# -*- coding: utf-8 -*-
"""Laboratorio Playwright do PJePlus (headless/visivel) na porta local (padrao 9222).

Replica a logica de criacao de driver e login da camada VT Headless do pw.py
(Playwright Firefox com fallback automatico para Chromium, TEMP/TMP local,
preferencias/stealth e login por cookies -> OIDC/Keycloak + TOTP via Windows
Credential Manager), sem depender de Firefox Developer Edition ou do Firefox
padrao instalado no sistema.

Uso:
  py tools/cdp_lab.py abrir [--headless] [--porta 9222] [--url URL] [--forcar-login]
  py tools/cdp_lab.py headless [--porta 9222]
  py tools/cdp_lab.py status
  py tools/cdp_lab.py goto <url> [--aba pje.trt2.jus.br]
  py tools/cdp_lab.py dom "<seletor>" [--limite 5] [--html] [--aba pje.trt2.jus.br]
  py tools/cdp_lab.py eval "<js>" [--aba pje.trt2.jus.br]
  py tools/cdp_lab.py inject <arquivo.js> [--aba pje.trt2.jus.br]
  py tools/cdp_lab.py fechar
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

PORTA_PADRAO = 9222
URL_LOGIN_PJE = "https://pje.trt2.jus.br/primeirograu/login.seam"
URL_PAINEL_PJE = "https://pje.trt2.jus.br/pjekz/gigs/meu-painel"
URLS_POS_LOGIN = ("gigs/meu-painel", "meu-painel", "quadro-avisos/visualizar", "pjekz")
LOG_SERVIDOR = RAIZ / "temp" / "pw" / "cdp_lab_server.log"

UA_PJE = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:91.0) "
    "Gecko/20100101 Firefox/91.0"
)
TIPOS_DOWNLOAD_DIRETO = (
    "application/pdf,application/octet-stream,application/zip,"
    "application/msword,"
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
PREFS_BASE: dict[str, Any] = {
    "dom.webdriver.enabled": False,
    "useAutomationExtension": False,
    "general.useragent.override": UA_PJE,
    "dom.webnotifications.enabled": False,
    "media.volume_scale": "0.0",
    "dom.min_background_timeout_value": 0,
    "dom.timeout.throttling_delay": 0,
    "dom.timeout.budget_throttling_max_delay": 0,
    "page.load.animation.disabled": True,
    "dom.disable_window_move_resize": False,
    "browser.cache.disk.enable": True,
    "browser.cache.memory.enable": True,
    "browser.cache.offline.enable": True,
    "network.http.use-cache": True,
    "browser.download.folderList": 2,
    "browser.download.manager.showWhenStarting": False,
    "browser.helperApps.neverAsk.saveToDisk": TIPOS_DOWNLOAD_DIRETO,
    "pdfjs.disabled": True,
}


def _esperar(segundos: float) -> None:
    threading.Event().wait(segundos)


def _porta_aberta(porta: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", porta), timeout=timeout):
            return True
    except OSError:
        return False


def _ativar_temp_local() -> Path:
    """Redireciona TEMP/TMP para <projeto>/temp/pw (evita EPERM em %TEMP% corporativo)."""
    pw_tmp = RAIZ / "temp" / "pw"
    pw_tmp.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = str(pw_tmp)
    os.environ["TMP"] = str(pw_tmp)
    dl_tmp = pw_tmp / "pje-downloads"
    dl_tmp.mkdir(parents=True, exist_ok=True)
    return dl_tmp


def _health_http(porta: int, timeout: float = 1.5) -> Optional[dict[str, Any]]:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{porta}/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, dict) and data.get("ok"):
                    return data
    except Exception:
        pass
    return None


def _decodificar_bidi(obj: Any) -> Any:
    if not isinstance(obj, dict):
        return obj
    tipo = obj.get("type")
    if tipo == "raw":
        return obj.get("value")
    if tipo in ("string", "number", "boolean"):
        return obj.get("value")
    if tipo in ("null", "undefined"):
        return None
    if tipo == "array":
        return [_decodificar_bidi(x) for x in (obj.get("value") or [])]
    if tipo == "object":
        out = {}
        for k, v in (obj.get("value") or []):
            out[str(k)] = _decodificar_bidi(v)
        return out
    return obj.get("value", obj)


class _BiDiClient:
    """Cliente compativel com o servidor Playwright Lab (HTTP/JSON) e WebDriver BiDi (WS)."""

    def __init__(self, porta: int = PORTA_PADRAO, timeout: float = 15.0):
        self.porta = porta
        self.timeout = timeout
        self.ws: Any = None
        self._modo_http = False
        self._seq = 0
        self.capabilities: dict[str, Any] = {}

    def __enter__(self) -> "_BiDiClient":
        info = _health_http(self.porta, timeout=min(2.0, self.timeout))
        if info is not None:
            self._modo_http = True
            res = self.cmd("session.new", {"capabilities": {}})
            self.capabilities = res.get("capabilities") or {}
            return self

        import websocket

        self.ws = websocket.create_connection(
            f"ws://127.0.0.1:{self.porta}/session",
            timeout=self.timeout,
            suppress_origin=True,
        )
        res = self.cmd("session.new", {"capabilities": {}})
        self.capabilities = res.get("capabilities") or {}
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._modo_http:
            try:
                self.cmd("session.end", {})
            except Exception:
                pass
            self._modo_http = False
            return
        if self.ws is not None:
            try:
                self.cmd("session.end", {})
            except Exception:
                pass
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None

    def cmd(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        req_id = self._seq
        payload = {"id": req_id, "method": method, "params": params}

        if self._modo_http:
            body = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.porta}/bidi",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    msg = json.loads(resp.read().decode("utf-8"))
            except urllib.error.URLError as exc:
                raise RuntimeError(f"Lab HTTP {method}: {exc}") from exc
            if msg.get("type") == "error":
                raise RuntimeError(f"BiDi {method}: {msg.get('error')} - {msg.get('message')}")
            return msg.get("result") or {}

        self.ws.send(json.dumps(payload))
        while True:
            raw = self.ws.recv()
            msg = json.loads(raw)
            if msg.get("id") != req_id:
                continue
            if msg.get("type") == "error":
                raise RuntimeError(f"BiDi {method}: {msg.get('error')} - {msg.get('message')}")
            return msg.get("result") or {}

    def contextos(self) -> list[dict[str, str]]:
        res = self.cmd("browsingContext.getTree", {})
        return [
            {"context": c["context"], "url": c.get("url") or ""}
            for c in (res.get("contexts") or [])
        ]

    def selecionar_contexto(self, filtro_aba: str = "pje.trt2.jus.br") -> dict[str, str]:
        ctxs = self.contextos()
        if not ctxs:
            criado = self.cmd("browsingContext.create", {"type": "tab"})
            return {"context": criado["context"], "url": "about:blank"}
        if filtro_aba:
            filtro = filtro_aba.lower()
            for c in reversed(ctxs):
                if filtro in c["url"].lower():
                    return c
        return ctxs[-1]

    def navegar(self, ctx: str, url: str, wait: str = "interactive") -> None:
        self.cmd("browsingContext.navigate", {"context": ctx, "url": url, "wait": wait})

    def eval_js(self, ctx: str, expression: str, await_promise: bool = False) -> Any:
        res = self.cmd(
            "script.evaluate",
            {
                "expression": expression,
                "target": {"context": ctx},
                "awaitPromise": await_promise,
                "resultOwnership": "none",
            },
        )
        if res.get("type") == "exception":
            det = res.get("exceptionDetails") or {}
            raise RuntimeError(f"JS exception: {det.get('text') or det}")
        return _decodificar_bidi(res.get("result"))

    def sessao_oauth_ativa(self) -> bool:
        try:
            res = self.cmd("storage.getCookies", {})
            nomes = {c.get("name") for c in (res.get("cookies") or [])}
            return bool(nomes & {"access_token", "sso_refresh_token"})
        except Exception:
            return False

    def fechar_navegador(self) -> None:
        try:
            self.cmd("browser.close", {})
        except Exception:
            pass


# ===================== SERVIDOR PLAYWRIGHT (LOGICA VT HEADLESS) =====================


def _criar_browser_playwright(headless: bool):
    """Replica a logica de criacao de browser de play/pjeplay/launcher.py (VT Headless)."""
    from playwright.sync_api import sync_playwright

    downloads_dir = Path.home() / "Downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    downloads_temp = _ativar_temp_local()

    prefs = dict(PREFS_BASE)
    prefs["browser.download.dir"] = str(downloads_dir)

    viewport_ctx = {"width": 1920, "height": 1080} if headless else None
    preferir_chromium = (os.environ.get("PJEPLUS_BROWSER") or "").strip().lower() in ("chromium", "chrome")

    def _lancar_chromium(pw_inst):
        browser_cr = pw_inst.chromium.launch(
            headless=headless,
            downloads_path=str(downloads_temp),
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx_kw: dict[str, Any] = {"accept_downloads": True}
        if viewport_ctx is not None:
            ctx_kw["viewport"] = viewport_ctx
        else:
            ctx_kw["no_viewport"] = True
        ctx_cr = browser_cr.new_context(**ctx_kw)
        ctx_cr.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        pag_cr = ctx_cr.new_page()
        return browser_cr, ctx_cr, pag_cr, "chromium"

    def _lancar_firefox(pw_inst):
        browser_ff = pw_inst.firefox.launch(
            headless=headless,
            firefox_user_prefs=prefs,
            downloads_path=str(downloads_temp),
        )
        ctx_kw: dict[str, Any] = {
            "user_agent": UA_PJE,
            "accept_downloads": True,
        }
        if viewport_ctx is not None:
            ctx_kw["viewport"] = viewport_ctx
        else:
            ctx_kw["no_viewport"] = True
        ctx_ff = browser_ff.new_context(**ctx_kw)
        ctx_ff.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        pag_ff = ctx_ff.new_page()
        return browser_ff, ctx_ff, pag_ff, "firefox"

    pw = None
    for tentativa in range(2):
        try:
            if pw is None:
                pw = sync_playwright().start()
            if preferir_chromium:
                browser, context, page, engine = _lancar_chromium(pw)
                return pw, browser, context, page, engine
            try:
                browser, context, page, engine = _lancar_firefox(pw)
                return pw, browser, context, page, engine
            except Exception as exc_ff:
                msg = str(exc_ff)
                if tentativa == 0 and ("EPERM" in msg or "mkdtemp" in msg):
                    downloads_temp = _ativar_temp_local()
                    try:
                        pw.stop()
                    except Exception:
                        pass
                    pw = None
                    continue
                print(
                    f"[LAB-SRV] Firefox Playwright falhou ({msg.splitlines()[0] if msg else exc_ff}); "
                    "usando fallback Chromium Playwright...",
                    flush=True,
                )
                browser, context, page, engine = _lancar_chromium(pw)
                return pw, browser, context, page, engine
        except Exception as exc:
            msg = str(exc)
            if tentativa == 0 and ("EPERM" in msg or "mkdtemp" in msg):
                downloads_temp = _ativar_temp_local()
                if pw is not None:
                    try:
                        pw.stop()
                    except Exception:
                        pass
                    pw = None
                continue
            if pw is not None:
                try:
                    pw.stop()
                except Exception:
                    pass
            raise

    raise RuntimeError("Nao foi possivel iniciar o navegador Playwright.")


class _PlaywrightLabRuntime:
    """Mantem o browser Playwright vivo na thread dona e atende comandos BiDi-compativeis."""

    def __init__(self, pw: Any, browser: Any, context: Any, page: Any, engine: str, headless: bool):
        self.pw = pw
        self.browser = browser
        self.context = context
        self.engine = engine
        self.headless = headless
        self.version = getattr(browser, "version", "?") or "?"
        self._page_ids: dict[int, str] = {}
        self._seq_ctx = 0
        self._registrar_page(page)
        self.deve_encerrar = False

    def _registrar_page(self, page: Any) -> str:
        key = id(page)
        if key not in self._page_ids:
            self._seq_ctx += 1
            self._page_ids[key] = f"ctx-{self._seq_ctx}"
        return self._page_ids[key]

    def _paginas_ativas(self) -> list[tuple[str, Any]]:
        ativas: list[tuple[str, Any]] = []
        for p in list(self.context.pages):
            try:
                if p.is_closed():
                    continue
            except Exception:
                continue
            ativas.append((self._registrar_page(p), p))
        return ativas

    def _obter_pagina(self, ctx_id: Optional[str]) -> Any:
        ativas = self._paginas_ativas()
        if ctx_id:
            for cid, p in ativas:
                if cid == ctx_id:
                    return p
        if ativas:
            return ativas[-1][1]
        nova = self.context.new_page()
        self._registrar_page(nova)
        return nova

    def executar(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "session.new":
            return {
                "capabilities": {
                    "browserName": f"playwright-{self.engine}",
                    "browserVersion": self.version,
                    "headless": self.headless,
                }
            }
        if method == "session.end":
            return {}

        if method == "browsingContext.getTree":
            ctxs = [{"context": cid, "url": p.url or ""} for cid, p in self._paginas_ativas()]
            return {"contexts": ctxs}

        if method == "browsingContext.create":
            nova = self.context.new_page()
            cid = self._registrar_page(nova)
            return {"context": cid}

        if method == "browsingContext.navigate":
            page = self._obter_pagina(params.get("context"))
            url = str(params.get("url") or "")
            wait_map = {
                "complete": "load",
                "interactive": "domcontentloaded",
                "none": "commit",
            }
            wait_until = wait_map.get(str(params.get("wait") or "interactive"), "domcontentloaded")
            page.goto(url, wait_until=wait_until, timeout=30000)
            return {"navigation": None, "url": page.url}

        if method == "script.evaluate":
            target = params.get("target") or {}
            page = self._obter_pagina(target.get("context"))
            expr = str(params.get("expression") or "")
            try:
                valor = page.evaluate(expr)
                return {"type": "success", "result": {"type": "raw", "value": valor}}
            except Exception as exc:
                return {"type": "exception", "exceptionDetails": {"text": str(exc)}}

        if method == "storage.getCookies":
            cookies_out = []
            for c in self.context.cookies():
                item: dict[str, Any] = {
                    "name": c.get("name", ""),
                    "value": {"type": "string", "value": str(c.get("value", ""))},
                    "domain": c.get("domain", ""),
                    "path": c.get("path", "/"),
                    "httpOnly": bool(c.get("httpOnly", False)),
                    "secure": bool(c.get("secure", False)),
                }
                exp = c.get("expires")
                if isinstance(exp, (int, float)) and exp > 0:
                    item["expiry"] = int(exp)
                cookies_out.append(item)
            return {"cookies": cookies_out}

        if method == "storage.setCookies":
            brutos = params.get("cookies") or []
            pw_cookies = []
            for c in brutos:
                if not isinstance(c, dict):
                    continue
                nome = c.get("name")
                val = c.get("value")
                if isinstance(val, dict):
                    val = val.get("value", "")
                if not nome or val is None:
                    continue
                dom = str(c.get("domain") or "pje.trt2.jus.br").strip()
                item_pw: dict[str, Any] = {
                    "name": str(nome),
                    "value": str(val),
                    "domain": dom,
                    "path": str(c.get("path") or "/"),
                    "secure": bool(c.get("secure", True)),
                    "httpOnly": bool(c.get("httpOnly", False)),
                }
                exp = c.get("expiry", c.get("expires"))
                if isinstance(exp, (int, float)) and exp > 0:
                    item_pw["expires"] = float(exp)
                pw_cookies.append(item_pw)
            if pw_cookies:
                self.context.add_cookies(pw_cookies)
            return {"count": len(pw_cookies)}

        if method == "storage.deleteCookies":
            self.context.clear_cookies()
            return {}

        if method == "page.click":
            page = self._obter_pagina(params.get("context"))
            page.click(str(params["selector"]), timeout=int(params.get("timeout", 10000)))
            return {"ok": True}

        if method == "page.fill":
            page = self._obter_pagina(params.get("context"))
            page.fill(
                str(params["selector"]),
                str(params.get("value", "")),
                timeout=int(params.get("timeout", 10000)),
            )
            return {"ok": True}

        if method == "browser.close":
            self.deve_encerrar = True
            return {}

        raise ValueError(f"Metodo nao suportado: {method}")

    def encerrar(self) -> None:
        for obj, meth in ((self.context, "close"), (self.browser, "close"), (self.pw, "stop")):
            if obj is not None:
                try:
                    getattr(obj, meth)()
                except Exception:
                    pass


def _rodar_servidor(porta: int, headless: bool) -> int:
    pw, browser, context, page, engine = _criar_browser_playwright(headless=headless)
    runtime = _PlaywrightLabRuntime(pw, browser, context, page, engine, headless)
    fila: queue.Queue[tuple[str, dict[str, Any], threading.Event, dict[str, Any]]] = queue.Queue()

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _responder_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._responder_json(
                    200,
                    {
                        "ok": True,
                        "mode": "pjeplay-lab",
                        "engine": runtime.engine,
                        "version": runtime.version,
                        "headless": runtime.headless,
                        "pid": os.getpid(),
                    },
                )
                return
            self._responder_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            if self.path != "/bidi":
                self._responder_json(404, {"type": "error", "error": "not_found", "message": self.path})
                return
            tamanho = int(self.headers.get("Content-Length") or 0)
            bruto = self.rfile.read(tamanho)
            try:
                req = json.loads(bruto.decode("utf-8"))
            except Exception as exc:
                self._responder_json(400, {"type": "error", "error": "invalid_json", "message": str(exc)})
                return

            req_id = req.get("id")
            method = str(req.get("method") or "")
            params = req.get("params") or {}
            ev = threading.Event()
            box: dict[str, Any] = {}
            fila.put((method, params, ev, box))
            ev.wait(timeout=60.0)
            if not ev.is_set():
                self._responder_json(
                    504,
                    {"id": req_id, "type": "error", "error": "timeout", "message": f"Timeout em {method}"},
                )
                return
            if "error" in box:
                self._responder_json(
                    200,
                    {"id": req_id, "type": "error", "error": "runtime_error", "message": box["error"]},
                )
                return
            self._responder_json(200, {"id": req_id, "type": "success", "result": box.get("result") or {}})

    server = ThreadingHTTPServer(("127.0.0.1", porta), _Handler)
    server.daemon_threads = True
    th_http = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    th_http.start()
    print(
        f"[LAB-SRV] Playwright {engine} ({'HEADLESS' if headless else 'VISIVEL'}) "
        f"ativo em http://127.0.0.1:{porta}",
        flush=True,
    )

    try:
        while not runtime.deve_encerrar:
            try:
                method, params, ev, box = fila.get(timeout=0.3)
            except queue.Empty:
                try:
                    if not browser.is_connected():
                        break
                except Exception:
                    break
                continue
            try:
                box["result"] = runtime.executar(method, params)
            except Exception as exc:
                box["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                ev.set()
    finally:
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
        runtime.encerrar()
    return 0


def _iniciar_servidor_lab(porta: int, headless: bool) -> bool:
    """Inicia o daemon Playwright (mesma logica VT Headless) em processo desacoplado."""
    _ativar_temp_local()
    LOG_SERVIDOR.parent.mkdir(parents=True, exist_ok=True)

    exe = sys.executable
    if os.name == "nt":
        pyw = Path(sys.executable).with_name("pythonw.exe")
        if pyw.is_file():
            exe = str(pyw)

    args = [
        exe,
        str(Path(__file__).resolve()),
        "--porta",
        str(porta),
        "_servidor",
    ]
    if headless:
        args.append("--headless")

    flags = 0
    startupinfo = None
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | subprocess.CREATE_NEW_PROCESS_GROUP
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0

    log_fp = open(LOG_SERVIDOR, "wb")
    try:
        proc = subprocess.Popen(
            args,
            cwd=str(RAIZ),
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            startupinfo=startupinfo,
            env=os.environ.copy(),
        )
    finally:
        log_fp.close()

    for _ in range(120):
        if _health_http(porta, timeout=0.5) is not None:
            _esperar(0.2)
            return True
        if proc.poll() is not None:
            break
        _esperar(0.25)

    print(f"ERRO: Servidor Playwright Lab nao respondeu na porta {porta}.")
    try:
        tail = LOG_SERVIDOR.read_text(encoding="utf-8", errors="replace").strip()[-800:]
        if tail:
            print(f"[LAB] Log do servidor ({LOG_SERVIDOR}):\n{tail}")
    except Exception:
        pass
    return False


# ===================== LOGICA DE LOGIN E COOKIES (VT HEADLESS) =====================


def _carregar_credenciais_pje() -> tuple[Optional[str], Optional[str]]:
    from Fix.sessao import obter_credencial

    cpf = obter_credencial(
        "PJE_CPF",
        servicos=("pjeplus", "pje", "sisbajud", "SISB"),
        aliases=("PJE_USER", "CPF", "PJE_SILAS", "SILAS", "SISB_CPF", "BP_SISB"),
    )
    senha = obter_credencial(
        "PJE_SENHA",
        servicos=("pjeplus", "pje", "sisbajud", "SISB"),
        aliases=("PJE_PASSWORD", "SENHA", "PASSWORD", "SISB_SENHA", "BP_PASS"),
    )
    return cpf, senha


def _carregar_cookies_salvos_no_lab(bidi: _BiDiClient, max_idade_horas: float = 24.0) -> bool:
    """Aplica o snapshot mais recente de cookies_sessoes/ no navegador do lab."""
    pasta = RAIZ / "cookies_sessoes"
    if not pasta.is_dir():
        return False
    arquivos = glob.glob(str(pasta / "cookies_sessao*.json"))
    if not arquivos:
        return False
    mais_recente = max(arquivos, key=os.path.getmtime)
    if (time.time() - os.path.getmtime(mais_recente)) > max_idade_horas * 3600.0:
        return False
    try:
        dados = json.loads(Path(mais_recente).read_text(encoding="utf-8"))
        cookies = dados.get("cookies") if isinstance(dados, dict) else dados
        if not cookies:
            return False
        bidi.cmd("storage.setCookies", {"cookies": cookies})
        return True
    except Exception:
        return False


def _salvar_cookies_do_lab(bidi: _BiDiClient, info_extra: str = "cdp_lab") -> Optional[Path]:
    """Persiste os cookies ativos do lab em cookies_sessoes/ (mesmo formato do Fix.sessao)."""
    try:
        res = bidi.cmd("storage.getCookies", {})
        cookies_raw = res.get("cookies") or []
    except Exception:
        return None
    cookies_out = []
    for c in cookies_raw:
        if not isinstance(c, dict):
            continue
        nome = c.get("name")
        val = c.get("value")
        if isinstance(val, dict):
            val = val.get("value", "")
        if not nome or val is None:
            continue
        dom = str(c.get("domain") or "").strip().lower()
        if dom and not (dom.lstrip(".") == "trt2.jus.br" or dom.lstrip(".").endswith(".trt2.jus.br")):
            continue
        item: dict[str, Any] = {
            "name": str(nome),
            "value": str(val),
            "domain": c.get("domain") or "pje.trt2.jus.br",
            "path": c.get("path") or "/",
            "secure": bool(c.get("secure", True)),
            "httpOnly": bool(c.get("httpOnly", False)),
        }
        if c.get("expiry") is not None:
            item["expiry"] = c.get("expiry")
        cookies_out.append(item)
    if not cookies_out:
        return None
    pasta = RAIZ / "cookies_sessoes"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / "cookies_sessao_atual.json"
    payload = {
        "timestamp": datetime.now().isoformat(),
        "url_base": URL_PAINEL_PJE,
        "origem": info_extra,
        "cookies": cookies_out,
    }
    destino.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def _aguardar_js(bidi: _BiDiClient, ctx: str, expr: str, timeout_s: float = 15.0) -> Any:
    limite = time.time() + timeout_s
    while time.time() < limite:
        try:
            val = bidi.eval_js(ctx, expr)
            if val:
                return val
        except Exception:
            pass
        _esperar(0.35)
    return None


def _preencher_e_enviar_otp(bidi: _BiDiClient, ctx: str, codigo: str) -> None:
    if bidi._modo_http:
        try:
            bidi.cmd("page.fill", {"context": ctx, "selector": '#otp, input[name="otp"]', "value": codigo})
            bidi.cmd(
                "page.click",
                {"context": ctx, "selector": 'input[type="submit"], button[type="submit"], #kc-login'},
            )
            return
        except Exception:
            pass
    bidi.eval_js(
        ctx,
        f"""(() => {{
            const inp = document.querySelector('#otp, input[name="otp"]');
            if (!inp) return false;
            inp.focus();
            inp.value = {json.dumps(codigo)};
            inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
            inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
            const btn = document.querySelector('input[type="submit"], button[type="submit"], #kc-login');
            if (btn) btn.click();
            else if (inp.form) inp.form.submit();
            return true;
        }})()""",
    )


def _validar_sessao_ativa(bidi: _BiDiClient, ctx: str, url_destino: Optional[str]) -> bool:
    """Verifica se os cookies carregados abrem o PJe autenticado sem cair em login/acesso-negado."""
    if not bidi.sessao_oauth_ativa():
        return False
    alvo = url_destino or URL_PAINEL_PJE
    cur_url = str(bidi.eval_js(ctx, "location.href") or "")
    if "/pjekz" not in cur_url.lower() or (url_destino and url_destino not in cur_url):
        bidi.navegar(ctx, alvo, wait="interactive")
    estado = _aguardar_js(
        bidi,
        ctx,
        """(() => {
            const u = location.href.toLowerCase();
            if (u.includes('acesso-negado') || u.includes('/login') || u.includes('/auth/') || u.includes('/realms/')) {
                return 'expirada';
            }
            if (u.includes('/pjekz')) return 'ok';
            return null;
        })()""",
        timeout_s=10,
    )
    if estado == "ok" and bidi.sessao_oauth_ativa():
        try:
            from Fix.variaveis import PjeApiClient
            from pje_api.session import session_from_bidi, validar_sessao_http

            sess, host = session_from_bidi(porta=bidi.porta, grau=1, timeout=6.0)
            if validar_sessao_http(PjeApiClient(sess, host), timeout=6.0):
                return True
            return False
        except Exception:
            return False
    return False


def _fazer_login(
    bidi: _BiDiClient,
    ctx: str,
    url_destino: Optional[str],
    headless: bool,
    timeout_otp_s: int,
    forcar_login: bool = False,
) -> bool:
    """Replica a cascata de login da camada VT Headless: cookies -> OIDC/CPF+senha -> TOTP/OTP."""
    if not forcar_login:
        if _validar_sessao_ativa(bidi, ctx, url_destino):
            print("[LAB] Sessao OAuth ja ativa no navegador.")
            return True
        if bidi._modo_http and _carregar_cookies_salvos_no_lab(bidi):
            if _validar_sessao_ativa(bidi, ctx, url_destino):
                print("[LAB] Sessao restaurada via cookies_sessoes/ sem novo login.")
                return True
            print("[LAB] Cookies salvos expirados — prosseguindo com login automatico.")

    if bidi._modo_http:
        try:
            bidi.cmd("storage.deleteCookies", {})
        except Exception:
            pass

    print(f"[LAB] Abrindo login PJe: {URL_LOGIN_PJE}")
    bidi.navegar(ctx, URL_LOGIN_PJE, wait="complete")

    if _aguardar_js(bidi, ctx, "Boolean(document.querySelector('#btnSsoPdpj'))", timeout_s=8):
        if bidi._modo_http:
            try:
                bidi.cmd("page.click", {"context": ctx, "selector": "#btnSsoPdpj"})
            except Exception:
                bidi.eval_js(ctx, "document.querySelector('#btnSsoPdpj')?.click()")
        else:
            bidi.eval_js(ctx, "document.querySelector('#btnSsoPdpj')?.click()")
        print("[LAB] Botao SSO PDPJ clicado.")

    estado = _aguardar_js(
        bidi,
        ctx,
        """(() => {
            const u = location.href.toLowerCase();
            if (u.includes('/pjekz')) return 'pjekz';
            if (document.querySelector('#username')) return 'username';
            if (document.querySelector('#otp, input[name="otp"]')) return 'otp';
            return null;
        })()""",
        timeout_s=15,
    )

    if estado == "username":
        cpf, senha = _carregar_credenciais_pje()
        if cpf and senha:
            preenchido = False
            if bidi._modo_http:
                try:
                    bidi.cmd("page.fill", {"context": ctx, "selector": "#username", "value": str(cpf)})
                    bidi.cmd("page.fill", {"context": ctx, "selector": "#password", "value": str(senha)})
                    bidi.cmd("page.click", {"context": ctx, "selector": "#kc-login"})
                    preenchido = True
                except Exception:
                    preenchido = False
            if not preenchido:
                bidi.eval_js(
                    ctx,
                    f"""(() => {{
                        const u = document.querySelector('#username');
                        const p = document.querySelector('#password');
                        if (!u || !p) return false;
                        u.value = {json.dumps(cpf)};
                        u.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        p.value = {json.dumps(senha)};
                        p.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        const btn = document.querySelector('#kc-login');
                        if (btn) btn.click();
                        return true;
                    }})()""",
                )
            print("[LAB] CPF e senha preenchidos via Windows Credential Manager.")
        else:
            print("[LAB] PJE_CPF/PJE_SENHA nao encontrados no Windows Credential Manager.")

        estado = _aguardar_js(
            bidi,
            ctx,
            """(() => {
                const u = location.href.toLowerCase();
                if (u.includes('/pjekz')) return 'pjekz';
                if (document.querySelector('#otp, input[name="otp"]')) return 'otp';
                return null;
            })()""",
            timeout_s=15,
        )

    if estado == "otp":
        from Fix.sessao import obter_totp_pje

        codigo_auto = obter_totp_pje()
        if codigo_auto:
            print("[LAB] OTP gerado automaticamente via TOTP (Windows Credential Manager).")
            _preencher_e_enviar_otp(bidi, ctx, codigo_auto)
        elif headless:
            if sys.stdin and sys.stdin.isatty():
                codigo = input("\n[LAB] Digite o codigo OTP (6 digitos): ").strip()
                if codigo:
                    _preencher_e_enviar_otp(bidi, ctx, codigo)
            else:
                print("[LAB] Tela de OTP exigida em modo headless sem TOTP/TTY.")
                return False
        else:
            bidi.eval_js(ctx, "document.querySelector('#otp, input[name=\"otp\"]')?.focus()")
            print("[LAB] >>> TELA DE OTP PRONTA! Digite o codigo OTP na janela do navegador.")

    timeout_final = min(timeout_otp_s, 90) if headless else timeout_otp_s
    print(f"[LAB] Aguardando conclusao do login (ate {timeout_final}s)...")
    inicio = time.time()
    autenticado = False
    while time.time() - inicio < timeout_final:
        try:
            cur = str(bidi.eval_js(ctx, "location.href") or "").lower()
            if any(u in cur for u in URLS_POS_LOGIN) or (
                not any(k in cur for k in ("login", "auth", "realms", "about:blank"))
                and bidi.sessao_oauth_ativa()
            ):
                if not any(u in cur for u in URLS_POS_LOGIN):
                    bidi.navegar(ctx, URL_PAINEL_PJE, wait="interactive")
                if bidi.sessao_oauth_ativa():
                    autenticado = True
                    break
        except Exception:
            pass
        _esperar(0.4)

    if not autenticado:
        try:
            cur = bidi.eval_js(ctx, "location.href")
        except Exception:
            cur = "?"
        print(f"[LAB] Timeout aguardando sessao OAuth em /pjekz/ (url atual: {cur}).")
        return False

    cur = bidi.eval_js(ctx, "location.href")
    print(f"[LAB] Login concluido: {cur}")
    if url_destino and url_destino not in str(cur):
        bidi.navegar(ctx, url_destino, wait="interactive")
    salvo = _salvar_cookies_do_lab(bidi, info_extra="cdp_lab_headless" if headless else "cdp_lab_visivel")
    if salvo:
        print(f"[LAB] Cookies salvos em: {salvo}")
    return True


# ===================== COMANDOS CLI =====================


def cmd_abrir(args: argparse.Namespace) -> int:
    if not _porta_aberta(args.porta):
        modo = "HEADLESS" if args.headless else "VISIVEL"
        print(f"[LAB] Iniciando Playwright Lab ({modo}) na porta {args.porta}...")
        if not _iniciar_servidor_lab(args.porta, headless=args.headless):
            return 1
    else:
        print(f"[LAB] Servidor Lab ja ativo na porta {args.porta}.")

    with _BiDiClient(args.porta, timeout=30.0) as bidi:
        alvo = bidi.selecionar_contexto("pje.trt2.jus.br")
        ok = _fazer_login(
            bidi,
            alvo["context"],
            args.url,
            args.headless,
            args.timeout_otp,
            forcar_login=getattr(args, "forcar_login", False),
        )
        if ok:
            print(f"[LAB] Pronto na porta {args.porta} (navegador mantido aberto).")
            return 0
        return 2


def cmd_headless(args: argparse.Namespace) -> int:
    if _porta_aberta(args.porta):
        print(f"[LAB] Encerrando instancia atual na porta {args.porta} para reiniciar em --headless...")
        try:
            with _BiDiClient(args.porta, timeout=8) as bidi:
                bidi.fechar_navegador()
        except Exception:
            pass
        for _ in range(30):
            if not _porta_aberta(args.porta):
                break
            _esperar(0.25)

    args.headless = True
    args.url = getattr(args, "url", None)
    args.timeout_otp = getattr(args, "timeout_otp", 180)
    args.forcar_login = getattr(args, "forcar_login", False)
    return cmd_abrir(args)


def cmd_status(args: argparse.Namespace) -> int:
    if not _porta_aberta(args.porta):
        print(f"[LAB] Inativo na porta {args.porta}. Rode: py tools/cdp_lab.py abrir --headless")
        return 1
    with _BiDiClient(args.porta) as bidi:
        ver = bidi.capabilities.get("browserVersion", "?")
        bname = bidi.capabilities.get("browserName", "playwright")
        modo = "headless" if bidi.capabilities.get("headless") else "visivel"
        oauth = "OK" if bidi.sessao_oauth_ativa() else "EXPIRADA/INATIVA"
        print(f"[LAB] Ativo ({bname} {ver}, {modo}) em 127.0.0.1:{args.porta} | OAuth: {oauth}")
        for idx, c in enumerate(bidi.contextos()):
            try:
                titulo = str(bidi.eval_js(c["context"], "document.title") or "").strip()[:60]
            except Exception:
                titulo = "?"
            print(f"  [{idx}] {titulo} | {c['url']}")
        return 0


def cmd_goto(args: argparse.Namespace) -> int:
    if not _porta_aberta(args.porta):
        print(f"[LAB] Inativo na porta {args.porta}.")
        return 1
    with _BiDiClient(args.porta, timeout=35.0) as bidi:
        alvo = bidi.selecionar_contexto(args.aba)
        bidi.navegar(alvo["context"], args.url, wait="interactive")
        print(f"[LAB] Navegado para: {bidi.eval_js(alvo['context'], 'location.href')}")
        return 0


def cmd_dom(args: argparse.Namespace) -> int:
    if not _porta_aberta(args.porta):
        print(f"[LAB] Inativo na porta {args.porta}.")
        return 1
    with _BiDiClient(args.porta) as bidi:
        alvo = bidi.selecionar_contexto(args.aba)
        expr = f"""JSON.stringify((() => {{
            const els = Array.from(document.querySelectorAll({json.dumps(args.seletor)}));
            return {{
                url: location.href,
                total: els.length,
                itens: els.slice(0, {int(args.limite)}).map(el => ({{
                    tag: el.tagName.toLowerCase(),
                    id: el.id || null,
                    classes: typeof el.className === 'string' ? el.className.trim() : null,
                    ariaLabel: el.getAttribute('aria-label'),
                    texto: (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 160),
                    outerHTML: {'el.outerHTML.slice(0, 2000)' if args.html else 'undefined'}
                }}))
            }};
        }})())"""
        raw = bidi.eval_js(alvo["context"], expr)
        print(json.dumps(json.loads(raw), ensure_ascii=False, indent=2))
        return 0


def cmd_eval(args: argparse.Namespace) -> int:
    if not _porta_aberta(args.porta):
        print(f"[LAB] Inativo na porta {args.porta}.")
        return 1
    with _BiDiClient(args.porta, timeout=getattr(args, "timeout", 15.0)) as bidi:
        alvo = bidi.selecionar_contexto(args.aba)
        res = bidi.eval_js(alvo["context"], args.codigo, await_promise=args.await_promise)
        url = bidi.eval_js(alvo["context"], "location.href")
        print(json.dumps({"url": url, "resultado": res}, ensure_ascii=False, indent=2, default=str))
        return 0


def cmd_inject(args: argparse.Namespace) -> int:
    caminho = Path(args.arquivo)
    if not caminho.is_file():
        print(f"ERRO: arquivo nao encontrado: {caminho}")
        return 1
    if not _porta_aberta(args.porta):
        print(f"[LAB] Inativo na porta {args.porta}.")
        return 1
    conteudo = caminho.read_text(encoding="utf-8")
    with _BiDiClient(args.porta) as bidi:
        alvo = bidi.selecionar_contexto(args.aba)
        bidi.eval_js(
            alvo["context"],
            f"""(() => {{
                const s = document.createElement('script');
                s.textContent = {json.dumps(conteudo)};
                (document.head || document.documentElement).appendChild(s);
                return true;
            }})()""",
        )
        print(f"[LAB] Injetado {caminho.name} em {bidi.eval_js(alvo['context'], 'location.href')}")
        return 0


def cmd_fechar(args: argparse.Namespace) -> int:
    if not _porta_aberta(args.porta):
        print(f"[LAB] Nenhuma instancia ativa na porta {args.porta}.")
        return 0
    with _BiDiClient(args.porta, timeout=8) as bidi:
        bidi.fechar_navegador()
    for _ in range(20):
        if not _porta_aberta(args.porta):
            break
        _esperar(0.2)
    print(f"[LAB] Servidor Lab encerrado (porta {args.porta}).")
    return 0


def cmd_servidor(args: argparse.Namespace) -> int:
    return _rodar_servidor(args.porta, headless=args.headless)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Laboratorio Playwright do PJePlus (logica VT Headless + porta local)"
    )
    parser.add_argument("--porta", type=int, default=PORTA_PADRAO, help="Porta local do Lab (padrao: 9222)")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_abrir = sub.add_parser("abrir", help="Abre navegador Playwright Lab e faz login PJe")
    p_abrir.add_argument("--headless", action="store_true", help="Roda sem janela visivel")
    p_abrir.add_argument("--url", default=None, help="URL opcional apos login")
    p_abrir.add_argument("--timeout-otp", type=int, default=240)
    p_abrir.add_argument("--forcar-login", action="store_true", help="Ignora cookies salvos e refaz login OIDC")
    p_abrir.set_defaults(func=cmd_abrir)

    p_hl = sub.add_parser("headless", help="Reinicia o Lab em modo headless")
    p_hl.add_argument("--url", default=None)
    p_hl.add_argument("--forcar-login", action="store_true")
    p_hl.set_defaults(func=cmd_headless)

    p_st = sub.add_parser("status", help="Lista abas e status da sessao no Lab")
    p_st.set_defaults(func=cmd_status)

    p_go = sub.add_parser("goto", help="Navega a aba ativa para uma URL")
    p_go.add_argument("url")
    p_go.add_argument("--aba", default="pje.trt2.jus.br")
    p_go.set_defaults(func=cmd_goto)

    p_dom = sub.add_parser("dom", help="Inspeciona DOM real na aba do PJe")
    p_dom.add_argument("seletor")
    p_dom.add_argument("--limite", type=int, default=5)
    p_dom.add_argument("--html", action="store_true")
    p_dom.add_argument("--aba", default="pje.trt2.jus.br")
    p_dom.set_defaults(func=cmd_dom)

    p_ev = sub.add_parser("eval", help="Executa JS na aba do PJe")
    p_ev.add_argument("codigo")
    p_ev.add_argument("--await", dest="await_promise", action="store_true")
    p_ev.add_argument("--timeout", type=float, default=15.0, help="Timeout em segundos (padrao: 15)")
    p_ev.add_argument("--aba", default="pje.trt2.jus.br")
    p_ev.set_defaults(func=cmd_eval)

    p_inj = sub.add_parser("inject", help="Injeta arquivo JS local na aba do PJe")
    p_inj.add_argument("arquivo")
    p_inj.add_argument("--aba", default="pje.trt2.jus.br")
    p_inj.set_defaults(func=cmd_inject)

    p_fechar = sub.add_parser("fechar", help="Encerra a instancia de laboratorio")
    p_fechar.set_defaults(func=cmd_fechar)

    p_srv = sub.add_parser("_servidor", help=argparse.SUPPRESS)
    p_srv.add_argument("--headless", action="store_true")
    p_srv.set_defaults(func=cmd_servidor)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
