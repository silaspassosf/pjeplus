"""Consulta INFOJUD via HTTP (sessão Playwright e-CAC) + gestão de endereços e certidão via API do PJe.

Uso principal: fluxo Argos (`pec_idpj` via `comunicacao_judicial_api`):
1. Antes de gravar as minutas, consulta o endereço de cada destinatário no INFOJUD (sem abrir abas).
2. Se o endereço do INFOJUD coincide com o da API do PJe (`API = INFOJUD`), gera apenas 1 minuta.
3. Se for diverso, localiza ou cadastra o endereço do INFOJUD na pessoa via API do PJe
   (`GET/POST /pessoas/{idPessoa}/enderecos`) e gera 2 minutas (API + INFOJUD) já com o endereço
   final vinculado — dispensando abrir modal de endereço ou CKEditor para trocar variável.
4. Ao final, junta automaticamente a certidão `Infojud - <nomes das partes pesquisadas>`
   (apenas partes do processo; sócios automáticos de CNPJ não entram na descrição).
5. Se a sessão do e-CAC não estiver autenticada no perfil Playwright, retorna `ativo=False`
   para fallback transparente no fluxo 2x padrão.
"""

from __future__ import annotations

import difflib
import html as html_lib
import http.cookiejar
import json
import logging
import re
import ssl
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

URL_ECAC_BASE = "https://cav.receita.fazenda.gov.br"
URL_BASE_CPF = "https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/detalheNICPF.asp?NI="
URL_BASE_CNPJ = "https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/detalheNICNPJ.asp?NI="
_USER_AGENT_FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:138.0) Gecko/20100101 Firefox/138.0"
_COOKIES_AUTENTICACAO_ECAC = ("COOKIECAV", "ASP.NET_SessionId", "ecacrlmp")

# Cache leve em memória para evitar reler cookies.sqlite/recovery.jsonlz4 a cada CPF no mesmo lote
_CACHE_COOKIES_ECAC: List[Dict[str, Any]] = []
_CACHE_COOKIE_JAR: Optional[http.cookiejar.CookieJar] = None


def _apenas_numeros(valor: Any) -> str:
    return re.sub(r"\D+", "", str(valor or ""))


