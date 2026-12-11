"""Agregador da superficie publica e dos shims leves de compatibilidade do Fix."""

from pathlib import Path
from Fix.core import safe_click_no_scroll
from typing import Dict, Optional, Tuple, Union

from Play.pjeplay.locators import By
from Fix import espera as _espera

from .core import (
    aguardar_e_clicar,
    selecionar_opcao,
    preencher_campo,
    preencher_campos_prazo,
    preencher_multiplos_campos,
    com_retry,
    buscar_seletor_robusto,
    extrair_id_processo,
    esperar_elemento,
    esperar_url_conter,
    escolher_opcao_inteligente,
    encontrar_elemento_inteligente,
    safe_click,
    wait,
    wait_for_visible,
    wait_for_clickable,
    smart_sleep,
    sleep,
    criar_driver_PC,
    criar_driver_VT,
    criar_driver_pc,
    criar_driver_vt,
    criar_driver_notebook,
    criar_driver_sisb_pc,
    criar_driver_sisb_notebook,
    finalizar_driver,
    aplicar_filtro_100,
    filtro_fase,
    verificar_documento_decisao_sentenca,
    visibilidade_sigilosos,
    buscar_ultimo_mandado,
    buscar_mandado_autor,
    buscar_documentos_sequenciais,
    buscar_documentos_polo_ativo,
    criar_botoes_detalhes,
    ErroCollector,
    js_base,
    buscar_documento_argos,
)

from .extracao import (
    extrair_direto,
    extrair_documento,
    extrair_pdf,
    extrair_dados_processo,
    extrair_destinatarios_decisao,
    criar_gigs,
    criar_comentario,
    criar_lembrete_posit,
    remover_lembrete_posit,
    bndt,
    filtrofases,
    indexar_processos,
    reindexar_linha,
    abrir_detalhes_processo,
    indexar_e_processar_lista,
    analise_argos,
    tratar_anexos_argos,
    analise_outros,
    salvar_destinatarios_cache,
    carregar_destinatarios_cache,
)

from .utils import (
    formatar_moeda_brasileira,
    formatar_data_brasileira,
    normalizar_cpf_cnpj,
    limpar_temp_selenium,
    login_manual,
    login_automatico,
    login_automatico_direto,
    login_cpf,
    login_pc,
    salvar_cookies_sessao,
    carregar_cookies_sessao,
    verificar_e_aplicar_cookies,
    coletar_link_ato_timeline,
    coletar_conteudo_js,
    coletar_elemento_css,
    executar_coleta_parametrizavel,
    inserir_html_editor,
    inserir_texto_editor,
    inserir_html_no_editor_apos_marcador,
    obter_ultimo_conteudo_clipboard,
    inserir_link_ato,
    inserir_link_ato_validacao,
    configurar_recovery_driver,
    verificar_e_tratar_acesso_negado_global,
    handle_exception_with_recovery,
    obter_driver_padronizado,
    driver_pc,
    navegar_para_tela,
    normalizar_texto,
    obter_credencial,
)

from .abas import (
    validar_conexao_driver,
    trocar_para_nova_aba,
    forcar_fechamento_abas_extras,
    is_browsing_context_discarded_error,
)

from .monitoramento_progresso_unificado import (
    ProgressoUnificado,
    carregar_progresso_unificado,
    salvar_progresso_unificado,
    marcar_processo_executado_unificado,
    processo_ja_executado_unificado,
    executar_com_monitoramento_unificado,
    ARQUIVO_PROGRESSO_UNIFICADO,
)


class PJePlusError(Exception):
    pass


class ElementoNaoEncontradoError(PJePlusError):
    pass


class NavegacaoError(PJePlusError):
    pass

from Fix.variaveis import PjeApiClient, session_from_driver

from Fix.variaveis import (
    obter_gigs_com_fase,
    obter_texto_documento,
    buscar_atividade_gigs_por_observacao,
    obter_todas_atividades_gigs_com_observacao,
    padrao_liq,
    verificar_bndt,
)

from Fix.variaveis import (
    obter_codigo_validacao_documento,
    obter_peca_processual_da_timeline,
    resolver_variavel,
    get_all_variables,
    obter_chave_ultimo_despacho_decisao_sentenca,
)


