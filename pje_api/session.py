"""core/session.py — Sessão HTTP pura do PJe (cookies_sessoes/, BiDi :9222 e renovação headless)."""

from __future__ import annotations

import glob
import json
import os
import time
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import unquote, urlparse

import requests

_DEFAULT_HOST = "pje.trt2.jus.br"
_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _host_trt2_valido(host: str) -> bool:
    h = str(host or "").strip().lower().lstrip(".")
    if not h or any(ch in h for ch in (":", "/", "@", "\\", " ", "\t", "\n")):
        return False
    return h == "trt2.jus.br" or h.endswith(".trt2.jus.br")


def _decodificar_valor_cookie(valor: Any) -> str:
    """Desembrulha valores de cookie no formato WebDriver BiDi ({type, value}) ou string simples."""
    if valor is None:
        return ""
    if isinstance(valor, dict):
        tipo = str(valor.get("type") or "").lower()
        bruto = valor.get("value")
        if bruto is None:
            return ""
        if tipo == "base64":
            import base64
            try:
                return base64.b64decode(str(bruto)).decode("utf-8", errors="replace")
            except Exception:
                return str(bruto)
        return str(bruto)
    return str(valor)


def _montar_sessao_com_cookies(
    cookies: Iterable[Dict[str, Any]],
    *,
    grau: int = 1,
    trt_host: str = _DEFAULT_HOST,
    user_agent: str = _DEFAULT_UA,
    filtrar_host: Optional[str] = None,
) -> Tuple[requests.Session, str]:
    host_seguro = trt_host.strip().lower() if _host_trt2_valido(trt_host) else _DEFAULT_HOST
    sess = requests.Session()
    xsrf_token: Optional[str] = None

    for c in cookies or []:
        if not isinstance(c, dict):
            continue
        nome = c.get("name")
        raw_valor = c.get("value")
        if not nome or raw_valor is None:
            continue
        valor = _decodificar_valor_cookie(raw_valor)
        if not valor:
            continue
        dom = str(c.get("domain") or "").strip().lower()
        if dom and not _host_trt2_valido(dom):
            continue
        if filtrar_host:
            alvo_filtro = str(filtrar_host).strip().lower().lstrip(".")
            dom_norm = dom.lstrip(".") if dom else host_seguro
            if dom_norm != alvo_filtro and not dom_norm.endswith("." + alvo_filtro):
                continue
        cookie_dom = dom if dom else host_seguro
        sess.cookies.set(
            nome,
            valor,
            domain=cookie_dom,
            path=c.get("path") or "/",
            secure=True,
        )
        if str(nome).upper() in ("XSRF-TOKEN", "XSRF_TOKEN"):
            xsrf_token = unquote(str(valor))

    sess.headers.update(
        {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "X-Grau-Instancia": str(grau),
            "User-Agent": user_agent,
        }
    )
    if xsrf_token:
        sess.headers["X-XSRF-TOKEN"] = xsrf_token

    return sess, host_seguro


def _extrair_host(url_base: str) -> str:
    parsed = urlparse(url_base or "")
    host = (parsed.hostname or "").strip().lower()
    if not _host_trt2_valido(host):
        return _DEFAULT_HOST
    return host