def _norm(texto: Any) -> str:
    s = unicodedata.normalize("NFD", str(texto or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip().upper()


def _formatar_doc(doc: str) -> str:
    n = _apenas_numeros(doc)
    if len(n) == 11:
        return f"{n[:3]}.{n[3:6]}.{n[6:9]}-{n[9:]}"
    if len(n) == 14:
        return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"
    return str(doc or "").strip()


def _limpar_logradouro(txt: Any) -> str:
    s = _norm(txt)
    s = re.sub(r"[^A-Z0-9\s]", " ", s)
    s = re.sub(
        r"\b(RUA|R|AVENIDA|AV|ALAMEDA|AL|TRAVESSA|TV|TRAV|PRACA|PCA|ESTRADA|EST|ESTR|RODOVIA|ROD|"
        r"LARGO|VIELA|BECO|PASSAGEM|DOUTOR|DR|DRA|PROFESSOR|PROF|ENGENHEIRO|ENG|PRESIDENTE|PRES|"
        r"GENERAL|GEN|CORONEL|CEL|MARECHAL|MAL|SENADOR|SEN|DEPUTADO|DEP|DONA|SAO|SANTO|SANTA|"
        r"DE|DA|DO|DAS|DOS)\b",
        " ",
        s,
    )
    return re.sub(r"\s+", " ", s).strip()


def _norm_numero(num: Any) -> str:
    s = _norm(num)
    if not s or s in ("SN", "S/N", "SEM NUMERO", "0"):
        return ""
    dig = _apenas_numeros(s)
    return dig.lstrip("0") or s


def _similaridade(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _parse_endereco(raw: str) -> Dict[str, str]:
    """Separa logradouro, número e complemento (alinhado a RoboPJE/decjuiz.ts `parsearEnderecoRaw`)."""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return {"rua": "", "numero": "", "complemento": "", "cep": ""}

    cep = ""
    m_cep = re.search(r"\b(\d{5})-?(\d{3})\b", s)
    if m_cep:
        cep = m_cep.group(1) + m_cep.group(2)

    # Padrão com vírgula explícita: "RUA FULANO, 123, APTO 4" ou "RUA FULANO, S/N"
    m_virg = re.match(r"^([^,]+),\s*([0-9]+|S/?N)\b(.*)$", s, flags=re.IGNORECASE)
    if m_virg:
        rua = m_virg.group(1).strip()
        num = m_virg.group(2).strip().upper()
        comp = m_virg.group(3).lstrip(" ,-/").strip()
        return {"rua": rua, "numero": num, "complemento": comp, "cep": cep}

    # Padrão Receita Federal por tokens ("AL HONOLULU 33 TAMBORE"): primeiro token puramente numérico
    tokens = s.split(" ")
    idx_num = next((i for i, tok in enumerate(tokens) if re.fullmatch(r"\d+", tok)), -1)
    if idx_num > 0:
        rua = " ".join(tokens[:idx_num]).rstrip(" ,-").strip()
        num = tokens[idx_num]
        comp = " ".join(tokens[idx_num + 1:]).lstrip(" ,-/").strip()
        return {"rua": rua, "numero": num, "complemento": comp, "cep": cep}

    m_esp = re.match(r"^([^\d,]+?)\s+(\d{1,6})\b(.*)$", s)
    if m_esp:
        rua = m_esp.group(1).strip(" ,-")
        num = m_esp.group(2).strip()
        comp = m_esp.group(3).lstrip(" ,-/").strip()
        return {"rua": rua, "numero": num, "complemento": comp, "cep": cep}

    return {"rua": s, "numero": "", "complemento": "", "cep": cep}


class _DecjuizTableParser(HTMLParser):
    """Extrai pares (label, valor) das células `td.azulEsquerdaNeg` + próximo `td`."""

    def __init__(self) -> None:
        super().__init__()
        self.pares: List[Tuple[str, str]] = []
        self._in_td = False
        self._td_is_label = False
        self._aguardando_valor = False
        self._label_atual = ""
        self._buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag.lower() != "td":
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls = attr_map.get("class", "")
        self._in_td = True
        self._buf = []
        if "azulesquerdaneg" in cls.lower():
            self._td_is_label = True
            self._aguardando_valor = False
        else:
            self._td_is_label = False

    def handle_data(self, data: str) -> None:
        if self._in_td:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "td" or not self._in_td:
            return
        texto = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        self._in_td = False
        self._buf = []
        if self._td_is_label:
            self._label_atual = texto.replace(":", "").strip()
            self._aguardando_valor = True
            self._td_is_label = False
        elif self._aguardando_valor:
            self.pares.append((self._label_atual, texto))
            self._aguardando_valor = False
            self._label_atual = ""


def _extrair_pares_html(html_texto: str) -> List[Tuple[str, str]]:
    parser = _DecjuizTableParser()
    parser.feed(html_texto or "")
    return parser.pares


def _extrair_dados_cpf(html_texto: str) -> Dict[str, Any]:
    d: Dict[str, Any] = {
        "nome": "", "cpf": "", "cepRaw": "", "endRaw": "", "cep": "",
        "rua": "", "numero": "", "complemento": "", "bairro": "", "municipio": "", "uf": "",
    }
    for raw_label, valor in _extrair_pares_html(html_texto):
        label = _norm(raw_label)
        if "NOME" in label and ("COMPLETO" in label or not d["nome"]):
            if not any(k in label for k in ("MAE", "PAI", "MUNICIP")):
                d["nome"] = valor
        if label == "CPF" or "CPF" in label:
            d["cpf"] = _apenas_numeros(valor)
        if label == "CEP" or "CEP" in label:
            d["cepRaw"] = valor
        if label in ("ENDERECO", "RUA", "AVENIDA") or "ENDERE" in label or "LOGRADOURO" in label:
            if not d["endRaw"] or label == "ENDERECO" or "LOGRADOURO" in label:
                d["endRaw"] = valor
        if "COMPLEMENTO" in label:
            d["complemento"] = valor
        if "BAIRRO" in label:
            d["bairro"] = valor
        if "MUNICIP" in label or "MUNICI" in label or "CIDADE" in label:
            d["municipio"] = valor
        if label in ("UF", "ESTADO"):
            d["uf"] = valor

    if d["cepRaw"]:
        cep = _apenas_numeros(d["cepRaw"])
        if len(cep) == 7:
            cep = "0" + cep
        d["cep"] = cep
    if d["endRaw"]:
        addr = _parse_endereco(d["endRaw"])
        d["rua"] = addr["rua"]
        d["numero"] = addr["numero"]
        d["complemento"] = addr["complemento"] or d["complemento"]
    return d


def _extrair_dados_cnpj(html_texto: str) -> Dict[str, Any]:
    d: Dict[str, Any] = {
        "empresaNome": "", "empresaCep": "", "empresaEnderecoRaw": "", "empresaEndereco": None,
        "empresaBairro": "", "empresaMunicipio": "", "empresaUf": "",
        "cpfResponsavel": "", "cnpj": "", "logradouro": "", "complemento": "",
        "bairro": "", "municipio": "", "uf": "",
    }
    for raw_label, valor in _extrair_pares_html(html_texto):
        label = _norm(raw_label)
        if "CPF" in label and "RESP" in label:
            d["cpfResponsavel"] = _apenas_numeros(valor)
        if label == "CNPJ" or "CNPJ" in label:
            d["cnpj"] = _apenas_numeros(valor)
        if any(k in label for k in ("NOME EMPRESARIAL", "NOME FANTASIA", "RAZAO SOCIAL")):
            if not d["empresaNome"] or "EMPRESARIAL" in label or "RAZ" in label:
                d["empresaNome"] = valor
        if label == "CEP" or "CEP" in label:
            cep = _apenas_numeros(valor)
            if len(cep) == 7:
                cep = "0" + cep
            d["empresaCep"] = cep
        if label in ("ENDERECO", "RUA", "AVENIDA") or "ENDERE" in label or "LOGRADOURO" in label:
            if not d["empresaEnderecoRaw"] or label == "ENDERECO" or "LOGRADOURO" in label:
                d["empresaEnderecoRaw"] = valor
                d["empresaEndereco"] = _parse_endereco(valor)
                d["logradouro"] = d["empresaEndereco"]["rua"]
                d["complemento"] = d["empresaEndereco"]["complemento"]
        if "COMPLEMENTO" in label:
            d["complemento"] = valor
        if "BAIRRO" in label:
            d["bairro"] = valor
            d["empresaBairro"] = valor
        if "MUNICIP" in label or "MUNICI" in label or "CIDADE" in label:
            d["municipio"] = valor
            d["empresaMunicipio"] = valor
        if label in ("UF", "ESTADO"):
            d["uf"] = valor
            d["empresaUf"] = valor

    if not d["empresaEndereco"] and (d["logradouro"] or d["complemento"] or d["bairro"]):
        assembled = f"{d['logradouro']} {d['complemento']}".strip()
        d["empresaEnderecoRaw"] = assembled
        d["empresaEndereco"] = _parse_endereco(assembled)
    return d


def _obter_page_playwright(driver: Any) -> Any:
    if driver is None:
        return None
    for attr in ("page", "_page"):
        p = getattr(driver, attr, None)
        if p is not None:
            return p
    return None


def _decodificar_html_decjuiz(body_bytes: bytes, content_type: str = "") -> str:
    """Espelha `decodificarHtmlIso88591` de RoboPJE/src/modules/infojud/decjuiz.ts."""
    ct = str(content_type or "").lower()
    if any(k in ct for k in ("8859", "1252", "latin")):
        return body_bytes.decode("iso-8859-1", errors="replace")
    if "utf-8" in ct or "utf8" in ct:
        return body_bytes.decode("utf-8", errors="replace")
    try:
        return body_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return body_bytes.decode("iso-8859-1", errors="replace")


def _eh_pagina_sessao_inativa(html_txt: str, status: int = 200, final_url: str = "") -> bool:
    """Espelha `ehPaginaSessaoInativa` de RoboPJE/src/modules/infojud/decjuiz.ts."""
    if status in (401, 403) or status >= 500:
        return True
    url_l = str(final_url or "").lower()
    if any(k in url_l for k in ("/autenticacao/", "acesso.gov.br", "/login", "ecac/default")):
        return True
    tem_celula = bool(re.search(r"\bazulEsquerdaNeg\b", html_txt or "", flags=re.IGNORECASE))
    if re.search(r"autenticacao/login|formul[aá]rio de login", html_txt or "", flags=re.IGNORECASE):
        return True
    if not tem_celula:
        texto = re.sub(r"<[^>]+>", " ", html_txt or "")
        if re.search(
            r"(acesso\.gov\.br|certificado\s+digital|sess[aã]o\s+expirada|autentica[cç][aã]o|"
            r"fa[cç]a\s+login|entrar\s+com\s+gov\.br|acesso\s+negado|acessar\s+o\s+e-?cac)",
            texto,
            flags=re.IGNORECASE,
        ):
            return True
    return False


def _tem_cookies_sessao_ecac(cookies: List[Dict[str, Any]]) -> bool:
    nomes = {str(c.get("name") or "") for c in cookies if isinstance(c, dict)}
    return bool(nomes.intersection(_COOKIES_AUTENTICACAO_ECAC))


def _extrair_cookies_do_contexto_pw(driver: Any) -> List[Dict[str, Any]]:
    page = _obter_page_playwright(driver)
    if page is None or not hasattr(page, "context"):
        return []
    try:
        raw = page.context.cookies([URL_ECAC_BASE])
        return [dict(c) for c in (raw or []) if isinstance(c, dict) and c.get("name")]
    except Exception:
        return []


def _extrair_cookies_firefox_ou_arquivo(perfil: Optional[str] = None) -> Tuple[List[Dict[str, Any]], str]:
    """Lê cookies do e-CAC (persistentes + HttpOnly de sessão em recovery.jsonlz4) do Firefox ativo ou JSON."""
    raiz = Path(__file__).resolve().parent.parent
    tools_dir = raiz / "tools"
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))

    # 1) Firefox ativo via tools/probe_ecac_sessao.py
    try:
        from probe_ecac_sessao import extrair_cookies_firefox, localizar_perfil_firefox  # type: ignore

        prof = localizar_perfil_firefox(perfil)
        cookies = extrair_cookies_firefox(prof, incluir_sso=False)
        if cookies:
            return cookies, f"firefox:{prof.name}"
    except Exception as e_ff:
        logger.debug("[INFOJUD_API] Leitura de cookies do Firefox ativo indisponível: %s", e_ff)

    # 2) Fallback: tools/ecac_sessao.json salvo previamente
    json_path = tools_dir / "ecac_sessao.json"
    if json_path.is_file():
        try:
            dados = json.loads(json_path.read_text(encoding="utf-8"))
            cookies = dados.get("cookies") or []
            if isinstance(cookies, list) and cookies:
                return cookies, f"arquivo:{json_path.name}"
        except Exception as e_js:
            logger.debug("[INFOJUD_API] Falha ao ler %s: %s", json_path, e_js)

    return [], "nenhuma"


def _injetar_cookies_no_contexto_pw(driver: Any, cookies: List[Dict[str, Any]]) -> bool:
    """Injeta cookies do e-CAC no `page.context` do Playwright quando disponível."""
    page = _obter_page_playwright(driver)
    if page is None or not hasattr(page, "context") or not cookies:
        return False
    try:
        limpos: List[Dict[str, Any]] = []
        for c in cookies:
            if not isinstance(c, dict) or not c.get("name") or not c.get("domain"):
                continue
            item: Dict[str, Any] = {
                "name": str(c["name"]),
                "value": str(c.get("value") or ""),
                "domain": str(c["domain"]),
                "path": str(c.get("path") or "/"),
                "secure": bool(c.get("secure")),
                "httpOnly": bool(c.get("httpOnly")),
            }
            if c.get("expires") is not None:
                try:
                    item["expires"] = float(c["expires"])
                except Exception:
                    pass
            ss = c.get("sameSite")
            if ss in ("Strict", "Lax", "None"):
                if ss == "None" and not item["secure"]:
                    ss = "Lax"
                item["sameSite"] = ss
            limpos.append(item)
        if limpos:
            page.context.add_cookies(limpos)
            return True
    except Exception as e:
        logger.debug("[INFOJUD_API] Falha ao injetar cookies no Playwright: %s", e)
    return False


def _popular_cookie_jar(cookies: List[Dict[str, Any]]) -> http.cookiejar.CookieJar:
    cj = http.cookiejar.CookieJar()
    for c in cookies:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        domain = str(c.get("domain") or "cav.receita.fazenda.gov.br")
        domain_dot = domain.startswith(".")
        path = str(c.get("path") or "/")
        exp = c.get("expires")
        try:
            exp_int = int(float(exp)) if exp is not None else None
        except Exception:
            exp_int = None
        cookie = http.cookiejar.Cookie(
            version=0,
            name=str(c["name"]),
            value=str(c.get("value") or ""),
            port=None,
            port_specified=False,
            domain=domain,
            domain_specified=True,
            domain_initial_dot=domain_dot,
            path=path,
            path_specified=True,
            secure=bool(c.get("secure")),
            expires=exp_int,
            discard=exp_int is None,
            comment=None,
            comment_url=None,
            rest={"HttpOnly": None} if c.get("httpOnly") else {},
            rfc2109=False,
        )
        cj.set_cookie(cookie)
    return cj


def sincronizar_cookies_ecac(
    driver: Any = None,
    perfil: Optional[str] = None,
    forcar: bool = False,
) -> Dict[str, Any]:
    """Carrega cookies e-CAC (Playwright -> Firefox ativo -> ecac_sessao.json) e sincroniza no driver."""
    global _CACHE_COOKIES_ECAC, _CACHE_COOKIE_JAR

    if not forcar and _CACHE_COOKIES_ECAC and _tem_cookies_sessao_ecac(_CACHE_COOKIES_ECAC):
        if driver is not None and not _tem_cookies_sessao_ecac(_extrair_cookies_do_contexto_pw(driver)):
            _injetar_cookies_no_contexto_pw(driver, _CACHE_COOKIES_ECAC)
        return {
            "ok": True,
            "origem": "cache",
            "qtd": len(_CACHE_COOKIES_ECAC),
            "autenticado": True,
            "injetado_pw": False,
        }

    # 1) Se não forçou refresh, tenta aproveitar cookies já existentes no contexto Playwright
    if not forcar and driver is not None:
        pw_cookies = _extrair_cookies_do_contexto_pw(driver)
        if _tem_cookies_sessao_ecac(pw_cookies):
            _CACHE_COOKIES_ECAC = pw_cookies
            _CACHE_COOKIE_JAR = _popular_cookie_jar(pw_cookies)
            return {
                "ok": True,
                "origem": "playwright",
                "qtd": len(pw_cookies),
                "autenticado": True,
                "injetado_pw": False,
            }

    # 2) Extrai do Firefox ativo (cookies.sqlite + recovery.jsonlz4) ou tools/ecac_sessao.json
    ff_cookies, origem = _extrair_cookies_firefox_ou_arquivo(perfil=perfil)
    if ff_cookies:
        _CACHE_COOKIES_ECAC = ff_cookies
        _CACHE_COOKIE_JAR = _popular_cookie_jar(ff_cookies)
        injetado = _injetar_cookies_no_contexto_pw(driver, ff_cookies) if driver is not None else False
        tem_auth = _tem_cookies_sessao_ecac(ff_cookies)
        logger.info(
            "[INFOJUD_API] Sessão e-CAC sincronizada (%s): %d cookies | auth=%s | injetado_pw=%s",
            origem,
            len(ff_cookies),
            tem_auth,
            injetado,
        )
        return {
            "ok": tem_auth,
            "origem": origem,
            "qtd": len(ff_cookies),
            "autenticado": tem_auth,
            "injetado_pw": injetado,
        }

    return {"ok": False, "origem": "nenhuma", "qtd": 0, "autenticado": False, "injetado_pw": False}


def _http_get_decjuiz_urllib(url: str, cookie_jar: http.cookiejar.CookieJar, timeout_s: float = 15.0) -> Tuple[int, str, str, bytes]:
    """GET direto em `cav.receita.fazenda.gov.br` via urllib (evita ECONNRESET/cert do Node.js Playwright)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "cav.receita.fazenda.gov.br":
        raise ValueError(f"URL não permitida no cliente INFOJUD: {url}")

    # Cadeia ICP-Brasil da Receita Federal não vem no bundle padrão do Python/Node no Windows
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl_ctx),
        urllib.request.HTTPCookieProcessor(cookie_jar),
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT_FIREFOX,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": f"{URL_ECAC_BASE}/Servicos/ATSDR/Decjuiz/principal.asp",
        },
        method="GET",
    )
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            final_url = str(resp.geturl() or url)
            content_type = str(resp.headers.get("Content-Type") or "")
            body_bytes = resp.read()
            return status, final_url, content_type, body_bytes
    except urllib.error.HTTPError as he:
        body_bytes = he.read() if hasattr(he, "read") else b""
        content_type = str(he.headers.get("Content-Type") or "") if he.headers else ""
        return int(he.code), str(he.geturl() or url), content_type, body_bytes


def _get_html_decjuiz(driver: Any, url: str) -> Dict[str, Any]:
    """Busca HTML da página Decjuiz via HTTP direto com cookies do e-CAC sincronizados (Playwright/Firefox)."""
    global _CACHE_COOKIE_JAR

    sync = sincronizar_cookies_ecac(driver=driver, forcar=False)
    if not sync.get("autenticado") or _CACHE_COOKIE_JAR is None:
        sync = sincronizar_cookies_ecac(driver=driver, forcar=True)
        if not sync.get("autenticado") or _CACHE_COOKIE_JAR is None:
            return {"ok": False, "motivo": "nao_autenticado", "status": 0}

    for tentativa in range(2):
        try:
            status, final_url, content_type, body_bytes = _http_get_decjuiz_urllib(url, _CACHE_COOKIE_JAR, timeout_s=15.0)
            html_txt = _decodificar_html_decjuiz(body_bytes, content_type)
            if _eh_pagina_sessao_inativa(html_txt, status=status, final_url=final_url):
                if tentativa == 0:
                    # Sessão em cache pode ter expirado — recarrega cookies frescos do Firefox ativo 1x
                    sync_refresh = sincronizar_cookies_ecac(driver=driver, forcar=True)
                    if sync_refresh.get("autenticado") and _CACHE_COOKIE_JAR is not None:
                        continue
                return {"ok": False, "motivo": "nao_autenticado", "status": status}
            return {"ok": True, "html": html_txt, "status": status, "final_url": final_url}
        except Exception as e:
            msg_curta = str(e).splitlines()[0][:140]
            logger.warning("[INFOJUD_API] Erro HTTP Decjuiz (%s): %s: %s", url, type(e).__name__, msg_curta)
            return {"ok": False, "motivo": f"erro_http:{type(e).__name__}:{msg_curta}"}
    return {"ok": False, "motivo": "nao_autenticado", "status": 0}


def consultar_doc_infojud_http(driver: Any, doc: str) -> Dict[str, Any]:
    """Consulta CPF (11) ou CNPJ (14 + sócio responsável) no INFOJUD via HTTP direto."""
    doc_num = _apenas_numeros(doc)
    if len(doc_num) not in (11, 14):
        return {"ok": False, "motivo": "doc_invalido"}

    if len(doc_num) == 11:
        r_cpf = _get_html_decjuiz(driver, URL_BASE_CPF + doc_num)
        if not r_cpf.get("ok"):
            return r_cpf
        html_txt = r_cpf.get("html") or ""
        if "Nenhum registro" in html_txt or "Erro" in html_txt and "azulEsquerdaNeg" not in html_txt:
            return {"ok": False, "motivo": "nenhum_registro"}
        dados = _extrair_dados_cpf(html_txt)
        if dados.get("cep") or dados.get("rua") or dados.get("endRaw"):
            dados["tipoOrigem"] = "CPF_DIRETO"
            return {"ok": True, "dados": dados}
        return {"ok": False, "motivo": "dados_incompletos"}

    r_cnpj = _get_html_decjuiz(driver, URL_BASE_CNPJ + doc_num)
    if not r_cnpj.get("ok"):
        return r_cnpj
    html_cnpj = r_cnpj.get("html") or ""
    if "Nenhum registro" in html_cnpj or ("Erro" in html_cnpj and "azulEsquerdaNeg" not in html_cnpj):
        return {"ok": False, "motivo": "nenhum_registro"}

    cnpj_dados = _extrair_dados_cnpj(html_cnpj)
    cpf_resp = cnpj_dados.get("cpfResponsavel") or ""
    if len(cpf_resp) == 11:
        r_socio = _get_html_decjuiz(driver, URL_BASE_CPF + cpf_resp)
        if r_socio.get("ok"):
            html_socio = r_socio.get("html") or ""
            if "Nenhum registro" not in html_socio:
                cpf_dados = _extrair_dados_cpf(html_socio)
                if cpf_dados.get("cep") or cpf_dados.get("rua") or cpf_dados.get("endRaw"):
                    merged = dict(cnpj_dados)
                    merged.update(cpf_dados)
                    merged["tipoOrigem"] = "CNPJ_NORMAL"
                    return {"ok": True, "dados": merged}

    if cnpj_dados.get("empresaNome") and (cnpj_dados.get("empresaEnderecoRaw") or cnpj_dados.get("empresaCep")):
        cnpj_dados["tipoOrigem"] = "CNPJ_NORMAL"
        return {"ok": True, "dados": cnpj_dados}
    return {"ok": False, "motivo": "dados_incompletos"}


def _extrair_cep_obj_pje(end_obj: Dict[str, Any]) -> str:
    if not isinstance(end_obj, dict):
        return ""
    cep_raw = end_obj.get("cep")
    if isinstance(cep_raw, dict):
        return _apenas_numeros(cep_raw.get("numero") or cep_raw.get("codigo") or cep_raw.get("cep") or "")
    return _apenas_numeros(cep_raw or end_obj.get("nroCep") or end_obj.get("numeroCep") or "")


def enderecos_iguais_pje_infojud(end_pje: Optional[Dict[str, Any]], d: Dict[str, Any]) -> bool:
    """Compara objeto endereço da API do PJe com dados retornados pelo INFOJUD."""
    if not isinstance(end_pje, dict) or not isinstance(d, dict):
        return False

    cep_pje = _extrair_cep_obj_pje(end_pje)
    rua_pje = _limpar_logradouro(end_pje.get("logradouro") or end_pje.get("nomeLogradouro") or end_pje.get("rua") or "")
    num_pje = _norm_numero(end_pje.get("numero") or end_pje.get("numeroEndereco") or "")
    comp_pje = _norm(end_pje.get("complemento") or "")

    candidatos: List[Dict[str, str]] = []
    if d.get("cep") or d.get("rua") or d.get("endRaw"):
        candidatos.append({
            "cep": _apenas_numeros(d.get("cep") or ""),
            "rua": _limpar_logradouro(d.get("rua") or d.get("endRaw") or ""),
            "numero": _norm_numero(d.get("numero") or ""),
            "complemento": _norm(d.get("complemento") or ""),
        })
    if d.get("empresaEndereco") or d.get("empresaEnderecoRaw") or d.get("empresaCep"):
        emp_end = d.get("empresaEndereco") or _parse_endereco(d.get("empresaEnderecoRaw") or "")
        candidatos.append({
            "cep": _apenas_numeros(d.get("empresaCep") or emp_end.get("cep") or ""),
            "rua": _limpar_logradouro(emp_end.get("rua") or d.get("empresaEnderecoRaw") or ""),
            "numero": _norm_numero(emp_end.get("numero") or ""),
            "complemento": _norm(emp_end.get("complemento") or ""),
        })

    for c in candidatos:
        if len(cep_pje) == 8 and len(c["cep"]) == 8 and cep_pje != c["cep"]:
            continue
        if num_pje and c["numero"] and num_pje != c["numero"]:
            continue
        if not rua_pje or not c["rua"]:
            if len(cep_pje) == 8 and cep_pje == c["cep"] and num_pje == c["numero"]:
                return True
            continue
        sim = _similaridade(rua_pje, c["rua"])
        match_rua = sim >= 0.68 or (rua_pje in c["rua"]) or (c["rua"] in rua_pje)
        if not match_rua:
            continue
        if comp_pje and c["complemento"]:
            nums_pje = "-".join(re.findall(r"\d+", comp_pje))
            nums_novo = "-".join(re.findall(r"\d+", c["complemento"]))
            if nums_pje and nums_novo and nums_pje != nums_novo:
                continue
        if (len(cep_pje) == 8 and cep_pje == c["cep"]) or sim >= 0.85:
            return True
    return False


def resolver_ou_cadastrar_endereco_infojud(
    client: Any,
    id_pessoa: Any,
    d: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Localiza o endereço INFOJUD já cadastrado na pessoa ou inclui via API de CEP + POST /enderecos."""
    cep_alvo = _apenas_numeros(d.get("cep") or d.get("empresaCep") or "")
    if len(cep_alvo) == 7:
        cep_alvo = "0" + cep_alvo
    if len(cep_alvo) != 8:
        return None

    emp_end = d.get("empresaEndereco") if isinstance(d.get("empresaEndereco"), dict) else {}
    rua_alvo = d.get("rua") or emp_end.get("rua") or d.get("logradouro") or d.get("endRaw") or d.get("empresaEnderecoRaw") or ""
    num_alvo = d.get("numero") or emp_end.get("numero") or ""
    comp_alvo = d.get("complemento") or emp_end.get("complemento") or ""
    if d.get("empresaNome") and d.get("nome"):
        sufixo = f"N/P {str(d['nome']).strip()}"
        comp_alvo = f"{comp_alvo} {sufixo}".strip() if comp_alvo else sufixo

    # 1) Verifica se já existe na lista de endereços da pessoa
    if id_pessoa:
        res_ends = client.request_gateway("GET", f"/pje-comum-api/api/pessoas/{int(id_pessoa)}/enderecos")
        if res_ends.get("ok") and isinstance(res_ends.get("data"), list):
            for e in res_ends["data"]:
                if isinstance(e, dict) and enderecos_iguais_pje_infojud(e, d):
                    logger.info("[INFOJUD_API] Endereço INFOJUD já cadastrado reutilizado (id=%s, cep=%s)", e.get("id"), e.get("nroCep"))
                    return e

    # 2) Consulta dados oficiais do CEP no PJe e cadastra o endereço na pessoa
    res_cep = client.request_gateway("GET", f"/pje-comum-api/api/cep/{cep_alvo}")
    cep_data = res_cep.get("data") if (res_cep.get("ok") and isinstance(res_cep.get("data"), dict)) else {}
    nro_cep_fmt = cep_data.get("numero") or f"{cep_alvo[:5]}-{cep_alvo[5:]}"

    payload_novo: Dict[str, Any] = {
        "logradouro": cep_data.get("nomeLogradouro") or rua_alvo,
        "numero": str(num_alvo or "").strip(),
        "complemento": str(comp_alvo or "").strip(),
        "bairro": cep_data.get("nomeBairro") or d.get("bairro") or "",
        "nroCep": nro_cep_fmt,
        "correspondencia": False,
        "situacao": "P",
        "pais": {"id": 271, "codigo": "076", "descricao": "Brasil"},
    }
    if cep_data.get("idMunicipio"):
        payload_novo["idMunicipio"] = int(cep_data["idMunicipio"])
    if cep_data.get("nomeMunicipio") or d.get("municipio"):
        payload_novo["municipio"] = cep_data.get("nomeMunicipio") or d.get("municipio")
    if cep_data.get("idEstado") or cep_data.get("siglaUf") or d.get("uf"):
        payload_novo["estado"] = {
            "id": int(cep_data.get("idEstado") or 26),
            "sigla": cep_data.get("siglaUf") or d.get("uf") or "SP",
            "descricao": cep_data.get("nomeEstado") or cep_data.get("siglaUf") or d.get("uf") or "SP",
        }

    if id_pessoa:
        payload_novo["idPessoa"] = int(id_pessoa)
        for ep in (
            f"/pje-comum-api/api/pessoas/{int(id_pessoa)}/enderecos",
            "/pje-comum-api/api/enderecos",
        ):
            res_add = client.request_gateway(
                "POST",
                ep,
                json_data=payload_novo,
                headers={"Content-Type": "application/json"},
            )
            if res_add.get("ok") and isinstance(res_add.get("data"), dict) and res_add["data"].get("id"):
                logger.info("[INFOJUD_API] Endereço INFOJUD (CEP %s) incluído via %s (id=%s)", nro_cep_fmt, ep, res_add["data"].get("id"))
                return res_add["data"]

    return payload_novo


def _formatar_endereco_certidao(d: Dict[str, Any], empresa: bool = False) -> str:
    if empresa and d.get("empresaEnderecoRaw"):
        partes = [str(d["empresaEnderecoRaw"]).strip()]
        b_emp = _norm(d.get("empresaBairro") or "")
        if b_emp and b_emp not in _norm(partes[0]):
            partes.append(b_emp)
        cid_emp = "/".join(p for p in (_norm(d.get("empresaMunicipio")), _norm(d.get("empresaUf"))) if p)
        if cid_emp:
            partes.append(cid_emp)
        cep = _apenas_numeros(d.get("empresaCep") or "")
        if len(cep) == 8:
            cep_fmt = f"{cep[:5]}-{cep[5:]}"
            if cep_fmt not in partes[0] and cep not in partes[0]:
                partes.append(f"CEP: {cep_fmt}")
        return " - ".join(p for p in partes if p)

    partes: List[str] = []
    if d.get("rua"):
        partes.append(_norm(d["rua"]))
    if d.get("numero"):
        partes.append(_norm(d["numero"]))
    if d.get("complemento"):
        partes.append(_norm(d["complemento"]))
    if d.get("bairro"):
        partes.append(_norm(d["bairro"]))
    end = ", ".join(p for p in partes if p)
    cidade_uf = "/".join(p for p in (_norm(d.get("municipio")), _norm(d.get("uf"))) if p)
    if cidade_uf:
        end += (" - " if end else "") + cidade_uf
    cep = _apenas_numeros(d.get("cep") or "")
    if len(cep) == 8:
        end += (" - CEP: " if end else "CEP: ") + f"{cep[:5]}-{cep[5:]}"
    return end.strip() or "Endereço não informado"


def _construir_html_certidao(itens: List[Dict[str, Any]]) -> str:
    style_titulo = "font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:center;text-indent:4.5cm;"
    style_corpo = "font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify;text-indent:4.5cm;"
    style_socio = "font-size:12pt;line-height:1.5;margin-left:1cm;text-align:justify;text-indent:4.5cm;"

    partes_html = [
        f'<p style="{style_titulo}" class="corpo"><strong>JUNTADA - pesquisa INFOJUD</strong></p>',
        f'<p class="corpo" style="{style_corpo}">Nessa data, procedo à juntada de pesquisa INFOJUD de endereços:</p>',
    ]
    for idx, bloco in enumerate(itens, start=1):
        nome = html_lib.escape(str(bloco.get("nome") or "Parte").strip())
        doc = html_lib.escape(str(bloco.get("documento") or "").strip())
        end = html_lib.escape(str(bloco.get("endereco") or "Endereço não informado").strip())
        if bloco.get("tipo") == "EMPRESA":
            partes_html.append(f'<p class="corpo" style="{style_corpo}"><strong>{idx}. {nome} - CNPJ {doc}</strong></p>')
            socio = bloco.get("socio")
            if isinstance(socio, dict) and socio.get("nome"):
                partes_html.append(f'<p class="corpo" style="{style_corpo}">{end}</p>')
                s_nome = html_lib.escape(str(socio.get("nome") or "").strip())
                s_cpf = html_lib.escape(str(socio.get("cpf") or "").strip())
                s_end = html_lib.escape(str(socio.get("endereco") or "Endereço não informado").strip())
                partes_html.append(f'<p class="corpo" style="{style_socio}"><u>{s_nome} (sócio desta empresa) - CPF {s_cpf}</u></p>')
                partes_html.append(f'<p class="corpo" style="{style_socio}">{s_end}</p>')
            else:
                partes_html.append(f'<p class="corpo" style="{style_corpo}">{end}</p>')
        else:
            partes_html.append(f'<p class="corpo" style="{style_corpo}"><strong>{idx}. {nome} - CPF {doc}</strong></p>')
            partes_html.append(f'<p class="corpo" style="{style_corpo}">{end}</p>')
    return "".join(partes_html)


def anexar_certidao_infojud_api(client: Any, pid: int, itens_certidao: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Junta certidão HTML de pesquisa INFOJUD via API (`/documentos/minuta/A/metadados`)."""
    if not itens_certidao:
        return {"ok": False, "motivo": "sem_itens"}

    vistos: set = set()
    nomes_partes: List[str] = []
    for it in itens_certidao:
        nm = str(it.get("nome") or "").strip()
        if nm and nm.lower() not in vistos:
            vistos.add(nm.lower())
            nomes_partes.append(nm)
    descricao = f"Infojud - {', '.join(nomes_partes)}" if nomes_partes else "Infojud"

    res_param = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/A/parametros")
    if not res_param.get("ok") or not isinstance(res_param.get("data"), dict):
        return {"ok": False, "motivo": "erro_parametros_A"}
    pdata = res_param["data"]
    estruturas = pdata.get("estruturasDocumento") or []
    estrutura = next((e for e in estruturas if e.get("padraoFuncionalidade")), estruturas[0] if estruturas else None)
    tipos_rec = pdata.get("tiposDocumentoProcessoRecurso") or []
    tipo_entry = next(
        (x for x in tipos_rec if _norm((x.get("tipo") or {}).get("nomeTipoProcessoDocumento")) == "CERTIDAO"),
        next((x for x in tipos_rec if "CERTID" in _norm((x.get("tipo") or {}).get("nomeTipoProcessoDocumento"))), tipos_rec[0] if tipos_rec else None),
    )
    if not tipo_entry or not isinstance(tipo_entry.get("tipo"), dict):
        return {"ok": False, "motivo": "tipo_certidao_nao_encontrado"}
    tipo_obj = tipo_entry["tipo"]

    meta_payload: Dict[str, Any] = {
        "responder": True,
        "estruturaDocumento": estrutura,
        "numComentariosNaoLidos": 0,
        "tipoArquivo": "HTML",
        "tipo": tipo_obj.get("nomeTipoProcessoDocumento", "Certidão"),
        "anexos": [],
        "titulo": descricao,
        "idTipo": int(tipo_obj["id"]),
        "sigiloso": False,
    }
    res_ex = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/A/metadados")
    if res_ex.get("ok") and isinstance(res_ex.get("data"), dict) and res_ex["data"].get("id"):
        for k in ("id", "version", "idBin", "md5", "idProcesso"):
            if res_ex["data"].get(k) is not None:
                meta_payload[k] = res_ex["data"][k]

    res_meta = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/A/metadados",
        json_data=meta_payload,
        headers={"Content-Type": "application/json"},
    )
    if not res_meta.get("ok") or not isinstance(res_meta.get("data"), dict) or not res_meta["data"].get("id"):
        return {"ok": False, "motivo": f"erro_meta:{res_meta.get('error')}"}
    meta = res_meta["data"]
    id_doc = int(meta["id"])

    res_min = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}")
    min_data = res_min.get("data") if (res_min.get("ok") and isinstance(res_min.get("data"), dict)) else {}
    topicos = [dict(t) for t in (min_data.get("topicos") or []) if isinstance(t, dict)]
    if not topicos:
        topicos = [{"tipo": "TEXTO", "titulo": "Conteúdo principal", "exibirTitulo": False, "somenteLeitura": False, "numerado": False, "conteudo": ""}]
    alvo = next((t for t in topicos if not t.get("somenteLeitura")), topicos[0])
    alvo["conteudo"] = _construir_html_certidao(itens_certidao)

    put_body: Dict[str, Any] = {"topicos": topicos}
    ver = min_data.get("version") if min_data.get("version") is not None else meta.get("version")
    md5 = min_data.get("md5") or meta.get("md5")
    if ver is not None:
        put_body["version"] = ver
    if md5:
        put_body["md5"] = md5

    res_put = client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
        json_data=put_body,
        headers={"Content-Type": "application/json"},
    )
    if not res_put.get("ok"):
        return {"ok": False, "motivo": f"erro_put:{res_put.get('error')}"}
    logger.info("[INFOJUD_API] Certidão juntada via API: idDoc=%s | descricao='%s'", id_doc, descricao)
    return {"ok": True, "idDoc": id_doc, "descricao": descricao}


def preparar_enderecos_infojud_para_destinatarios(
    driver: Any,
    client: Any,
    destinatarios: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Consulta INFOJUD para os destinatários e resolve a lista exata de endereços antes de salvar minutas.

    Retorna:
      - `ativo`: True se a sessão e-CAC respondeu e ao menos 1 destinatário foi consultado;
                 False se e-CAC estiver deslogado (fallback seguro para 2x padrão).
      - `enderecos_por_pessoa`: `{id_pessoa: [end_api]}` (se igual) ou `{id_pessoa: [end_api, end_infojud]}` (se diverso).
      - `itens_certidao`: lista estruturada para juntada automática da certidão INFOJUD.
    """
    enderecos_por_pessoa: Dict[int, List[Optional[Dict[str, Any]]]] = {}
    itens_certidao: List[Dict[str, Any]] = []
    docs_vistos: set = set()
    consultados_ok = 0

    for dest in destinatarios:
        id_pessoa = dest.get("idPessoa") or (dest.get("pessoa") or {}).get("id")
        doc_raw = (
            dest.get("documento")
            or (dest.get("parteProcessualResumo") or {}).get("numeroDocumentoPrincipal")
            or dest.get("cpfCnpj")
            or ""
        )
        doc_num = _apenas_numeros(doc_raw)
        if not id_pessoa or len(doc_num) not in (11, 14):
            continue

        res = consultar_doc_infojud_http(driver, doc_num)
        if not res.get("ok"):
            if res.get("motivo") == "nao_autenticado":
                logger.info("[INFOJUD_API] Sessão e-CAC inativa no Playwright — fallback para pec_idpj 2x padrão")
                return {"ativo": False, "motivo": "nao_autenticado", "enderecos_por_pessoa": {}, "itens_certidao": []}
            logger.info("[INFOJUD_API] Sem retorno INFOJUD para %s (%s) — mantendo endereço padrão", _formatar_doc(doc_num), res.get("motivo"))
            continue

        consultados_ok += 1
        d = res["dados"]
        end_api = dest.get("endereco")
        igual_pje = enderecos_iguais_pje_infojud(end_api, d)
        nome_parte = str(dest.get("nome") or dest.get("nomeParte") or d.get("empresaNome") or d.get("nome") or "Parte").strip()

        if igual_pje:
            logger.info("[INFOJUD_API] %s (%s): API = INFOJUD — gerando 1 única minuta", nome_parte, _formatar_doc(doc_num))
            enderecos_por_pessoa[int(id_pessoa)] = [end_api]
        else:
            end_infojud = resolver_ou_cadastrar_endereco_infojud(client, id_pessoa, d)
            if end_infojud:
                logger.info("[INFOJUD_API] %s (%s): endereço diverso — gerando 2 minutas (API + INFOJUD)", nome_parte, _formatar_doc(doc_num))
                enderecos_por_pessoa[int(id_pessoa)] = [end_api, end_infojud] if end_api else [end_infojud]
            else:
                logger.warning("[INFOJUD_API] %s (%s): endereço diverso mas não cadastrado via API — mantendo 2x", nome_parte, _formatar_doc(doc_num))
                enderecos_por_pessoa[int(id_pessoa)] = [end_api, end_api]

        if doc_num not in docs_vistos:
            docs_vistos.add(doc_num)
            if len(doc_num) == 14:
                itens_certidao.append({
                    "tipo": "EMPRESA",
                    "nome": (d.get("empresaNome") or nome_parte).strip(),
                    "documento": _formatar_doc(doc_num),
                    "endereco": _formatar_endereco_certidao(d, empresa=True),
                    "socio": (
                        {
                            "nome": str(d.get("nome") or "").strip(),
                            "cpf": _formatar_doc(d.get("cpf") or ""),
                            "endereco": _formatar_endereco_certidao(d, empresa=False),
                        }
                        if (d.get("nome") and d.get("cpf"))
                        else None
                    ),
                })
            else:
                itens_certidao.append({
                    "tipo": "PF",
                    "nome": (d.get("nome") or nome_parte).strip(),
                    "documento": _formatar_doc(doc_num),
                    "endereco": _formatar_endereco_certidao(d, empresa=False),
                    "socio": None,
                })

    return {
        "ativo": consultados_ok > 0,
        "motivo": "ok" if consultados_ok > 0 else "nenhum_consultado",
        "enderecos_por_pessoa": enderecos_por_pessoa,
        "itens_certidao": itens_certidao,
    }