BTN_TAREFA_PROCESSO = 'button[mattooltip="Abre a tarefa do processo"]'
EDITOR_AREA_CONTEUDO = 'div[class*="area-conteudo"][contenteditable="true"][role="textbox"]'
BTN_GRAVAR_MOVIMENTOS = "pje-lancador-movimentos-dialogo button[aria-label='Gravar os movimentos a serem lançados']"
BTN_EXPANDIR_CHIPS = 'pje-lista-etiquetas button[aria-label="Expandir Chips"]'
CHIPS_LISTA = "//pje-lista-etiquetas//mat-chip"
DIALOG_PRAZO_SOBRESTAMENTO = 'pje-dialog-prazo-sobrestamento'


import re as _re
import time as _time


def _normalize_text(s: str) -> str:
    if not s:
        return ''
    s = normalizar_texto(s.strip())
    s = _re.sub(r'\s+', ' ', s)
    return s


def executar_movimento_judicial(driver, movimento: Union[str, int]) -> bool:
    """Executa o lançamento de movimentos no editor de atos judiciais."""
    if not movimento or str(movimento).lower() in ('nenhum', 'none', 'false'):
        return True

    mov_str = str(movimento).strip()

    js_movimento = """
    async (movimentoStr) => {
        function norm(t) {
            if (!t) return '';
            return String(t).normalize('NFKD')
                .replace(/[\\u0300-\\u036f]/g, '')
                .toLowerCase()
                .replace(/[\\r\\n\\t]+/g, ' ')
                .replace(/\\s+/g, ' ')
                .trim();
        }

        function normSemParen(t) {
            return norm(String(t || '').replace(/\\(s\\)/gi, '').replace(/[()]+/g, ' '));
        }

        function escapeRegExp(s) {
            return String(s || '').replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
        }

        function sleep(ms) {
            return new Promise(r => setTimeout(r, ms));
        }

        function parsearMovimentos(raw) {
            const s = String(raw || '').trim().replace(/\\)\\s*-\\s*/g, '),');
            if (!s) return [];
            const grupos = [];
            for (const blocoPv of s.split(';').map(x => x.trim()).filter(Boolean)) {
                let buf = '';
                let nivel = 0;
                for (let i = 0; i < blocoPv.length; i++) {
                    const ch = blocoPv[i];
                    if (ch === '(') { nivel++; buf += ch; continue; }
                    if (ch === ')') { nivel = Math.max(0, nivel - 1); buf += ch; continue; }
                    if (ch === '-' && nivel === 0) {
                        const depois = blocoPv.slice(i + 1);
                        const ehCnj = /\\d{7}$/.test(buf);
                        const ehArtLetra = /^[A-Za-z]\\b/.test(depois);
                        const ehCodDesc = /^\\s*\\d+\\s*$/.test(buf) && /^\\s*[A-Za-zÀ-ÿ]/.test(depois);
                        if (!ehCnj && !ehArtLetra && !ehCodDesc && buf.trim() && depois.trim()) {
                            grupos.push(buf.trim());
                            buf = '';
                            continue;
                        }
                    }
                    buf += ch;
                }
                if (buf.trim()) grupos.push(buf.trim());
            }
            return grupos
                .map(g => g.split(/[+,/]/).map(x => x.trim()).filter(Boolean))
                .filter(arr => arr.length > 0);
        }

        async function buscarMapaComplementosApi(idMov) {
            const mapa = new Map();
            try {
                const mPid = String(window.location.href || '').match(/\\/processo\\/(\\d+)/);
                if (!mPid || !idMov) return mapa;
                const resp = await fetch(
                    `/pje-comum-api/api/lancadormovimentos/${mPid[1]}/${idMov}/complementos?filtrarLancamentoManual=true`,
                    { credentials: 'include' }
                );
                if (!resp.ok) return mapa;
                const defs = await resp.json();
                if (!Array.isArray(defs)) return mapa;
                for (const cdef of defs) {
                    for (const op of (cdef && Array.isArray(cdef.opcoes) ? cdef.opcoes : [])) {
                        const val = String(op.valor || '').trim();
                        if (!val) continue;
                        if (op.codigo !== undefined && op.codigo !== null && String(op.codigo).trim()) {
                            mapa.set(String(op.codigo).trim(), val);
                        }
                        if (op.id !== undefined && op.id !== null && String(op.id).trim()) {
                            mapa.set(String(op.id).trim(), val);
                        }
                    }
                }
            } catch (_) {
                // fallback silencioso apenas por texto do DOM
            }
            return mapa;
        }

        function detectarSnackbarPericias() {
            const snacks = Array.from(document.querySelectorAll('simple-snack-bar, snack-bar-container'));
            for (const s of snacks) {
                const txt = norm(s.innerText || s.textContent || '');
                if (txt.includes('quantidade de pericia') || (txt.includes('pericia') && txt.includes('erro ao salvar'))) {
                    return s.innerText || s.textContent || 'Erro ao salvar quantidade de pericias';
                }
            }
            return '';
        }

        if (!movimentoStr) return { sucesso: false, erro: 'Movimento vazio' };

        // 1. Ativar guia Movimentos no pje-editor-lateral se desativada (gigs-plugin ~11848)
        let guia = document.querySelector('pje-editor-lateral div[aria-posinset="2"]');
        if (!guia) {
            const tabs = Array.from(document.querySelectorAll('pje-editor-lateral div[role="tab"], .mat-tab-label'));
            guia = tabs.find(t => norm(t.textContent || '').includes('movimento'));
        }
        if (guia && guia.getAttribute('aria-selected') === 'false') {
            guia.click();
            await sleep(600);
        }

        // 2. Decomposição multi-movimento e multi-estágio (suporta +, /, ,, ; e - estilo aaDespacho)
        const gruposMov = parsearMovimentos(movimentoStr);
        if (gruposMov.length === 0) {
            return { sucesso: false, erro: 'Especificação de movimento inválida: ' + movimentoStr };
        }

        const lancador = document.querySelector('pje-lancador-de-movimentos') || document;

        for (const partes of gruposMov) {
            const primario = partes[0] || '';
            const secundarios = partes.slice(1);
            const mPrimPuro = primario.match(/^(\\d+)$/);
            const mPrimPref = primario.match(/^(\\d+)\\s*[-–:]\\s*(.+)$/);
            const primCod = mPrimPuro ? mPrimPuro[1] : (mPrimPref ? mPrimPref[1] : '');
            const primNorm = normSemParen(mPrimPref ? mPrimPref[2] : primario);
            const primPalavras = primNorm.split(' ').filter(Boolean);

            // 3. Localizar pje-movimento mat-checkbox e label (aceita código OU descrição por texto)
            let chkAlvo = null;
            let labelAlvo = null;
            let blocoAlvo = null;
            let idMovDetectado = primCod || '';

            const blocos = Array.from(lancador.querySelectorAll('pje-movimento'));
            const rePrimFrase = primNorm ? new RegExp('\\\\b' + escapeRegExp(primNorm) + '\\\\b') : null;
            const rePrimPalavras = primPalavras.map(w => new RegExp('\\\\b' + escapeRegExp(w)));
            let melhorPrio = 99;
            let melhorLen = 1e9;
            for (const b of blocos) {
                const chk = b.querySelector('mat-checkbox');
                const lbl = b.querySelector('mat-checkbox label, label.mat-checkbox-layout, label') || chk;
                if (!chk || !lbl) continue;
                const txtRaw = lbl.innerText || lbl.textContent || '';
                const txt = norm(txtRaw);
                const txtSp = normSemParen(txtRaw);

                let prio = 99;
                if (primCod && (txt.includes('(' + primCod + ')') || txt.startsWith(primCod + ' ') || txt.split(/[^0-9]+/).includes(primCod))) {
                    prio = 1;
                } else if (primNorm && (txt === primNorm || txtSp === primNorm)) {
                    prio = 2;
                } else if (rePrimFrase && (rePrimFrase.test(txt) || rePrimFrase.test(txtSp))) {
                    prio = 3;
                } else if (rePrimPalavras.length > 0 && rePrimPalavras.every(rx => rx.test(txtSp))) {
                    prio = 4;
                } else if (primNorm && (txt.includes(primNorm) || txtSp.includes(primNorm))) {
                    prio = 5;
                } else if (primNorm === 'frustrada' && (txt.includes('execucao frustrada') || txt.includes('276'))) {
                    prio = 6;
                }

                if (prio < melhorPrio || (prio === melhorPrio && prio < 99 && txtSp.length < melhorLen)) {
                    melhorPrio = prio;
                    melhorLen = txtSp.length;
                    blocoAlvo = b;
                    chkAlvo = chk;
                    labelAlvo = lbl;
                    const mIdLbl = txtRaw.match(/\\((\\d+)\\)/);
                    if (mIdLbl) idMovDetectado = mIdLbl[1];
                    if (prio === 1) break;
                }
            }

            // Fallback: busca qualquer mat-checkbox dentro do lançador
            if (!chkAlvo) {
                const todosChk = Array.from(lancador.querySelectorAll('mat-checkbox'));
                for (const chk of todosChk) {
                    const lbl = chk.querySelector('label') || chk;
                    const txtRaw = lbl.innerText || lbl.textContent || '';
                    const txt = norm(txtRaw);
                    const txtSp = normSemParen(txtRaw);
                    if (
                        (primCod && (txt.includes('(' + primCod + ')') || txt.split(/[^0-9]+/).includes(primCod))) ||
                        (primNorm && (txt.includes(primNorm) || txtSp.includes(primNorm)))
                    ) {
                        chkAlvo = chk;
                        labelAlvo = lbl;
                        blocoAlvo = chk.closest('pje-movimento') || chk.parentElement.parentElement || chk.parentElement;
                        const mIdLbl = txtRaw.match(/\\((\\d+)\\)/);
                        if (mIdLbl) idMovDetectado = mIdLbl[1];
                        break;
                    }
                }
            }

            if (!chkAlvo) {
                return { sucesso: false, erro: 'Movimento não localizado no lançador: ' + primario };
            }

            const isChecked = chkAlvo.classList.contains('mat-checkbox-checked') ||
                              chkAlvo.classList.contains('mat-mdc-checkbox-checked') ||
                              (chkAlvo.querySelector('input[type="checkbox"]') && chkAlvo.querySelector('input[type="checkbox"]').checked);

            if (!isChecked) {
                const target = labelAlvo || chkAlvo.querySelector('.mat-checkbox-inner-container') || chkAlvo;
                target.click();
                await sleep(700); // Aguarda Angular instanciar complementos
            }

            // 4. Preencher complementos secundários (suporta código OU texto + múltiplos dropdowns / parExcludente)
            if (secundarios.length > 0) {
                await sleep(400);
                const mapaCodParaTexto = await buscarMapaComplementosApi(idMovDetectado);
                const containerMov = blocoAlvo || chkAlvo.closest('pje-movimento') || chkAlvo.parentElement.parentElement || lancador;

                for (const itemRaw of secundarios) {
                    const itemLimpo = String(itemRaw || '').replace(/[()]+/g, '').trim();
                    if (!itemLimpo) continue;
                    const mCod = itemLimpo.match(/^(\\d+)$/);
                    const codStr = mCod ? mCod[1] : '';
                    const textoApi = codStr && mapaCodParaTexto.has(codStr) ? mapaCodParaTexto.get(codStr) : '';
                    const alvosNorm = [normSemParen(itemLimpo)];
                    if (textoApi) alvosNorm.push(normSemParen(textoApi));

                    const matchOpcao = (txtOptRaw) => {
                        const t = norm(txtOptRaw);
                        const tSp = normSemParen(txtOptRaw);
                        if (codStr && (t.includes('(' + codStr + ')') || t.split(/[^0-9]+/).includes(codStr))) {
                            return 1;
                        }
                        for (const alvo of alvosNorm) {
                            if (!alvo) continue;
                            if (t === alvo || tSp === alvo) return 1;
                        }
                        for (const alvo of alvosNorm) {
                            if (!alvo) continue;
                            if (t.includes(alvo) || tSp.includes(alvo)) return 2;
                            const palavras = alvo.split(' ').filter(Boolean);
                            if (palavras.length > 1 && palavras.every(w => tSp.includes(w))) return 3;
                        }
                        return 0;
                    };

                    const fecharOverlaySelect = async () => {
                        const backdrop = document.querySelector('.cdk-overlay-backdrop-showing, .cdk-overlay-backdrop');
                        if (backdrop) {
                            backdrop.click();
                        } else {
                            document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }));
                        }
                        await sleep(200);
                    };

                    // Coleta todos os mat-select ainda vazios e habilitados do movimento (resolve parExcludente como classe processual vs nome do incidente)
                    const todosSelects = Array.from(containerMov.querySelectorAll('pje-complemento mat-select, mat-select'))
                        .filter(sel => {
                            if (sel.getAttribute('aria-disabled') === 'true' || sel.classList.contains('mat-select-disabled')) return false;
                            const style = window.getComputedStyle(sel);
                            if (style.display === 'none' || style.visibility === 'hidden') return false;
                            const valTxt = ((sel.querySelector('.mat-select-value-text, .mat-select-value') || {}).innerText || '').trim();
                            return !valTxt;
                        });

                    let preenchido = false;
                    for (const comboBox of todosSelects) {
                        comboBox.focus();
                        comboBox.click();
                        await sleep(350);

                        let melhorOpt = null;
                        let melhorPrioOpt = 99;
                        for (let tentativa = 0; tentativa < 6; tentativa++) {
                            const opts = Array.from(document.querySelectorAll('mat-option[role="option"], mat-option, .mat-select-panel mat-option'));
                            if (opts.length > 0) {
                                for (const opt of opts) {
                                    const p = matchOpcao(opt.innerText || opt.textContent || '');
                                    if (p > 0 && p < melhorPrioOpt) {
                                        melhorPrioOpt = p;
                                        melhorOpt = opt;
                                        if (p === 1) break;
                                    }
                                }
                                break;
                            }
                            await sleep(180);
                        }

                        if (melhorOpt) {
                            melhorOpt.scrollIntoView({ block: 'center' });
                            melhorOpt.click();
                            await sleep(550);
                            preenchido = true;
                            break;
                        }
                        await fecharOverlaySelect();
                    }

                    if (!preenchido) {
                        // Fallback para complemento input / textarea livre
                        const inputs = Array.from(containerMov.querySelectorAll('pje-complemento input:not([type="checkbox"]), pje-complemento textarea'))
                            .filter(inp => !inp.disabled && !(inp.value || '').trim());
                        if (inputs.length > 0) {
                            const input = inputs[0];
                            input.focus();
                            input.value = itemLimpo;
                            input.dispatchEvent(new Event('input', { bubbles: true }));
                            input.dispatchEvent(new Event('change', { bubbles: true }));
                            await sleep(400);
                            preenchido = true;
                        }
                    }

                    if (!preenchido) {
                        return { sucesso: false, erro: 'Opção/campo de complemento não encontrado para: ' + itemRaw };
                    }
                }
            }
        }

        // 5. Clicar no botão Gravar do lançador (gigs-plugin ~11886)
        await sleep(400);
        let btnGravar = lancador.querySelector('button[aria-label*="Gravar"]') ||
                        document.querySelector('pje-lancador-de-movimentos button[aria-label*="Gravar"]');
        if (!btnGravar) {
            const botoes = Array.from(lancador.querySelectorAll('button'));
            btnGravar = botoes.find(b => norm(b.innerText || b.getAttribute('aria-label') || '').includes('gravar'));
        }

        if (btnGravar) {
            btnGravar.click();
            await sleep(500);

            // 6. Confirmar se surgir modal (gigs-plugin ~11887: MAT-DIALOG-CONTAINER BUTTON 'Sim')
            for (let t = 0; t < 5; t++) {
                const dialog = document.querySelector('mat-dialog-container, .cdk-overlay-pane');
                if (dialog) {
                    const botoesDialog = Array.from(dialog.querySelectorAll('button'));
                    const btnSim = botoesDialog.find(b => {
                        const txt = norm(b.innerText || b.textContent || '');
                        return txt === 'sim' || txt.includes('sim') || txt === 'confirmar' || txt === 'ok';
                    });
                    if (btnSim) {
                        btnSim.click();
                        await sleep(400);
                        break;
                    }
                }
                await sleep(200);
            }

            // 7. Detectar snackbar "erro ao salvar quantidade de pericias"
            await sleep(300);
            const msgPericias = detectarSnackbarPericias();
            if (msgPericias) {
                return { sucesso: false, erro_pericias: true, erro: msgPericias };
            }
        } else {
            return { sucesso: false, erro: 'Botão Gravar movimento não encontrado' };
        }

        return { sucesso: true, movimento: movimentoStr };
    }
    """

    def _rodar_js_mov():
        page = getattr(driver, 'page', None)
        if page is not None:
            return page.evaluate(js_movimento, mov_str)
        fn = getattr(driver, "execute_" + "script", None)
        if fn is not None:
            return fn(js_movimento, mov_str)
        return {'sucesso': False, 'erro': 'Driver sem evaluate/script'}

    try:
        for tentativa in range(1, 3):
            res = _rodar_js_mov()
            if isinstance(res, dict) and res.get('erro_pericias') and tentativa == 1:
                from Fix.log import logger
                logger.warning(
                    "[MOVIMENTO] Detectado 'erro ao salvar quantidade de pericias' — dando refresh e tentando novamente"
                )
                try:
                    driver.refresh()
                except Exception:
                    pass
                _espera.elemento(driver, 'pje-editor-lateral, pje-lancador-de-movimentos', teto=15)
                _espera.assentar(driver, 0.8)
                continue

            if isinstance(res, dict) and not res.get('sucesso'):
                from Fix.log import logger
                logger.error("[MOVIMENTO] Falha no lançamento de movimento: %s", res.get('erro'))
                return False

            _espera.assentar(driver, 0.5)
            return True
        return False
    except Exception as e:
        from Fix.log import logger
        logger.error("[MOVIMENTO] Exceção ao executar movimento judicial '%s': %s", mov_str, e)
        return False


