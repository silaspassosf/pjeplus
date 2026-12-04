// ==UserScript==
// @name         PJe Tools Pro
// @namespace    http://tampermonkey.net/
// @version      2.6.114
// @description  Suite de ferramentas para PJe
// @author       Silas
// @updateURL    https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjetools.user.js
// @downloadURL  https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/pjetools.user.js
// ═══════════════════════════════════════════════════════════════════════════
//  ⚠️  REGRA OBRIGATÓRIA — LEIA ANTES DE ALTERAR QUALQUER MÓDULO
// ═══════════════════════════════════════════════════════════════════════════
//  Os módulos abaixo são carregados via @require com um sufixo ?v=X.Y.Z.
//  O Tampermonkey guarda o arquivo em cache por URL: se o conteúdo do módulo
//  mudar e o sufixo continuar igual, o navegador NUNCA baixa a versão nova e
//  a alteração simplesmente não chega ao usuário.
//
//  Portanto, ao alterar QUALQUER dependência deste userscript:
//    1. Suba o ?v= do @require daquele módulo (ex: ?v=2.6.2 -> ?v=2.6.3).
//    2. Suba também o @version AQUI no pjetools.user.js (sempre um a mais).
//    3. Commite e dê push dos DOIS arquivos: o alterado e este.
//
//  EXCEÇÃO (correção de 28/11): os módulos abaixo estão presos ao commit (SHA)
//  em vez de ?v=, porque o CDN do raw.githubusercontent.com cacheia por PATH e
//  ignorava o ?v= por alguns minutos — o Tampermonkey baixava o corpo ANTIGO
//  numa URL nova e ficava com ele para sempre. Ao alterar qualquer um destes,
//  troque o SHA da linha de @require pelo commit novo:
//    modules/atalhos/atalhos.js
//    modules/sisbajud/abrir_minutas.js
//    modules/gigs/atividades.js
//    modules/infojud/infojud.js
//
//  Commitar apenas o módulo não publica nada — o cache do Tampermonkey
//  continua servindo a versão antiga. Sempre os dois, sempre com push.
// ═══════════════════════════════════════════════════════════════════════════
// ── PJe (cobre todas as rotas com um único match)
// @match        https://pje.trt2.jus.br/aud/*
// @match        https://pje.trt2.jus.br/*
// @match        https://pje.trt2.jus.br/pjekz/*
// @match        https://pje.trt2.jus.br/primeirograu/*
// @match        https://pje.trt2.jus.br/segundograu/*
// @match        https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/*
// @match        https://simba-novo.redejt/*
// @match        https://www3.bcb.gov.br/saj/*
// @match        https://www3.bcb.gov.br/saj/requisicao-extratos-cadastro*
// ── Alvará Eletrônico (módulo saldo_extracao)
// @match        https://alvaraeletronico.trt2.jus.br/*
// ── eCarta (módulo carta — botões Últimas/Antigas com auditoria de falsos positivos)
// @match        https://aplicacoes1.trt2.jus.br/eCarta-web/*
// ── Sisbajud
// @match        https://sisbajud.cnj.jus.br/*
// @match        https://sisbajud.pdpj.jus.br/*
// ── SSO PJe / SISBAJUD (módulo otp.js)
// @match        https://sso.cloud.pje.jus.br/auth/*
// ── Único require: o loader (bumpar só ele ao adicionar módulos)
// (loader injetado inline — remove dependência externa)
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_deleteValue
// ── Módulo PjeAbas (atalhos.js): registro/foco de abas entre domínios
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
// @run-at       document-idle
// ── pdf.js no sandbox do userscript (mesma técnica do hcalc.user.js:
// a injeção dinâmica via <script> é bloqueada pelo CSP da página)
// @require      https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.min.js
// @require      https://unpkg.com/pdf-lib@1.17.1/dist/pdf-lib.min.js
// @require      https://unpkg.com/tesseract.js@5.1.1/dist/tesseract.min.js
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/core/utils.js?v=2.1.71
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/core/state.js?v=2.1.70
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/core/extrair.js?v=2.3.24
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/lista/lista.check.js?v=2.6.22
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/lista/lista.edital.js?v=2.1.70
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/lista/lista.pgto.js?v=2.1.76
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/fc0027d8fd70/Script/modules/atalhos/atalhos.js?v=2.7.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/atalhos/atalhos.worker.js?v=2.1.70
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/atalhos/trt.js?v=1.0.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/atalhos/otp.js?v=1.1.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/a1ed47d81734/Script/ui/painel.js?v=2.3.111
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/71a0a7afeeac/Script/modules/infojud/infojud.js?v=2.3.3
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/core.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/relatorios.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/ordens.js?v=2.6.4
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/detalhes.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/minuta.js?v=2.6.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/sisbajud.js?v=2.6.6
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/472a4c7a3618/Script/modules/sisbajud/sisbpje.js?v=2.6.6
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/dados.js?v=2.6.16
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/552e9bc44895/Script/modules/sisbajud/protocolos.js?v=1.3.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/879015c0933a/Script/modules/sisbajud/abrir_minutas.js?v=1.6.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/extrair.js?v=1.0.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/desbloquear.js?v=1.0.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/sisbajud/series.js?v=1.0.4
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/ee91b6a56e09/Script/modules/gigs/atividades.js?v=1.2.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/alvara/extracao_siscondj.js?v=2.8.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/alvara/siscon_consulta.js?v=2.1.12
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/alvara/saldo_extracao.js?v=2.1.2
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/carta/carta.js?v=2.1.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/simba/simba.js?v=2.1.74
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/debito/registrar_debito.js?v=2.1.71
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/argos/argos_poupa.js?v=1.6.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/819e51bfc317/Script/modules/argos/argos.js?v=2.5.0
// ── AUD modularizado: DADOS (textos jurídicos) carregados ANTES da LÓGICA;
// Aud.js original permanece no repo como fallback, mas não é mais carregado.
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/Aud.data.js?v=1.1.0
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/Aud.core.js?v=2.3.97
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/marcar.js?v=1.3.8
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/Aud/Aud.detalhe.js?v=1.0.1
// @require      https://raw.githubusercontent.com/silaspassosf/pjeplus/main/Script/modules/pdf/pdf.compress.js?v=2.1.0
// ==/UserScript==
(async function () {
    'use strict';
    window.__pjeToolsVersion = '2.6.108';
    console.log('[Loader] PJe Tools Pro v2.6.108 loaded');

    const url = window.location.href;

    // ── SSO PJe / SISBAJUD (botões manuais de OTP) ──
    if (url.includes('sso.cloud.pje.jus.br/auth')) {
        if (window.PjeOtp && typeof window.PjeOtp.init === 'function') {
            window.PjeOtp.init();
        }
        return;
    }
    const isAud = url.includes('/aud') || (function () { try { return window.top && window.top.location.href.includes('/aud'); } catch (e) { return false; } })();

    // Módulos SISB carregados via @require (git), como os demais módulos.
    // Permite execução em iframes APENAS se for ambiente AUD
    if (window.self !== window.top && !isAud) return;

    // W = window real da página (unsafeWindow quando disponível)
    const W = (typeof unsafeWindow !== 'undefined') ? unsafeWindow : window;

    // ── Módulo AUD (carregado via @require de Script/modules/Aud/Aud.js) ──
    if (isAud) {
        if (window.PJeAud && typeof window.PJeAud.init === 'function') {
            window.PJeAud.init();
        }
    }
    const isReceita = url.includes('cav.receita.fazenda.gov.br');
    const isSisbajud = url.includes('sisbajud.cnj.jus.br') || url.includes('sisbajud.pdpj.jus.br');
    const isPjeDomain = url.includes('pje.trt2.jus.br') || url.includes('pje1g.trt2.jus.br');
    // Todo o domínio /saj/ (raiz e requisicao-extratos-cadastro)
    const isBcb = url.includes('bcb.gov.br/saj');

    // (No match da Receita, content scripts já estão via @require em header)

    // ── Alvará Eletrônico (injeção do botão "Extrair saldo") ──
    // O módulo também se auto-injeta no @require; esta rota é rede de segurança
    // e fonte de diagnóstico no console (loga se o módulo carregou ou não).
    const isAlvaraEletronico = url.includes('alvaraeletronico.trt2.jus.br');
    if (isAlvaraEletronico) {
        console.log('[Loader] Alvará Eletrônico detectado:', url, '| PjeAlvaraSaldo:', typeof window.PjeAlvaraSaldo);
        const tentarAlv = function (restantes) {
            if (window.PjeAlvaraSaldo && typeof window.PjeAlvaraSaldo.injetarBotao === 'function') {
                window.PjeAlvaraSaldo.injetarBotao('loader');
            } else if (restantes > 0) {
                console.warn('[Loader] PjeAlvaraSaldo ainda indisponível — tentativas restantes:', restantes);
                setTimeout(function () { tentarAlv(restantes - 1); }, 1000);
            } else {
                console.error('[Loader] PjeAlvaraSaldo NÃO carregou — verifique o @require saldo_extracao.js no header do userscript');
            }
        };
        tentarAlv(5);
        return;
    }

    // ── Lógica BCB (terceira execução Simba) ──
    if (isBcb) {
        console.log('[Loader] Detectada URL do BCB, carregando Simba BCB...');

        // Etapa do botão: 'minuta' (Parte 1: vara → telefone) e depois
        // 'investigados' (Parte 2: diálogo "Adicionar Investigado").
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
            if (document.getElementById('btnSimbaBcbExtratos')) return;
            if (!document.body) return;
            const btn = document.createElement('button');
            btn.id = 'btnSimbaBcbExtratos';
            aplicarRotuloBcb(btn);
            btn.style.cssText = `position:fixed;bottom:20px;right:20px;z-index:999999999;
                padding:10px 15px;background-color:#ff6600;color:white;border:none;
                border-radius:4px;font-weight:bold;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,0.3);
                font-size:14px;text-shadow:0 1px 2px rgba(0,0,0,0.3);`;

            btn.onclick = async (e) => {
                e.preventDefault();
                e.stopPropagation();
                btn.disabled = true;
                btn.textContent = 'Processando...';

                if (etapaBcb === 'minuta') {
                    try {
                        await window.executarSimbaBcbParte1?.();
                    } catch (err) {
                        console.error('[Loader BCB] Erro na minuta:', err);
                    } finally {
                        // Vira "BCB Investigados" mesmo com erros pontuais na Parte 1
                        etapaBcb = 'investigados';
                        aplicarRotuloBcb(btn);
                        btn.disabled = false;
                    }
                    return;
                }

                try {
                    await window.executarSimbaBcbInvestigados?.();
                } catch (err) {
                    console.error('[Loader BCB] Erro nos investigados:', err);
                } finally {
                    aplicarRotuloBcb(btn);
                    btn.disabled = false;
                }
            };

            document.body.appendChild(btn);
            console.log('[Loader] Botão BCB criado com sucesso');
        };

        setTimeout(criarBotaoBcb, 800);
        // O SAJ navega entre /saj/ e /saj/requisicao-extratos-cadastro sem recarregar
        // o documento; recria o botão se ele sair do DOM.
        setInterval(criarBotaoBcb, 2000);
        return;
    }

    // ── Roteamento (roda depois de todos os @require carregados)
    if (isPjeDomain || isReceita) {

        // Se for Receita Federal (e-CAC), não roteamos aqui — o módulo carregado via @require
        // já executa sua Parte 2 quando a aba do e-CAC abre. Permitimos que o módulo aja.
        if (isReceita) return;
        // Dynamic loader removed: all modules must be provided via @require in the userscript header.

        // ── Monitoramento SPA global
        if (!window.__pjeToolsLoaded) {
            window.__pjeToolsLoaded = true;
            console.log('[Loader] Registrando monitor de SPA...');

            window.monitorarSPA && window.monitorarSPA(() => {
                console.log('[Loader] Navegação SPA detectada. Verificando rota...');
                setTimeout(rotear, 300);
            });
        }

        rotear();

        function rotear() {
            const currentUrl = window.location.href;
            const routeMinutas = currentUrl.includes('/comunicacoesprocessuais/minutas');
            const routeDetalhe = /\/processo\/\d+\/detalhe/.test(currentUrl);
            const routeObrigacao = currentUrl.includes('/obrigacao-pagar/');
            const routeAud = currentUrl.includes('/aud');
            const routeRetificar = /\/processo\/\d+\/retificar/.test(currentUrl);
            const routePauta = currentUrl.includes('/pauta-audiencias');
            const routePainelGlobal = currentUrl.includes('/painel/global/');

            if (routePainelGlobal) {
                if (window.injetarBotaoLivresPainelGlobal) {
                    window.injetarBotaoLivresPainelGlobal();
                } else if (window.initAtalhos) {
                    window.initAtalhos();
                }
                return;
            }

            if (routeRetificar) {
                if (window.PjeMarcarAud && window.PjeMarcarAud.initRetificar) {
                    window.PjeMarcarAud.initRetificar();
                }
                return;
            }

            if (routePauta) {
                if (window.PjeMarcarAud && window.PjeMarcarAud.initPauta) {
                    window.PjeMarcarAud.initPauta();
                }
                return;
            }

            if (routeMinutas) {
                if (window.__infojudWorkerRodando) return;
                window.__infojudWorkerRodando = true;
                console.log('[Loader] Iniciando Worker Infojud...');
                setTimeout(() => {
                    if (W.runInfojudWorker) {
                        W.runInfojudWorker();
                    }
                    window.__infojudWorkerRodando = false;
                }, 1500);
                return;
            }

            if (routeObrigacao) {
                setTimeout(() => {
                    try {
                        if (/\/obrigacao-pagar\/\d+\/cadastro/.test(currentUrl)) {
                            window.PjeRegistrarDebito?.onCadastro();
                        } else if (/\/obrigacao-pagar\/\d+\/inclusao/.test(currentUrl)) {
                            window.PjeRegistrarDebito?.onInclusao();
                        }
                    } catch (e) { }
                }, 1500);
                return;
            }

            if (routeAud) {
                console.log('[Loader] Detectado ambiente AUD:', window.location.href);
                window.__pjeAudFechadoManualmente = false;

                const tentarInitAud = () => {
                    const audApi = window.PJeAud || W.PJeAud;
                    if (typeof audApi?.init === 'function') {
                        audApi.init();
                    }
                };

                tentarInitAud();
                setTimeout(tentarInitAud, 500);
                setTimeout(tentarInitAud, 1500);
                return;
            }

            if (routeDetalhe) {
                if (window.PjeMarcarAud && window.PjeMarcarAud.checarConfirmacao) {
                    window.PjeMarcarAud.checarConfirmacao();
                }
                const pathAtual = window.location.pathname;
                if (window.PJeState && window.PJeState._iniciado && window.__pjeToolsLastDetalhePath === pathAtual) {
                    return;
                }
                window.__pjeToolsLastDetalhePath = pathAtual;
                window.PJeState && window.PJeState.dispose && window.PJeState.dispose();
                bootDetalhe();
                return;
            }
        }

        function bootDetalhe() {
            if (!/\/processo\/\d+\/detalhe/.test(window.location.href)) {
                return;
            }
            // FIX: módulos registrados via @require expõem suas funções no sandbox `window`,
            // portanto chamamos `window.*` aqui em vez de `W` (unsafeWindow).
            if (!window.PJeState) {
                console.warn('[Loader] bootDetalhe: window.PJeState ainda não existe! Módulo state.js carregou?');
                return;
            }
            if (window.PJeState._iniciado) {
                console.log('[Loader] bootDetalhe: já inicializado anteriormente (PJeState._iniciado=true).');
                return;
            }
            window.PJeState._iniciado = true;
            console.log('[Loader] Inicializando painel e atalhos. inicializarPainel existe?', typeof window.inicializarPainel, '| initAtalhos existe?', typeof window.initAtalhos);
            window.inicializarPainel && window.inicializarPainel();
            window.initAtalhos && window.initAtalhos();
            // Marcador do dia da semana da audiência: módulo próprio, porque o
            // Aud.core.js só roda em /aud. Aqui estamos em /detalhe.
            if (window.PjeAudDetalhe && typeof window.PjeAudDetalhe.iniciar === 'function') {
                window.PjeAudDetalhe.iniciar();
            }
            window.__pjeAudFechadoManualmente = false;
            const audApi = window.PJeAud || W.PJeAud;
            if (typeof audApi?.init === 'function') {
                audApi.init();
            }
        }
    }
})();