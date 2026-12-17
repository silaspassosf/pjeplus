import time
from typing import Any
from Fix.core import (
    aguardar_renderizacao_nativa,
    safe_click_no_scroll,
    safe_click,
    esperar_elemento,
    wait_for_clickable,
    preencher_campo,
    _executar_js,
)
from Fix.browser_suporte import click_headless_safe, scroll_to_element_safe
from Fix.errors import NavegacaoError
from Fix.log import log_start, log_fim
from .wrappers_utils import executar_visibilidade_sigilosos_se_necessario
from Fix import espera


def _tentar_otp_automatico(driver: Any, timeout_fechar: float = 20.0, log=None) -> bool:
    """Preenche input.codigo-otp com o TOTP do Credential Manager e confirma; True se o dialog fechou."""
    if log is None:
        def log(_msg):
            return None
    try:
        from Fix.sessao import obter_totp_pje
        codigo = obter_totp_pje()
    except Exception as e:
        log(f'[COMUNICACAO][OTP_AUTO] TOTP indisponivel: {e}')
        return False
    if not codigo:
        log('[COMUNICACAO][OTP_AUTO] Sem segredo TOTP — seguindo para confirmacao manual.')
        return False
    try:
        page = getattr(driver, 'page', None)
        if page is None:
            return False
        campo = page.locator('input.codigo-otp').first
        campo.fill(codigo, timeout=5000)
        btn = page.locator('mat-dialog-container button:has-text("Confirmar"), mat-dialog-container button:has-text("Validar"), mat-dialog-container button:has-text("Assinar")').first
        try:
            btn.click(timeout=4000)
        except Exception:
            campo.press('Enter')
        log('[COMUNICACAO][OTP_AUTO] Codigo TOTP enviado — aguardando dialog fechar...')
        return bool(aguardar_renderizacao_nativa(driver, 'mat-dialog-container', modo='sumir', timeout=timeout_fechar))
    except Exception as e:
        log('[COMUNICACAO][OTP_AUTO] Falha ao preencher OTP: %s' % e)
        return False


def _assinar_aquecimento_vt_headless(driver: Any, timeout_fechar: float = 20.0, log=None) -> bool:
    """No aquecimento PEC em vt_headless, seleciona 'Autorizar todas as assinaturas durante esta sessão.' e envia o OTP digitado no terminal."""
    if log is None:
        def log(_msg):
            return None

    page = getattr(driver, 'page', None)

    # 1. Selecionar radio value="0" ("Autorizar todas as assinaturas durante esta sessão.")
    radio_marcado = False
    try:
        if page is not None:
            loc_label = page.locator(
                'mat-dialog-container mat-radio-button:has(input[type="radio"][value="0"]) label.mat-radio-label, '
                'mat-dialog-container mat-radio-button:has-text("Autorizar todas as assinaturas durante esta sessão") label.mat-radio-label'
            ).first
            loc_input = page.locator('mat-dialog-container input[type="radio"][value="0"]').first
            try:
                if loc_input.count() > 0 and loc_input.is_checked():
                    radio_marcado = True
            except Exception:
                pass
            if not radio_marcado:
                try:
                    loc_label.click(timeout=5000)
                    radio_marcado = True
                except Exception:
                    if loc_input.count() > 0:
                        loc_input.click(force=True, timeout=5000)
                        radio_marcado = True
        if not radio_marcado:
            _radio = esperar_elemento(
                driver,
                'mat-dialog-container input[type="radio"][value="0"]',
                timeout=4,
            ) or esperar_elemento(driver, 'input[type="radio"][value="0"]', timeout=3)
            if _radio:
                scroll_to_element_safe(driver, _radio)
                safe_click_no_scroll(driver, _radio)
                radio_marcado = True
    except Exception as e:
        log(f'[COMUNICACAO][VT_HL] Erro ao selecionar radio value=0: {e}')

    if radio_marcado:
        log('[COMUNICACAO][VT_HL] Opcao "Autorizar todas as assinaturas durante esta sessao." (value=0) selecionada.')
    else:
        log('[COMUNICACAO][VT_HL][WARN] Nao foi possivel confirmar selecao do radio value=0 — prosseguindo com OTP.')

    # 2. Solicitar OTP no terminal (mesma logica do login_cpf sem cookies) e confirmar
    for tentativa in range(1, 4):
        try:
            codigo = input("\n[ASSINATURA] Digite o código de validação (OTP): ").strip()
        except EOFError:
            log('[COMUNICACAO][VT_HL][ERRO] Terminal sem entrada interativa (EOF) para digitar OTP.')
            return False

        if not codigo:
            log('[COMUNICACAO][VT_HL][WARN] Codigo OTP vazio — cancelando tentativa.')
            return False

        try:
            if page is not None:
                campo = page.locator('input.codigo-otp').first
                campo.fill('', timeout=5000)
                campo.fill(codigo, timeout=5000)
                btn = page.locator(
                    'mat-dialog-container button[aria-label="Confirmar"], '
                    'mat-dialog-container button:has-text("Confirmar"), '
                    'mat-dialog-container button:has-text("Validar"), '
                    'mat-dialog-container button:has-text("Assinar")'
                ).first
                try:
                    btn.click(timeout=4000)
                except Exception:
                    campo.press('Enter')
            else:
                from Fix.core import preencher_campo
                preencher_campo(driver, 'input.codigo-otp', codigo)
                _btn_confirmar = esperar_elemento(
                    driver,
                    '//button[@aria-label="Confirmar" or .//span[normalize-space(text())="Confirmar"]]',
                    timeout=4,
                )
                if _btn_confirmar:
                    scroll_to_element_safe(driver, _btn_confirmar)
                    safe_click_no_scroll(driver, _btn_confirmar)

            log(f'[COMUNICACAO][VT_HL] Codigo OTP enviado (tentativa {tentativa}/3) — aguardando dialog fechar...')
            if aguardar_renderizacao_nativa(driver, 'mat-dialog-container', modo='sumir', timeout=timeout_fechar):
                log('[COMUNICACAO][VT_HL] Dialog fechado apos confirmacao por OTP no terminal.')
                return True

            if not espera.elemento(driver, 'input.codigo-otp', teto=1):
                return True
            log(f'[COMUNICACAO][VT_HL][WARN] Dialog ainda aberto apos tentativa {tentativa}/3 (OTP invalido ou expirado?).')
        except Exception as e:
            log(f'[COMUNICACAO][VT_HL][WARN] Falha ao enviar OTP (tentativa {tentativa}/3): {e}')

    return False

def _detectar_tipo_ato_para_modelo(driver, debug=False, log=None):
    if log is None:
        def log(_msg):
            return None

    try:
        elementos = espera.elementos(
            driver,
            "//span[contains(normalize-space(.),'ATOrd')] | //span[contains(normalize-space(.),'ATSum')]",
            teto=2
        )
        for elemento in elementos:
            texto = (getattr(elemento, 'text', '') or '').strip()
            if 'ATSum' in texto:
                return 'ATSUM'
            if 'ATOrd' in texto:
                return 'ATORD'

        elementos = espera.elementos(
            driver,
            "//*[contains(normalize-space(.),'ATOrd')] | //*[contains(normalize-space(.),'ATSum')]",
            teto=2
        )
        for elemento in elementos:
            texto = (getattr(elemento, 'text', '') or '').strip()
            if 'ATSum' in texto:
                return 'ATSUM'
            if 'ATOrd' in texto:
                return 'ATORD'

        if debug:
            log('[COMUNICACAO] Tipo de ato não detectado na página para trocar modelo')
        return None
    except Exception as e:
        log(f'[COMUNICACAO][WARN] Falha ao detectar tipo de ato: {e}')
        return None


def _linhas_correios(driver):
    """Retorna lista de elementos <tr> cujo meio de expedicao e Correios."""
    xpath = (
        '//tbody[contains(@class,"cdk-drop-list")]//tr[contains(@class,"cdk-drag")]'
        '[.//span[contains(@class,"mat-select-min-line") and '
        'contains(translate(.,"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),"correio")]]'
    )
    return espera.elementos(driver, xpath, teto=2)


