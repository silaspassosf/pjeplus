// ==UserScript==
// @name         PJe Actions API
// @namespace    http://tampermonkey.net/
// @version      1.3.0
// @description  Ações automatizadas do PJe via API REST + integração sob demanda de PJeTools, HCalc e PJe Probe
// @author       Silas
// @updateURL    https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjeactions.user.js
// @downloadURL  https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjeactions.user.js
// ── PJe + domínios dos módulos integrados (PJeTools, HCalc, Probe)
// @match        https://pje.trt2.jus.br/*
// @match        https://pje.trt2.jus.br/pjekz/*
// @match        https://pje.trt2.jus.br/aud/*
// @match        https://pje.trt2.jus.br/primeirograu/*
// @match        https://pje.trt2.jus.br/segundograu/*
// @match        *://*.jus.br/*
// @match        https://cav.receita.fazenda.gov.br/*
// @match        *://*.receita.fazenda.gov.br/*
// @match        *://*.acesso.gov.br/*
// @match        https://simba-novo.redejt/*
// @match        https://www3.bcb.gov.br/saj/*
// @match        https://www3.bcb.gov.br/saj/requisicao-extratos-cadastro*
// @match        https://alvaraeletronico.trt2.jus.br/*
// @match        https://aplicacoes1.trt2.jus.br/eCarta-web/*
// @match        https://sisbajud.cnj.jus.br/*
// @match        https://sisbajud.pdpj.jus.br/*
// @match        https://sso.cloud.pje.jus.br/auth/*
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_deleteValue
// @grant        GM_getTab
// @grant        GM_saveTab
// @grant        GM_getTabs
// @grant        GM_addValueChangeListener
// @grant        GM_removeValueChangeListener
// @grant        GM_openInTab
// @grant        GM_xmlhttpRequest
// @grant        window.close
// @grant        unsafeWindow
// @grant        GM_setClipboard
// @connect      raw.githubusercontent.com
// @connect      cdnjs.cloudflare.com
// @connect      unpkg.com
// @connect      cdn.jsdelivr.net
// @connect      consultadecep.com
// @connect      viacep.com.br
// @connect      brasilapi.com.br
// @connect      brasilcep.dev
// @connect      aplicacoes1.trt2.jus.br
// @connect      alvaraeletronico.trt2.jus.br
// @connect      siscondj.trt2.jus.br
// @connect      pje.trt2.jus.br
// @connect      sisbajud.pdpj.jus.br
// @connect      cav.receita.fazenda.gov.br
// @connect      127.0.0.1
// @connect      localhost
// ── Bibliotecas compartilhadas (PDF.js, pdf-lib, Tesseract)
// @require      https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.min.js
// @require      https://unpkg.com/pdf-lib@1.17.1/dist/pdf-lib.min.js
// @require      https://unpkg.com/tesseract.js@5.1.1/dist/tesseract.min.js
// ── PJe Actions (núcleo)
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/601d7063b646/Script/pjeactions/config_default.js?v=1.2.12
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/6e138f8c92c3/Script/pjeactions/api_engine.js?v=1.2.14
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/c60181570660/Script/pjeactions/ui_dock.js?v=1.3.0
// ── Módulo 1: PJe Tools Pro (v2.6.106)
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/core/utils.js?v=2.1.71
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/core/state.js?v=2.1.70
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/core/extrair.js?v=2.3.24
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/lista/lista.check.js?v=2.6.22
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/lista/lista.edital.js?v=2.1.70
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/lista/lista.pgto.js?v=2.1.76
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/4acd291f7eb1/Script/modules/atalhos/atalhos.js?v=2.7.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/atalhos/atalhos.worker.js?v=2.1.70
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/atalhos/trt.js?v=1.0.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/atalhos/otp.js?v=1.1.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/c60181570660/Script/ui/painel.js?v=2.3.110
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/94864ce1120b/Script/modules/infojud/infojud.js?v=2.3.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/core.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/relatorios.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/ordens.js?v=2.6.4
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/detalhes.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/minuta.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/sisbajud.js?v=2.6.6
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/sisbpje.js?v=2.6.5
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/dados.js?v=2.6.16
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/552e9bc44895/Script/modules/sisbajud/protocolos.js?v=1.3.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/879015c0933a/Script/modules/sisbajud/abrir_minutas.js?v=1.6.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/extrair.js?v=1.0.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/desbloquear.js?v=1.0.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/series.js?v=1.0.4
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/ee91b6a56e09/Script/modules/gigs/atividades.js?v=1.2.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/alvara/extracao_siscondj.js?v=2.8.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/alvara/siscon_consulta.js?v=2.1.12
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/alvara/saldo_extracao.js?v=2.1.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/carta/carta.js?v=2.1.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/simba/simba.js?v=2.1.74
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/debito/registrar_debito.js?v=2.1.71
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/argos/argos_poupa.js?v=1.6.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/argos/argos.js?v=2.3.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/Aud.data.js?v=1.1.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/Aud.core.js?v=2.3.97
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/marcar.js?v=1.3.8
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/Aud.detalhe.js?v=1.0.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/pdf/pdf.compress.js?v=2.1.0
// ── Módulo 2: Homologação de Cálculos — HCalc (v3.1.92)
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-core.js?v=3187&t=202611231715
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-pdf.js?v=3180&t=202608290040
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-prep.js?v=3190&t=202611292020
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-overlay-draft.js?v=3179&t=202608290040
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-overlay-depositos.js?v=3187&t=202611231715
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-overlay-responsabilidades.js?v=3179&t=202608290040
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-overlay-partes.js?v=3186&t=202610221600
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/calc/BASE/hcalc-overlay-decisao.js?v=3188&t=202611251650
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/c60181570660/Script/calc/BASE/hcalc-overlay.js?v=3192
// ── Módulo 3: PJe Probe (v2.3)
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/c60181570660/tools/pje_probe.user.js?v=2.3
// @run-at       document-idle
// ==/UserScript==