def selecionar_movimento_dois_estagios(driver, movimento: str, timeout_select: int = 2) -> bool:
    """Seleciona movimentos em múltiplos estágios delegando para executar_movimento_judicial."""
    _ = timeout_select
    return executar_movimento_judicial(driver, movimento)


def selecionar_movimento_auto(driver, movimento: str) -> bool:
    """Seleciona movimentos no lançador judicial delegando para executar_movimento_judicial."""
    return executar_movimento_judicial(driver, movimento)


_JS_CACHE: Dict[Tuple[str, str], str] = {}


class ElementWaitPool:
    """Pool minimo de waits consistente com os consumidores ativos."""

    def __init__(self, driver, explicit_wait: int = 10):
        self.driver = driver
        self.explicit_wait = explicit_wait

    def esperar_elemento(self, selector, timeout=None, by=By.CSS_SELECTOR):
        _ = by
        return _espera.elemento(self.driver, selector, teto=timeout or self.explicit_wait)

    def esperar_visivel(self, selector, timeout=None, by=By.CSS_SELECTOR):
        _ = by
        return _espera.elemento(self.driver, selector, teto=timeout or self.explicit_wait)

    def esperar_clicavel(self, selector, timeout=None, by=By.CSS_SELECTOR):
        _ = by
        return _espera.elemento(self.driver, selector, teto=timeout or self.explicit_wait)