def _botao_confeccionar_correios(driver, indice=0):
    """Retorna elemento do botao Confeccionar/Alterar ato na linha Correios de indice N, re-consultando o DOM."""
    xpath = (
        f'(//tbody[contains(@class,"cdk-drop-list")]//tr[contains(@class,"cdk-drag")]'
        f'[.//span[contains(@class,"mat-select-min-line") and '
        f'contains(translate(.,"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),"correio")]]'
        f'//button[@aria-label="Confeccionar ato" or @aria-label="Alterar ato"])[{indice + 1}]'
    )
    btn = espera.elemento(driver, xpath, teto=3)
    if not btn:
        xpath_fallback = (
            f'(//tbody[contains(@class,"cdk-drop-list")]//tr[contains(@class,"cdk-drag")]'
            f'[.//span[contains(@class,"mat-select-min-line") and '
            f'contains(translate(.,"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),"correio")]]'
            f'//button[@aria-label="Confeccionar ato"])[{indice + 1}]'
        )
        btn = espera.elemento(driver, xpath_fallback, teto=2)
    return btn


def _contar_linhas_correios(driver):
    return len(_linhas_correios(driver))


def _limpar_snackbar_se_houver(driver):
    """Fecha snackbar ativa se houver para evitar falsos positivos de detecção de texto."""
    try:
        btn_snack = espera.elemento(driver, 'simple-snack-bar button, snack-bar-container button', teto=0.5)
        if btn_snack:
            safe_click_no_scroll(driver, btn_snack)
    except Exception:
        pass


def _fechar_dialogos_residuais(driver, log=None):
    """Fecha diálogos modais de modelo ou de elaboração que tenham permanecido abertos."""
    from atos.comunicacao_preenchimento import aguardar_fechamento_dialogo_elaboracao

    btn_fechar_prev = espera.elemento(
        driver,
        'pje-dialogo-visualizar-modelo button[aria-label*="Fechar" i], '
        'pje-dialogo-visualizar-modelo button[aria-label*="Cancelar" i], '
        'pje-dialogo-visualizar-modelo a[mattooltip*="Fechar" i], '
        'pje-dialogo-visualizar-modelo .div-preview-botoes button:last-child',
        teto=1
    )
    if btn_fechar_prev:
        safe_click_no_scroll(driver, btn_fechar_prev)
        aguardar_renderizacao_nativa(driver, 'pje-dialogo-visualizar-modelo', modo='sumir', timeout=3)

    if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=1):
        if log:
            log('[TROCAR_MODELO][WARN] Diálogo de elaboração detectado aberto — acionando botão de fechamento')
        btn_fechar_elab = espera.elemento(
            driver,
            'pje-pec-dialogo-ato a[mattooltip="Fechar"], '
            'pje-pec-dialogo-ato button[aria-label*="Fechar" i], '
            'pje-pec-dialogo-ato a[aria-label*="Fechar" i], '
            'pje-pec-dialogo-ato button[aria-label="Cancelar"]',
            teto=1
        )
        if btn_fechar_elab:
            safe_click_no_scroll(driver, btn_fechar_elab)
            espera.pausa(driver, 0.5, motivo='fechamento de emergencia do dialogo de elaboracao')

        aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5)


def _abrir_e_limpar_editor(driver, botao, debug=False, log=None):
    if log is None:
        def log(_msg):
            return None

    try:
        scroll_to_element_safe(driver, botao)
        safe_click_no_scroll(driver, botao)
        log('[COMUNICACAO] Clique no botao Confeccionar ato realizado')

        aguardar_renderizacao_nativa(driver, '.ck-editor__editable[contenteditable="true"]', modo='aparecer', timeout=15)
        editor = wait_for_clickable(driver, '.ck-editor__editable[contenteditable="true"]', timeout=15)
        if not editor:
            log('[COMUNICACAO][WARN] Editor CKEditor nao apareceu apos clicar no botao de edicao')
            return False
        log('[COMUNICACAO] Editor CKEditor aberto')

        limpo = False
        if hasattr(editor, '_js'):
            limpo = bool(editor._js("""el => {
                var ck = el.ckeditorInstance || (el.closest('.ck-editor') ? el.closest('.ck-editor').ckeditorInstance : null);
                if (ck) {
                    ck.setData('');
                    return ck.getData().trim() === '';
                }
                el.focus();
                el.innerHTML = '';
                el.dispatchEvent(new InputEvent('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));
                return el.innerText.trim().length === 0;
            }"""))
        elif hasattr(driver, 'page'):
            limpo = bool(driver.page.evaluate("""() => {
                var el = document.querySelector('.ck-editor__editable[contenteditable="true"]');
                if (!el) return false;
                var ck = el.ckeditorInstance || (el.closest('.ck-editor') ? el.closest('.ck-editor').ckeditorInstance : null);
                if (ck) {
                    ck.setData('');
                    return ck.getData().trim() === '';
                }
                el.focus();
                el.innerHTML = '';
                el.dispatchEvent(new InputEvent('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));
                return el.innerText.trim().length === 0;
            }"""))

        if not limpo:
            log('[COMUNICACAO][WARN] Editor nao ficou vazio apos limpeza via ckInstance.setData - abortando linha')
            return False

        if debug:
            log('[COMUNICACAO][DEBUG] Editor limpo com sucesso via ckInstance')
        return True
    except Exception as e:
        log(f'[COMUNICACAO][WARN] Falha ao abrir/limpar editor: {e}')
        raise NavegacaoError(f'abrir_limpar_editor: {e}')


def _inserir_modelo_por_nome(driver, modelo_nome, debug=False, log=None):
    if log is None:
        def log(_msg):
            return None

    from .judicial_modelos import inserir_modelo_no_editor
    if not inserir_modelo_no_editor(driver, modelo_nome, log=log):
        log(f'[COMUNICACAO][WARN] Modelo "{modelo_nome}" não confirmado no editor-alvo')
        return False
    return True


def trocar_modelo_minuta(driver, modelo_troca=None, debug=False, log=None):
    if log is None:
        def log(_msg):
            return None

    log(f'[TROCAR_MODELO] Iniciando troca de modelo (modelo_troca={modelo_troca})')

    from atos.comunicacao_preenchimento import (
        finalizar_minuta,
        aguardar_fechamento_dialogo_elaboracao,
    )

    if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=3):
        log('[TROCAR_MODELO][WARN] Diálogo residual aberto antes de iniciar — tentando fechar...')
        _fechar_dialogos_residuais(driver, log=log)
        if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5):
            log('[TROCAR_MODELO][ERRO] Diálogo de elaboração residual não pôde ser fechado')
            return False

    if not esperar_elemento(driver, 'tbody.cdk-drop-list tr.cdk-drag', timeout=20):
        log('[TROCAR_MODELO] Tabela de destinatários não carregou')
        return False

    espera.assentar(driver, 2, motivo='Angular renderizar dropdowns de todas as linhas')

    tipo_ato = _detectar_tipo_ato_para_modelo(driver, debug=debug, log=log)
    if not tipo_ato:
        log('[TROCAR_MODELO] Não foi possível detectar tipo de ato')
        return False

    if modelo_troca:
        modelo_reaplicar = modelo_troca
    else:
        modelo_reaplicar = 'ar-sum' if tipo_ato == 'ATSUM' else 'ar-ord'
    log(f'[TROCAR_MODELO] Tipo={tipo_ato}, modelo={modelo_reaplicar}')

    total = _contar_linhas_correios(driver)
    total_linhas = len(espera.elementos(driver, 'tbody.cdk-drop-list tr.cdk-drag', teto=2))
    log(f'[TROCAR_MODELO] Encontradas {total_linhas} linhas na tabela de destinatários, sendo {total} de Correios')
    if total == 0:
        log('[TROCAR_MODELO] Nenhuma linha com Correios encontrada')
        return False
    log(f'[TROCAR_MODELO] {total} linha(s) Correios para processar')

    for i in range(total):
        if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5):
            log(f'[TROCAR_MODELO][WARN] Diálogo anterior não fechou antes da linha {i + 1} — tentando fechar...')
            _fechar_dialogos_residuais(driver, log=log)
            if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5):
                raise RuntimeError(
                    f'Diálogo anterior permaneceu visível no DOM antes da linha {i + 1} — '
                    'abortando para evitar execução indevida por trás da modal'
                )

        log(f'[TROCAR_MODELO] Linha {i + 1}/{total}: abrindo editor...')
        botao = _botao_confeccionar_correios(driver, indice=i)
        if not botao:
            log(f'[TROCAR_MODELO][ERRO] Botão Confeccionar ato não encontrado na linha {i + 1}')
            raise RuntimeError(f'Botão Confeccionar ato não encontrado na linha {i + 1}')

        if not _abrir_e_limpar_editor(driver, botao, debug=debug, log=log):
            log(f'[TROCAR_MODELO][ERRO] Falha ao abrir/limpar editor na linha {i + 1}')
            _fechar_dialogos_residuais(driver, log=log)
            raise RuntimeError(f'Falha ao abrir/limpar editor na linha {i + 1}')

        if not _inserir_modelo_por_nome(driver, modelo_reaplicar, debug=debug, log=log):
            log(f'[TROCAR_MODELO][ERRO] Falha ao inserir modelo na linha {i + 1}')
            _fechar_dialogos_residuais(driver, log=log)
            raise RuntimeError(f'Falha ao inserir modelo na linha {i + 1}')

        _limpar_snackbar_se_houver(driver)

        try:
            sucesso_fim = finalizar_minuta(driver, log=log)
        except Exception as e:
            log(f'[TROCAR_MODELO][WARN] Exceção em finalizar_minuta na linha {i + 1}: {e}')
            sucesso_fim = False

        if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=15):
            log(f'[TROCAR_MODELO][WARN] Diálogo da linha {i + 1} não fechou no timeout de 15s — tentando fechar...')
            _fechar_dialogos_residuais(driver, log=log)
            if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5):
                raise RuntimeError(
                    f'Diálogo de elaboração da linha {i + 1} não fechou após finalizar minuta — '
                    'abortando para evitar que o robô continue executando por trás da modal'
                )
            sucesso_fim = False

        if not sucesso_fim:
            raise RuntimeError(
                f'Falha ao finalizar minuta da linha {i + 1} — '
                'abortando para impedir salvamento de ato inconsistente'
            )

        log(f'[TROCAR_MODELO] Linha {i + 1}/{total} finalizada com sucesso e diálogo fechado')
        espera.assentar(driver, 1.0, motivo='estabilização da tabela pós-fechamento do diálogo da linha')

    if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5):
        _fechar_dialogos_residuais(driver, log=log)
        if not aguardar_fechamento_dialogo_elaboracao(driver, log=log, timeout=5):
            raise RuntimeError('Diálogo de elaboração permaneceu aberto ao fim do processamento de linhas')

    log(f'[TROCAR_MODELO] Concluído — {total} linha(s) processadas com sucesso')
    return True


