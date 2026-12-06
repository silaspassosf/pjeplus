# -*- coding: utf-8 -*-
"""Camada de coleta via API REST do PJe para o Buscador Automatico de Padroes."""

from __future__ import annotations

import base64
import copy
import html as html_lib
import importlib.util
import io
import json
import logging
import os
import re
import socket
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import unquote, urlparse

import requests
from requests.adapters import HTTPAdapter

from .tipos import AtoJudicialEncontrado, ModeloPJe

logger = logging.getLogger("peticao.buscador.coleta")

DEFAULT_ORIGIN = "https://pje.trt2.jus.br"
DEFAULT_TIMEOUT: Tuple[int, int] = (10, 30)

_BIDI_CLIENT_CACHE: Any = None
_BIDI_CLIENT_LOCK = threading.Lock()

_RE_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_RE_SCRIPT_STYLE = re.compile(
    r"<(script|style|noscript)\b[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)
_RE_BLOCK_TAGS = re.compile(
    r"</?(?:p|br|div|tr|li|h[1-6]|blockquote|hr|section|article|header|footer)\b[^>]*>",
    re.IGNORECASE,
)
_RE_ANY_TAG = re.compile(r"<[^>]+>")
_RE_HTML_DETECT = re.compile(
    r"<(?:html|head|body|div|p|br|span|table|tr|td|h[1-6]|ul|ol|li|strong|b|em|i)\b",
    re.IGNORECASE,
)
_RE_HORIZONTAL_WS = re.compile(r"[ \t\f\v]+")
_RE_EXCESS_NEWLINES = re.compile(r"\n{3,}")

_TAGS_BLOCO = (
    "p",
    "div",
    "tr",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "blockquote",
    "section",
    "article",
    "header",
    "footer",
    "pre",
)

_TERMOS_DECISORIOS_FORTES = ("despacho", "decis", "sentenc")
_TERMOS_DECISORIOS_AMPLOS = (
    "despacho",
    "decis",
    "sentenc",
    "1-andrei",
    "minuta",
    "conhecimento",
    "liquidacao",
    "execucao",
    "recurso",
    "admissibilidade",
    "agravo",
    "embargos",
)
_RE_EXCLUSAO_PASTA = re.compile(
    r"(?:\bcertid|\bintimac|\bcomunicac|\boficio|\bmandado|\balvara|\batas?\b|\bedital|\bcarta)",
    re.IGNORECASE,
)

_CHAVES_HTML_DOC = (
    "modeloDocumento",
    "conteudoHtml",
    "conteudo",
    "html",
    "texto",
)
_CHAVES_CORPO_MODELO = (
    "conteudo",
    "corpo",
    "modeloDocumento",
    "conteudoHtml",
    "html",
    "texto",
)
_CHAVES_BASE64_DOC = (
    "conteudoBase64",
    "arquivo",
    "pdf",
    "bytes",
    "conteudo",
)


def _normalizar_base_url(url_ou_host: str, fallback: str = DEFAULT_ORIGIN) -> str:
    bruto = (url_ou_host or "").strip() or fallback
    if not bruto.startswith(("http://", "https://")):
        bruto = f"https://{bruto}"
    return bruto.rstrip("/")


def _extrair_dominio_base(base_url: str) -> str:
    host = (urlparse(base_url).hostname or "pje.trt2.jus.br").lower()
    partes = [p for p in host.split(".") if p]
    if len(partes) >= 3 and partes[0] in ("pje", "www", "sso"):
        return ".".join(partes[1:])
    if len(partes) >= 4:
        return ".".join(partes[1:])
    return host


def _extrair_xsrf_token(session: requests.Session) -> str:
    candidato_ci = ""
    for cookie in session.cookies:
        nome = cookie.name or ""
        if nome == "Xsrf-Token" and cookie.value:
            return unquote(cookie.value)
        if nome.lower() == "xsrf-token" and cookie.value and not candidato_ci:
            candidato_ci = unquote(cookie.value)
    return candidato_ci


def _montar_adapter(session: requests.Session, pool_size: int) -> None:
    tamanho = max(1, int(pool_size))
    adapter = HTTPAdapter(pool_connections=tamanho, pool_maxsize=tamanho)
    session.mount("https://", adapter)
    session.mount("http://", adapter)


def _configurar_sessao_padrao(
    session: requests.Session,
    grau: int,
    xsrf_token: str,
    pool_size: int = 20,
) -> None:
    session.headers.update(
        {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "X-Grau-Instancia": str(grau),
        }
    )
    if xsrf_token:
        session.headers["X-XSRF-TOKEN"] = xsrf_token
    _montar_adapter(session, pool_size=pool_size)


def _porta_bidi_acessivel(porta: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=timeout):
            return True
    except OSError:
        return False


def _carregar_bidi_client() -> Any:
    global _BIDI_CLIENT_CACHE
    with _BIDI_CLIENT_LOCK:
        if _BIDI_CLIENT_CACHE is not None:
            return _BIDI_CLIENT_CACHE
        caminho_cdp_lab = Path(__file__).resolve().parents[2] / "tools" / "cdp_lab.py"
        if not caminho_cdp_lab.is_file():
            raise RuntimeError(
                f"Arquivo tools/cdp_lab.py nao encontrado em {caminho_cdp_lab}."
            )
        spec = importlib.util.spec_from_file_location(
            "_pjeplus_cdp_lab_coleta",
            str(caminho_cdp_lab),
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(
                f"Nao foi possivel carregar especificacao de {caminho_cdp_lab}."
            )
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        bidi_cls = getattr(modulo, "_BiDiClient", None)
        if bidi_cls is None:
            raise RuntimeError(
                "Classe _BiDiClient nao encontrada em tools/cdp_lab.py."
            )
        _BIDI_CLIENT_CACHE = bidi_cls
        return _BIDI_CLIENT_CACHE


def _decodificar_valor_cookie_bidi(raw_value: Any) -> str:
    if raw_value is None:
        return ""
    if isinstance(raw_value, dict):
        tipo = str(raw_value.get("type") or "").lower()
        valor = raw_value.get("value")
        if valor is None:
            return ""
        if tipo == "base64":
            try:
                return base64.b64decode(str(valor)).decode("utf-8", errors="replace")
            except Exception:
                return str(valor)
        return str(valor)
    return str(raw_value)


def _normalizar_espacos_texto(texto: str) -> str:
    if not texto:
        return ""
    limpo = texto.replace("\xa0", " ").replace("\u200b", "")
    limpo = limpo.replace("\r\n", "\n").replace("\r", "\n")
    linhas = [_RE_HORIZONTAL_WS.sub(" ", linha).strip() for linha in limpo.split("\n")]
    unido = "\n".join(linhas)
    unido = _RE_EXCESS_NEWLINES.sub("\n\n", unido)
    return unido.strip()


def _normalizar_ascii(texto: str) -> str:
    if not texto:
        return ""
    decomp = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(ch for ch in decomp if not unicodedata.combining(ch))
    return sem_acento.lower()


def _parece_html(texto: str) -> bool:
    if not texto or "<" not in texto:
        return False
    return bool(_RE_HTML_DETECT.search(texto))


def _tentar_decodificar_base64_texto_ou_pdf(valor: str) -> str:
    candidato = (valor or "").strip()
    if len(candidato) < 16 or " " in candidato[:64]:
        return ""
    try:
        bruto = base64.b64decode(candidato, validate=True)
    except Exception:
        return ""
    if not bruto:
        return ""
    if bruto.startswith(b"%PDF"):
        return extrair_texto_pdf_bytes(bruto)
    try:
        decodificado = bruto.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    if _parece_html(decodificado):
        return html_para_texto(decodificado)
    return ""


def clonar_sessao(session: requests.Session, pool_size: int = 16) -> requests.Session:
    """Clona uma requests.Session com cookies/headers e pool dedicado para uso em threads."""
    nova = requests.Session()
    nova.headers.update(session.headers)
    nova.proxies.update(session.proxies)
    nova.verify = session.verify
    for cookie in session.cookies:
        nova.cookies.set_cookie(copy.copy(cookie))
    _montar_adapter(nova, pool_size=pool_size)
    return nova


def criar_sessao_pje(
    driver: Any = None,
    porta_bidi: int = 9222,
    grau: int = 1,
    origin: str = DEFAULT_ORIGIN,
) -> Tuple[requests.Session, str, str]:
    """Cria sessao autenticada do PJe a partir do driver ativo ou do lab BiDi."""
    if driver is not None:
        from Fix.variaveis import session_from_driver

        session, trt_host = session_from_driver(driver, grau=grau)
        base_url = _normalizar_base_url(trt_host, fallback=origin)
        xsrf_token = _extrair_xsrf_token(session)
        _configurar_sessao_padrao(session, grau=grau, xsrf_token=xsrf_token, pool_size=20)
        logger.info(
            "Sessao PJe criada via driver para %s (grau=%s, xsrf=%s)",
            base_url,
            grau,
            "presente" if xsrf_token else "ausente",
        )
        return session, base_url, xsrf_token

    base_url = _normalizar_base_url(origin)
    host = (urlparse(base_url).hostname or "pje.trt2.jus.br").lower()
    dominio_base = _extrair_dominio_base(base_url)

    if not _porta_bidi_acessivel(porta_bidi):
        raise RuntimeError(
            f"WebDriver BiDi inacessivel na porta {porta_bidi}. "
            "Execute: py tools/cdp_lab.py abrir --headless"
        )

    bidi_cls = _carregar_bidi_client()
    try:
        with bidi_cls(porta=porta_bidi) as cliente_bidi:
            res = cliente_bidi.cmd("storage.getCookies", {})
            raw_cookies = res.get("cookies") if isinstance(res, dict) else []
            nomes_atuais = {
                str(c.get("name") or "").lower()
                for c in (raw_cookies if isinstance(raw_cookies, list) else [])
                if isinstance(c, dict) and dominio_base in str(c.get("domain") or "").lower()
            }
            if "xsrf-token" not in nomes_atuais or "access_token" not in nomes_atuais:
                logger.info(
                    "Cookies OAuth/XSRF ausentes no BiDi (%s); renovando aba em %s/pjekz/gigs/meu-painel",
                    sorted(nomes_atuais),
                    base_url,
                )
                try:
                    alvo = cliente_bidi.selecionar_contexto(host)
                    cliente_bidi.navegar(
                        alvo["context"],
                        f"{base_url}/pjekz/gigs/meu-painel",
                        wait="complete",
                    )
                    ev_espera = threading.Event()
                    for _ in range(20):
                        res = cliente_bidi.cmd("storage.getCookies", {})
                        rc = res.get("cookies") if isinstance(res, dict) else []
                        nomes_pos = {
                            str(c.get("name") or "").lower()
                            for c in (rc if isinstance(rc, list) else [])
                            if isinstance(c, dict)
                            and dominio_base in str(c.get("domain") or "").lower()
                        }
                        if "xsrf-token" in nomes_pos and "access_token" in nomes_pos:
                            break
                        ev_espera.wait(0.5)
                except Exception as exc_nav:
                    logger.warning("Falha ao renovar sessao BiDi: %s", exc_nav)
    except Exception as exc:
        raise RuntimeError(
            f"Falha ao obter cookies via BiDi na porta {porta_bidi}: {exc}. "
            "Execute: py tools/cdp_lab.py abrir --headless"
        ) from exc

    raw_cookies = res.get("cookies") if isinstance(res, dict) else []
    if not isinstance(raw_cookies, list):
        raw_cookies = []

    session = requests.Session()
    cookies_carregados = 0
    for cookie in raw_cookies:
        if not isinstance(cookie, dict):
            continue
        nome = str(cookie.get("name") or "").strip()
        if not nome:
            continue
        dominio_cookie = str(cookie.get("domain") or "").lstrip(".").lower()
        if not dominio_cookie:
            continue
        if (
            dominio_base not in dominio_cookie
            and dominio_cookie != host
            and not host.endswith(f".{dominio_cookie}")
        ):
            continue
        valor = _decodificar_valor_cookie_bidi(cookie.get("value"))
        caminho = str(cookie.get("path") or "/")
        session.cookies.set(nome, valor, domain=dominio_cookie, path=caminho)
        cookies_carregados += 1

    if cookies_carregados == 0:
        raise RuntimeError(
            f"Nenhum cookie de sessao encontrado para '{dominio_base}' na porta BiDi {porta_bidi}. "
            "Verifique a sessao ou execute: py tools/cdp_lab.py abrir --headless"
        )

    xsrf_token = _extrair_xsrf_token(session)
    if not xsrf_token:
        raise RuntimeError(
            f"Sessao PJe expirada ou nao autenticada na porta BiDi {porta_bidi} "
            f"(Xsrf-Token ausente; {cookies_carregados} cookies encontrados). "
            "Refaca o login executando: py tools/cdp_lab.py abrir --headless"
        )
    _configurar_sessao_padrao(session, grau=grau, xsrf_token=xsrf_token, pool_size=20)
    logger.info(
        "Sessao PJe criada via BiDi (porta=%s) para %s (%d cookies, grau=%s, xsrf=%s)",
        porta_bidi,
        base_url,
        cookies_carregados,
        grau,
        "presente" if xsrf_token else "ausente",
    )
    return session, base_url, xsrf_token


def html_para_texto(html: str) -> str:
    """Converte HTML em texto preservando quebras de linha logicas e removendo ruido."""
    if not html or not isinstance(html, str):
        return ""

    sem_img = _RE_IMG_TAG.sub("", html)
    try:
        from bs4 import BeautifulSoup  # type: ignore

        soup = BeautifulSoup(sem_img, "html.parser")
        for tag in soup.find_all(["script", "style", "img", "svg", "noscript"]):
            tag.decompose()
        for br in soup.find_all(["br", "hr"]):
            br.replace_with("\n")
        for celula in soup.find_all(["td", "th"]):
            celula.append(" ")
        for bloco in soup.find_all(_TAGS_BLOCO):
            bloco.insert(0, "\n")
            bloco.append("\n")
        texto = soup.get_text("")
        return _normalizar_espacos_texto(texto)
    except Exception as exc:
        logger.debug("Fallback regex em html_para_texto: %s", exc)

    limpo = _RE_SCRIPT_STYLE.sub("", sem_img)
    limpo = _RE_BLOCK_TAGS.sub("\n", limpo)
    limpo = _RE_ANY_TAG.sub("", limpo)
    limpo = html_lib.unescape(limpo)
    return _normalizar_espacos_texto(limpo)


def _indices_paginas_amostra(total_paginas: int, max_paginas: int = 12) -> List[int]:
    """Seleciona primeiras e ultimas paginas de PDFs extensos (capa/resumo + pedidos finais)."""
    if total_paginas <= max_paginas:
        return list(range(total_paginas))
    qtd_fim = max(2, max_paginas // 3)
    qtd_inicio = max_paginas - qtd_fim
    indices = list(range(qtd_inicio)) + list(range(total_paginas - qtd_fim, total_paginas))
    return sorted(set(indices))


def extrair_texto_pdf_bytes(conteudo: bytes, max_paginas: int = 12) -> str:
    """Extrai texto de bytes PDF tentando PyMuPDF (fitz) com limite de paginas.

    Se o PyMuPDF abrir o PDF sem erro e nao houver texto extraivel (PDF escaneado),
    retorna "" imediatamente sem acionar pdfplumber/PyPDF2 sobre todas as paginas.
    """
    if not conteudo:
        return ""

    fitz_abriu_ok = False
    try:
        import fitz  # type: ignore

        with fitz.open(stream=conteudo, filetype="pdf") as doc:
            fitz_abriu_ok = True
            indices = _indices_paginas_amostra(len(doc), max_paginas=max_paginas)
            partes = [doc[i].get_text("text") or "" for i in indices]
        texto = "\n".join(p.strip() for p in partes if p and p.strip())
        if texto.strip():
            return _normalizar_espacos_texto(texto)
        if fitz_abriu_ok:
            return ""
    except Exception as exc:
        logger.debug("Extracao PDF com fitz falhou: %s", exc)

    try:
        import pdfplumber  # type: ignore

        with pdfplumber.open(io.BytesIO(conteudo)) as pdf:
            indices = _indices_paginas_amostra(len(pdf.pages), max_paginas=min(8, max_paginas))
            partes = [(pdf.pages[i].extract_text() or "") for i in indices]
        texto = "\n".join(p.strip() for p in partes if p and p.strip())
        if texto.strip():
            return _normalizar_espacos_texto(texto)
    except Exception as exc:
        logger.debug("Extracao PDF com pdfplumber falhou: %s", exc)

    try:
        import PyPDF2  # type: ignore

        reader = PyPDF2.PdfReader(io.BytesIO(conteudo))
        indices = _indices_paginas_amostra(len(reader.pages), max_paginas=min(8, max_paginas))
        partes = [(reader.pages[i].extract_text() or "") for i in indices]
        texto = "\n".join(p.strip() for p in partes if p and p.strip())
        if texto.strip():
            return _normalizar_espacos_texto(texto)
    except Exception as exc:
        logger.debug("Extracao PDF com PyPDF2 falhou: %s", exc)

    return ""


def _extrair_highlight(item: Dict[str, Any]) -> str:
    raw = item.get("highlight")
    if raw is None:
        raw = item.get("highlights")
    if isinstance(raw, list):
        return "\n".join(str(x).strip() for x in raw if x is not None and str(x).strip())
    if isinstance(raw, dict):
        partes: List[str] = []
        for val in raw.values():
            if isinstance(val, list):
                partes.extend(str(x).strip() for x in val if x is not None and str(x).strip())
            elif val:
                partes.append(str(val).strip())
        return "\n".join(partes)
    if raw is None:
        return ""
    return str(raw).strip()


def _converter_int_seguro(valor: Any) -> Optional[int]:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _extrair_lista_documentos_pesquisa(dados: Any) -> List[Dict[str, Any]]:
    if isinstance(dados, list):
        return [x for x in dados if isinstance(x, dict)]
    if isinstance(dados, dict):
        for chave in ("resultado", "documentos", "content", "itens"):
            valor = dados.get(chave)
            if isinstance(valor, list):
                return [x for x in valor if isinstance(x, dict)]
    return []


def buscar_atos_pesquisa_textual(
    session: requests.Session,
    base_url: str,
    termo: str = "ANDREI BOARETO",
    dias: int = 30,
    tipos: Sequence[str] = ("Despacho", "Decisão", "Sentença"),
    data_inicio: Optional[str] = None,
    data_fim: Optional[str] = None,
    grau: int = 1,
    tamanho_pagina: int = 50,
    limite_docs: Optional[int] = None,
    max_paginas: int = 40,
) -> List[AtoJudicialEncontrado]:
    """Busca despachos, decisoes e sentencas via pesquisa textual paginada do PJe."""
    hoje = date.today()
    dt_fim = data_fim or hoje.strftime("%Y-%m-%d")
    dt_ini = data_inicio or (hoje - timedelta(days=dias)).strftime("%Y-%m-%d")
    tipos_lista = [str(t) for t in tipos if t]
    url = f"{_normalizar_base_url(base_url)}/pje-pesquisatextual-api/api/documentos/"

    resultados: List[AtoJudicialEncontrado] = []
    ids_vistos: Set[int] = set()
    paginas_consultadas = 0

    for pagina in range(1, max(1, int(max_paginas)) + 1):
        payload = {
            "expressaoExata": termo,
            "grau": str(grau),
            "descricaoTipoDocumento": tipos_lista,
            "dataInicio": dt_ini,
            "dataFim": dt_fim,
            "pagina": str(pagina),
            "tamanhoPagina": str(tamanho_pagina),
        }
        try:
            resp = session.post(url, json=payload, timeout=(10, 45))
        except Exception as exc:
            logger.warning(
                "Erro de rede na pesquisa textual (pagina %d): %s",
                pagina,
                exc,
            )
            break

        if resp.status_code in (401, 403):
            raise RuntimeError(
                f"Pesquisa textual retornou HTTP {resp.status_code} "
                "(sessao expirada ou sem permissao)."
            )
        if not resp.ok:
            logger.warning(
                "Pesquisa textual retornou HTTP %d na pagina %d: %s",
                resp.status_code,
                pagina,
                (resp.text or "")[:200],
            )
            break

        try:
            dados = resp.json()
        except ValueError as exc:
            logger.warning(
                "Resposta nao-JSON na pesquisa textual (pagina %d): %s",
                pagina,
                exc,
            )
            break

        paginas_consultadas += 1
        itens = _extrair_lista_documentos_pesquisa(dados)
        if not itens:
            break

        novos_na_pagina = 0
        for item in itens:
            id_doc = _converter_int_seguro(
                item.get("idProcessoDocumento")
                or item.get("idDocumento")
                or item.get("id")
            )
            id_proc = _converter_int_seguro(item.get("idProcesso"))
            if id_doc is None or id_proc is None:
                continue
            if id_doc in ids_vistos:
                continue

            ids_vistos.add(id_doc)
            novos_na_pagina += 1

            assinante_raw = item.get("nomePessoaAssinatura")
            if isinstance(assinante_raw, list):
                assinante = ", ".join(str(a).strip() for a in assinante_raw if a)
            else:
                assinante = str(assinante_raw or "").strip()

            criador = str(
                item.get("nomePessoaInclusao")
                or item.get("nomeCriador")
                or item.get("criador")
                or ""
            ).strip()

            ato = AtoJudicialEncontrado(
                id_processo=id_proc,
                id_documento=id_doc,
                numero_processo=str(item.get("numeroProcesso") or "").strip(),
                tipo_documento=str(item.get("descricaoTipoDocumento") or "").strip(),
                descricao_documento=str(item.get("descricaoDocumento") or "").strip(),
                data_juntada=str(item.get("dataJuntada") or "").strip(),
                orgao_julgador=str(item.get("descricaoOrgaoJulgador") or "").strip(),
                assinante=assinante,
                criador=criador,
                highlight=_extrair_highlight(item),
            )
            resultados.append(ato)

            if limite_docs is not None and len(resultados) >= limite_docs:
                logger.info(
                    "Pesquisa textual atingiu limite_docs=%d em %d paginas (termo='%s', %s a %s)",
                    limite_docs,
                    paginas_consultadas,
                    termo,
                    dt_ini,
                    dt_fim,
                )
                return resultados

        if novos_na_pagina == 0:
            break

    logger.info(
        "Pesquisa textual concluida: %d atos unicos em %d paginas (termo='%s', %s a %s)",
        len(resultados),
        paginas_consultadas,
        termo,
        dt_ini,
        dt_fim,
    )
    return resultados


def _eh_pasta_decisoria(caminho_pasta: str, titulo: str) -> bool:
    """Heuristica para identificar modelos/pastas de natureza decisoria."""
    combinado = f"{_normalizar_ascii(caminho_pasta)} {_normalizar_ascii(titulo)}".strip()
    if not combinado:
        return False

    if any(termo in combinado for termo in _TERMOS_DECISORIOS_FORTES):
        return True

    if _RE_EXCLUSAO_PASTA.search(combinado):
        return False

    return any(termo in combinado for termo in _TERMOS_DECISORIOS_AMPLOS)


def _coletar_nodos_arvore(
    nodos: Any,
    pilha_pastas: List[str],
    destino: List[ModeloPJe],
    profundidade: int = 0,
) -> None:
    if profundidade > 32 or nodos is None:
        return

    lista_nodos = nodos if isinstance(nodos, list) else [nodos]
    for nodo in lista_nodos:
        if not isinstance(nodo, dict):
            continue

        titulo_nodo = str(
            nodo.get("titulo")
            or nodo.get("nome")
            or nodo.get("descricao")
            or ""
        ).strip()
        ref = nodo.get("nodoReferenciado")
        eh_pasta = bool(nodo.get("nodoPasta"))
        filhos = nodo.get("nodosFilhos")

        if eh_pasta:
            proxima_pilha = pilha_pastas + ([titulo_nodo] if titulo_nodo else [])
            if isinstance(filhos, list) and filhos:
                _coletar_nodos_arvore(filhos, proxima_pilha, destino, profundidade + 1)
            elif isinstance(ref, dict) and isinstance(ref.get("nodosFilhos"), list):
                _coletar_nodos_arvore(
                    ref.get("nodosFilhos"),
                    proxima_pilha,
                    destino,
                    profundidade + 1,
                )
            continue

        modelo_id = _converter_int_seguro(nodo.get("id"))
        if modelo_id is None:
            continue

        ref_id = _converter_int_seguro(ref.get("id")) if isinstance(ref, dict) else None
        eh_link = bool(ref)
        id_efetivo = ref_id if ref_id is not None else modelo_id

        if not titulo_nodo and isinstance(ref, dict):
            titulo_nodo = str(ref.get("titulo") or ref.get("nome") or "").strip()
        if not titulo_nodo:
            titulo_nodo = f"Modelo {modelo_id}"

        caminho_pasta = " / ".join(pilha_pastas)
        destino.append(
            ModeloPJe(
                id=modelo_id,
                id_efetivo=id_efetivo,
                titulo=titulo_nodo,
                caminho_pasta=caminho_pasta,
                eh_link=eh_link,
                eh_pasta_decisoria=_eh_pasta_decisoria(caminho_pasta, titulo_nodo),
            )
        )


def _extrair_corpo_resposta_modelo(resp: requests.Response) -> str:
    if not resp.ok or not resp.text:
        return ""
    texto_bruto = resp.text.strip()
    if not texto_bruto:
        return ""
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if "json" in ctype or texto_bruto.startswith(("{", '"')):
        try:
            dados = resp.json()
            if isinstance(dados, str):
                return dados
            if isinstance(dados, dict):
                for chave in _CHAVES_CORPO_MODELO:
                    valor = dados.get(chave)
                    if isinstance(valor, str) and valor.strip():
                        return valor
        except ValueError:
            pass
    return resp.text


def _carregar_cache_modelos(
    cache_path: Path,
    ttl_horas: float,
    apenas_pastas_decisorias: bool,
) -> Optional[List[ModeloPJe]]:
    if not cache_path.is_file():
        return None
    try:
        agora_ts = datetime.now(timezone.utc).timestamp()
        idade_horas = (agora_ts - cache_path.stat().st_mtime) / 3600.0
        if idade_horas >= ttl_horas:
            return None
        bruto = json.loads(cache_path.read_text(encoding="utf-8"))
        lista_raw = bruto.get("modelos") if isinstance(bruto, dict) else None
        if not isinstance(lista_raw, list):
            return None

        modelos: List[ModeloPJe] = []
        for item in lista_raw:
            if not isinstance(item, dict):
                continue
            mod_id = _converter_int_seguro(item.get("id"))
            if mod_id is None:
                continue
            id_efetivo = _converter_int_seguro(item.get("id_efetivo")) or mod_id
            titulo = str(item.get("titulo") or "")
            caminho_pasta = str(item.get("caminho_pasta") or "")
            eh_dec = (
                bool(item["eh_pasta_decisoria"])
                if "eh_pasta_decisoria" in item
                else _eh_pasta_decisoria(caminho_pasta, titulo)
            )
            modelos.append(
                ModeloPJe(
                    id=mod_id,
                    id_efetivo=id_efetivo,
                    titulo=titulo,
                    caminho_pasta=caminho_pasta,
                    eh_link=bool(item.get("eh_link", False)),
                    eh_pasta_decisoria=eh_dec,
                    conteudo_html=str(item.get("conteudo_html") or ""),
                    texto_limpo=str(item.get("texto_limpo") or ""),
                    texto_pos_vistos=str(item.get("texto_pos_vistos") or ""),
                    tem_vistos=bool(item.get("tem_vistos", False)),
                )
            )

        if apenas_pastas_decisorias:
            modelos = [m for m in modelos if m.eh_pasta_decisoria]

        logger.info(
            "Arvore de modelos carregada do cache %s (%d modelos, idade=%.2fh)",
            cache_path,
            len(modelos),
            idade_horas,
        )
        return modelos
    except Exception as exc:
        logger.warning("Falha ao ler cache de modelos %s: %s", cache_path, exc)
        return None


def _salvar_cache_modelos(cache_path: Path, modelos: List[ModeloPJe]) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "gerado_em": datetime.now(timezone.utc).isoformat(),
            "total": len(modelos),
            "modelos": [asdict(m) for m in modelos],
        }
        tmp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, cache_path)
        logger.info("Cache de modelos salvo em %s (%d modelos)", cache_path, len(modelos))
    except Exception as exc:
        logger.warning("Falha ao salvar cache de modelos em %s: %s", cache_path, exc)


def carregar_arvore_modelos(
    session: requests.Session,
    base_url: str,
    cache_path: Optional[Path] = None,
    ttl_horas: float = 24.0,
    atualizar: bool = False,
    apenas_pastas_decisorias: bool = False,
    max_workers: int = 12,
) -> List[ModeloPJe]:
    """Carrega arvore de modelos do PJe com cache JSON e download paralelo de corpos."""
    caminho_cache = Path(cache_path) if cache_path is not None else None
    if caminho_cache is not None and not atualizar:
        em_cache = _carregar_cache_modelos(
            caminho_cache,
            ttl_horas=ttl_horas,
            apenas_pastas_decisorias=apenas_pastas_decisorias,
        )
        if em_cache is not None:
            return em_cache

    base = _normalizar_base_url(base_url)
    url_raiz = f"{base}/pje-comum-api/api/modelosdocumentos/pastas/raiz"
    resp = session.get(url_raiz, timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()
    raiz = resp.json()

    modelos: List[ModeloPJe] = []
    _coletar_nodos_arvore(raiz, [], modelos)

    if apenas_pastas_decisorias:
        modelos = [m for m in modelos if m.eh_pasta_decisoria]

    ids_unicos = sorted({m.id_efetivo for m in modelos})
    corpos_por_id: Dict[int, str] = {}
    textos_por_id: Dict[int, str] = {}

    if ids_unicos:
        workers = max(1, min(int(max_workers), len(ids_unicos)))
        tls = threading.local()
        sessoes_criadas: List[requests.Session] = []
        sessoes_lock = threading.Lock()

        def _sessao_thread() -> requests.Session:
            sess = getattr(tls, "session", None)
            if sess is None:
                sess = clonar_sessao(session, pool_size=max(4, workers))
                tls.session = sess
                with sessoes_lock:
                    sessoes_criadas.append(sess)
            return sess

        def _baixar_corpo(id_efetivo: int) -> Tuple[int, str]:
            url_corpo = (
                f"{base}/pje-comum-api/api/modelosdocumentos/modelos/{id_efetivo}/corpo"
            )
            sess = _sessao_thread()
            try:
                r = sess.post(url_corpo, data="", timeout=DEFAULT_TIMEOUT)
                return id_efetivo, _extrair_corpo_resposta_modelo(r)
            except Exception as exc:
                logger.debug("Erro ao baixar corpo do modelo %d: %s", id_efetivo, exc)
                return id_efetivo, ""

        try:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futuros = [executor.submit(_baixar_corpo, mid) for mid in ids_unicos]
                for futuro in as_completed(futuros):
                    mid, corpo_html = futuro.result()
                    corpos_por_id[mid] = corpo_html
                    textos_por_id[mid] = html_para_texto(corpo_html) if corpo_html else ""
        finally:
            for sess in sessoes_criadas:
                try:
                    sess.close()
                except Exception:
                    pass

    for modelo in modelos:
        modelo.conteudo_html = corpos_por_id.get(modelo.id_efetivo, "")
        modelo.texto_limpo = textos_por_id.get(modelo.id_efetivo, "")

    logger.info(
        "Arvore de modelos coletada: %d entradas (%d corpos unicos baixados)",
        len(modelos),
        len(ids_unicos),
    )

    if caminho_cache is not None and not apenas_pastas_decisorias:
        _salvar_cache_modelos(caminho_cache, modelos)

    return modelos


def obter_timeline_processo(
    session: requests.Session,
    base_url: str,
    id_processo: int,
) -> List[Dict[str, Any]]:
    """Retorna os documentos da timeline de um processo."""
    url = (
        f"{_normalizar_base_url(base_url)}"
        f"/pje-comum-api/api/processos/id/{id_processo}/timeline"
    )
    params = {
        "somenteDocumentosAssinados": "false",
        "buscarMovimentos": "false",
        "buscarDocumentos": "true",
    }
    try:
        resp = session.get(url, params=params, timeout=DEFAULT_TIMEOUT)
        if not resp.ok:
            logger.warning(
                "Timeline processo %s retornou HTTP %d",
                id_processo,
                resp.status_code,
            )
            return []
        dados = resp.json()
        if isinstance(dados, list):
            return [item for item in dados if isinstance(item, dict)]
        if isinstance(dados, dict):
            for chave in ("content", "resultado", "itens"):
                valor = dados.get(chave)
                if isinstance(valor, list):
                    return [item for item in valor if isinstance(item, dict)]
        return []
    except Exception as exc:
        logger.warning("Erro ao obter timeline do processo %s: %s", id_processo, exc)
        return []


def obter_metadados_documento(
    session: requests.Session,
    base_url: str,
    id_processo: int,
    id_documento: int,
) -> Dict[str, Any]:
    """Retorna metadados completos de um documento (com assinatura e anexos)."""
    url = (
        f"{_normalizar_base_url(base_url)}"
        f"/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_documento}"
    )
    params = {
        "incluirAssinatura": "true",
        "incluirAnexos": "true",
    }
    try:
        resp = session.get(url, params=params, timeout=DEFAULT_TIMEOUT)
        if not resp.ok:
            logger.warning(
                "Metadados doc %s/%s retornou HTTP %d",
                id_processo,
                id_documento,
                resp.status_code,
            )
            return {}
        dados = resp.json()
        return dados if isinstance(dados, dict) else {}
    except Exception as exc:
        logger.warning(
            "Erro ao obter metadados do documento %s/%s: %s",
            id_processo,
            id_documento,
            exc,
        )
        return {}


def _extrair_texto_de_payload_json(dados: Any, permitir_base64: bool = False) -> str:
    if isinstance(dados, str):
        texto = dados.strip()
        if not texto:
            return ""
        if permitir_base64 and texto.startswith("JVBERi0"):
            extraido = _tentar_decodificar_base64_texto_ou_pdf(texto)
            if extraido:
                return extraido
        return html_para_texto(texto) if _parece_html(texto) else _normalizar_espacos_texto(texto)

    if isinstance(dados, dict):
        if permitir_base64:
            for chave_b64 in _CHAVES_BASE64_DOC:
                val_b64 = dados.get(chave_b64)
                if isinstance(val_b64, str) and val_b64.strip():
                    extraido = _tentar_decodificar_base64_texto_ou_pdf(val_b64)
                    if extraido:
                        return extraido
        for chave in _CHAVES_HTML_DOC:
            valor = dados.get(chave)
            if isinstance(valor, str) and valor.strip():
                if chave in ("modeloDocumento", "conteudoHtml", "html") or _parece_html(valor):
                    return html_para_texto(valor)
                return _normalizar_espacos_texto(valor)
    return ""


def obter_texto_documento_rapido(
    session: requests.Session,
    base_url: str,
    id_processo: int,
    id_documento: int,
) -> str:
    """Obtem o texto limpo de um documento tentando /html e depois fallback /conteudo."""
    base = _normalizar_base_url(base_url)
    url_base_doc = (
        f"{base}/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_documento}"
    )

    try:
        resp_html = session.get(f"{url_base_doc}/html", timeout=DEFAULT_TIMEOUT)
        if resp_html.status_code == 200 and resp_html.text and resp_html.text.strip():
            bruto = resp_html.text.strip()
            ctype = (resp_html.headers.get("Content-Type") or "").lower()
            if "json" in ctype or bruto.startswith(("{", '"')):
                try:
                    texto = _extrair_texto_de_payload_json(resp_html.json(), permitir_base64=False)
                    if texto:
                        return texto
                except ValueError:
                    pass
            texto = html_para_texto(bruto) if _parece_html(bruto) else _normalizar_espacos_texto(bruto)
            if texto:
                return texto
    except Exception as exc:
        logger.debug(
            "Falha ao obter /html do doc %s/%s: %s",
            id_processo,
            id_documento,
            exc,
        )

    try:
        resp_cont = session.get(f"{url_base_doc}/conteudo", timeout=DEFAULT_TIMEOUT)
        if resp_cont.status_code != 200 or not resp_cont.content:
            return ""
        ctype = (resp_cont.headers.get("Content-Type") or "").lower()
        if "pdf" in ctype or resp_cont.content.startswith(b"%PDF"):
            return extrair_texto_pdf_bytes(resp_cont.content)

        bruto = (resp_cont.text or "").strip()
        if not bruto:
            return ""

        if "json" in ctype or bruto.startswith(("{", '"')):
            try:
                texto = _extrair_texto_de_payload_json(resp_cont.json(), permitir_base64=True)
                if texto:
                    return texto
            except ValueError:
                pass

        if bruto.startswith("JVBERi0"):
            extraido = _tentar_decodificar_base64_texto_ou_pdf(bruto)
            if extraido:
                return extraido

        return html_para_texto(bruto) if _parece_html(bruto) else _normalizar_espacos_texto(bruto)
    except Exception as exc:
        logger.debug(
            "Falha ao obter /conteudo do doc %s/%s: %s",
            id_processo,
            id_documento,
            exc,
        )
        return ""


def obter_fase_processo(
    session: requests.Session,
    base_url: str,
    id_processo: int,
) -> str:
    """Retorna a fase processual do processo ou string vazia em caso de falha."""
    url = f"{_normalizar_base_url(base_url)}/pje-comum-api/api/processos/id/{id_processo}"
    try:
        resp = session.get(url, timeout=DEFAULT_TIMEOUT)
        if not resp.ok:
            return ""
        dados = resp.json()
        if not isinstance(dados, dict):
            return ""

        label = dados.get("labelFaseProcessual")
        if isinstance(label, str) and label.strip():
            return label.strip()

        fase = dados.get("faseProcessual")
        if isinstance(fase, str) and fase.strip():
            return fase.strip()
        if isinstance(fase, dict):
            for chave in ("descricao", "label", "nome", "sigla"):
                valor = fase.get(chave)
                if isinstance(valor, str) and valor.strip():
                    return valor.strip()
        return ""
    except Exception as exc:
        logger.debug("Erro ao obter fase do processo %s: %s", id_processo, exc)
        return ""
