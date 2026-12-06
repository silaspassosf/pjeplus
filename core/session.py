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


def _montar_sessao_com_cookies(
    cookies: Iterable[Dict[str, Any]],
    *,
    grau: int = 1,
    trt_host: str = _DEFAULT_HOST,
    user_agent: str = _DEFAULT_UA,
    filtrar_host: Optional[str] = None,
) -> Tuple[requests.Session, str]:
    sess = requests.Session()
    xsrf_token: Optional[str] = None

    for c in cookies or []:
        if not isinstance(c, dict):
            continue
        nome = c.get("name")
        valor = c.get("value")
        if not nome or valor is None:
            continue
        dom = str(c.get("domain") or "")
        if filtrar_host and dom and filtrar_host not in dom:
            continue
        if dom:
            sess.cookies.set(nome, valor, domain=dom, path=c.get("path") or "/")
        else:
            sess.cookies.set(nome, valor)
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

    return sess, trt_host


def _extrair_host(url_base: str) -> str:
    parsed = urlparse(url_base or "")
    host = parsed.netloc or _DEFAULT_HOST
    if "trt2.jus.br" not in host:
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


def session_from_bidi(
    porta: int = 9222,
    grau: int = 1,
    timeout: float = 5.0,
) -> Tuple[requests.Session, str]:
    """Extrai cookies ativos diretamente do Firefox Dev Edition BiDi (`tools/cdp_lab.py`)."""
    from tools.cdp_lab import _BiDiClient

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
    """Ping leve GET `/pje-comum-api/api/usuario` para confirmar sessão autenticada."""
    try:
        res = client.request_gateway("GET", "/pje-comum-api/api/usuario", timeout=timeout)
        return bool(res and res.get("ok") and isinstance(res.get("data"), dict))
    except Exception:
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