def vincular_primeiro_endereco_valido(driver, linha=None, idx=1, debug=False, log=None):
    """Vincula o primeiro endereço disponível da lista para o destinatário na linha informada."""
    if log is None:
        def log(_msg):
            pass

    log(f'[COMUNICACAO] Linha {idx}: Vinculando endereço válido via envelope...')

    _JS_CLICAR_ENVELOPE = """(targetIdx) => {
        const rows = document.querySelectorAll('tbody.cdk-drop-list tr.cdk-drag, pje-pec-tabela-destinatarios tbody tr, mat-table tbody tr');
        const tr = rows[targetIdx - 1];
        if (!tr) return { ok: false, motivo: 'linha_nao_encontrada' };

        let btn = tr.querySelector(
            'button[aria-label="Alterar endereço"], ' +
            'button[mattooltip="Alterar endereço"], ' +
            'button[aria-label*="endereço" i], ' +
            'button[mattooltip*="endereço" i], ' +
            'button[aria-label*="endereco" i], ' +
            'button[mattooltip*="endereco" i], ' +
            'pje-pec-coluna-endereco button, ' +
            '.pec-item-coluna-endereco-tabela-destinatarios button, ' +
            'td.mat-column-endereco button'
        );
        if (!btn) {
            const icon = tr.querySelector('.fa-envelope, i[class*="fa-envelope"], i[class*="envelope"]');
            if (icon) btn = icon.closest('button') || icon;
        }
        if (!btn) return { ok: false, motivo: 'botao_envelope_nao_encontrado' };

        const elClick = btn.closest('button') || btn;
        try { elClick.scrollIntoView({ block: 'center', behavior: 'instant' }); } catch(e) {}
        elClick.click();
        return { ok: true };
    }"""

    envelope_clicado = False
    try:
        if hasattr(driver, 'page') and driver.page:
            res_env = driver.page.evaluate(_JS_CLICAR_ENVELOPE, idx)
            envelope_clicado = bool(isinstance(res_env, dict) and res_env.get('ok'))
        else:
            res_env = espera._executar_script(driver, f"return ({_JS_CLICAR_ENVELOPE})({idx});")
            envelope_clicado = bool(isinstance(res_env, dict) and res_env.get('ok'))
    except Exception as e_env:
        if debug:
            log(f'[COMUNICACAO][DEBUG] Linha {idx}: Falha via JS ao clicar envelope ({e_env})')

    if not envelope_clicado:
        sel_env = (
            f'(//tbody[contains(@class,"cdk-drop-list")]//tr[contains(@class,"cdk-drag")])[{idx}]'
            f'//button[contains(@aria-label, "endereço") or contains(@aria-label, "Endereço") or '
            f'contains(@mattooltip, "endereço") or contains(@mattooltip, "Endereço") or '
            f'.//i[contains(@class, "fa-envelope")]]'
        )
        btn_env = espera.elemento(driver, sel_env, teto=2)
        if not btn_env:
            sel_env_col = f'(//tbody[contains(@class,"cdk-drop-list")]//tr[contains(@class,"cdk-drag")])[{idx}]//pje-pec-coluna-endereco//button'
            btn_env = espera.elemento(driver, sel_env_col, teto=2)
        if btn_env:
            safe_click_no_scroll(driver, btn_env)
            envelope_clicado = True

    if not envelope_clicado:
        log(f'[COMUNICACAO][WARN] Linha {idx}: Botão de envelope não encontrado para vincular endereço')
        return False

    sel_modal = 'pje-pec-dialogo-endereco, .pec-dialogo-endereco, .pec-consulta-enderecos, mat-dialog-container'
    try:
        aguardar_renderizacao_nativa(driver, sel_modal, modo='aparecer', timeout=5)
    except Exception:
        pass

    modal_visivel = espera.elemento(driver, sel_modal, teto=3)
    if not modal_visivel:
        log(f'[COMUNICACAO][WARN] Linha {idx}: Diálogo de endereços não apareceu após clicar no envelope')
        return False

    sel_btn_seta = (
        'pje-pec-dialogo-endereco button[aria-label="Selecionar endereço"], '
        'mat-dialog-container button[aria-label="Selecionar endereço"], '
        'button[aria-label="Selecionar endereço"], '
        'button[mattooltip="Selecionar endereço"], '
        'mat-dialog-container button .fa-arrow-up, '
        'mat-dialog-container .fa-arrow-up, '
        '.fa-arrow-up'
    )
    try:
        aguardar_renderizacao_nativa(driver, sel_btn_seta, modo='aparecer', timeout=5)
    except Exception:
        pass

    _JS_CLICAR_PRIMEIRA_SETA = """() => {
        const modal = document.querySelector('pje-pec-dialogo-endereco, .pec-dialogo-endereco, .pec-consulta-enderecos, mat-dialog-container');
        if (!modal) return { ok: false, motivo: 'modal_nao_encontrado' };

        const seletores = [
            'button[aria-label="Selecionar endereço"]',
            'button[mattooltip="Selecionar endereço"]',
            'button[aria-label*="Selecionar" i]',
            'table[name="Endereços do destinatário no sistema"] tbody tr button',
            'pje-data-table tbody tr button'
        ];
        for (const sel of seletores) {
            const btn = modal.querySelector(sel);
            if (btn) {
                const elClick = btn.closest('button') || btn;
                try { elClick.scrollIntoView({ block: 'center', behavior: 'instant' }); } catch(e) {}
                elClick.click();
                return { ok: true, seletor: sel };
            }
        }
        const iconSeta = modal.querySelector('.fa-arrow-up, i[class*="fa-arrow-up"]');
        if (iconSeta) {
            const elClick = iconSeta.closest('button') || iconSeta;
            try { elClick.scrollIntoView({ block: 'center', behavior: 'instant' }); } catch(e) {}
            elClick.click();
            return { ok: true, seletor: 'icon_fa_arrow_up' };
        }
        return { ok: false, motivo: 'botao_seta_nao_encontrado' };
    }"""

    seta_clicada = False
    try:
        if hasattr(driver, 'page') and driver.page:
            res_seta = driver.page.evaluate(_JS_CLICAR_PRIMEIRA_SETA)
            seta_clicada = bool(isinstance(res_seta, dict) and res_seta.get('ok'))
        else:
            res_seta = espera._executar_script(driver, f"return ({_JS_CLICAR_PRIMEIRA_SETA})();")
            seta_clicada = bool(isinstance(res_seta, dict) and res_seta.get('ok'))
    except Exception as e_seta:
        if debug:
            log(f'[COMUNICACAO][DEBUG] Linha {idx}: Falha via JS ao clicar seta ({e_seta})')

    if not seta_clicada:
        btn_seta = espera.elemento(driver, sel_btn_seta, teto=3)
        if btn_seta:
            safe_click_no_scroll(driver, btn_seta)
            seta_clicada = True

    if seta_clicada:
        log(f'[COMUNICACAO]  Linha {idx}: Primeira seta para cima selecionada com sucesso')
        espera.assentar(driver, 0.5, motivo='estabilizacao pos-selecao de endereco')
    else:
        log(f'[COMUNICACAO][WARN] Linha {idx}: Nenhuma seta de seleção de endereço encontrada no modal')

    _JS_FECHAR_MODAL = """() => {
        const modal = document.querySelector('pje-pec-dialogo-endereco, .pec-dialogo-endereco, .pec-consulta-enderecos, mat-dialog-container');
        if (!modal) return { ok: true, motivo: 'modal_ja_fechado' };

        const seletoresFechar = [
            'a[mattooltip="Fechar"]',
            'button[mattooltip="Fechar"]',
            'button[aria-label="Fechar"]',
            'a[aria-label="Fechar"]',
            'i.fa-window-close',
            '.btn-fechar',
            'button.close',
            '[mat-dialog-close]'
        ];
        for (const sel of seletoresFechar) {
            const btn = modal.querySelector(sel);
            if (btn) {
                const elClick = btn.closest('button') || btn.closest('a') || btn;
                elClick.click();
                return { ok: true, fechado_via: sel };
            }
        }
        return { ok: false, motivo: 'botao_fechar_nao_encontrado' };
    }"""

    fechado = False
    try:
        if hasattr(driver, 'page') and driver.page:
            res_fechar = driver.page.evaluate(_JS_FECHAR_MODAL)
            fechado = bool(isinstance(res_fechar, dict) and res_fechar.get('ok'))
        else:
            res_fechar = espera._executar_script(driver, f"return ({_JS_FECHAR_MODAL})();")
            fechado = bool(isinstance(res_fechar, dict) and res_fechar.get('ok'))
    except Exception as e_f:
        if debug:
            log(f'[COMUNICACAO][DEBUG] Linha {idx}: Falha via JS ao fechar modal ({e_f})')

    if not fechado:
        sel_fechar = (
            'pje-pec-dialogo-endereco a[mattooltip="Fechar"], '
            'mat-dialog-container i.fa-window-close, '
            'mat-dialog-container .btn-fechar, '
            'mat-dialog-container button[aria-label="Fechar"], '
            'i.fa.fa-window-close.btn-fechar'
        )
        btn_fechar = espera.elemento(driver, sel_fechar, teto=2)
        if btn_fechar:
            safe_click_no_scroll(driver, btn_fechar)
            fechado = True

    if hasattr(driver, 'page') and driver.page:
        try:
            if driver.page.locator(sel_modal).first.is_visible():
                driver.page.keyboard.press("Escape")
        except Exception:
            pass

    try:
        aguardar_renderizacao_nativa(driver, sel_modal, modo='sumir', timeout=4)
    except Exception:
        pass

    espera.assentar(driver, 0.4, motivo='estabilizacao pos-fechamento modal endereco')
    log(f'[COMUNICACAO] Linha {idx}: Diálogo de endereços fechado. Expediente com endereço válido.')
    return seta_clicada