(function () {
    'use strict';

    window.__pjeActionsHost = true;
    window.__pjeToolsVersion = '2.6.106';

    const url = window.location.href;
    const W = (typeof unsafeWindow !== 'undefined') ? unsafeWindow : window;

    // ── SSO PJe / SISBAJUD (botões manuais de OTP) ──
    if (url.includes('sso.cloud.pje.jus.br/auth')) {
        if (window.PjeOtp && typeof window.PjeOtp.init === 'function') {
            window.PjeOtp.init();
        }
        return;
    }

    const isAud = url.includes('/aud') || (function () {
        try { return !!(window.top && window.top.location.href.includes('/aud')); } catch (e) { return false; }
    })();

    if (window.self !== window.top && !isAud) return;

    if (document.documentElement.getAttribute('data-pjeactions-boot')) return;
    document.documentElement.setAttribute('data-pjeactions-boot', '1');

    console.log('[PJeActions] v1.3.0 iniciado (módulos integrados: PJeTools v2.6.106, HCalc v3.1.92, Probe v2.3)');

    // ── AUD (pode rodar em iframe) ──
    if (isAud) {
        if (window.PJeAud && typeof window.PJeAud.init === 'function') {
            window.PJeAud.init();
        }
    }

    const isReceita = url.includes('cav.receita.fazenda.gov.br');
    const isPjeDomain = url.includes('pje.trt2.jus.br') || url.includes('pje1g.trt2.jus.br');
    const isBcb = url.includes('bcb.gov.br/saj');
    const isAlvaraEletronico = url.includes('alvaraeletronico.trt2.jus.br');

    // ── Alvará Eletrônico ──
    if (isAlvaraEletronico) {
        const tentarAlv = function (restantes) {
            if (window.PjeAlvaraSaldo && typeof window.PjeAlvaraSaldo.injetarBotao === 'function') {
                window.PjeAlvaraSaldo.injetarBotao('loader');
            } else if (restantes > 0) {
                setTimeout(() => tentarAlv(restantes - 1), 1000);
            }
        };
        tentarAlv(5);
        return;
    }

    // ── BCB (Simba) ──
    if (isBcb) {
        let etapaBcb = 'minuta';
        const aplicarRotuloBcb = (btn) => {
            if (etapaBcb === 'minuta') {
                btn.textContent = '🦁 BCB Minuta';
                btn.title = 'Parte 1: preenche a primeira página da requisição (vara até telefone)';
            } else {
                btn.textContent = '🦁 BCB Investigados';
                btn.title = 'Parte 2: preenche os investigados no diálogo "Adicionar Investigado"';
            }
        };
        const criarBotaoBcb = () => {
            if (document.getElementById('btnSimbaBcbExtratos') || !document.body) return;
            const btn = document.createElement('button');
            btn.id = 'btnSimbaBcbExtratos';
            aplicarRotuloBcb(btn);
            btn.style.cssText = 'position:fixed;bottom:20px;right:20px;z-index:999999999;' +
                'padding:10px 15px;background-color:#ff6600;color:white;border:none;' +
                'border-radius:4px;font-weight:bold;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,0.3);' +
                'font-size:14px;text-shadow:0 1px 2px rgba(0,0,0,0.3);';
            btn.onclick = async (e) => {
                e.preventDefault();
                e.stopPropagation();
                btn.disabled = true;
                btn.textContent = 'Processando...';
                if (etapaBcb === 'minuta') {
                    try { await window.executarSimbaBcbParte1?.(); }
                    catch (err) { console.error('[PJeActions BCB] Erro na minuta:', err); }
                    finally { etapaBcb = 'investigados'; aplicarRotuloBcb(btn); btn.disabled = false; }
                    return;
                }
                try { await window.executarSimbaBcbInvestigados?.(); }
                catch (err) { console.error('[PJeActions BCB] Erro nos investigados:', err); }
                finally { aplicarRotuloBcb(btn); btn.disabled = false; }
            };
            document.body.appendChild(btn);
        };
        setTimeout(criarBotaoBcb, 800);
        setInterval(criarBotaoBcb, 2000);
        return;
    }

    if (isReceita) return;
    if (!isPjeDomain) return;

    // ═══════════════════════════════════════════════════════════════════════
    // INTEGRAÇÃO SOB DEMANDA DOS 3 MÓDULOS (botão "🧩 Módulos" no PJeActions)
    // ═══════════════════════════════════════════════════════════════════════
    function alinharModulosVerticais() {
        const probeEl = document.getElementById('pje-probe-btn') || document.querySelector('[data-pje-probe-ui="1"]');
        const hcalcEl = document.getElementById('hcalc-floating-wrap');
        const painelEl = document.getElementById('pjetools-painel');

        const GAP = 8;
        let bottomAtual = 16;

        if (probeEl) {
            probeEl.style.right = '20px';
            probeEl.style.bottom = bottomAtual + 'px';
            const h = Math.ceil(probeEl.getBoundingClientRect().height || 36);
            bottomAtual += h + GAP;
        }

        if (hcalcEl) {
            hcalcEl.style.right = '20px';
            hcalcEl.style.bottom = bottomAtual + 'px';
            const h = Math.ceil(hcalcEl.getBoundingClientRect().height || 74);
            bottomAtual += h + GAP;
        }

        // Só ajusta o painel se o usuário não o arrastou manualmente (top = auto)
        if (painelEl && (!painelEl.style.top || painelEl.style.top === 'auto')) {
            painelEl.style.right = '20px';
            painelEl.style.bottom = bottomAtual + 'px';
        }
    }

    function carregarPjeTools() {
        if (!/\/processo\/\d+\/detalhe/.test(window.location.href)) return false;
        try {
            if (window.PjeMarcarAud && window.PjeMarcarAud.checarConfirmacao) {
                window.PjeMarcarAud.checarConfirmacao();
            }
            const jaTemPainel = !!document.getElementById('pjetools-painel');
            if (!jaTemPainel) {
                if (window.PJeState) {
                    window.PJeState._iniciado = true;
                }
                if (typeof window.inicializarPainel === 'function') {
                    window.inicializarPainel();
                }
                if (typeof window.initAtalhos === 'function') {
                    window.initAtalhos();
                }
                if (window.PjeAudDetalhe && typeof window.PjeAudDetalhe.iniciar === 'function') {
                    window.PjeAudDetalhe.iniciar();
                }
                window.__pjeAudFechadoManualmente = false;
                const audApi = window.PJeAud || W.PJeAud;
                if (typeof audApi?.init === 'function') {
                    audApi.init();
                }
            }
            return !!document.getElementById('pjetools-painel');
        } catch (err) {
            console.error('[PJeActions] Erro ao carregar PJeTools:', err);
            return false;
        }
    }

    function carregarHCalc() {
        if (!/\/processo\/\d+\/detalhe/.test(window.location.href)) return false;
        try {
            if (!document.getElementById('hcalc-floating-wrap') && typeof window.hcalcInitBotao === 'function') {
                window.__hcalcBotaoInitialized = false;
                window.hcalcInitBotao();
            }
            return !!document.getElementById('hcalc-floating-wrap');
        } catch (err) {
            console.error('[PJeActions] Erro ao carregar HCalc:', err);
            return false;
        }
    }

    function carregarProbe() {
        try {
            const existente = document.getElementById('pje-probe-btn') || document.querySelector('[data-pje-probe-ui="1"]');
            if (!existente && typeof window.PjeProbeInit === 'function') {
                window.PjeProbeInit();
            }
            return !!(document.getElementById('pje-probe-btn') || document.querySelector('[data-pje-probe-ui="1"]'));
        } catch (err) {
            console.error('[PJeActions] Erro ao carregar Probe:', err);
            return false;
        }
    }

    function estaCarregado() {
        const temPainel = !!document.getElementById('pjetools-painel');
        const temHcalc = !!document.getElementById('hcalc-floating-wrap');
        const temProbe = !!(document.getElementById('pje-probe-btn') || document.querySelector('[data-pje-probe-ui="1"]'));
        return temPainel || temHcalc || temProbe;
    }

    function carregarTodos() {
        const res = {
            pjetools: carregarPjeTools(),
            hcalc: carregarHCalc(),
            probe: carregarProbe(),
        };
        alinharModulosVerticais();
        requestAnimationFrame(alinharModulosVerticais);
        setTimeout(alinharModulosVerticais, 120);
        return res;
    }

    window.PjeActionsModulos = {
        carregarTodos,
        alinharModulosVerticais,
        estaCarregado,
    };

    // ═══════════════════════════════════════════════════════════════════════
    // ROTEAMENTO SPA (PJeActions + rotas auxiliares do PJeTools)
    // ═══════════════════════════════════════════════════════════════════════
    let lastPath = '';

    function rotearAuxiliaresPjeTools(currentUrl) {
        if (currentUrl.includes('/painel/global/')) {
            if (window.injetarBotaoLivresPainelGlobal) window.injetarBotaoLivresPainelGlobal();
            else if (window.initAtalhos) window.initAtalhos();
            return;
        }
        if (/\/processo\/\d+\/retificar/.test(currentUrl)) {
            window.PjeMarcarAud?.initRetificar?.();
            return;
        }
        if (currentUrl.includes('/pauta-audiencias')) {
            window.PjeMarcarAud?.initPauta?.();
            return;
        }
        if (currentUrl.includes('/comunicacoesprocessuais/minutas')) {
            if (!window.__infojudWorkerRodando) {
                window.__infojudWorkerRodando = true;
                setTimeout(() => {
                    if (W.runInfojudWorker) W.runInfojudWorker();
                    window.__infojudWorkerRodando = false;
                }, 1500);
            }
            return;
        }
        if (currentUrl.includes('/obrigacao-pagar/')) {
            setTimeout(() => {
                try {
                    if (/\/obrigacao-pagar\/\d+\/cadastro/.test(currentUrl)) {
                        window.PjeRegistrarDebito?.onCadastro();
                    } else if (/\/obrigacao-pagar\/\d+\/inclusao/.test(currentUrl)) {
                        window.PjeRegistrarDebito?.onInclusao();
                    }
                } catch (e) {}
            }, 1500);
            return;
        }
        if (currentUrl.includes('/aud')) {
            window.__pjeAudFechadoManualmente = false;
            const tentarInitAud = () => {
                const audApi = window.PJeAud || W.PJeAud;
                if (typeof audApi?.init === 'function') audApi.init();
            };
            tentarInitAud();
            setTimeout(tentarInitAud, 500);
            setTimeout(tentarInitAud, 1500);
        }
    }

    function sincronizarRota() {
        const currentUrl = window.location.href;
        const path = window.location.pathname;

        rotearAuxiliaresPjeTools(currentUrl);

        const mPec = path.match(/\/processo\/(\d+)\/comunicacoesprocessuais\/minutas/);
        if (mPec) {
            const existentePec = document.getElementById('pjeactions-dock-root');
            if (existentePec) existentePec.remove();
            if (path !== lastPath) {
                lastPath = path;
                if (window.PjeActionsApi && typeof window.PjeActionsApi.hidratarAtoAgrupadoPec === 'function') {
                    window.PjeActionsApi.hidratarAtoAgrupadoPec(mPec[1]).catch(() => {});
                }
            }
            return;
        }

        if (path === lastPath && document.getElementById('pjeactions-dock-root')) return;
        const mudouPath = path !== lastPath;
        lastPath = path;

        if (mudouPath) {
            // Ao trocar de processo/rota, limpa instâncias anteriores do PJeTools se houver
            if (window.PJeState && window.PJeState.dispose) {
                window.PJeState.dispose();
            }
            const hcalcPrev = document.getElementById('hcalc-floating-wrap');
            if (hcalcPrev) {
                hcalcPrev.remove();
                window.__hcalcBotaoInitialized = false;
            }
        }

        const existente = document.getElementById('pjeactions-dock-root');
        if (!/\/processo\/\d+\/detalhe/.test(path)) {
            if (existente) existente.remove();
            return;
        }
        if (existente) existente.remove();

        // Aguarda cabeçalho do processo montar antes de injetar o dock
        let tentativas = 0;
        const tentar = () => {
            if (++tentativas > 40) return;
            const pronto = document.querySelector('pje-cabecalho-processo, pje-cabecalho, li.tl-item-container');
            if (pronto && window.PjeActionsUI && typeof window.PjeActionsUI.montarDock === 'function') {
                window.PjeActionsUI.montarDock();
            } else {
                setTimeout(tentar, 250);
            }
        };
        tentar();
    }

    if (typeof window.monitorarSPA === 'function') {
        window.monitorarSPA(() => setTimeout(sincronizarRota, 150));
    } else {
        const origPush = history.pushState.bind(history);
        history.pushState = function (...args) {
            origPush(...args);
            setTimeout(sincronizarRota, 150);
        };
        window.addEventListener('popstate', () => setTimeout(sincronizarRota, 150));
    }

    sincronizarRota();
})();
