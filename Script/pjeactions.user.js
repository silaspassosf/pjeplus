// ==UserScript==
// @name         PJe Actions API
// @namespace    http://tampermonkey.net/
// @version      1.2.14
// @description  Ações automatizadas do PJe via API REST (substitui automação DOM do +PJe com velocidade 5-10x maior)
// @author       Silas
// @match        https://pje.trt2.jus.br/pjekz/*
// @updateURL    https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjeactions.user.js
// @downloadURL  https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjeactions.user.js
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/601d7063b646/Script/pjeactions/config_default.js?v=1.2.12
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/6e138f8c92c3/Script/pjeactions/api_engine.js?v=1.2.14
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/6e138f8c92c3/Script/pjeactions/ui_dock.js?v=1.2.14
// @run-at       document-idle
// @grant        none
// ==/UserScript==

(function () {
    'use strict';

    if (window.self !== window.top) return;
    if (document.documentElement.getAttribute('data-pjeactions-boot')) return;
    document.documentElement.setAttribute('data-pjeactions-boot', '1');

    console.log('[PJeActions] v1.2.14 iniciado');

    let lastPath = '';

    function sincronizarRota() {
        const path = window.location.pathname;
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
        lastPath = path;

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

    // Monitor SPA (ignora mudanças apenas de #hash)
    const origPush = history.pushState.bind(history);
    history.pushState = function (...args) {
        origPush(...args);
        setTimeout(sincronizarRota, 150);
    };
    window.addEventListener('popstate', () => setTimeout(sincronizarRota, 150));

    sincronizarRota();
})();
