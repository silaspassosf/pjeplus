"""PWDriver — fachada WebDriver sobre Playwright."""
import logging
import time

logger = logging.getLogger("pjeplus.driver")

from . import script as ponte
from .element import PWElement
from .errors import (
    NoAlertPresentException,
    NoSuchElementException,
    NoSuchFrameException,
    NoSuchWindowException,
    traduzir,
)
from .locators import By, traduzir as traduzir_seletor


class Alert:
    """Fachada do Alert do Selenium sobre um Dialog do Playwright."""

    def __init__(self, dialogo, driver):
        self._dialogo = dialogo
        self._driver = driver

    @property
    def text(self):
        return self._dialogo.message

    def accept(self):
        self._dialogo.accept()
        self._driver._dialogo_pendente = None

    def dismiss(self):
        self._dialogo.dismiss()
        self._driver._dialogo_pendente = None

    def send_keys(self, texto):
        self._dialogo.accept(texto)
        self._driver._dialogo_pendente = None


class SwitchTo:
    def __init__(self, driver):
        self._driver = driver

    @property
    def alert(self):
        driver = self._driver
        if driver._dialogo_pendente is None:
            driver.pulsar()
        if driver._dialogo_pendente is None:
            raise NoAlertPresentException("Nenhum alerta presente")
        return Alert(driver._dialogo_pendente, driver)

    @property
    def active_element(self):
        handle = self._driver._ctx.evaluate_handle("() => document.activeElement")
        return PWElement(handle, self._driver.page)

    def window(self, handle):
        self._driver._ativar_janela(handle)

    def new_window(self, tipo="tab"):
        nova = self._driver._context.new_page()
        self._driver._registrar_pagina(nova)
        self._driver._pagina = nova
        self._driver._frame = None
        self._driver._ultima_url_navegada = None

    def default_content(self):
        self._driver._frame = None

    def parent_frame(self):
        frame = self._driver._frame
        self._driver._frame = frame.parent_frame if frame is not None else None

    def frame(self, referencia):
        self._driver._frame = self._driver._resolver_frame(referencia)


class Timeouts:
    def __init__(self, driver):
        self._driver = driver

    @property
    def implicit_wait(self):
        return self._driver._implicito

    @implicit_wait.setter
    def implicit_wait(self, valor):
        self._driver._implicito = float(valor)

    @property
    def page_load(self):
        return self._driver._timeout_pagina

    @page_load.setter
    def page_load(self, valor):
        self._driver._timeout_pagina = float(valor)

    @property
    def script(self):
        return self._driver._timeout_script

    @script.setter
    def script(self, valor):
        self._driver._timeout_script = float(valor)


