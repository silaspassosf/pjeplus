"""Fabricas de driver Playwright — IMPLEMENTAÇÃO INTERNA DO SHIM."""
import logging
import os
import tempfile

from playwright.sync_api import sync_playwright
from .driver import PWDriver

logger = logging.getLogger("pjeplay")

_pw_instancia = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOADS = os.path.join(os.path.expanduser("~"), "Downloads")
DOWNLOADS_TEMP = os.path.join(tempfile.gettempdir(), "pje-downloads")

UA_PJE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:91.0) "
          "Gecko/20100101 Firefox/91.0")

TIPOS_DOWNLOAD_DIRETO = (
    "application/pdf,application/octet-stream,application/zip,"
    "application/msword,"
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)

PREFS_BASE = {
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
}

PREFS_CACHE_LIGADO = {
    "browser.cache.disk.enable": True,
    "browser.cache.memory.enable": True,
    "browser.cache.offline.enable": True,
    "network.http.use-cache": True,
}

# Espelha o bloco anti-cache/telemetria dos drivers SISBAJUD.
PREFS_SISB = {
    "browser.startup.homepage": "about:blank",
    "startup.homepage_welcome_url": "about:blank",
    "startup.homepage_welcome_url.additional": "about:blank",
    "browser.startup.page": 0,
    "browser.cache.disk.enable": False,
    "browser.cache.memory.enable": False,
    "browser.cache.offline.enable": False,
    "network.http.use-cache": False,
    "browser.safebrowsing.enabled": False,
    "browser.safebrowsing.malware.enabled": False,
    "datareporting.healthreport.uploadEnabled": False,
    "datareporting.policy.dataSubmissionEnabled": False,
    "toolkit.telemetry.enabled": False,
}

PREFS_DOWNLOAD = {
    "browser.download.folderList": 2,
    "browser.download.manager.showWhenStarting": False,
    "browser.download.dir": DOWNLOADS,
    "browser.helperApps.neverAsk.saveToDisk": TIPOS_DOWNLOAD_DIRETO,
    "pdfjs.disabled": True,
}

RECURSOS_DESCARTAVEIS = ("image", "font", "media")


def _bloquear_recursos(context):
    context.route(
        "**/*",
        lambda rota: rota.abort()
        if rota.request.resource_type in RECURSOS_DESCARTAVEIS
        else rota.continue_(),
    )


def _ativar_temp_local():
    """Redireciona TEMP/TMP para <projeto>/temp/pw quando %TEMP% da maquina gera EPERM."""
    global _pw_instancia, DOWNLOADS_TEMP
    raiz_proj = os.path.dirname(RAIZ)
    pw_tmp = os.path.join(raiz_proj, "temp", "pw")
    os.makedirs(pw_tmp, exist_ok=True)
    os.environ["TEMP"] = pw_tmp
    os.environ["TMP"] = pw_tmp
    DOWNLOADS_TEMP = os.path.join(pw_tmp, "pje-downloads")
    os.makedirs(DOWNLOADS_TEMP, exist_ok=True)
    if _pw_instancia is not None:
        try:
            _pw_instancia.stop()
        except Exception:
            pass
        _pw_instancia = None
    return pw_tmp


def _iniciar_chromium(pw, headless, perfil, viewport_ctx):
    """Inicia Chromium Playwright como fallback quando Firefox falha no SO (ex.: 0xC0000005)."""
    args = ["--disable-blink-features=AutomationControlled"]
    if perfil:
        context_kw = dict(
            headless=headless,
            downloads_path=DOWNLOADS_TEMP,
            accept_downloads=True,
            args=args,
        )
        if viewport_ctx is not None:
            context_kw["viewport"] = viewport_ctx
        else:
            context_kw["no_viewport"] = True
        context = pw.chromium.launch_persistent_context(perfil, **context_kw)
        browser = context.browser
        pagina = context.pages[0] if context.pages else context.new_page()
        return browser, context, pagina

    browser = pw.chromium.launch(
        headless=headless,
        downloads_path=DOWNLOADS_TEMP,
        args=args,
    )
    context_kw = dict(accept_downloads=True)
    if viewport_ctx is not None:
        context_kw["viewport"] = viewport_ctx
    else:
        context_kw["no_viewport"] = True
    context = browser.new_context(**context_kw)
    pagina = context.new_page()
    return browser, context, pagina