_XP_LINHA_DESTINATARIO = '(//tbody[contains(@class,"cdk-drop-list")]//tr[contains(@class,"cdk-drag")])[{idx}]'

_SEL_CSS_MEIO_EXPEDICAO = (
    'pje-pec-coluna-meio-expedicao .mat-select-value-text .mat-select-min-line, '
    '.pec-item-coluna-meio-expedicao-tabela-destinatarios .mat-select-value-text .mat-select-min-line, '
    'mat-select[placeholder="Meios de Expedição"] .mat-select-min-line, '
    'mat-select[id*="MeioExpedicao"] .mat-select-min-line'
)

_XP_OPCAO_CORREIOS = (
    '//div[contains(@class,"cdk-overlay-pane")]//mat-option'
    '[translate(@name,"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz")="correios"'
    ' or contains(translate(normalize-space(.),"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),"correio")]'
)

# Overlay/backdrop do Angular Material (mat-select abre em cdk-overlay-pane).
_SEL_OVERLAYS_MATERIAL = '.cdk-overlay-backdrop, div.cdk-overlay-pane'
_SEL_SPINNERS = '.loading-spinner, .mat-progress-spinner, mat-progress-bar, .loading-overlay'


def _linha_destinatario(driver, idx):
    """Re-consulta a <tr> do destinatário `idx` (1-based). None se não existir."""
    return espera.elemento(driver, _XP_LINHA_DESTINATARIO.format(idx=idx), teto=2)


def _dropdown_meio_linha(driver, idx):
    """Localiza o mat-select de "Meios de Expedição" da linha `idx`."""
    xp_linha = _XP_LINHA_DESTINATARIO.format(idx=idx)
    seletores = (
        xp_linha + '//mat-select[contains(@id,"MeioExpedicao") or @placeholder="Meios de Expedição"]',
        xp_linha + '//pje-pec-coluna-meio-expedicao//mat-select',
        xp_linha + '//pje-pec-coluna-meio-expedicao//div[contains(@class,"mat-form-field-infix")]',
    )
    for sel in seletores:
        el = espera.elemento(driver, sel, teto=2)
        if el:
            return el
    return None


def _meio_atual_linha(driver, idx):
    """Texto do meio de expedição atualmente exibido na coluna de Meios de Expedição da linha `idx`."""
    xp_linha = _XP_LINHA_DESTINATARIO.format(idx=idx)
    try:
        texto = _executar_js(
            driver,
            "(function(){var r=__pjeEls(%r)[0];if(!r)return '';"
            "var s=r.querySelector(%r);"
            "return s ? (s.innerText || s.textContent || '').trim() : '';})()"
            % (xp_linha, _SEL_CSS_MEIO_EXPEDICAO),
        )
        if texto:
            return str(texto).strip()
    except Exception:
        pass
    for sel in (
        xp_linha + '//pje-pec-coluna-meio-expedicao//span[contains(@class,"mat-select-min-line")]',
        xp_linha + '//mat-select[@placeholder="Meios de Expedição" or contains(@id,"MeioExpedicao")]//span[contains(@class,"mat-select-min-line")]',
    ):
        el = espera.elemento(driver, sel, teto=1)
        if el:
            return (getattr(el, 'text', '') or '').strip()
    return ''


def _fechar_overlays(driver):
    """Fecha overlays/backdrops do Material que tenham sobrado abertos."""
    try:
        if hasattr(driver, 'page') and driver.page:
            driver.page.keyboard.press('Escape')
    except Exception:
        pass
    try:
        _executar_js(
            driver,
            "document.querySelectorAll('.cdk-overlay-backdrop').forEach(el => el.click());",
        )
    except Exception:
        pass
    try:
        espera.ate_sumir(driver, '.cdk-overlay-backdrop', teto=3)
    except Exception:
        pass


def _opcao_correios_visivel(driver):
    try:
        opcoes = espera.elementos(driver, _XP_OPCAO_CORREIOS, teto=1)
        if not opcoes:
            opcoes = espera.elementos(driver, 'mat-option', teto=2)
        for el in opcoes:
            try:
                if hasattr(el, 'is_displayed') and not el.is_displayed():
                    continue
            except Exception:
                pass
            txt = getattr(el, 'text', '') or ''
            name = (el.get_attribute('name') or '') if hasattr(el, 'get_attribute') else ''
            if 'correio' in txt.lower() or 'correio' in name.lower():
                return el
    except Exception:
        pass
    return None


