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
import sqlite3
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
_STATUS_RETRY = frozenset({429, 500, 502, 503, 504})


def _raiz_projeto() -> Path:
    """Resolve a raiz de D:/PjePlus de forma independente da profundidade do pacote."""
    atual = Path(__file__).resolve()
    for pai in atual.parents:
        if (pai / "pw.py").is_file() or (pai / "pje_api").is_dir():
            return pai
    return atual.parents[3]


def _request_com_retry(
    session: requests.Session,
    method: str,
    url: str,
    *,
    max_tentativas: int = 3,
    backoff_base: float = 0.6,
    **kwargs: Any,
) -> requests.Response:
    """Executa requisicao HTTP com retry controlado (sem time.sleep) para erros transitorios."""
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)
    ev = threading.Event()
    ultima_exc: Optional[Exception] = None
    ultima_resp: Optional[requests.Response] = None

    for tentativa in range(1, max(1, int(max_tentativas)) + 1):
        try:
            resp = session.request(method, url, **kwargs)
            ultima_resp = resp
            if resp.status_code in (401, 403):
                return resp
            if resp.status_code not in _STATUS_RETRY or tentativa == max_tentativas:
                return resp
            espera = backoff_base * (2 ** (tentativa - 1))
            logger.debug(
                "[HTTP_RETRY] %s %s -> HTTP %d (tentativa %d/%d, aguardando %.1fs)",
                method,
                url,
                resp.status_code,
                tentativa,
                max_tentativas,
                espera,
            )
            ev.wait(espera)
        except requests.RequestException as exc:
            ultima_exc = exc
            if tentativa == max_tentativas:
                raise
            espera = backoff_base * (2 ** (tentativa - 1))
            logger.debug(
                "[HTTP_RETRY] %s %s -> %s (tentativa %d/%d, aguardando %.1fs)",
                method,
                url,
                exc,
                tentativa,
                max_tentativas,
                espera,
            )
            ev.wait(espera)

    if ultima_resp is not None:
        return ultima_resp
    if ultima_exc is not None:
        raise ultima_exc
    raise RuntimeError(f"Falha inesperada em _request_com_retry para {url}")