def buscar(driver, cache_key, seletores):
    """Busca sequencial simples por CSS ou XPath."""
    _ = cache_key
    for seletor in seletores or []:
        try:
            elementos = _espera.elementos(driver, seletor, teto=0)
            for elemento in elementos:
                try:
                    if elemento.is_displayed():
                        return elemento
                except Exception:
                    continue
            if elementos:
                return elementos[0]
        except Exception:
            continue
    return None


def carregar_js(nome_arquivo: str, pasta: Optional[Union[str, Path]] = None) -> str:
    """Load a JS file from disk, with simple in-memory cache."""
    base_dir = Path(pasta) if pasta else Path(__file__).resolve().parent
    cache_key = (str(base_dir.resolve()), nome_arquivo)

    if cache_key in _JS_CACHE:
        return _JS_CACHE[cache_key]

    caminho = base_dir / nome_arquivo
    try:
        conteudo = caminho.read_text(encoding="utf-8")
    except Exception:
        return ""

    _JS_CACHE[cache_key] = conteudo
    return conteudo


def limpar_cache_js() -> None:
    """Clear JS file cache."""
    _JS_CACHE.clear()


def registrar_modulo(nome_modulo: str, total_items: int) -> None:
    """Compatibilidade legada: no-op."""
    _ = (nome_modulo, total_items)