_JS_CONF_PRAZO = """(function(){
    var tr = __pjeEls(%r)[0];
    if (!tr) return false;
    var m = tr.querySelector('pje-pec-coluna-tipo-prazo mat-radio-button.mat-radio-checked')
         || tr.querySelector('mat-radio-button[id*="TipoPrazo"][class*="mat-radio-checked"]');
    if (!m) return false;
    var t = (m.innerText || m.textContent || '')
        .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    if (t.indexOf('uteis') === -1) return false;
    var i = tr.querySelector("input[id$='PrazoDiasUteis']");
    return !!i && String(i.value).trim() === %r;
})()"""


def _tipo_prazo_atual(driver, idx):
    """Tipo de prazo marcado na linha: 'dias_uteis'|'sem_prazo'|'data_certa'|'dias_corridos'|''."""
    try:
        res = _executar_js(
            driver,
            """(function(){
                var tr = document.evaluate(%r, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                if (!tr) return '';
                var m = tr.querySelector('pje-pec-coluna-tipo-prazo mat-radio-button.mat-radio-checked')
                     || tr.querySelector('mat-radio-button[id*="TipoPrazo"][class*="mat-radio-checked"]');
                if (!m) return '';
                var t = (m.innerText || m.textContent || '')
                    .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
                if (t.indexOf('sem prazo') !== -1) return 'sem_prazo';
                if (t.indexOf('data certa') !== -1) return 'data_certa';
                if (t.indexOf('corridos') !== -1) return 'dias_corridos';
                if (t.indexOf('uteis') !== -1) return 'dias_uteis';
                return '';
            })()""" % _XP_LINHA_DESTINATARIO.format(idx=idx),
        )
        return str(res or '')
    except Exception:
        return ''


def _valor_prazo_atual(driver, idx):
    """Valor atual do input de prazo em dias úteis (string) ou ''."""
    try:
        res = _executar_js(
            driver,
            """(function(){
                var tr = document.evaluate(%r, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                if (!tr) return '';
                var inp = tr.querySelector('input[id$="PrazoDiasUteis"]');
                return inp ? String(inp.value == null ? '' : inp.value) : '';
            })()""" % _XP_LINHA_DESTINATARIO.format(idx=idx),
        )
        return str(res or '')
    except Exception:
        return ''


def _restabelecer_prazo_da_linha(driver, idx, prazo_dias=5, debug=False, log=None):
    """Restabelece o prazo em dias úteis depois de trocar a linha para Correios."""
    if log is None:
        def log(_msg):
            return None
    try:
        prazo_alvo = int(prazo_dias)
    except Exception:
        prazo_alvo = 5
    if prazo_alvo <= 0:
        return True

    # entre uma chamada e outra o Angular pode re-renderizar a linha.
    _JS_MARCAR_E_PREENCHER = """(function(){
        var alvo = %r;
        var tr = document.evaluate(%r, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
        if (!tr) return 'sem_linha';
        var radio = tr.querySelector("pje-pec-coluna-tipo-prazo mat-radio-button[id$='TipoPrazoD'] input[type='radio']")
                 || tr.querySelector("mat-radio-button[id$='TipoPrazoD'] input[type='radio']");
        if (!radio) return 'sem_radio';
        if (!radio.checked) radio.click();
        var inp = tr.querySelector("input[id$='PrazoDiasUteis']");
        if (!inp) return 'sem_input';
        var setter = Object.getOwnPropertyDescriptor(
            window.HTMLInputElement.prototype, 'value').set;
        setter.call(inp, alvo);
        inp.dispatchEvent(new Event('input', {bubbles: true}));
        inp.dispatchEvent(new Event('change', {bubbles: true}));
        inp.dispatchEvent(new Event('blur', {bubbles: true}));
        return 'ok';
    })()""" % (str(prazo_alvo), _XP_LINHA_DESTINATARIO.format(idx=idx))

    def _aplicar():
        try:
            return str(_executar_js(driver, _JS_MARCAR_E_PREENCHER, str(prazo_alvo)) or '')
        except Exception as e:
            log(f'[COMUNICACAO][WARN] Linha {idx}: falha ao marcar/preencher prazo ({str(e)[:60]})')
            return 'erro'

    def _confirmado():
        return (_tipo_prazo_atual(driver, idx) == 'dias_uteis'
                and _valor_prazo_atual(driver, idx).strip() == str(prazo_alvo))

    res = _aplicar()
    if res in ('sem_linha', 'sem_radio', 'sem_input'):
        log(f'[COMUNICACAO][WARN] Linha {idx}: não foi possível restabelecer o prazo ({res})')
        return False

    try:
        if espera.ate_js(driver, _JS_CONF_PRAZO % (
                _XP_LINHA_DESTINATARIO.format(idx=idx), str(prazo_alvo)), teto=3):
            if debug:
                log(f'[COMUNICACAO][DEBUG] Linha {idx}: prazo restabelecido em {prazo_alvo} dias úteis')
            return True
    except Exception:
        pass

    _aplicar()
    espera.assentar(driver, 0.6, motivo='retentativa de prazo')
    if _confirmado():
        if debug:
            log(f'[COMUNICACAO][DEBUG] Linha {idx}: prazo restabelecido em {prazo_alvo} dias úteis (2ª tentativa)')
        return True

    log(f'[COMUNICACAO][WARN] Linha {idx}: não foi possível confirmar o prazo de {prazo_alvo} dias úteis '
        f'(tipo={_tipo_prazo_atual(driver, idx) or "?"}, valor={_valor_prazo_atual(driver, idx) or "?"})')
    return False


def _alterar_meio_da_linha_para_correios(driver, idx, debug=False, log=None):
    """Troca o meio de expedição da linha `idx` para Correios e CONFIRMA a troca."""
    if log is None:
        def log(_msg):
            return None

    if 'correio' in _meio_atual_linha(driver, idx).lower():
        return True

    for tentativa in range(1, 4):
        if not _linha_destinatario(driver, idx):
            log(f'[COMUNICACAO][WARN] Linha {idx}: linha de destinatário sumiu do DOM (tentativa {tentativa})')
            espera.ate_aparecer(driver, _XP_LINHA_DESTINATARIO.format(idx=idx), teto=3)
            if not _linha_destinatario(driver, idx):
                return False

        _fechar_overlays(driver)

        dropdown = _dropdown_meio_linha(driver, idx)
        if not dropdown:
            log(f'[COMUNICACAO][WARN] Linha {idx}: Dropdown "Meios de Expedição" não encontrado')
            return False

        try:
            scroll_to_element_safe(driver, dropdown)
        except Exception:
            pass
        if not _clicar_elemento_real(driver, dropdown):
            safe_click_no_scroll(driver, dropdown)

        if not espera.ate_aparecer(driver, 'div.cdk-overlay-pane mat-option, mat-option', teto=3):
            if debug:
                log(f'[COMUNICACAO][DEBUG] Linha {idx}: painel não abriu (tentativa {tentativa})')
            _fechar_overlays(driver)
            continue

        opcao = _opcao_correios_visivel(driver)
        if not opcao:
            log(f'[COMUNICACAO][WARN] Linha {idx}: opção "Correios" não visível no overlay (tentativa {tentativa})')
            _fechar_overlays(driver)
            continue

        try:
            scroll_to_element_safe(driver, opcao)
        except Exception:
            pass
        if not _clicar_elemento_real(driver, opcao):
            safe_click_no_scroll(driver, opcao)

        espera.ate_sumir(driver, 'div.cdk-overlay-pane mat-option', teto=2)
        if espera.ate_js(
            driver,
            "(function(){var r=__pjeEls(%r)[0];if(!r)return false;"
            "var s=r.querySelector(%r);"
            "return !!(s && (s.innerText||s.textContent||'').toLowerCase().indexOf('correio')!==-1);})()"
            % (_XP_LINHA_DESTINATARIO.format(idx=idx), _SEL_CSS_MEIO_EXPEDICAO),
            teto=4,
        ):
            try:
                espera.ate_sumir(driver, _SEL_SPINNERS, teto=5)
            except Exception:
                pass
            return True

        log(f'[COMUNICACAO][WARN] Linha {idx}: clique em Correios não registrou (tentativa {tentativa})')
        _fechar_overlays(driver)

    return False