class PWDriver:
    """WebDriver-compativel. `driver.page` expoe a Page Playwright crua."""

    def __init__(self, playwright, browser, context, pagina, headless=False,
                 espera_navegacao="domcontentloaded"):
        self._pw = playwright
        self._browser = browser
        self._context = context
        self._pagina = pagina
        self._frame = None
        self._handles = {}
        self._urls_por_pagina = {}
        self._ultima_url_navegada = None
        self._proximo_handle = 0
        self._implicito = 0.0
        self._timeout_pagina = 30.0
        self._timeout_script = 30.0
        self._dialogo_pendente = None
        self._encerrado = False
        self.headless = headless
        self.espera_navegacao = espera_navegacao
        self.auto_dialogo = "accept"
        self.ultimo_dialogo = None
        self.implicito_em_find_elements = True

        self._context.on("page", self._registrar_pagina)
        self._registrar_pagina(pagina)

    def _registrar_pagina(self, pagina):
        if any(p is pagina for p in self._handles.values()):
            return
        self._proximo_handle += 1
        self._handles[f"pw-window-{self._proximo_handle}"] = pagina
        pagina.on("dialog", self._ao_abrir_dialogo)
        pagina.on("close", lambda p=pagina: self._ao_fechar_pagina(p))
        try:
            from . import probe_api
            probe_api.anexar_se_ativo(pagina)
        except Exception:
            pass

    def _ao_fechar_pagina(self, pagina):
        self._urls_por_pagina.pop(id(pagina), None)
        for handle, alvo in list(self._handles.items()):
            if alvo is pagina:
                self._handles.pop(handle, None)
        if self._pagina is pagina:
            vivas = [p for p in self._handles.values() if not p.is_closed()]
            self._pagina = vivas[0] if vivas else None
            self._frame = None
            self._ultima_url_navegada = (
                self._urls_por_pagina.get(id(self._pagina)) if self._pagina is not None else None
            )

    def _ao_abrir_dialogo(self, dialogo):
        self.ultimo_dialogo = dialogo.message
        if dialogo.type == "beforeunload" or self.auto_dialogo:
            (dialogo.accept if self.auto_dialogo != "dismiss" else dialogo.dismiss)()
            return
        self._dialogo_pendente = dialogo

    def pulsar(self, segundos=0.05):
        """Cede tempo ao loop de eventos do Playwright durante polls Python."""
        try:
            self.page.wait_for_timeout(int(segundos * 1000))
        except Exception:
            time.sleep(segundos)

    def _ativar_janela(self, handle):
        pagina = self._handles.get(handle)
        if pagina is None or pagina.is_closed():
            raise NoSuchWindowException(f"Janela inexistente: {handle}")
        self._pagina = pagina
        self._frame = None
        self._ultima_url_navegada = self._urls_por_pagina.get(id(pagina))
        pagina.bring_to_front()

    def _resolver_frame(self, referencia):
        if isinstance(referencia, PWElement):
            frame = referencia._handle.content_frame()
        elif isinstance(referencia, int):
            iframes = self.page.query_selector_all("iframe, frame")
            if referencia >= len(iframes):
                raise NoSuchFrameException(f"Frame indice {referencia} inexistente")
            frame = iframes[referencia].content_frame()
        else:
            frame = next(
                (f for f in self.page.frames if f.name == referencia), None
            )
            if frame is None:
                alvo = self.page.query_selector(
                    f'iframe#{referencia}, iframe[name="{referencia}"], '
                    f'frame#{referencia}, frame[name="{referencia}"]'
                )
                frame = alvo.content_frame() if alvo else None
        if frame is None:
            raise NoSuchFrameException(f"Frame nao encontrado: {referencia!r}")
        return frame

    @property
    def page(self):
        """Page Playwright ativa (escape hatch para codigo novo)."""
        if self._pagina is None or self._pagina.is_closed():
            vivas = [p for p in self._handles.values() if not p.is_closed()]
            if not vivas:
                if self._context:
                    vivas_ctx = [p for p in self._context.pages if not p.is_closed()]
                    if vivas_ctx:
                        self._registrar_pagina(vivas_ctx[0])
                        self._pagina = vivas_ctx[0]
                        return self._pagina
                    nova = self._context.new_page()
                    self._registrar_pagina(nova)
                    self._pagina = nova
                    return self._pagina
                raise NoSuchWindowException(f"Nenhuma janela aberta (abas registradas: {len(self._handles)})")
            self._pagina = vivas[0]
        return self._pagina

    @property
    def _ctx(self):
        """Contexto de busca corrente: a Page ou o frame selecionado."""
        return self._frame if self._frame is not None else self.page

    @property
    def context(self):
        return self._context

    @property
    def playwright(self):
        return self._pw

    @property
    def current_url(self):
        return self.page.url

    @property
    def title(self):
        return self.page.title()

    @property
    def page_source(self):
        return self.page.content()

    @property
    def name(self):
        return "firefox"

    @property
    def session_id(self):
        return f"pjeplay-{id(self):x}"

    @property
    def capabilities(self):
        return {"browserName": "firefox", "pjeplay": True, "headless": self.headless}

    @property
    def switch_to(self):
        return SwitchTo(self)

    @property
    def timeouts(self):
        return Timeouts(self)

    @property
    def window_handles(self):
        return [h for h, p in self._handles.items() if not p.is_closed()]

    @property
    def current_window_handle(self):
        atual = self.page
        for handle, pagina in self._handles.items():
            if pagina is atual:
                return handle
        raise NoSuchWindowException("Janela atual nao registrada")

    # 'pjekz' e '/processo/', entao login.seam e o SSO do Keycloak ficavam sem
    _ROTAS_VIGIADAS = (
        'pjekz', '/processo/', 'login.seam', '/realms/', '/auth/',
    )

    def get(self, url, auto_garantir=True):
        pagina_atual = self.page
        self._ultima_url_navegada = url
        self._urls_por_pagina[id(pagina_atual)] = url
        try:
            pagina_atual.goto(
                url,
                wait_until=self.espera_navegacao,
                timeout=int(self._timeout_pagina * 1000),
            )
        except Exception as e:
            raise traduzir(e) from e
        self._frame = None
        if auto_garantir and isinstance(url, str) and any(r in url for r in self._ROTAS_VIGIADAS):
            # Telas de login/SSO nao tem a casca Angular do PJe (sao Seam e
            # Keycloak), entao a lista padrao de seletores nunca acerta nelas.
            alvo = None
            if 'login.seam' in url:
                alvo = '#btnSsoPdpj, #username, form input[type="submit"]'
            elif '/realms/' in url or '/auth/' in url:
                alvo = '#username, #kc-login, #otp, input[name="otp"]'
            self.garantir_carregamento(timeout_refresh=None, url_alvo=url,
                                       seletor_esperado=alvo)

    # DOM dessas telas mantém a casca Angular e engana qualquer verificação
    _URL_INVALIDA = (
        'acesso-negado', 'access-denied', 'login.seam', 'login.jsp',
        '/realms/', 'error.jsp', 'sessao-expirada',
    )

    _ROTAS_LOGIN = ('login.seam', 'login.jsp', '/realms/', '/protocol/openid-connect', '/auth/')

    def _pagina_desviada(self, target_url=None):
        """True se a URL atual não corresponde à página esperada."""
        try:
            curr = (self.current_url or '').lower()
        except Exception:
            return True
        if not curr:
            return True

        alvo_url = (target_url or '').lower()
        alvo_e_login = any(k in alvo_url for k in self._ROTAS_LOGIN)

        if any(k in curr for k in self._URL_INVALIDA):
            if not (alvo_e_login and any(k in curr for k in self._ROTAS_LOGIN)):
                return True
        if target_url:
            alvo = target_url.lower()
            if '/processo/' in alvo and '/processo/' not in curr:
                return True
            if '/tarefa/' in alvo and '/tarefa/' not in curr:
                return True
        return False

    def garantir_carregamento(self, seletor_esperado=None, timeout_refresh=None, timeout_pos_refresh=10.0, log=True, url_alvo=None):
        """Monitora o carregamento inicial da página com barreira anti-travamento."""
        urls_map = getattr(self, '_urls_por_pagina', None) or {}
        url_aba = urls_map.get(id(self.page))
        target_url = url_alvo or url_aba or self.current_url
        is_processo_ou_tarefa = bool(target_url and ('/processo/' in target_url or '/tarefa/' in target_url))
        # Login/SSO sao telas leves, mas respondem por rede externa (Keycloak):
        is_login = bool(target_url and ('login.seam' in target_url or '/realms/' in target_url or '/auth/' in target_url))

        if timeout_refresh is None:
            if is_processo_ou_tarefa:
                timeout_refresh = 10.0
            elif is_login:
                timeout_refresh = 12.0
            else:
                timeout_refresh = 5.0

        js_verificar = """
        (args) => {
            const seletorExtra = args.seletorExtra;
            const isProcessoOuTarefa = args.isProcessoOuTarefa;

            // Se o chamador especificou um seletor esperado, SÓ ELE define o sucesso
            if (seletorExtra) {
                try {
                    const extraEls = document.querySelectorAll(seletorExtra);
                    for (let i = 0; i < extraEls.length; i++) {
                        const el = extraEls[i];
                        if (el && (el.getClientRects().length > 0 || (el.offsetWidth > 0 && el.offsetHeight > 0))) {
                            return { ok: true, seletor: seletorExtra, tag: el.tagName.toLowerCase() };
                        }
                    }
                } catch(e) {}
                return { ok: false, seletor: null, tag: null };
            }

            // Seletores padrão de conteúdo PJe
            const seletoresPje = [
                'pje-cabecalho-processo',
                'pje-cabecalho-tarefa',
                'pje-timeline',
                'pje-botoes-transicao button',
                'pje-concluso-tarefa-botao button',
                'pje-arvore-modelo-documento',
                'input#inputFiltro',
                'pje-detalhes-processo',
                'mat-tab-group',
                'button[aria-label*="Conclusão"]',
                'button[aria-label*="Análise"]'
            ];

            // Em páginas de processo ou tarefa, #botao-menu NÃO indica que o conteúdo carregou!
            if (!isProcessoOuTarefa) {
                seletoresPje.push('#botao-menu');
            }

            for (let i = 0; i < seletoresPje.length; i++) {
                const sel = seletoresPje[i];
                const el = document.querySelector(sel);
                if (el && (el.getClientRects().length > 0 || (el.offsetWidth > 0 && el.offsetHeight > 0))) {
                    return { ok: true, seletor: sel, tag: el.tagName.toLowerCase() };
                }
            }

            if (!isProcessoOuTarefa) {
                const appRoot = document.querySelector('app-root');
                if (appRoot && appRoot.children.length > 0) {
                    const filhosReais = Array.from(appRoot.children).filter(c => {
                        const tag = c.tagName.toLowerCase();
                        const cls = (c.className || '').toLowerCase();
                        return !cls.includes('splash') && 
                               !cls.includes('spinner') && 
                               !cls.includes('carregando') &&
                               tag !== 'mat-progress-bar';
                    });
                    for (let i = 0; i < filhosReais.length; i++) {
                        const f = filhosReais[i];
                        if (f && (f.getClientRects().length > 0 || (f.offsetWidth > 0 && f.offsetHeight > 0))) {
                            return { ok: true, seletor: 'app-root > ' + f.tagName.toLowerCase(), tag: f.tagName.toLowerCase() };
                        }
                    }
                }
            }
            return { ok: false, seletor: null, tag: null };
        }
        """
        payload = {"seletorExtra": seletor_esperado, "isProcessoOuTarefa": is_processo_ou_tarefa}

        t_inicio = time.time()
        alvo_str = f" [alvo: {seletor_esperado}]" if seletor_esperado else ""
        if log:
            logger.info(f"[CARREGAMENTO] ⏳ Monitorando carregamento inicial (barreira de {timeout_refresh:.1f}s){alvo_str}...")

        def _em_sessao_invalida():
            if is_login:
                return False
            try:
                curr_now = (self.current_url or '').lower()
            except Exception:
                return False
            return ('acesso-negado' in curr_now) or any(k in curr_now for k in self._ROTAS_LOGIN)

        while time.time() - t_inicio < timeout_refresh:
            if _em_sessao_invalida():
                if log:
                    logger.warning(
                        f"[CARREGAMENTO] ⚠️ Sessão inválida/acesso negado ({self.current_url}) — abortando carregamento para recuperação de login."
                    )
                return False
            try:
                res = self.page.evaluate(js_verificar, payload)
                if res and res.get('ok'):
                    if self._pagina_desviada(target_url):
                        if log:
                            logger.warning(
                                f"[CARREGAMENTO] ⚠️ Conteúdo presente, mas URL inválida ({self.current_url}) — não considerando carregada")
                        break
                    elapsed = time.time() - t_inicio
                    sel_achado = res.get('seletor') or res.get('tag')
                    if log:
                        logger.info(f"[CARREGAMENTO] ✅ Elemento válido detectado em {elapsed:.2f}s ({sel_achado}) — página viva, refresh abortado.")
                    return True
            except Exception:
                pass
            self.page.wait_for_timeout(150)

        elapsed_antes = time.time() - t_inicio
        if log:
            logger.warning(
                f"[CARREGAMENTO] ⚠️ Nenhum elemento válido detectado após {elapsed_antes:.2f}s "
                f"(lentidão/travamento sistêmico detectado) — tentando destravar..."
            )

        try:
            # Em Angular KZ, reload() em rotas de tarefa reseta para o painel global (#botao-menu).
            # Para evitar desvio indesejado, recarregar a URL alvo diretamente:
            if target_url and ('/tarefa/' in target_url or '/processo/' in target_url):
                if log:
                    logger.info(f"[CARREGAMENTO] 🔄 Re-navegando diretamente para URL alvo para preservar rota: {target_url}")
                self.page.goto(target_url, wait_until=self.espera_navegacao, timeout=int(self._timeout_pagina * 1000))
            else:
                self.refresh()
        except Exception as e:
            if log:
                logger.warning(f"[CARREGAMENTO] Falha ao tentar destravar: {e}")

        if _em_sessao_invalida():
            if log:
                logger.warning(
                    f"[CARREGAMENTO] ⚠️ Sessão inválida/acesso negado após destravamento ({self.current_url}) — abortando sem re-navegar."
                )
            return False

        if target_url and is_processo_ou_tarefa:
            curr = (self.current_url or '').lower()
            if self._pagina_desviada(target_url) or ('/painel' in curr):
                if log:
                    logger.warning(f"[CARREGAMENTO] ⚠️ Página desviada para {curr} — forçando retorno para {target_url}")
                try:
                    self.page.goto(target_url, wait_until=self.espera_navegacao, timeout=int(self._timeout_pagina * 1000))
                except Exception:
                    pass

        if log:
            logger.info(f"[CARREGAMENTO] 🔄 Recuperação executada. Monitorando pós-recuperação (teto de {timeout_pos_refresh:.1f}s)...")

        t_pos = time.time()
        while time.time() - t_pos < timeout_pos_refresh:
            if _em_sessao_invalida():
                if log:
                    logger.warning(
                        f"[CARREGAMENTO] ⚠️ Sessão inválida/acesso negado pós-recuperação ({self.current_url}) — abortando."
                    )
                return False
            try:
                if self._pagina_desviada(target_url):
                    self.page.wait_for_timeout(200)
                    continue
                res = self.page.evaluate(js_verificar, payload)
                if res and res.get('ok'):
                    elapsed_pos = time.time() - t_pos
                    sel_achado = res.get('seletor') or res.get('tag')
                    if log:
                        logger.info(f"[CARREGAMENTO] ✅ Elemento válido detectado pós-recuperação em {elapsed_pos:.2f}s ({sel_achado}) — página destravada com sucesso.")
                    return True
            except Exception:
                pass
            self.page.wait_for_timeout(200)

        if log:
            logger.error(f"[CARREGAMENTO] ❌ Página não renderizou elemento válido após recuperação ({timeout_pos_refresh:.1f}s).")
        return False

    def refresh(self):
        self.page.reload(wait_until=self.espera_navegacao,
                         timeout=int(self._timeout_pagina * 1000))
        self._frame = None

    def back(self):
        self.page.go_back(wait_until=self.espera_navegacao)
        self._frame = None

    def forward(self):
        self.page.go_forward(wait_until=self.espera_navegacao)
        self._frame = None

    def find_element(self, by=By.CSS_SELECTOR, value=None):
        seletor = traduzir_seletor(by, value)
        ctx = self._ctx
        try:
            if self._implicito > 0:
                achado = ctx.wait_for_selector(
                    seletor, state="attached", timeout=int(self._implicito * 1000)
                )
            else:
                achado = ctx.query_selector(seletor)
        except Exception as e:
            erro = traduzir(e, seletor)
            if type(erro).__name__ == "TimeoutException":
                raise NoSuchElementException(f"Elemento nao encontrado: {seletor}") from e
            raise erro from e
        if achado is None:
            raise NoSuchElementException(f"Elemento nao encontrado: {seletor}")
        return PWElement(achado, self.page)

    def find_elements(self, by=By.CSS_SELECTOR, value=None):
        seletor = traduzir_seletor(by, value)
        ctx = self._ctx
        try:
            achados = ctx.query_selector_all(seletor)
            if not achados and self._implicito > 0 and self.implicito_em_find_elements:
                try:
                    ctx.wait_for_selector(
                        seletor, state="attached",
                        timeout=int(self._implicito * 1000),
                    )
                    achados = ctx.query_selector_all(seletor)
                except Exception:
                    achados = []
        except Exception:
            return []
        return [PWElement(h, self.page) for h in achados]

    def find_elements_by_xpath(self, xpath):
        return self.find_elements(By.XPATH, xpath)

    def find_element_by_css_selector(self, seletor):
        return self.find_element(By.CSS_SELECTOR, seletor)

    def execute_script(self, script, *args):
        return ponte.executar(self._ctx, script, args, assincrono=False)

    def execute_async_script(self, script, *args):
        self.page.set_default_timeout(int(self._timeout_script * 1000))
        return ponte.executar(self._ctx, script, args, assincrono=True)

    def execute_cdp_cmd(self, *args, **kwargs):
        """Firefox/Playwright nao expoe CDP; mantido como no-op de compatibilidade."""
        return {}

    def implicitly_wait(self, segundos):
        self._implicito = float(segundos)

    def set_script_timeout(self, segundos):
        self._timeout_script = float(segundos)

    def set_page_load_timeout(self, segundos):
        self._timeout_pagina = float(segundos)

    def maximize_window(self):
        if not self.headless:
            return None
        self.set_window_size(1920, 1080)

    def minimize_window(self):
        return None

    def fullscreen_window(self):
        if not self.headless:
            return None
        self.set_window_size(1920, 1080)

    def set_window_size(self, largura, altura, windowHandle="current"):
        if not self.headless:
            return {"width": int(largura), "height": int(altura)}
        self.page.set_viewport_size({"width": int(largura), "height": int(altura)})
        return {"width": int(largura), "height": int(altura)}

    def get_window_size(self, windowHandle="current"):
        vp = self.page.viewport_size or {"width": 1920, "height": 1080}
        return {"width": vp["width"], "height": vp["height"]}

    def set_window_position(self, x, y, windowHandle="current"):
        return {"x": x, "y": y}

    def get_window_position(self, windowHandle="current"):
        return {"x": 0, "y": 0}

    def save_screenshot(self, caminho):
        try:
            self.page.screenshot(path=caminho, full_page=False)
            return True
        except Exception:
            return False

    get_screenshot_as_file = save_screenshot

    def get_screenshot_as_png(self):
        return self.page.screenshot()

    def get_cookies(self):
        saida = []
        for c in self._context.cookies():
            item = {
                "name": c.get("name"), "value": c.get("value"),
                "domain": c.get("domain"), "path": c.get("path", "/"),
                "secure": c.get("secure", False),
                "httpOnly": c.get("httpOnly", False),
            }
            expira = c.get("expires", -1)
            if expira and expira > 0:
                item["expiry"] = int(expira)
            if c.get("sameSite"):
                item["sameSite"] = c["sameSite"]
            saida.append(item)
        return saida

    def get_cookie(self, nome):
        return next((c for c in self.get_cookies() if c["name"] == nome), None)

    def add_cookie(self, cookie):
        item = dict(cookie)
        if "expiry" in item:
            item["expires"] = float(item.pop("expiry"))
        item.setdefault("path", "/")
        if not item.get("domain") and not item.get("url"):
            item["url"] = self.current_url
        self._context.add_cookies([item])

    def delete_cookie(self, nome):
        restantes = [c for c in self._context.cookies() if c.get("name") != nome]
        self._context.clear_cookies()
        if restantes:
            self._context.add_cookies(restantes)

    def delete_all_cookies(self):
        self._context.clear_cookies()

    def close(self):
        try:
            atual = self._pagina
            if atual is not None and not atual.is_closed():
                atual.close()
        except Exception:
            pass

    def quit(self):
        if self._encerrado:
            return
        self._encerrado = True
        for fechar in (
            lambda: self._context.close(),
            lambda: self._browser.close(),
        ):
            try:
                fechar()
            except Exception:
                pass
        self._handles.clear()
        self._pagina = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.quit()
        return False


def aguardar(condicao, timeout=10, intervalo=0.05):
    """Poll generico usado pelos compatibilizadores (WebDriverWait/EC)."""
    limite = time.monotonic() + float(timeout)
    while True:
        resultado = condicao()
        if resultado:
            return resultado
        if time.monotonic() >= limite:
            return False
        time.sleep(intervalo)