class CacheColetaAPI:
    """Cache thread-safe (memoria + SQLite WAL) para timeline, fase e textos de documentos."""

    def __init__(
        self,
        caminho_db: Optional[Path] = None,
        ttl_timeline_horas: float = 12.0,
        ttl_fase_horas: float = 24.0,
        ttl_doc_horas: float = 168.0,
    ) -> None:
        self._caminho_db = Path(caminho_db) if caminho_db else None
        self._ttl_tl = ttl_timeline_horas * 3600.0
        self._ttl_fase = ttl_fase_horas * 3600.0
        self._ttl_doc = ttl_doc_horas * 3600.0
        self._mem_tl: Dict[int, List[Dict[str, Any]]] = {}
        self._mem_fase: Dict[int, str] = {}
        self._mem_doc: Dict[Tuple[int, int], str] = {}
        self._lock = threading.Lock()
        self._inflight_lock = threading.Lock()
        self._inflight: Dict[str, threading.Lock] = {}
        self._conn: Optional[sqlite3.Connection] = None

        if self._caminho_db is not None:
            try:
                self._caminho_db.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(self._caminho_db), check_same_thread=False)
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS cache_kv ("
                    "ns TEXT NOT NULL, chave TEXT NOT NULL, valor TEXT NOT NULL, ts REAL NOT NULL, "
                    "PRIMARY KEY (ns, chave))"
                )
                conn.commit()
                self._conn = conn
            except Exception as exc:
                logger.debug("Cache SQLite desabilitado (%s): %s", self._caminho_db, exc)
                self._conn = None

    def _lock_chave(self, chave_composta: str) -> threading.Lock:
        with self._inflight_lock:
            lk = self._inflight.get(chave_composta)
            if lk is None:
                lk = threading.Lock()
                self._inflight[chave_composta] = lk
            return lk

    def _db_get(self, ns: str, chave: str, ttl_seg: float) -> Optional[str]:
        if self._conn is None:
            return None
        with self._lock:
            try:
                row = self._conn.execute(
                    "SELECT valor, ts FROM cache_kv WHERE ns = ? AND chave = ?",
                    (ns, chave),
                ).fetchone()
            except Exception:
                return None
        if not row:
            return None
        valor, ts = row
        if ttl_seg > 0 and (datetime.now(timezone.utc).timestamp() - float(ts)) > ttl_seg:
            return None
        return str(valor)

    def _db_set(self, ns: str, chave: str, valor: str) -> None:
        if self._conn is None:
            return
        ts = datetime.now(timezone.utc).timestamp()
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT OR REPLACE INTO cache_kv (ns, chave, valor, ts) VALUES (?, ?, ?, ?)",
                    (ns, chave, valor, ts),
                )
                self._conn.commit()
            except Exception:
                pass

    def obter_ou_buscar_timeline(
        self,
        id_processo: int,
        fetcher: Any,
    ) -> List[Dict[str, Any]]:
        if id_processo in self._mem_tl:
            return self._mem_tl[id_processo]
        lk = self._lock_chave(f"tl:{id_processo}")
        with lk:
            if id_processo in self._mem_tl:
                return self._mem_tl[id_processo]
            raw = self._db_get("tl", str(id_processo), self._ttl_tl)
            if raw is not None:
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list) and parsed:
                        self._mem_tl[id_processo] = parsed
                        return parsed
                except Exception:
                    pass
            res = fetcher() or []
            if res:
                self._mem_tl[id_processo] = res
                self._db_set("tl", str(id_processo), json.dumps(res, ensure_ascii=False))
            return res

    def obter_ou_buscar_fase(self, id_processo: int, fetcher: Any) -> str:
        if id_processo in self._mem_fase:
            return self._mem_fase[id_processo]
        lk = self._lock_chave(f"fase:{id_processo}")
        with lk:
            if id_processo in self._mem_fase:
                return self._mem_fase[id_processo]
            raw = self._db_get("fase", str(id_processo), self._ttl_fase)
            if raw is not None:
                self._mem_fase[id_processo] = raw
                return raw
            res = str(fetcher() or "")
            if res:
                self._mem_fase[id_processo] = res
                self._db_set("fase", str(id_processo), res)
            return res

    def obter_ou_buscar_doc(self, id_processo: int, id_documento: int, fetcher: Any) -> str:
        key = (int(id_processo), int(id_documento))
        if key in self._mem_doc:
            return self._mem_doc[key]
        kstr = f"{key[0]}:{key[1]}"
        lk = self._lock_chave(f"doc:{kstr}")
        with lk:
            if key in self._mem_doc:
                return self._mem_doc[key]
            raw = self._db_get("doc", kstr, self._ttl_doc)
            if raw is not None:
                self._mem_doc[key] = raw
                return raw
            res = str(fetcher() or "")
            if res:
                self._mem_doc[key] = res
                self._db_set("doc", kstr, res)
            return res

    def close(self) -> None:
        if self._conn is not None:
            with self._lock:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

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
        caminho_cdp_lab = _raiz_projeto() / "tools" / "cdp_lab.py"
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
    permitir_renovar_headless: bool = True,
) -> Tuple[requests.Session, str, str]:
    """Cria sessao autenticada HTTP pura (driver -> cookies_sessoes/ -> BiDi :9222 -> login headless)."""
    if driver is not None:
        from Fix.variaveis import session_from_driver

        session, trt_host = session_from_driver(driver, grau=grau)
        base_url = _normalizar_base_url(trt_host, fallback=origin)
        xsrf_token = _extrair_xsrf_token(session)
        _configurar_sessao_padrao(session, grau=grau, xsrf_token=xsrf_token, pool_size=32)
        logger.info(
            "Sessao PJe criada via driver para %s (grau=%s, xsrf=%s)",
            base_url,
            grau,
            "presente" if xsrf_token else "ausente",
        )
        return session, base_url, xsrf_token

    # Via canonica da refatoracao API-first: pje_api.session (cookies_sessoes -> BiDi -> headless)
    try:
        from pje_api.session import obter_cliente_http_puro

        pasta_cookies = str(_raiz_projeto() / "cookies_sessoes")
        client = obter_cliente_http_puro(
            grau=grau,
            porta_bidi=porta_bidi,
            permitir_renovar_headless=permitir_renovar_headless,
            validar=True,
            pasta_cookies=pasta_cookies,
        )
        session = client.sess
        base_url = _normalizar_base_url(getattr(client, "trt_host", "") or origin, fallback=origin)
        xsrf_token = _extrair_xsrf_token(session)
        _configurar_sessao_padrao(session, grau=grau, xsrf_token=xsrf_token, pool_size=32)
        logger.info(
            "Sessao PJe HTTP pura autenticada via pje_api.session para %s (grau=%s, xsrf=%s)",
            base_url,
            grau,
            "presente" if xsrf_token else "ausente",
        )
        return session, base_url, xsrf_token
    except Exception as exc_http:
        logger.info(
            "pje_api.session indisponivel (%s); tentando fallback BiDi direto na porta %s",
            exc_http,
            porta_bidi,
        )

    base_url = _normalizar_base_url(origin)
    host = (urlparse(base_url).hostname or "pje.trt2.jus.br").lower()
    dominio_base = _extrair_dominio_base(base_url)

    if not _porta_bidi_acessivel(porta_bidi):
        raise RuntimeError(
            f"Sessao HTTP pura indisponivel e WebDriver BiDi inacessivel na porta {porta_bidi}. "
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
    _configurar_sessao_padrao(session, grau=grau, xsrf_token=xsrf_token, pool_size=32)
    logger.info(
        "Sessao PJe criada via BiDi (porta=%s) para %s (%d cookies, grau=%s, xsrf=%s)",
        porta_bidi,
        base_url,
        cookies_carregados,
        grau,
        "presente" if xsrf_token else "ausente",
    )
    return session, base_url, xsrf_token


_RE_SVG_TAG = re.compile(r"<svg\b[^>]*>.*?</svg>", re.IGNORECASE | re.DOTALL)
_RE_CELL_CLOSE = re.compile(r"</(?:td|th)\b[^>]*>", re.IGNORECASE)


def html_para_texto(html: str) -> str:
    """Converte HTML em texto preservando quebras logicas via regex C-speed (30x mais rapido que BeautifulSoup)."""
    if not html or not isinstance(html, str):
        return ""

    limpo = _RE_IMG_TAG.sub("", html)
    limpo = _RE_SCRIPT_STYLE.sub("", limpo)
    limpo = _RE_SVG_TAG.sub("", limpo)
    limpo = _RE_CELL_CLOSE.sub(" ", limpo)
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


def _normalizar_data_iso(valor: Optional[str]) -> Optional[str]:
    if not valor:
        return None
    s = str(valor).strip()
    m_br = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m_br:
        return f"{m_br.group(3)}-{m_br.group(2)}-{m_br.group(1)}"
    return s


def buscar_atos_pesquisa_textual(
    session: requests.Session,
    base_url: str,
    termo: str = "ANDREI BOARETO",
    dias: int = 90,
    tipos: Sequence[str] = ("Despacho", "Decisão", "Sentença"),
    data_inicio: Optional[str] = None,
    data_fim: Optional[str] = None,
    grau: int = 1,
    tamanho_pagina: int = 50,
    limite_docs: Optional[int] = None,
    max_paginas: int = 100,
) -> List[AtoJudicialEncontrado]:
    """Busca despachos, decisoes e sentencas via pesquisa textual paginada do PJe."""
    hoje = date.today()
    dt_fim = _normalizar_data_iso(data_fim) or hoje.strftime("%Y-%m-%d")
    dt_ini = _normalizar_data_iso(data_inicio) or (hoje - timedelta(days=dias)).strftime("%Y-%m-%d")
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
            resp = _request_com_retry(session, "POST", url, json=payload, timeout=(10, 45))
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


def listar_processos_painel_global_periodo(
    session: requests.Session,
    base_url: str,
    data_inicio: str,
    cache_api: Optional[CacheColetaAPI] = None,
    max_workers: int = 8,
) -> List[Dict[str, Any]]:
    """Lista processos da vara com `dataEntradaTarefa >= data_inicio` via agrupamentos do Painel Global.

    Contorna o limite de ~14 dias do indice da pesquisa textual do PJe TRT2, cobrindo 90+ dias
    com fase processual ja preenchida.
    """
    base = _normalizar_base_url(base_url)
    chave_cache = f"painel_{data_inicio}"
    if cache_api is not None:
        raw_cache = cache_api._db_get("painel", chave_cache, 6.0 * 3600.0)
        if raw_cache:
            try:
                parsed = json.loads(raw_cache)
                if isinstance(parsed, list) and parsed:
                    logger.info(
                        "[PAINEL] %d processos (>= %s) carregados do cache local",
                        len(parsed),
                        data_inicio,
                    )
                    return parsed
            except Exception:
                pass

    r_ag = _request_com_retry(session, "GET", f"{base}/pje-comum-api/api/agrupamentotarefas", timeout=DEFAULT_TIMEOUT)
    if r_ag.status_code in (401, 403):
        raise PermissionError(f"Agrupamentos retornou HTTP {r_ag.status_code} (sessao expirada).")
    r_ag.raise_for_status()
    agrupamentos = [a for a in (r_ag.json() or []) if isinstance(a, dict) and int(a.get("quantidadeProcessos") or 0) > 0]

    def _coletar_agrup(ag: Dict[str, Any]) -> List[Dict[str, Any]]:
        aid = ag.get("idAgrupamentoProcessoTarefa")
        if aid is None:
            return []
        s = clonar_sessao(session, pool_size=4)
        encontrados: List[Dict[str, Any]] = []
        try:
            for pg in range(1, 60):
                resp = _request_com_retry(
                    s,
                    "PATCH",
                    f"{base}/pje-comum-api/api/agrupamentotarefas/{aid}/processos",
                    json={
                        "pagina": pg,
                        "tamanhoPagina": 100,
                        "ordenacaoColuna": "dataEntradaTarefa",
                        "ordenacaoCrescente": False,
                    },
                    timeout=(10, 40),
                )
                if resp.status_code in (401, 403):
                    raise PermissionError(f"Agrupamento {aid} retornou HTTP {resp.status_code}")
                if not resp.ok:
                    break
                dados = resp.json()
                res = dados.get("resultado") if isinstance(dados, dict) else []
                if not isinstance(res, list) or not res:
                    break
                parar = False
                for x in res:
                    if not isinstance(x, dict):
                        continue
                    dt = str(x.get("dataEntradaTarefa") or "")[:10]
                    if dt and dt < data_inicio:
                        parar = True
                        break
                    pid = _converter_int_seguro(x.get("id"))
                    if pid is None:
                        continue
                    encontrados.append(
                        {
                            "id": pid,
                            "numeroProcesso": str(x.get("numeroProcesso") or "").strip(),
                            "faseProcessual": str(x.get("labelFaseProcessual") or x.get("faseProcessual") or "").strip(),
                            "orgaoJulgador": str(x.get("descricaoOrgaoJulgador") or "").strip(),
                            "dataEntradaTarefa": dt,
                        }
                    )
                if parar or len(res) < 100:
                    break
        finally:
            try:
                s.close()
            except Exception:
                pass
        return encontrados

    por_id: Dict[int, Dict[str, Any]] = {}
    workers = max(1, min(int(max_workers), len(agrupamentos) or 1))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_coletar_agrup, a) for a in agrupamentos]
        for fut in as_completed(futs):
            for p in fut.result():
                pid = int(p["id"])
                if pid not in por_id:
                    por_id[pid] = p

    lista = sorted(por_id.values(), key=lambda x: x.get("dataEntradaTarefa", ""), reverse=True)
    logger.info(
        "[PAINEL] Listagem concluida: %d processos unicos com movimentacao >= %s (%d agrupamentos)",
        len(lista),
        data_inicio,
        len(agrupamentos),
    )
    if cache_api is not None and lista:
        cache_api._db_set("painel", chave_cache, json.dumps(lista, ensure_ascii=False))
    return lista