def _clicar_elemento_real(driver, elemento):
    """Clique real (Playwright) no elemento, com scroll."""
    try:
        if hasattr(elemento, '_handle') and elemento._handle:
            elemento._handle.click(timeout=3000)
            return True
    except Exception:
        pass
    try:
        if hasattr(driver, 'page') and driver.page and isinstance(elemento, str):
            driver.page.locator(elemento).first.click(timeout=3000)
            return True
    except Exception:
        pass
    return False


def alterar_meio_expedicao(driver, debug=False, log=None, wrapper_name=None, vincular_primeiro_endereco=None,
                           restabelecer_prazo=None, prazo_dias=5):
    if log is None:
        def log(_msg):
            return None

    if vincular_primeiro_endereco is not None:
        deve_vincular_endereco = bool(vincular_primeiro_endereco)
    else:
        deve_vincular_endereco = (wrapper_name == 'pec_exeq')

    if restabelecer_prazo is None:
        esperado = prazo_dias
        restabelecer_prazo = wrapper_name != 'pec_exeq' and bool(esperado) and int(esperado) > 0

    log_start('COMUNICACAO_MEIO_EXPEDICAO')
    try:
        log('[COMUNICACAO]  Alterando meio de expedição IMEDIATAMENTE (pós-seleção de destinatários, pré-salvamento)...')
        t0_expediente = time.perf_counter()

        try:
            aguardar_renderizacao_nativa(driver, 'tbody.cdk-drop-list tr.cdk-drag', modo='aparecer', timeout=1)
        except Exception:
            pass
        linhas_prontas = espera.elementos(driver, 'tbody.cdk-drop-list tr.cdk-drag', teto=1)
        if len(linhas_prontas) > 0:
            log('[COMUNICACAO] Tabela já contém destinatários - pulando esperas')
            linhas_tabela = linhas_prontas
            total_linhas = len(linhas_tabela)
        else:
            log('[COMUNICACAO] Verificando spinner/modal rapidamente (observer)...')
            t_spinner = time.perf_counter()
            try:
                seletores_loading = '.loading-spinner, .mat-progress-spinner, .cdk-overlay-backdrop, .modal-backdrop, .loading-overlay'
                ok_spinner = aguardar_renderizacao_nativa(driver, seletores_loading, modo='sumir', timeout=3)
            except Exception:
                ok_spinner = False

            if not ok_spinner:
                log('[COMUNICACAO][WARN] Spinner ainda presente ou observer indisponível, prosseguindo mesmo assim')
            else:
                tempo_spinner = time.perf_counter() - t_spinner
                if debug:
                    log(f'[COMUNICACAO][DEBUG] Spinner sumiu em {tempo_spinner:.3f}s')

            log('[COMUNICACAO] Aguardando destinatários aparecerem (observer)...')
            t_dest = time.perf_counter()
            try:
                ok_rows = aguardar_renderizacao_nativa(driver, 'tbody.cdk-drop-list tr.cdk-drag', modo='aparecer', timeout=5)
            except Exception:
                ok_rows = False

            if not ok_rows:
                if espera.elemento(driver, 'tbody.cdk-drop-list tr.cdk-drag', teto=5, visivel=False):
                    linhas_tabela = espera.elementos(driver, 'tbody.cdk-drop-list tr.cdk-drag', teto=2)
                else:
                    log('[COMUNICACAO][WARN] Timeout aguardando destinatários, prosseguindo mesmo assim')
                    return False

                tempo_dest = time.perf_counter() - t_dest
                if debug:
                    log(f'[COMUNICACAO][DEBUG] Destinatários apareceram em {tempo_dest:.3f}s (espera.elemento)')
            else:
                tempo_dest = time.perf_counter() - t_dest
                if debug:
                    log(f'[COMUNICACAO][DEBUG] Destinatários apareceram em {tempo_dest:.3f}s (observer)')
                linhas_tabela = espera.elementos(driver, 'tbody.cdk-drop-list tr.cdk-drag', teto=2)

            log('[COMUNICACAO] Verificação rápida de estabilização...')
            contagem_inicial = len(linhas_tabela)
            espera.ate_js(
                driver,
                "__pjeEls('tbody.cdk-drop-list tr.cdk-drag').length >= %d" % contagem_inicial,
                teto=2,
            )
            linhas_atual = espera.elementos(driver, 'tbody.cdk-drop-list tr.cdk-drag', teto=1)
            contagem_atual = len(linhas_atual)
            if contagem_atual != contagem_inicial:
                if debug:
                    log(f'[COMUNICACAO][DEBUG] Contagem mudou {contagem_inicial} → {contagem_atual}')
            else:
                if debug:
                    log(f'[COMUNICACAO][DEBUG] Contagem estabilizada em {contagem_atual}')

            linhas_tabela = linhas_atual
            total_linhas = len(linhas_tabela)

        if total_linhas == 0:
            log('[COMUNICACAO][WARN] Nenhuma linha de destinatário encontrada na tabela após espera!')
            return False

        log(f'[COMUNICACAO] Verificando {total_linhas} destinatário(s) para alterar meio de expedição')

        linhas_para_alterar = []
        for idx, linha in enumerate(linhas_tabela, 1):
            try:
                meio_atual = ''
                if hasattr(linha, '_js'):
                    meio_atual = linha._js(
                        "el => { const s = el.querySelector(%r); return s ? s.innerText.trim() : ''; }"
                        % _SEL_CSS_MEIO_EXPEDICAO
                    ) or ''
                else:
                    meio_atual = _meio_atual_linha(driver, idx)

                if meio_atual and 'correio' in meio_atual.lower():
                    if deve_vincular_endereco:
                        if debug:
                            log(f'[COMUNICACAO] Linha {idx}: "{meio_atual}" já está como Correio - garantindo vínculo de endereço...')
                        try:
                            vincular_primeiro_endereco_valido(driver, linha=linha, idx=idx, debug=debug, log=log)
                        except Exception as e_vinc:
                            if debug:
                                log(f'[COMUNICACAO][DEBUG] Linha {idx}: Vínculo de endereço pré-existente: {e_vinc}')
                    else:
                        if debug:
                            log(f'[COMUNICACAO] Linha {idx}: "{meio_atual}" já está como Correio - mantido sem alteração de endereço')
                else:
                    linhas_para_alterar.append((idx, linha, meio_atual))
            except Exception as e_ler:
                if debug:
                    log(f'[COMUNICACAO][WARN] Linha {idx}: Erro ao ler meio de expedição ({e_ler}) - incluindo para alteração')
                linhas_para_alterar.append((idx, linha, ''))

        log(f'[COMUNICACAO] Encontradas {len(linhas_para_alterar)} linhas para alterar (de {total_linhas} total)')

        alterados = 0
        pulados = total_linhas - len(linhas_para_alterar)

        for idx, linha, meio_orig in linhas_para_alterar:
            t_linha = time.perf_counter()
            try:
                log(f'[COMUNICACAO] Linha {idx}: meio "{meio_orig or "não identificado"}" detectado — alterando para Correio...')

                alterado = _alterar_meio_da_linha_para_correios(driver, idx, debug=debug, log=log)

                if alterado:
                    alterados += 1
                    log(f'[COMUNICACAO]  Linha {idx}: "{meio_orig or "Anterior"}" → "Correios"')
                    if deve_vincular_endereco:
                        try:
                            linha_atual = _linha_destinatario(driver, idx) or linha
                            vincular_primeiro_endereco_valido(driver, linha=linha_atual, idx=idx, debug=debug, log=log)
                        except Exception as e_vinc:
                            log(f'[COMUNICACAO][WARN] Linha {idx}: Falha ao vincular endereço válido pós-mudança para Correio: {e_vinc}')
                    else:
                        if debug:
                            log(f'[COMUNICACAO] Linha {idx}: Meio alterado para Correio (seleção de primeiro endereço reservada para pec_exeq)')

                    if restabelecer_prazo:
                        _restabelecer_prazo_da_linha(
                            driver, idx, prazo_dias=prazo_dias, debug=debug, log=log
                        )
                else:
                    log(f'[COMUNICACAO][WARN] Linha {idx}: não foi possível confirmar a troca para Correios')

            except Exception as e_linha:
                log(f'[COMUNICACAO][WARN] Linha {idx}: Erro ao processar - {str(e_linha)[:60]}')
                continue

            tempo_linha = time.perf_counter() - t_linha
            if debug:
                log(f'[COMUNICACAO][DEBUG] Linha {idx} processada em {tempo_linha:.3f}s')

        tempo_total = time.perf_counter() - t0_expediente
        log(f'[COMUNICACAO]  Alterados: {alterados} | Não precisavam: {pulados} | Total: {total_linhas} (tempo: {tempo_total:.3f}s)')

        log_fim('COMUNICACAO_MEIO_EXPEDICAO', {'status': 'sucesso', 'alterados': alterados, 'total': total_linhas})
        return True
    except Exception as e:
        log(f'[COMUNICACAO][WARN] Falha ao alterar meio de expedição para Correio: {e}')
        log_fim('COMUNICACAO_MEIO_EXPEDICAO', {'status': 'erro', 'motivo': str(e)[:80]})
        raise NavegacaoError(f'alterar_meio_expedicao_para_correio: {e}')


