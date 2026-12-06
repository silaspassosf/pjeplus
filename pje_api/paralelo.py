"""api/paralelo.py — Pool de workers HTTP thread-safe para execução paralela na camada API.

Regras:
- Nunca compartilha `APIRequestContext` do Playwright entre threads (Playwright síncrono é
  single-thread). Os cookies/headers são extraídos UMA vez na thread principal e cada worker
  usa sua própria `requests.Session`.
- Quando há mais tarefas que `max_workers`, o `ThreadPoolExecutor` enfileira automaticamente
  e despacha o próximo item assim que qualquer worker termina.
- Se a clonagem de sessão não for possível (ex.: cliente fake/mock em testes), cai de forma
  transparente para execução sequencial com o cliente original.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import unquote

logger = logging.getLogger(__name__)


def _extrair_snapshot_http(client_ou_driver: Any) -> Optional[Tuple[str, int, Dict[str, str], Dict[str, str]]]:
    """Extrai `(trt_host, grau, headers, cookies)` na thread principal para clonagem thread-safe."""
    if client_ou_driver is None:
        return None

    # 1) PjeApiClient já instanciado
    sess = getattr(client_ou_driver, "sess", None)
    trt_host = getattr(client_ou_driver, "trt_host", None)
    grau = int(getattr(client_ou_driver, "grau", 1) or 1)
    if sess is not None and trt_host:
        # 1a) requests.Session direta
        if hasattr(sess, "headers") and hasattr(sess, "cookies") and not hasattr(sess, "_browser_context"):
            hdrs = dict(sess.headers)
            cks = dict(sess.cookies.get_dict()) if hasattr(sess.cookies, "get_dict") else dict(sess.cookies or {})
            return str(trt_host), grau, hdrs, cks

        # 1b) _RequestContextComoSessao (Playwright)
        bctx = getattr(sess, "_browser_context", None)
        if bctx is not None:
            origin = getattr(sess, "_origin", "") or f"https://{trt_host}"
            raw_cookies = bctx.cookies(origin) if origin else bctx.cookies()
            cks: Dict[str, str] = {}
            xsrf = ""
            for c in (raw_cookies or []):
                nome = str(c.get("name") or "")
                val = str(c.get("value") or "")
                if nome:
                    cks[nome] = val
                    if nome.upper() in ("XSRF-TOKEN", "XSRF_TOKEN") and val:
                        xsrf = unquote(val)
            hdrs = dict(getattr(sess, "_headers", None) or {
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "X-Grau-Instancia": str(grau),
            })
            if xsrf and "X-XSRF-TOKEN" not in hdrs:
                hdrs["X-XSRF-TOKEN"] = xsrf
            return str(trt_host), grau, hdrs, cks

    # 2) Driver Playwright (extrai via session_from_driver na thread principal)
    if hasattr(client_ou_driver, "current_url") or hasattr(client_ou_driver, "context"):
        try:
            from Fix.variaveis import session_from_driver
            s_base, host = session_from_driver(client_ou_driver, grau=grau)
            if s_base and host:
                cks = dict(s_base.cookies.get_dict()) if hasattr(s_base.cookies, "get_dict") else {}
                return str(host), grau, dict(s_base.headers), cks
        except Exception as e:
            logger.debug("[API_PARALELO] session_from_driver indisponível: %s", e)

    return None


def criar_fabrica_client_threadsafe(client_ou_driver: Any) -> Optional[Callable[[], Any]]:
    """Devolve uma função `() -> PjeApiClient` segura para chamar de qualquer worker thread."""
    snap = _extrair_snapshot_http(client_ou_driver)
    if not snap:
        return None
    trt_host, grau, hdrs, cks = snap

    def _criar() -> Any:
        import requests
        from Fix.variaveis import PjeApiClient

        s = requests.Session()
        s.headers.update(hdrs)
        for k, v in cks.items():
            s.cookies.set(k, v, domain=trt_host)
        return PjeApiClient(s, trt_host, grau=grau)

    return _criar


def executar_tarefas_paralelas_api(
    client_ou_driver: Any,
    tarefas: Dict[str, Callable[[Any], Any]],
    *,
    max_workers: int = 4,
) -> Dict[str, Any]:
    """Executa um dicionário `{nome: fn(worker_client)}` em paralelo com fila limitada.

    Propaga `PermissionError` (401) e retorna `{nome: resultado}` para cada tarefa.
    """
    if not tarefas:
        return {}
    fabrica = criar_fabrica_client_threadsafe(client_ou_driver)
    workers = max(1, min(int(max_workers or 4), len(tarefas)))

    if fabrica is None or workers <= 1:
        return {nome: fn(client_ou_driver) for nome, fn in tarefas.items()}

    resultados: Dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futuros = {pool.submit(fn, fabrica()): nome for nome, fn in tarefas.items()}
        for fut in as_completed(futuros):
            nome = futuros[fut]
            resultados[nome] = fut.result()
    return resultados


def executar_lote_api(
    client_ou_driver: Any,
    itens: Iterable[Any],
    fn_item: Callable[[Any, Any], Any],
    *,
    max_workers: int = 4,
) -> List[Any]:
    """Processa `itens` em paralelo chamando `fn_item(worker_client, item)`.

    - Respeita o limite de `max_workers`: quando todos os workers estão ocupados, o próximo
      item aguarda na fila e inicia assim que um worker libera.
    - Preserva a ordem original dos itens na lista de resultados retornada.
    - Propaga `PermissionError` (sessão expirada 401) imediatamente.
    """
    lista = list(itens or [])
    if not lista:
        return []
    fabrica = criar_fabrica_client_threadsafe(client_ou_driver)
    workers = max(1, min(int(max_workers or 4), len(lista)))

    if fabrica is None or workers <= 1:
        return [fn_item(client_ou_driver, item) for item in lista]

    resultados: List[Any] = [None] * len(lista)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futuros = {
            pool.submit(fn_item, fabrica(), item): idx
            for idx, item in enumerate(lista)
        }
        for fut in as_completed(futuros):
            idx = futuros[fut]
            resultados[idx] = fut.result()
    return resultados


__all__ = [
    "criar_fabrica_client_threadsafe",
    "executar_tarefas_paralelas_api",
    "executar_lote_api",
]
