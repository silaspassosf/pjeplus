// ==UserScript==
// @name         PJe Actions API
// @namespace    http://tampermonkey.net/
// @version      1.3.67
// @description  Ações automatizadas do PJe via API REST + integração sob demanda de PJeTools, HCalc e PJe Probe
// @author       Silas
// @updateURL    https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjeactions.user.js
// @downloadURL  https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjeactions.user.js
// @match        *://*.jus.br/*
// @match        *://*.receita.fazenda.gov.br/*
// @match        *://*.acesso.gov.br/*
// @match        https://simba-novo.redejt/*
// @match        https://www3.bcb.gov.br/saj/*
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
// @connect      jus.br
// @connect      receita.fazenda.gov.br
// @connect      raw.githubusercontent.com
// @connect      cdnjs.cloudflare.com
// @connect      unpkg.com
// @connect      cdn.jsdelivr.net
// @connect      viacep.com.br
// @connect      brasilapi.com.br
// @connect      consultadecep.com
// @connect      brasilcep.dev
// @connect      localhost
// @connect      127.0.0.1
// @require      https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.min.js
// @require      https://unpkg.com/pdf-lib@1.17.1/dist/pdf-lib.min.js
// @require      https://unpkg.com/tesseract.js@5.1.1/dist/tesseract.min.js
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/3b159100123e/Script/pjeactions/modulos_bundle.js?v=1.3.67
// @run-at       document-idle
// ==/UserScript==

(function () {
    'use strict';

    window.__pjeActionsHost = true;
    window.__pjeToolsVersion = '2.6.108';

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

    console.log('[PJeActions] v1.3.67 iniciado (bundle único: PJeTools v2.6.108, HCalc v3.1.94, Robô PJe + Petição + F1, Probe v2.3)');

    // ── AUD (pode rodar em iframe) ──
    if (isAud) {
        if (window.PJeAud && typeof window.PJeAud.init === 'function') {
            window.PJeAud.init();
        }
    }

    const isReceita = url.includes('cav.receita.fazenda.gov.br');
    const isPjeDomain = url.includes('pje.trt2.jus.br') || url.includes('pje1g.trt2.jus.br');
    const isBcb = url.includes('bcb.gov.br/saj');
    const isAlvaraEletronico = url.includes('alvaraeletronico.trt2.jus.br') || url.includes('siscondj.trt');
    const isSif = url.includes('.jus.br/sif') || window.location.pathname.toLowerCase().startsWith('/sif');

    // ── Alvará Eletrônico (SISCONDJ) ──
    if (isAlvaraEletronico) {
        const tentarAlv = function (restantes) {
            if (window.PjeAlvaraSaldo && typeof window.PjeAlvaraSaldo.injetarBotao === 'function') {
                window.PjeAlvaraSaldo.injetarBotao('loader');
            }
            if (window.Alv?.dockSiscondj?.iniciarPainelSiscondj) {
                window.Alv.dockSiscondj.iniciarPainelSiscondj();
            }
            if (restantes > 0) {
                setTimeout(() => tentarAlv(restantes - 1), 1000);
            }
        };
        tentarAlv(5);
        return;
    }

    // ── Alvará Eletrônico (SIF / CEF) ──
    if (isSif) {
        const tentarSif = function (restantes) {
            if (window.Alv?.dockSiscondj?.iniciarPainelSiscondj) {
                window.Alv.dockSiscondj.iniciarPainelSiscondj();
            }
            if (restantes > 0 && !document.getElementById('pje-alvara-siscondj-dock')) {
                setTimeout(() => tentarSif(restantes - 1), 800);
            }
        };
        tentarSif(10);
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
        const probeEl = document.getElementById('pje-probe-wrap') || document.getElementById('pje-probe-btn') || document.querySelector('[data-pje-probe-ui="1"]');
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

    function garantirBasePjeTools() {
        if (!/\/processo\/\d+\/detalhe/.test(window.location.href)) return false;
        try {
            if (window.PjeMarcarAud && window.PjeMarcarAud.checarConfirmacao) {
                window.PjeMarcarAud.checarConfirmacao();
            }
            if (window.PJeState && !window.PJeState._iniciado) {
                window.PJeState._iniciado = true;
                if (typeof window.initAtalhos === 'function') window.initAtalhos();
                if (window.PjeAudDetalhe && typeof window.PjeAudDetalhe.iniciar === 'function') window.PjeAudDetalhe.iniciar();
                window.__pjeAudFechadoManualmente = false;
                const audApi = window.PJeAud || W.PJeAud;
                if (typeof audApi?.init === 'function') audApi.init();
            }
            return true;
        } catch (err) {
            console.error('[PJeActions] Erro em garantirBasePjeTools:', err);
            return false;
        }
    }

    function carregarPjeTools() {
        if (!/\/processo\/\d+\/detalhe/.test(window.location.href)) return false;
        try {
            garantirBasePjeTools();
            if (!document.getElementById('pjetools-painel') && typeof window.inicializarPainel === 'function') {
                window.inicializarPainel();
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
        garantirBasePjeTools,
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
            // Ao trocar de processo/rota, limpa cache compartilhado e instâncias anteriores
            try { window.PjeActionsApi?.invalidarCacheTimeline?.(); } catch (_) {}
            try { if (typeof window.invalidarCacheTimeline === 'function') window.invalidarCacheTimeline(); } catch (_) {}
            try { window.PjeRobo?.resetarExecucaoAuto?.(); } catch (_) {}
            if (window.PJeState && window.PJeState.dispose) {
                window.PJeState.dispose();
            }
            const hcalcPrev = document.getElementById('hcalc-floating-wrap');
            if (hcalcPrev) {
                hcalcPrev.remove();
                window.__hcalcBotaoInitialized = false;
            }
            const hcalcOvPrev = document.getElementById('homologacao-overlay');
            if (hcalcOvPrev) {
                hcalcOvPrev.remove();
                window.__hcalcOverlayInitialized = false;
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
                if (window.PjeRobo && typeof window.PjeRobo.executarRegrasAoAbrir === 'function') {
                    const mProc = path.match(/\/processo\/(\d+)\/detalhe/);
                    if (mProc) {
                        setTimeout(() => {
                            window.PjeRobo.executarRegrasAoAbrir(mProc[1]).catch(err =>
                                console.error('[PJeActions] Erro no Robô PJe automático:', err)
                            );
                        }, 600);
                    }
                }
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

    window.PjePesquisaF1?.init?.();
    sincronizarRota();
})();