def salvar_minuta_final(driver, sigilo, gigs_extra=None, debug=False, log=None, executar_visibilidade=False, assinar=False, remover_endereco_invalido=True, pular_salvar_se_assinar_pronto=False):
    if log is None:
        def log(_msg):
            return None

    log_start('COMUNICACAO_SALVAR_MINUTA')
    if remover_endereco_invalido:
        try:
            from .comunicacao_destinatarios import remover_destinatarios_endereco_invalido
            remover_destinatarios_endereco_invalido(driver, log=log, debug=debug)
        except Exception:
            pass

    _SEL_ASSINAR = (
        'pje-pec-tabela-destinatarios button[aria-label="Assinar ato(s)"],'
        'pje-pec-tabela-destinatarios button[aria-label="Enviar para assinatura"]'
    )
    btn_finalizar = None
    _pulou_salvar = False
    if pular_salvar_se_assinar_pronto and aguardar_renderizacao_nativa(driver, _SEL_ASSINAR, modo='habilitado', timeout=5):
        btn_finalizar = esperar_elemento(driver, _SEL_ASSINAR, timeout=3)
        if btn_finalizar:
            _pulou_salvar = True
            log('[COMUNICACAO] Minuta já salva via API e botão Assinar já habilitado — pulando clique em Salvar.')

    if not _pulou_salvar:
        try:
            fn_exec = getattr(driver, 'execute_script', None)
            if fn_exec:
                fn_exec("if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();")
            espera.pausa(driver, 0.5, motivo='blur de campo ativo antes de salvar')
        except Exception:
            pass

        _SEL_SALVAR = 'pje-pec-tabela-destinatarios button[aria-label="Salva os expedientes"], button[aria-label="Salva os expedientes"]'
        aguardar_renderizacao_nativa(driver, _SEL_SALVAR, modo='habilitado', timeout=15)

        clicado = False
        try:
            if hasattr(driver, 'page') and driver.page:
                driver.page.locator(_SEL_SALVAR).first.click(timeout=4000)
                clicado = True
        except Exception:
            pass
        if not clicado:
            clicado = click_headless_safe(driver, _SEL_SALVAR, timeout=5)

        if not clicado:
            log('[COMUNICACAO][ERRO] Botão Salvar não encontrado/habilitado!')
            log_fim('COMUNICACAO_SALVAR_MINUTA', {'status': 'erro', 'motivo': 'btn_salvar_nao_encontrado'})
            return False
        log('[COMUNICACAO] Clique no botão Salvar realizado.')

        espera.pausa(driver, 3.0, motivo='processamento do salvamento (LEGADO L2450-2454)')

        texto_snack = ''
        try:
            el_snack = espera.elemento(driver, 'snack-bar-container, simple-snack-bar', teto=3)
            if el_snack:
                texto_snack = (getattr(el_snack, 'text', '') or '').strip()
        except Exception:
            texto_snack = ''

        if texto_snack:
            log(f'[COMUNICACAO] Snackbar pós-salvamento detectada: "{texto_snack}"')
            texto_snack_lower = texto_snack.lower()
            termos_erro = [
                'campos n', 'campos obrigat', 'obrigat', 'não preenchid', 'nao preenchid',
                'selecione o endere', 'erro ao salvar', 'falha ao salvar', 'inválid', 'invalid',
                'informe o conte', 'conteúdo do documento', 'conteudo do documento',
                'não foi poss', 'nao foi poss', 'selecione pelo menos',
            ]
            if any(t in texto_snack_lower for t in termos_erro):
                log(f'[COMUNICACAO][ERRO] Salvamento rejeitado pelo PJe: "{texto_snack}" — abortando.')
                log_fim('COMUNICACAO_SALVAR_MINUTA', {'status': 'erro', 'motivo': f'snackbar_erro: {texto_snack[:80]}'})
                return False

        try:
            snack_btn = espera.elemento(driver, 'snack-bar-container button, simple-snack-bar button', teto=1)
            if snack_btn:
                safe_click_no_scroll(driver, snack_btn)
        except Exception:
            pass

        if aguardar_renderizacao_nativa(driver, _SEL_ASSINAR, modo='habilitado', timeout=15):
            btn_finalizar = esperar_elemento(driver, _SEL_ASSINAR, timeout=5)
        elif aguardar_renderizacao_nativa(driver, _SEL_ASSINAR, modo='habilitado', timeout=12):
            btn_finalizar = esperar_elemento(driver, _SEL_ASSINAR, timeout=5)

    if not btn_finalizar:
        log('[COMUNICACAO][ERRO] Botão Assinar não habilitou em 27s.')
        log_fim('COMUNICACAO_SALVAR_MINUTA', {'status': 'erro', 'motivo': 'assinar_nao_habilitou_27s'})
        return False
    log('[COMUNICACAO] Botão Assinar disponível.')

    if gigs_extra:
        log('[GIGS_EXTRA][WARN] Criação de GIGS via minuta removida. Use criar_gigs na aba /detalhe antes do fluxo.')

    if assinar:
        try:
            from Fix.debug_assinatura import ativo as _dbg_ativo, capturar_estado_browser, diff_estado, salvar_delta
            _debug_assin = _dbg_ativo()
        except Exception:
            _debug_assin = False

        _estado_antes = None
        if _debug_assin:
            try:
                _estado_antes = capturar_estado_browser(driver)
            except Exception:
                log('[COMUNICACAO][DEBUG] capturar_estado_browser falhou (não crítico)')

        try:
            from Fix.assinatura_cookies import reinjetar_antes_assinatura
            reinjetar_antes_assinatura(driver)
        except Exception:
            log('[COMUNICACAO][DEBUG] reinjetar_antes_assinatura não disponível (1a assinatura)')

        if not btn_finalizar:
            btn_finalizar = esperar_elemento(driver, _SEL_ASSINAR, timeout=10)
        if not btn_finalizar:
            log('[COMUNICACAO][ERRO] Botão Assinar não encontrado — não é possível assinar.')
            log_fim('COMUNICACAO_SALVAR_MINUTA', {'status': 'erro', 'motivo': 'btn_finalizar_none_antes_assinar'})
            raise NavegacaoError('assinar_atos: btn_finalizar é None')

        try:
            fn_exec = getattr(driver, 'execute_script', None)
            if fn_exec:
                fn_exec("document.querySelectorAll('snack-bar-container button, simple-snack-bar button').forEach(b => b.click());")
        except Exception:
            pass

        _modo_vt_hl = getattr(driver, '_driver_type', None) == 'vt_headless'
        _stop_pin_watcher = None
        if getattr(driver, '_pec_modo_aquecimento', False) and not _modo_vt_hl:
            try:
                from browser_quarantine.pjeoffice_pin import iniciar_watcher_pin_pjeoffice
                _stop_pin_watcher = iniciar_watcher_pin_pjeoffice(timeout=180.0)
            except Exception as _e_pin:
                log(f'[COMUNICACAO][DEBUG] Watcher de PIN PJeOffice indisponível: {_e_pin}')

        try:
            clicado_assinar = False
            try:
                if hasattr(driver, 'page') and driver.page:
                    driver.page.locator(_SEL_ASSINAR).first.click(timeout=5000)
                    clicado_assinar = True
            except Exception:
                pass
            if not clicado_assinar:
                try:
                    clicado_assinar = click_headless_safe(driver, _SEL_ASSINAR, timeout=5)
                except Exception as e:
                    log(f'[COMUNICACAO][ERRO] Falha ao clicar em Assinar ato(s): {e}')
                    log('Comunicação processual finalizada.')
                    raise NavegacaoError(f'assinar_atos: {e}')
            log('[COMUNICACAO] Botão Assinar ato(s) clicado.')
        except Exception:
            if _stop_pin_watcher is not None:
                _stop_pin_watcher.set()
            raise

        _TIMEOUT_VALIDACAO_MOVEL = 180
        _teto_dialog = 8 if _modo_vt_hl else 3
        _dialog_apareceu = aguardar_renderizacao_nativa(driver, 'input.codigo-otp', 'aparecer', _teto_dialog)
        dialog_movel = espera.elemento(driver, 'input.codigo-otp', teto=1) if _dialog_apareceu else None

        if dialog_movel:
            log('[COMUNICACAO] Dialog "Validacao por dispositivo movel" detectado.')
            if _modo_vt_hl:
                log('[COMUNICACAO] Modo vt_headless — autorizando todas as assinaturas na sessao via OTP no terminal...')
                if not _assinar_aquecimento_vt_headless(driver, log=log):
                    log('[COMUNICACAO][ERRO] Assinatura vt_headless via OTP no terminal nao confirmada.')
                    log('Comunicacao processual finalizada.')
                    return False
            else:
                try:
                    from Fix.assinatura_cookies import cache_tem_cookies
                    _tem_cache = cache_tem_cookies()
                except Exception:
                    _tem_cache = False

                # Assinatura NUNCA usa o TOTP de login: 1a assinatura = usuario valida no navegador.
                if _tem_cache:
                    log('[COMUNICACAO] Cache de assinatura com cookies — tentando reconfirmar via "Utilizar certificado digital nesta sessao"...')
                    _dialog_fechou_auto = False
                    try:
                        _radio = esperar_elemento(
                            driver,
                            'mat-dialog-container input[type="radio"][value="2"]',
                            timeout=4
                        )
                        if _radio:
                            scroll_to_element_safe(driver, _radio)
                            safe_click_no_scroll(driver, _radio)
                            log('[COMUNICACAO] Radio "Utilizar certificado digital nesta sessao" clicado (value=2).')
                        else:
                            _radio_fb = esperar_elemento(
                                driver,
                                'input[type="radio"][value="2"]',
                                timeout=3
                            )
                            if _radio_fb:
                                safe_click_no_scroll(driver, _radio_fb)
                                log('[COMUNICACAO] Radio clicado via fallback value=2.')
                            else:
                                log('[COMUNICACAO][WARN] Radio value=2 nao localizado — aguardando confirmacao manual.')

                        _btn_confirmar = esperar_elemento(
                            driver,
                            '//button[@aria-label="Confirmar" or .//span[normalize-space(text())="Confirmar"]]',
                            timeout=4
                        )
                        if _btn_confirmar:
                            scroll_to_element_safe(driver, _btn_confirmar)
                            safe_click_no_scroll(driver, _btn_confirmar)
                            log('[COMUNICACAO] Botao Confirmar clicado — aguardando dialog fechar...')
                            _dialog_fechou_auto = aguardar_renderizacao_nativa(
                                driver, 'mat-dialog-container', modo='sumir', timeout=15
                            )
                            if _dialog_fechou_auto:
                                log('[COMUNICACAO] Dialog fechou automaticamente apos reconfirmacao por sessao.')
                            else:
                                log('[COMUNICACAO][WARN] Dialog nao fechou em 15s apos Confirmar — pode precisar de acao manual.')
                        else:
                            log('[COMUNICACAO][WARN] Botao Confirmar nao localizado no dialog.')
                    except Exception as _e_auto:
                        log(f'[COMUNICACAO][WARN] Erro na tentativa automatica de reconfirmacao: {_e_auto}')
                        _dialog_fechou_auto = False

                    if not _dialog_fechou_auto:
                        log('[COMUNICACAO] Aguardando confirmacao manual do usuario (timeout 3 min)...')
                        dialog_sumiu = aguardar_renderizacao_nativa(
                            driver, 'mat-dialog-container', modo='sumir', timeout=_TIMEOUT_VALIDACAO_MOVEL
                        )
                        if not dialog_sumiu:
                            log('[COMUNICACAO][ERRO] Timeout de 3 min aguardando autenticacao por dispositivo movel — assinatura nao confirmada.')
                            log('Comunicacao processual finalizada.')
                            return False
                else:
                    log('[COMUNICACAO] Sem cache de cookies (1a assinatura) — aguardando autenticacao do usuario...')
                    dialog_sumiu = aguardar_renderizacao_nativa(
                        driver, 'mat-dialog-container', modo='sumir', timeout=_TIMEOUT_VALIDACAO_MOVEL
                    )
                    if not dialog_sumiu:
                        log('[COMUNICACAO][ERRO] Timeout de 3 min aguardando autenticacao por dispositivo movel — assinatura nao confirmada.')
                        log('Comunicacao processual finalizada.')
                        return False

            log('[COMUNICACAO] Dialog de validacao movel fechado — verificando confirmacao...')
            try:
                from Fix.assinatura_cookies import capturar_apos_assinatura
                capturar_apos_assinatura(driver)
            except Exception:
                log('[COMUNICACAO][DEBUG] capturar_apos_assinatura não disponível')
            if _debug_assin and _estado_antes:
                try:
                    salvar_delta(diff_estado(_estado_antes, capturar_estado_browser(driver)))
                except Exception:
                    log('[COMUNICACAO][DEBUG] salvar_delta falhou (não crítico)')

            _assinou = False
            limite_assin = time.monotonic() + 20
            while time.monotonic() < limite_assin:
                _lista_vazia = bool(espera.elementos(
                    driver,
                    "//span[contains(normalize-space(.),'Não há expedientes sendo confeccionados')]",
                    teto=0.5
                ))
                if _lista_vazia:
                    log('[COMUNICACAO] Assinatura confirmada — lista de expedientes vazia.')
                    _assinou = True
                    break
                snack_final = espera.elemento(driver, 'snack-bar-container, simple-snack-bar', teto=0.5)
                if snack_final:
                    txt = getattr(snack_final, 'text', '') or ''
                    if 'assinado' in txt.lower() and 'sucesso' in txt.lower():
                        log(f'[COMUNICACAO] Assinatura confirmada: "{txt.strip()}"')
                        _assinou = True
                        break
                espera.pausa(driver, 0.5, motivo='aguardando confirmacao de assinatura (ramo dialog)')

            if not _assinou:
                log('[COMUNICACAO][WARN] Confirmação de assinatura (snackbar/lista vazia) não detectada em 20s.')
        else:
            log('[COMUNICACAO] Sem dialog de validação móvel — aguardando confirmação de assinatura...')
            try:
                from Fix.assinatura_cookies import capturar_apos_assinatura
                capturar_apos_assinatura(driver)
            except Exception:
                log('[COMUNICACAO][DEBUG] capturar_apos_assinatura não disponível')
            if _debug_assin and _estado_antes:
                try:
                    salvar_delta(diff_estado(_estado_antes, capturar_estado_browser(driver)))
                except Exception:
                    log('[COMUNICACAO][DEBUG] salvar_delta falhou (não crítico)')
            _assinou = False
            limite_assin = time.monotonic() + 20
            while time.monotonic() < limite_assin:
                _lista_vazia_nd = bool(espera.elementos(
                    driver,
                    "//span[contains(normalize-space(.),'Não há expedientes sendo confeccionados')]",
                    teto=0.5
                ))
                if _lista_vazia_nd:
                    log('[COMUNICACAO] Assinatura confirmada — lista de expedientes vazia.')
                    _assinou = True
                    break
                snack = espera.elemento(driver, 'snack-bar-container, simple-snack-bar', teto=0.5)
                if snack:
                    txt = getattr(snack, 'text', '') or ''
                    if 'assinado' in txt.lower() or 'sucesso' in txt.lower():
                        log(f'[COMUNICACAO] Assinatura confirmada: "{txt.strip()}"')
                        _assinou = True
                        break
                espera.pausa(driver, 0.5, motivo='aguardando confirmacao de assinatura')

            if not _assinou:
                log('[COMUNICACAO][WARN] Confirmação de assinatura (snackbar/lista vazia) não detectada em 20s.')

        if _stop_pin_watcher is not None:
            _stop_pin_watcher.set()

    log_fim('COMUNICACAO_SALVAR_MINUTA', {'status': 'sucesso'})
    log('Comunicação processual finalizada.')
    return True