def session_from_cookies_file(
    pasta: Optional[str] = None,
    grau: int = 1,
    max_idade_horas: float = 24.0,
) -> Tuple[requests.Session, str]:
    """Cria `requests.Session` a partir do snapshot mais recente de `cookies_sessoes/`."""
    pasta_alvo = pasta or os.path.join(os.getcwd(), "cookies_sessoes")
    if not os.path.isdir(pasta_alvo):
        raise FileNotFoundError(f"Pasta de cookies não encontrada: {pasta_alvo}")

    arquivos = glob.glob(os.path.join(pasta_alvo, "cookies_sessao*.json"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum arquivo cookies_sessao*.json em {pasta_alvo}")

    mais_recente = max(arquivos, key=os.path.getmtime)
    idade_seg = time.time() - os.path.getmtime(mais_recente)
    if max_idade_horas > 0 and idade_seg > max_idade_horas * 3600.0:
        raise TimeoutError(
            f"Cookies expirados ({idade_seg / 3600.0:.1f}h > {max_idade_horas}h): {mais_recente}"
        )

    with open(mais_recente, "r", encoding="utf-8") as fp:
        dados = json.load(fp)

    cookies = dados.get("cookies") if isinstance(dados, dict) else dados
    if not cookies:
        raise ValueError(f"Arquivo de cookies vazio: {mais_recente}")

    trt_host = _extrair_host(dados.get("url_base", "") if isinstance(dados, dict) else "")
    return _montar_sessao_com_cookies(cookies, grau=grau, trt_host=trt_host)


def _carregar_bidi_client_cls() -> Any:
    """Carrega `_BiDiClient` de `tools/cdp_lab.py` por caminho absoluto (evita colisao com site-packages/tools)."""
    import importlib.util
    from pathlib import Path

    caminho = Path(__file__).resolve().parents[1] / "tools" / "cdp_lab.py"
    if not caminho.is_file():
        raise FileNotFoundError(f"tools/cdp_lab.py nao encontrado em {caminho}")
    spec = importlib.util.spec_from_file_location("_pjeplus_tools_cdp_lab", str(caminho))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Falha ao carregar spec de {caminho}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._BiDiClient


def session_from_bidi(
    porta: int = 9222,
    grau: int = 1,
    timeout: float = 5.0,
) -> Tuple[requests.Session, str]:
    """Extrai cookies ativos diretamente do Firefox Dev Edition BiDi (`tools/cdp_lab.py`)."""
    _BiDiClient = _carregar_bidi_client_cls()

    with _BiDiClient(porta=porta, timeout=timeout) as bidi:
        res = bidi.cmd("storage.getCookies", {})
        cookies = res.get("cookies") or []
    if not cookies:
        raise RuntimeError(f"Nenhum cookie retornado via BiDi na porta {porta}")

    return _montar_sessao_com_cookies(
        cookies,
        grau=grau,
        trt_host=_DEFAULT_HOST,
        filtrar_host="trt2.jus.br",
    )


def validar_sessao_http(client: Any, timeout: float = 8.0) -> bool:
    """Ping leve GET `/pje-seguranca/api/token/perfis` (fallback `/pje-comum-api/api/usuario`) para confirmar sessao autenticada."""
    for endpoint in ("/pje-seguranca/api/token/perfis", "/pje-comum-api/api/usuario"):
        try:
            res = client.request_gateway("GET", endpoint, timeout=timeout)
            if res and res.get("ok") and isinstance(res.get("data"), (dict, list)) and res.get("data"):
                return True
        except Exception:
            continue
    return False


def _renovar_cookies_headless() -> bool:
    """Sobe driver headless somente para login OIDC+TOTP e persistência de cookies."""
    from Fix.core import finalizar_driver
    from x import DriverType, _criar_driver_headless

    drv = _criar_driver_headless(DriverType.PC_HEADLESS, vt_mode=False, forcar_login=True)
    if not drv:
        return False
    try:
        return True
    finally:
        try:
            finalizar_driver(drv)
        except Exception:
            pass


def obter_cliente_http_puro(
    grau: int = 1,
    porta_bidi: int = 9222,
    permitir_renovar_headless: bool = False,
    validar: bool = True,
    pasta_cookies: Optional[str] = None,
) -> Any:
    """Obtém `PjeApiClient` sem driver (cookies_sessoes/ -> BiDi :9222 -> renovação headless opcional)."""
    if os.environ.get("PJEPLUS_DRIVER", "").strip().upper().startswith("VT_"):
        raise PermissionError("Modo convidado (VT) não pode carregar cookies_sessoes/ nem sessão BiDi do dono.")

    from Fix.variaveis import PjeApiClient

    for fonte in (
        lambda: session_from_cookies_file(pasta=pasta_cookies, grau=grau),
        lambda: session_from_bidi(porta=porta_bidi, grau=grau),
    ):
        try:
            sess, host = fonte()
            client = PjeApiClient(sess, host, grau=grau)
            if not validar or validar_sessao_http(client):
                return client
        except Exception:
            continue

    if permitir_renovar_headless and _renovar_cookies_headless():
        sess, host = session_from_cookies_file(pasta=pasta_cookies, grau=grau)
        client = PjeApiClient(sess, host, grau=grau)
        if not validar or validar_sessao_http(client):
            return client

    raise RuntimeError("Sessão HTTP do PJe indisponível (cookies/BiDi expirados)")