def buscar_atos_painel_global(
    session: requests.Session,
    base_url: str,
    termo: str = "ANDREI BOARETO",
    dias: int = 90,
    tipos: Sequence[str] = ("Despacho", "Decisão", "Sentença"),
    data_inicio: Optional[str] = None,
    data_fim: Optional[str] = None,
    limite_docs: Optional[int] = None,
    max_workers: int = 20,
    cache_api: Optional[CacheColetaAPI] = None,
) -> List[AtoJudicialEncontrado]:
    """Varre processos do Painel Global no periodo via API pura, filtrando atos que contenham `termo`.

    Pre-popula `texto_completo`, `fase_processual` e o `cache_api` (timeline + HTML dos atos),
    eliminando chamadas redundantes na etapa de analise.
    """
    hoje = date.today()
    dt_fim = _normalizar_data_iso(data_fim) or hoje.strftime("%Y-%m-%d")
    dt_ini = _normalizar_data_iso(data_inicio) or (hoje - timedelta(days=dias)).strftime("%Y-%m-%d")
    termo_norm = _normalizar_ascii(termo).strip()
    tipos_norm = {_normalizar_ascii(t).strip() for t in tipos if t}

    processos = listar_processos_painel_global_periodo(
        session=session,
        base_url=base_url,
        data_inicio=dt_ini,
        cache_api=cache_api,
        max_workers=min(10, max(4, max_workers)),
    )
    if not processos:
        return []

    tls = threading.local()
    sessoes_clonadas: List[requests.Session] = []
    lock_sess = threading.Lock()

    def _sess_w() -> requests.Session:
        s = getattr(tls, "session", None)
        if s is None:
            s = clonar_sessao(session, pool_size=max(8, max_workers))
            tls.session = s
            with lock_sess:
                sessoes_clonadas.append(s)
        return s

    def _inspecionar_processo(proc: Dict[str, Any]) -> Tuple[List[AtoJudicialEncontrado], int]:
        pid = int(proc["id"])
        num_proc = proc.get("numeroProcesso") or ""
        fase_proc = proc.get("faseProcessual") or ""
        oj_proc = proc.get("orgaoJulgador") or ""
        s = _sess_w()

        if cache_api is not None:
            if fase_proc:
                cache_api._mem_fase[pid] = fase_proc
            tl = cache_api.obter_ou_buscar_timeline(
                pid,
                lambda: obter_timeline_processo(s, base_url, pid),
            )
        else:
            tl = obter_timeline_processo(s, base_url, pid)

        achados: List[AtoJudicialEncontrado] = []
        docs_lidos = 0
        for item in tl:
            dt_doc = str(item.get("data") or item.get("dataJuntada") or "")[:10]
            if not dt_doc:
                continue
            if dt_doc < dt_ini:
                # Timeline vem em ordem decrescente; documentos ainda mais antigos saem da janela.
                break
            if dt_doc > dt_fim:
                continue
            tipo_raw = str(item.get("tipo") or item.get("tipoDocumento") or "").strip()
            if _normalizar_ascii(tipo_raw) not in tipos_norm:
                continue
            id_doc = _converter_int_seguro(item.get("id") or item.get("idDocumento"))
            if id_doc is None:
                continue

            if cache_api is not None:
                texto = cache_api.obter_ou_buscar_doc(
                    pid,
                    id_doc,
                    lambda pid_=pid, id_doc_=id_doc: obter_texto_documento_rapido(
                        s, base_url, pid_, id_doc_, max_paginas_pdf=4
                    ),
                )
            else:
                texto = obter_texto_documento_rapido(s, base_url, pid, id_doc, max_paginas_pdf=4)
            docs_lidos += 1

            if termo_norm and termo_norm not in _normalizar_ascii(texto):
                continue

            achados.append(
                AtoJudicialEncontrado(
                    id_processo=pid,
                    id_documento=id_doc,
                    numero_processo=num_proc,
                    tipo_documento=tipo_raw,
                    descricao_documento=str(item.get("titulo") or item.get("descricao") or "").strip(),
                    data_juntada=str(item.get("data") or item.get("dataJuntada") or "").strip(),
                    orgao_julgador=oj_proc,
                    assinante=str(item.get("nomeSignatario") or "").strip(),
                    criador=str(item.get("nomeResponsavel") or "").strip(),
                    fase_processual=fase_proc,
                    texto_completo=texto,
                )
            )
        return achados, docs_lidos

    resultados: List[AtoJudicialEncontrado] = []
    ids_vistos: Set[int] = set()
    total_procs = len(processos)
    procs_feitos = 0
    total_docs_lidos = 0
    passo = max(50, total_procs // 8 or 1)

    try:
        workers = max(1, min(int(max_workers), total_procs))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_inspecionar_processo, p) for p in processos]
            for fut in as_completed(futs):
                procs_feitos += 1
                try:
                    achados, lidos = fut.result()
                    total_docs_lidos += lidos
                    for ato in achados:
                        if ato.id_documento not in ids_vistos:
                            ids_vistos.add(ato.id_documento)
                            resultados.append(ato)
                except PermissionError:
                    raise
                except Exception as exc:
                    logger.debug("[PAINEL] Falha ao inspecionar processo: %s", exc)

                if procs_feitos % passo == 0 or procs_feitos == total_procs:
                    logger.info(
                        "[PAINEL] Progresso varredura: %d/%d processos | docs_lidos=%d | atos '%s'=%d",
                        procs_feitos,
                        total_procs,
                        total_docs_lidos,
                        termo,
                        len(resultados),
                    )
                if limite_docs is not None and len(resultados) >= limite_docs:
                    break
    finally:
        for s in sessoes_clonadas:
            try:
                s.close()
            except Exception:
                pass

    resultados.sort(key=lambda a: a.data_juntada or "", reverse=True)
    if limite_docs is not None and len(resultados) > limite_docs:
        resultados = resultados[:limite_docs]

    logger.info(
        "[PAINEL] Varredura concluida: %d atos de '%s' em %d processos (%d atos decisorios lidos, %s a %s)",
        len(resultados),
        termo,
        procs_feitos,
        total_docs_lidos,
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
    """Retorna os documentos da timeline de um processo com retry e deteccao de sessao expirada."""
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
        resp = _request_com_retry(session, "GET", url, params=params, timeout=DEFAULT_TIMEOUT)
        if resp.status_code in (401, 403):
            raise PermissionError(
                f"Timeline processo {id_processo} retornou HTTP {resp.status_code} (sessao expirada)."
            )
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
    except PermissionError:
        raise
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
    max_paginas_pdf: int = 8,
) -> str:
    """Obtem o texto limpo de um documento tentando /html e depois fallback /conteudo com retry."""
    base = _normalizar_base_url(base_url)
    url_base_doc = (
        f"{base}/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_documento}"
    )

    try:
        resp_html = _request_com_retry(session, "GET", f"{url_base_doc}/html", timeout=DEFAULT_TIMEOUT)
        if resp_html.status_code in (401, 403):
            raise PermissionError(
                f"Doc {id_processo}/{id_documento} /html retornou HTTP {resp_html.status_code}"
            )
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
    except PermissionError:
        raise
    except Exception as exc:
        logger.debug(
            "Falha ao obter /html do doc %s/%s: %s",
            id_processo,
            id_documento,
            exc,
        )

    try:
        resp_cont = _request_com_retry(session, "GET", f"{url_base_doc}/conteudo", timeout=(10, 40))
        if resp_cont.status_code in (401, 403):
            raise PermissionError(
                f"Doc {id_processo}/{id_documento} /conteudo retornou HTTP {resp_cont.status_code}"
            )
        if resp_cont.status_code != 200 or not resp_cont.content:
            return ""
        ctype = (resp_cont.headers.get("Content-Type") or "").lower()
        if "pdf" in ctype or resp_cont.content.startswith(b"%PDF"):
            return extrair_texto_pdf_bytes(resp_cont.content, max_paginas=max_paginas_pdf)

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
    except PermissionError:
        raise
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
        resp = _request_com_retry(session, "GET", url, timeout=DEFAULT_TIMEOUT)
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