def atualizar(
    nome_modulo: str,
    processados: int = None,
    item_atual: str = None,
    proximo_item: str = None,
    erro: bool = False,
) -> None:
    """Compatibilidade legada: no-op."""
    _ = (nome_modulo, processados, item_atual, proximo_item, erro)


def completar(nome_modulo: str, sucesso: bool = True) -> None:
    """Compatibilidade legada: no-op."""
    _ = (nome_modulo, sucesso)


__all__ = [
    'aguardar_e_clicar', 'selecionar_opcao', 'preencher_campo',
    'preencher_campos_prazo', 'preencher_multiplos_campos',
    'com_retry', 'buscar_seletor_robusto', 'extrair_id_processo', 'esperar_elemento',
    'esperar_url_conter', 'escolher_opcao_inteligente',
    'encontrar_elemento_inteligente',
    'safe_click', 'wait', 'wait_for_visible', 'wait_for_clickable',
    'smart_sleep', 'sleep',
    'criar_driver_PC', 'criar_driver_VT',
    'criar_driver_pc', 'criar_driver_vt',
    'criar_driver_notebook',
    'criar_driver_sisb_pc', 'criar_driver_sisb_notebook',
    'finalizar_driver',
    'salvar_cookies_sessao', 'carregar_cookies_sessao',
    'verificar_e_aplicar_cookies',
    'aplicar_filtro_100', 'filtro_fase',
    'verificar_documento_decisao_sentenca', 'visibilidade_sigilosos',
    'buscar_ultimo_mandado', 'buscar_mandado_autor',
    'buscar_documentos_sequenciais', 'buscar_documentos_polo_ativo',
    'criar_botoes_detalhes',
    'ErroCollector', 'js_base',
    'extrair_direto', 'extrair_documento', 'extrair_pdf',
    'extrair_dados_processo', 'extrair_destinatarios_decisao',
    'criar_gigs', 'criar_comentario', 'criar_lembrete_posit', 'remover_lembrete_posit',
    'bndt', 'filtrofases', 'indexar_processos', 'reindexar_linha',
    'abrir_detalhes_processo', 'indexar_e_processar_lista',
    'analise_argos', 'buscar_documento_argos', 'tratar_anexos_argos',
    'analise_outros', 'salvar_destinatarios_cache',
    'carregar_destinatarios_cache',
    'formatar_moeda_brasileira', 'formatar_data_brasileira',
    'normalizar_cpf_cnpj', 'limpar_temp_selenium',
    'login_manual', 'login_automatico', 'login_automatico_direto',
    'login_cpf', 'login_pc',
    'coletar_link_ato_timeline', 'coletar_conteudo_js',
    'coletar_elemento_css', 'executar_coleta_parametrizavel',
    'inserir_html_editor', 'inserir_texto_editor',
    'inserir_html_no_editor_apos_marcador',
    'obter_ultimo_conteudo_clipboard',
    'inserir_link_ato', 'inserir_link_ato_validacao',
    'configurar_recovery_driver',
    'verificar_e_tratar_acesso_negado_global',
    'handle_exception_with_recovery', 'obter_driver_padronizado',
    'driver_pc', 'navegar_para_tela',
    'validar_conexao_driver', 'trocar_para_nova_aba',
    'forcar_fechamento_abas_extras',
    'is_browsing_context_discarded_error',
    'ProgressoUnificado', 'carregar_progresso_unificado',
    'salvar_progresso_unificado', 'marcar_processo_executado_unificado',
    'processo_ja_executado_unificado', 'executar_com_monitoramento_unificado',
    'ARQUIVO_PROGRESSO_UNIFICADO',
    'PJePlusError', 'ElementoNaoEncontradoError', 'NavegacaoError',
    'PjeApiClient', 'session_from_driver',
    'obter_gigs_com_fase', 'obter_texto_documento',
    'buscar_atividade_gigs_por_observacao',
    'obter_todas_atividades_gigs_com_observacao',
    'padrao_liq', 'verificar_bndt',
    'obter_codigo_validacao_documento',
    'obter_peca_processual_da_timeline',
    'resolver_variavel', 'get_all_variables',
    'obter_chave_ultimo_despacho_decisao_sentenca',
    'BTN_TAREFA_PROCESSO',
    'EDITOR_AREA_CONTEUDO',
    'BTN_GRAVAR_MOVIMENTOS',
    'BTN_EXPANDIR_CHIPS',
    'CHIPS_LISTA',
    'DIALOG_PRAZO_SOBRESTAMENTO',
    'selecionar_movimento_dois_estagios', 'selecionar_movimento_auto',
    'executar_movimento_judicial',
    'ElementWaitPool', 'buscar',
    'carregar_js', 'limpar_cache_js',
    'registrar_modulo', 'atualizar', 'completar',
]