def criar_driver(headless=False, perfil=None, prefs_extra=None, cache=True,
                 bloquear_midia=False, viewport=(1920, 1080),
                 espera_navegacao="domcontentloaded", implicito=10):
    """Cria um PWDriver (Firefox padrão, com fallback automático para Chromium)."""
    global _pw_instancia

    prefs = dict(PREFS_BASE)
    prefs.update(PREFS_CACHE_LIGADO if cache else {})
    prefs.update(PREFS_DOWNLOAD)
    prefs.update(prefs_extra or {})

    os.makedirs(DOWNLOADS, exist_ok=True)
    os.makedirs(DOWNLOADS_TEMP, exist_ok=True)

    largura, altura = viewport
    viewport_ctx = {"width": largura, "height": altura} if headless else None
    preferir_chromium = (os.environ.get("PJEPLUS_BROWSER") or "").strip().lower() in ("chromium", "chrome")

    for tentativa in range(2):
        if _pw_instancia is None:
            _pw_instancia = sync_playwright().start()
        pw = _pw_instancia

        try:
            if preferir_chromium:
                browser, context, pagina = _iniciar_chromium(pw, headless, perfil, viewport_ctx)
                break
            if perfil:
                context_kw = dict(
                    headless=headless,
                    firefox_user_prefs=prefs,
                    downloads_path=DOWNLOADS_TEMP,
                    accept_downloads=True,
                    user_agent=UA_PJE,
                )
                if viewport_ctx is not None:
                    context_kw["viewport"] = viewport_ctx
                else:
                    context_kw["no_viewport"] = True
                context = pw.firefox.launch_persistent_context(
                    perfil, **context_kw
                )
                browser = context.browser
                pagina = context.pages[0] if context.pages else context.new_page()
            else:
                browser = pw.firefox.launch(
                    headless=headless,
                    firefox_user_prefs=prefs,
                    downloads_path=DOWNLOADS_TEMP,
                )
                context_kw = dict(
                    user_agent=UA_PJE,
                    accept_downloads=True,
                )
                if viewport_ctx is not None:
                    context_kw["viewport"] = viewport_ctx
                else:
                    context_kw["no_viewport"] = True
                context = browser.new_context(**context_kw)
                pagina = context.new_page()
            break
        except Exception as e:
            msg = str(e)
            if tentativa == 0 and ("EPERM" in msg or "mkdtemp" in msg):
                pw_tmp = _ativar_temp_local()
                logger.warning(
                    "criar_driver: EPERM em TEMP do sistema; redirecionando TEMP/TMP para %s e tentando novamente.",
                    pw_tmp,
                )
                continue
            if not preferir_chromium:
                logger.warning(
                    "criar_driver: Firefox Playwright falhou (%s); tentando fallback Chromium...",
                    msg.splitlines()[0] if msg else e,
                )
                try:
                    browser, context, pagina = _iniciar_chromium(pw, headless, perfil, viewport_ctx)
                    logger.info("criar_driver: Chromium Playwright iniciado com sucesso (fallback).")
                    break
                except Exception as e_cr:
                    logger.error("criar_driver: fallback Chromium tambem falhou: %s", e_cr)
                    return None
            logger.error("criar_driver: falha ao iniciar browser Playwright: %s", e)
            return None

    if bloquear_midia:
        _bloquear_recursos(context)

    driver = PWDriver(pw, browser, context, pagina, headless=headless,
                      espera_navegacao=espera_navegacao)
    driver.implicitly_wait(implicito)
    from .api_resiliencia import registrar_driver
    registrar_driver(driver)
    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    if headless:
        try:
            from . import headless as _headless_layer
            _headless_layer.ativar_para_driver(driver)
        except Exception as e:
            logger.warning("camada headless nao ativada: %s", e)
    return driver


def criar_driver_PC(headless=False, **kwargs):
    driver = criar_driver(headless=headless, **kwargs)
    if driver:
        logger.info("driver criado: PC (playwright)")
    return driver


def criar_driver_VT(headless=False, **kwargs):
    driver = criar_driver(headless=headless, **kwargs)
    if driver:
        logger.info("driver criado: VT (playwright)")
    return driver


def criar_driver_notebook(headless=False, **kwargs):
    driver = criar_driver(headless=headless, **kwargs)
    if driver:
        logger.info("driver criado: NOTEBOOK (playwright)")
    return driver


def criar_driver_sisb_pc(headless=False, **kwargs):
    kwargs.setdefault("prefs_extra", PREFS_SISB)
    kwargs.setdefault("cache", False)
    driver = criar_driver(headless=headless, **kwargs)
    if driver:
        logger.info("driver criado: SISB PC (playwright)")
    return driver


def criar_driver_sisb_vt(headless=False, **kwargs):
    kwargs.setdefault("prefs_extra", PREFS_SISB)
    kwargs.setdefault("cache", False)
    driver = criar_driver(headless=headless, **kwargs)
    if driver:
        logger.info("driver criado: SISB VT (playwright)")
    return driver


criar_driver_pc = criar_driver_PC
criar_driver_vt = criar_driver_VT
driver_pc = criar_driver_PC


def finalizar_driver(driver, log=True):
    """Encerra o driver de forma segura (equivale a Fix.core.finalizar_driver)."""
    global _pw_instancia
    if driver is None:
        return True
    try:
        driver.quit()
        if _pw_instancia is not None:
            _pw_instancia.stop()
            _pw_instancia = None
        if log:
            logger.info("driver finalizado")
        return True
    except Exception as e:
        logger.warning("finalizar_driver: %s", e)
        return False
