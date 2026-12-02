// ==UserScript==
// @name         PJeTools Argos
// @namespace    http://tampermonkey.net/
// @description  Botão Argos na lista check: abre "Nova Pesquisa" no ARGOS preenchida a partir do processo PJe (polo ativo, polo passivo e valor da execução via API)
// @author       Silas
// ==/UserScript==
'use strict';

(function () {
    const KEY = 'pjetools_argos_dados';
    const FLAG_CPF_KEY = 'pjetools_argos_tem_cpf';
    const FLUXO_KEY = 'pjetools_argos_fluxo';

    // ── Primitivas (fallback caso core/utils.js não tenha carregado) ──────
    const sleep = window.sleep || (ms => new Promise(r => setTimeout(r, ms)));
    const showToast = window.showToast || function (texto, cor, dur) {
        console.log('[Argos]', texto);
    };
    const waitElementVisible = window.waitElementVisible || (async function (sel, timeout) {
        timeout = timeout || 8000;
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const el = document.querySelector(sel);
            if (el) return el;
            await sleep(100);
        }
        return null;
    });
    const normalize = window.normalizeText || function (s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase().trim();
    };
    const parseMoney = window.parseMoney || function (s) {
        if (!s) return 0;
        const n = parseFloat(String(s).replace(/R\$\s*/g, '').replace(/\./g, '').replace(',', '.').trim());
        return Number.isFinite(n) ? n : 0;
    };

    // ── Persistência entre reloads (checkpoint) ────────────────────────────
    // O F5 derruba a instância do userscript; o estado precisa ser salvo ANTES
    // do reload e retomado na próxima execução. Usa GM (Tampermonkey) com
    // fallback em sessionStorage.
    function _gmSet(key, val) {
        const s = (typeof val === 'string') ? val : JSON.stringify(val);
        try { if (typeof GM_setValue === 'function') { GM_setValue(key, s); return; } } catch (e) { /* ignore */ }
        try { sessionStorage.setItem(key, s); } catch (e2) { /* ignore */ }
    }
    function _gmGet(key) {
        let raw = null;
        try { if (typeof GM_getValue === 'function') raw = GM_getValue(key, null); } catch (e) { /* ignore */ }
        if (raw === null || raw === undefined) {
            try { raw = sessionStorage.getItem(key); } catch (e2) { /* ignore */ }
        }
        if (raw === null || raw === undefined) return null;
        if (typeof raw === 'object') return raw;
        try { return JSON.parse(raw); } catch (e) { return raw; }
    }
    function _gmDel(key) {
        try { if (typeof GM_deleteValue === 'function') { GM_deleteValue(key); return; } } catch (e) { /* ignore */ }
        try { sessionStorage.removeItem(key); } catch (e2) { /* ignore */ }
    }

    // ── API helpers (mesmo padrão do hcalc-prep) ───────────────────────────
    function _xsrf() {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith('xsrf-token='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }
    function _headers() {
        const h = { 'Accept': 'application/json', 'Content-Type': 'application/json', 'X-Grau-Instancia': '1' };
        const x = _xsrf();
        if (x) h['X-XSRF-TOKEN'] = x;
        return h;
    }
    function _idProcesso() {
        const m = window.location.pathname.match(/\/processo\/(\d+)/);
        return m ? m[1] : null;
    }
    async function _getJson(url) {
        const r = await fetch(url, { method: 'GET', credentials: 'include', headers: _headers() });
        if (!r.ok) throw new Error('HTTP ' + r.status + ': ' + url);
        return r.json();
    }

    // Número do processo no padrão CNJ (nnnnnnn-nn.nnnn.5.02.nnnn) — do título ou do DOM
    function _numeroProcesso() {
        const re = /\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}/;
        let m = document.title.match(re);
        if (m) return m[0];
        const el = document.querySelector('.texto-numero-processo');
        if (el) {
            m = (el.textContent || '').match(re);
            if (m) return m[0];
        }
        return null;
    }

    // Polo ativo + passivo via /partes (mesmo endpoint do hcalc-prep)
    async function _fetchPartes() {
        const id = _idProcesso();
        if (!id) return { ativo: [], passivo: [] };
        const raw = await _getJson(window.location.origin + '/pje-comum-api/api/processos/id/' + id + '/partes');
        const shape = function (lista) {
            return (lista || []).map(function (p) {
                return { nome: (p.nome || '').trim(), documento: (p.documento || '').trim() };
            });
        };
        return { ativo: shape(raw.ATIVO), passivo: shape(raw.PASSIVO), outros: shape(raw.TERCEIROS) };
    }

    function _valorParaNumero(v) {
        if (v === null || v === undefined) return 0;
        if (typeof v === 'number') return Number.isFinite(v) ? v : 0;
        const s = String(v).trim().replace(/R\$\s*/g, '');
        if (!s) return 0;
        // ponto como decimal (ex.: "241561.65") sem vírgula -> número direto
        if (!s.includes(',') && /^\d+(\.\d+)?$/.test(s)) return parseFloat(s) || 0;
        // senão, formatação pt-BR (ex.: "241.561,65")
        return parseMoney(s);
    }

    // Fetch igual ao ApiWrapper do maispje (APIS/): SÓ Content-Type, sem X-XSRF-TOKEN/X-Grau-Instancia.
    async function _getValorDetalhado(url) {
        try {
            const r = await fetch(url, { method: 'GET', headers: { 'Content-Type': 'application/json' } });
            const txt = await r.text();
            console.log('[Argos] API status', r.status, url, '→', (txt || '').slice(0, 500));
            if (!r.ok) return null;
            try { return JSON.parse(txt); } catch (e) { console.warn('[Argos] resposta não-JSON:', (txt || '').slice(0, 200)); return null; }
        } catch (e) {
            console.warn('[Argos] fetch exceção:', e.message, url);
            return null;
        }
    }

    async function _obterValorExecucao() {
        const id = _idProcesso();
        if (!id) return null;

        // 1) GIGS — valor da execução (mesmo endpoint do maispje)
        const dados = await _getValorDetalhado(window.location.origin + '/pje-gigs-api/api/execucao/processo/' + id);
        const vGigs = dados && (dados.valor ?? dados.valorExecucao ?? dados.total);
        console.log('[Argos] valor da execução (GIGS):', vGigs, '| data:', dados && dados.data);
        const nGigs = _valorParaNumero(vGigs);
        if (nGigs > 0) return nGigs;

        // 2) PJeCalc — últimos cálculos (MESMOS params do ApiWrapper calculosProcesso do APIS/)
        const qs = new URLSearchParams({
            idProcesso: id,
            pagina: '1',
            tamanhoPagina: '10',
            ordenacaoCrescente: 'true',
            mostrarCalculosHomologados: 'true',
            incluirCalculosHomologados: 'true'
        });
        const calc = await _getValorDetalhado(window.location.origin + '/pje-comum-api/api/calculos/processo?' + qs.toString());
        const resultado = calc && Array.isArray(calc.resultado) ? calc.resultado : [];
        if (resultado.length) {
            let ultimo = resultado[0];
            let maior = new Date(1900, 1, 1).getTime();
            for (const c of resultado) {
                const dt = new Date(c.dataHoraImportacao).getTime();
                if (Number.isFinite(dt) && dt > maior) { maior = dt; ultimo = c; }
            }
            const v = ultimo && (ultimo.total ?? ultimo.valor ?? ultimo.valorExecucao);
            console.log('[Argos] valor (fallback PJeCalc):', v);
            const n = _valorParaNumero(v);
            if (n > 0) return n;
        } else {
            console.warn('[Argos] PJeCalc sem resultado (resultado vazio)');
        }
        return null;
    }

    // ── Helpers de interação (SPA Angular) ─────────────────────────────────

    // Clica no primeiro elemento de `tag` cujo texto normalizado contém `textoNorm`
    async function _clicarTexto(tag, textoNorm, timeout) {
        timeout = timeout || 10000;
        const alvo = normalize(textoNorm);
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const els = Array.from(document.querySelectorAll(tag));
            const el = els.find(e => normalize(e.textContent).includes(alvo));
            if (el) {
                try { el.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
                el.click();
                return true;
            }
            await sleep(150);
        }
        return false;
    }

    // Espera robusta por elemento via MutationObserver (evento, sem polling fixo):
    // resolve no instante em que o seletor aparece (mesmo padrão do esperarElemento
    // do maispje). Retorna o elemento ou null no timeout.
    async function _esperarElemento(seletor, timeout) {
        timeout = timeout || 20000;
        const existe = document.querySelector(seletor);
        if (existe) return existe;
        return new Promise(function (resolve) {
            let obs = null;
            const raiz = document.body || document.documentElement;
            function ver() {
                const e = document.querySelector(seletor);
                if (e) { if (obs) obs.disconnect(); resolve(e); return true; }
                return false;
            }
            if (ver()) return;
            obs = new MutationObserver(function () { ver(); });
            obs.observe(raiz, { childList: true, subtree: true });
            setTimeout(function () { if (obs) obs.disconnect(); resolve(null); }, timeout);
        });
    }

    // Versão rápida do _clicarTexto para elementos OPCIONAIS (ex.: "+ mais
    // recente"): tenta poucas vezes e retorna logo se não existir, sem esperar
    // o timeout todo.
    async function _clicarTextoRapido(tag, textoNorm, tentativas) {
        tentativas = tentativas || 4;
        const alvo = normalize(textoNorm);
        for (let i = 0; i < tentativas; i++) {
            const els = Array.from(document.querySelectorAll(tag));
            const el = els.find(e => normalize(e.textContent).includes(alvo));
            if (el) {
                try { el.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
                el.click();
                return true;
            }
            await sleep(120);
        }
        return false;
    }

    // Digita dígito por dígito (máscara de moeda processa) — "digitado, não colado"
    async function _digitarMoeda(input, digitos) {
        const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        input.focus();
        await sleep(80);
        set.call(input, '');
        input.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'deleteContentBackward' }));
        await sleep(40);
        for (const ch of digitos) {
            input.dispatchEvent(new KeyboardEvent('keydown', { key: ch, bubbles: true, cancelable: true }));
            input.dispatchEvent(new KeyboardEvent('keypress', { key: ch, bubbles: true, cancelable: true, charCode: ch.charCodeAt(0) }));
            input.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: ch }));
            input.dispatchEvent(new KeyboardEvent('keyup', { key: ch, bubbles: true }));
            await sleep(30);
        }
        input.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function _tipoDoc(doc) {
        const d = String(doc || '').replace(/\D/g, '');
        if (d.length === 11) return 'CPF';
        if (d.length === 14) return 'CNPJ';
        return null;
    }

    // ── Fluxo no ARGOS ─────────────────────────────────────────────────────

    // Aguarda o dropdown do autocomplete e devolve a mat-option do POLO ATIVO
    async function _aguardarOpcaoAtivo(ativo, timeout) {
        timeout = timeout || 8000;
        const alvoNome = normalize(ativo.nome);
        const alvoDoc = String(ativo.documento || '').replace(/\D/g, '');
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const opts = Array.from(document.querySelectorAll('mat-option'));
            let opt = opts.find(function (o) {
                const t = normalize(o.textContent); // normalizeText devolve MAIÚSCULAS
                if (!t.includes('POLO ATIVO')) return false;
                return (alvoDoc && t.includes(alvoDoc)) || (alvoNome && t.includes(alvoNome));
            });
            if (!opt) opt = opts.find(o => normalize(o.textContent).includes('POLO ATIVO'));
            if (opt) {
                try { opt.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
                return opt;
            }
            await sleep(150);
        }
        console.warn('[Argos] opção do polo ativo não encontrada. mat-options no DOM:', Array.from(document.querySelectorAll('mat-option')).map(function (o) {
            return normalize(o.textContent).slice(0, 60);
        }));
        return null;
    }

    // Clique robusto numa mat-option (Angular Material registra mousedown/click)
    function _clicarOpcao(opt) {
        try { opt.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
        // NÃO usar `view: window`: no sandbox do Tampermonkey isso lança
        // "MouseEvent constructor: 'view' member ... does not implement interface Window",
        // abortando o try antes de chegar no opt.click().
        const evOpts = { bubbles: true, cancelable: true };
        try {
            opt.dispatchEvent(new MouseEvent('mousedown', evOpts));
            opt.dispatchEvent(new MouseEvent('mouseup', evOpts));
            opt.dispatchEvent(new MouseEvent('click', evOpts));
        } catch (e) {
            console.warn('[Argos] falha ao disparar MouseEvent:', e.message);
        }
        try {
            if (typeof opt.click === 'function') opt.click();
        } catch (e) {
            console.warn('[Argos] falha no opt.click():', e.message);
        }
    }

    // Confirma que o campo foi preenchido com o polo ativo após o clique
    async function _confirmarPoloAtivoPreenchido(input, ativo, timeout) {
        timeout = timeout || 6000;
        const alvoNome = normalize(ativo.nome);
        const alvoDoc = String(ativo.documento || '').replace(/\D/g, '');
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const valor = normalize(input.value || '');
            if (valor && ((alvoDoc && valor.includes(alvoDoc)) || (alvoNome && valor.includes(alvoNome)))) {
                console.log('[Argos] campo polo ativo preenchido:', input.value);
                return true;
            }
            await sleep(150);
        }
        console.warn('[Argos] polo ativo NÃO confirmado no campo. Valor atual:', input.value);
        return false;
    }

    // Decisão pura de seleção de executados (testável):
    //  - considera APENAS linhas do polo PASSIVO (ATIVO e TERCEIROS são
    //    sempre ignorados — nunca marcados e fora da regra CPF/CNPJ);
    //  - entre as PASSIVO, marca o grupo líder do MESMO tipo de documento
    //    (CNPJ/CPF) — cobre os 3 casos pedidos:
    //      * só CNPJ           -> marca todos;
    //      * começa com CPF    -> marca só os CPF (líder);
    //      * CNPJ, CPF, CNPJ   -> marca só os primeiros CNPJ.
    // Retorna as linhas que devem ser marcadas.
    function _decidirSelecaoExecutados(linhas) {
        const executados = (linhas || []).filter(function (l) {
            return normalize(l.polo).includes('PASSIVO');
        });
        const tipados = executados.map(function (l) {
            return { l, tipo: _tipoDoc(l.doc) };
        }).filter(x => x.tipo);
        if (!tipados.length) return [];
        const primeiroTipo = tipados[0].tipo;
        const selecionados = [];
        for (const t of tipados) {
            if (t.tipo !== primeiroTipo) break;
            selecionados.push(t.l);
        }
        return selecionados;
    }

    // Seleção de executados: se o usuário escolheu partes específicas no diálogo
    // (dados.docsAlvo), marca exatamente essas linhas; senão usa _decidirSelecaoExecutados.
    async function _selecionarExecutados(timeout, dados) {
        timeout = timeout || 12000;
        const tab = await waitElementVisible(
            '.executados app-tabela-executados table, mat-dialog-container table',
            timeout
        );
        if (!tab) {
            showToast('Argos: tabela de executados não encontrada', '#dc3545', 5000);
            return;
        }
        // Linhas: data-cy^="executado-" (padrão) ou cdk-row com coluna Polo
        const rows = Array.from(tab.querySelectorAll('tr[data-cy^="executado-"], tr.cdk-row')).filter(function (row) {
            const poloEl = row.querySelector('td.mat-column-polo label') || row.querySelectorAll('td')[3];
            return !!poloEl;
        });
        const linhas = rows.map(function (row) {
            const docEl = row.querySelector('td.mat-column-documento label') || row.querySelectorAll('td')[1];
            const nomeEl = row.querySelector('td.mat-column-nome label') || row.querySelectorAll('td')[2];
            const poloEl = row.querySelector('td.mat-column-polo label') || row.querySelectorAll('td')[3];
            const cbInput = row.querySelector('input[type="checkbox"]');
            return {
                row,
                cbInput,
                doc: docEl ? docEl.textContent.trim() : '',
                nome: nomeEl ? nomeEl.textContent.trim() : '',
                polo: normalize(poloEl ? poloEl.textContent : ''),
            };
        });
        console.log('[Argos] linhas de executados lidas:', linhas.length);

        let selecionados;
        if (dados && Array.isArray(dados.docsAlvo) && dados.docsAlvo.length > 0) {
            const alvoSet = new Set(dados.docsAlvo.map(d => String(d || '').replace(/\D/g, '')).filter(Boolean));
            selecionados = linhas.filter(l => alvoSet.has(String(l.doc || '').replace(/\D/g, '')));
            console.log('[Argos] seleção guiada pelo diálogo de partes:', selecionados.length, 'de', alvoSet.size);
        } else {
            selecionados = _decidirSelecaoExecutados(linhas);
        }
        if (!selecionados.length) {
            showToast('Argos: nenhum executado com CPF/CNPJ na tabela', '#dc3545', 5000);
            return;
        }
        let marcados = 0;
        for (const l of selecionados) {
            // Clique no input nativo (#checkbox-N-input, confirmado por probe)
            const cb = l.cbInput;
            if (cb) {
                if (cb.checked) continue;
                try { cb.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
                cb.click();
                marcados++;
                await sleep(120);
                continue;
            }
            // fallback: clicar no mat-checkbox
            const mcb = l.row.querySelector('mat-checkbox');
            if (!mcb) continue;
            const inp = mcb.querySelector('input[type="checkbox"]');
            if (inp && inp.checked) continue;
            try { mcb.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
            mcb.click();
            marcados++;
            await sleep(120);
        }

        // Flag p/ a próxima página: ao menos um CPF entre os executados selecionados
        const temCpf = selecionados.some(function (l) { return _tipoDoc(l.doc) === 'CPF'; });
        try { sessionStorage.setItem(FLAG_CPF_KEY, temCpf ? '1' : '0'); } catch (e) { /* ignore */ }
        if (window.PjeArgos) window.PjeArgos.temCpf = temCpf;
        console.log('[Argos] selecionouCpf =', temCpf, '| selecionados:', selecionados.map(function (l) {
            return l.nome + ' (' + (_tipoDoc(l.doc) || '?') + ')';
        }));

        showToast('Argos: ' + marcados + ' executado(s) selecionado(s)', marcados ? '#28a745' : '#dc3545', 4000);
    }

    // Marca um mat-checkbox por texto do label dentro de um escopo (seletor CSS).
    // Usado nos convênios, na dialog de finalização e na dialog de visibilidade/sigilo.
    async function _marcarCheckboxPorLabel(scopeSel, nome, timeout) {
        timeout = timeout || 10000;
        const alvo = normalize(nome);
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const escopo = document.querySelector(scopeSel);
            if (escopo) {
                const cb = Array.from(escopo.querySelectorAll('mat-checkbox'))
                    .find(function (el) {
                        const lbl = el.querySelector('.mat-checkbox-label');
                        const txt = normalize(lbl ? lbl.textContent : '');
                        return txt.includes(alvo);
                    });
                if (cb) {
                    const input = cb.querySelector('input[type="checkbox"]');
                    if (input) {
                        if (input.checked) return true;
                        try { input.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ }
                        input.click();
                        await sleep(250);
                        return !!input.checked;
                    }
                }
            }
            await sleep(150);
        }
        return false;
    }

    // Marca um convênio na dialog "Convênios" (SISBAJUD, RENAJUD, CNIB, SERASAJUD,
    // ARISP, INFOJUD e sub-opções DIRPF, DECRED, DOI, DIMOB). Ordem importa: o
    // INFOJUD deve ser marcado por último, pois revela as sub-opções.
    async function _marcarConvenio(nome, timeout) {
        return _marcarCheckboxPorLabel('app-escolher-convenios, .convenios', nome, timeout);
    }

    async function executarFluxoArgos(dados) {
        console.log('[Argos] fluxo iniciado — dados:', JSON.stringify(dados));
        showToast('Argos: iniciando fluxo de "Nova Pesquisa"...', '#6f42c1', 3000);

        // 1. "Ordens em cumprimento"
        if (!(await _clicarTexto('mat-panel-title', 'ordens em cumprimento', 20000))) {
            console.warn('[Argos] painel "Ordens em cumprimento" não encontrado');
            showToast('Argos: painel "Ordens em cumprimento" não encontrado', '#dc3545', 5000);
            return;
        }
        console.log('[Argos] painel "Ordens em cumprimento" clicado');
        await sleep(700); // deixa o painel expandir

        // 2. "Nova ordem"
        if (!(await _clicarTexto('button', 'nova ordem', 15000))) {
            console.warn('[Argos] botão "Nova ordem" não encontrado');
            showToast('Argos: botão "Nova ordem" não encontrado', '#dc3545', 5000);
            return;
        }
        console.log('[Argos] botão "Nova ordem" clicado');
        await sleep(900); // deixa o diálogo abrir

        // 3. Diálogo "Nova Pesquisa" (mat-dialog-container confirmado por probe)
        const h = await waitElementVisible(
            'mat-dialog-container[role="dialog"], h1.titulo-nova-ordem',
            12000
        );
        if (!h) {
            console.warn('[Argos] diálogo "Nova Pesquisa" não abriu');
            showToast('Argos: diálogo "Nova Pesquisa" não abriu', '#dc3545', 5000);
            return;
        }
        console.log('[Argos] diálogo "Nova Pesquisa" aberto');
        await sleep(500);

        // 4. Valor da execução (apenas números, digitado)
        if (dados.valor && dados.valor > 0) {
            const inValor = await waitElementVisible(
                'input[data-cy="input-valor-execucao"], input[aria-label="Digite o valor da execução"]',
                8000
            );
            if (inValor) {
                const centavos = String(Math.round(dados.valor * 100));
                console.log('[Argos] digitando valor da execução:', dados.valor, '→ dígitos:', centavos);
                await _digitarMoeda(inValor, centavos);
                console.log('[Argos] valor digitado — campo agora:', JSON.stringify(inValor.value));
            } else {
                console.warn('[Argos] input de valor da execução não encontrado');
            }
        } else {
            console.warn('[Argos] valor da execução não detectado (dados.valor =', dados.valor, ')');
            showToast('Argos: valor da execução não detectado — preencher manualmente', '#ff9800', 4000);
        }

        // 5. Selecionar o POLO ATIVO: clicar no campo abre o dropdown (sem digitar);
        //    clicar na linha (Polo ATIVO) e CONFIRMAR que o campo foi preenchido
        let poloAtivoOk = false;
        const ativo = dados.ativo && dados.ativo[0];
        if (ativo) {
            const inDoc = await waitElementVisible('input[aria-label="Digite o documento ou o nome"], input[data-placeholder="Digite o documento ou o nome"]', 8000);
            if (inDoc) {
                for (let tentativa = 0; tentativa < 2 && !poloAtivoOk; tentativa++) {
                    inDoc.click();
                    console.log('[Argos] campo "documento ou nome" clicado (tentativa ' + (tentativa + 1) + ')');
                    const opt = await _aguardarOpcaoAtivo(ativo, 8000);
                    if (opt) {
                        console.log('[Argos] opção do polo ativo encontrada:', opt.textContent.trim().slice(0, 80));
                        _clicarOpcao(opt);
                        poloAtivoOk = await _confirmarPoloAtivoPreenchido(inDoc, ativo, 6000);
                        console.log('[Argos] polo ativo confirmado?', poloAtivoOk);
                    } else {
                        console.warn('[Argos] opção do polo ativo não encontrada no dropdown (tentativa ' + (tentativa + 1) + ')');
                        showToast('Argos: opção do polo ativo não encontrada no dropdown', '#ff9800', 4000);
                        break;
                    }
                }
                if (!poloAtivoOk) {
                    showToast('Argos: não foi possível confirmar o polo ativo no campo', '#dc3545', 5000);
                }
            } else {
                console.warn('[Argos] campo "documento ou nome" não encontrado');
            }
        } else {
            console.warn('[Argos] polo ativo não identificado (dados.ativo =', JSON.stringify(dados.ativo), ')');
            showToast('Argos: polo ativo não identificado', '#ff9800', 4000);
        }

        // 6. Selecionar executados — só após confirmar o polo ativo preenchido
        if (poloAtivoOk) {
            console.log('[Argos] iniciando seleção de executados');
            await _selecionarExecutados(12000, dados);
        } else {
            console.warn('[Argos] executados NÃO selecionados (polo ativo não confirmado)');
        }

        // 7. Aguardar o clique manual em "Prosseguir" e o carregar da dialog de
        //    convênios (mat-stepper passo 1 -> app-escolher-convenios)
        console.log('[Argos] aguardando clique manual em "Prosseguir"...');
        showToast('Argos: clique em "Prosseguir" para continuar', '#6f42c1', 6000);
        const convenios = await waitElementVisible('app-escolher-convenios, .convenios', 60000);
        if (!convenios) {
            console.warn('[Argos] dialog de convênios não carregou');
            showToast('Argos: dialog de convênios não carregou', '#dc3545', 5000);
            return;
        }
        console.log('[Argos] dialog de convênios carregada');
        await sleep(500);

        // 8. Marcar convênios conforme a regra (flag cpf), excluindo os que já
        //    possuem pesquisa reaproveitável válida (Art. 131 CNC) pelo Poupa:
        const temCpf = window.PjeArgos && window.PjeArgos.temCpfSelecionado
            ? window.PjeArgos.temCpfSelecionado()
            : false;
        const ordemBase = temCpf
            ? ['SISBAJUD', 'RENAJUD', 'CNIB', 'SERASAJUD', 'ARISP', 'INFOJUD', 'DIRPF', 'DECRED', 'DOI', 'DIMOB']
            : ['SISBAJUD', 'RENAJUD', 'CNIB', 'SERASAJUD', 'ARISP', 'INFOJUD', 'DECRED', 'DOI', 'DIMOB'];
        const excluidosSet = new Set((dados && Array.isArray(dados.conveniosExcluidos) ? dados.conveniosExcluidos : [])
            .map(n => normalize(n)));
        const ordem = ordemBase.filter(nome => !excluidosSet.has(normalize(nome)));
        if (excluidosSet.size) {
            console.log('[Argos] convênios EXCLUÍDOS por já existirem no Poupa (Art. 131):', Array.from(excluidosSet).join(', '));
            showToast('Poupa: excluindo já válidas — ' + Array.from(excluidosSet).join(', '), '#0d9488', 5000);
        }
        console.log('[Argos] marcando convênios (flag cpf=' + temCpf + '):', ordem.join(', '));
        let marcados = 0;
        for (const nome of ordem) {
            if (await _marcarConvenio(nome, 10000)) {
                marcados++;
                await sleep(250);
            } else {
                console.warn('[Argos] convênio não marcado:', nome);
            }
        }
        showToast('Argos: ' + marcados + ' convênio(s) marcado(s)', marcados ? '#28a745' : '#dc3545', 4000);
        console.log('[Argos] fluxo de convênios concluído');

        // 9. Aguardar clique manual em "Encaminhar ordem de pesquisa" e a dialog
        //    "Finalizar expedição de ordem de pesquisa(s)"
        console.log('[Argos] aguardando clique manual em "Encaminhar ordem de pesquisa"...');
        showToast('Argos: clique em "Encaminhar ordem de pesquisa" para continuar', '#6f42c1', 6000);
        const confirma = await waitElementVisible('app-confirmacao-criacao-ordem, .paragrafo-detalhamento', 60000);
        if (!confirma) {
            console.warn('[Argos] dialog de confirmação da ordem não abriu');
            showToast('Argos: dialog de confirmação da ordem não abriu', '#dc3545', 5000);
            return;
        }
        console.log('[Argos] dialog "Finalizar expedição de ordem de pesquisa(s)" aberta');
        await sleep(500);

        // 9.1 Marcar "Atribuir sigilo aos documentos juntados" (mat-checkbox-27 no probe)
        const sigiloOk = await _marcarCheckboxPorLabel('app-confirmacao-criacao-ordem', 'Atribuir sigilo aos documentos juntados', 8000);
        console.log('[Argos] "Atribuir sigilo aos documentos juntados" marcado?', sigiloOk);

        // 9.2 Confirmar
        if (!(await _clicarTexto('button', 'confirmar', 10000))) {
            console.warn('[Argos] botão "Confirmar" não encontrado');
            showToast('Argos: botão "Confirmar" não encontrado', '#dc3545', 5000);
            return;
        }
        console.log('[Argos] "Confirmar" clicado');

        // 9.3 Aguardar snackbar de sucesso e fechar
        const snack = await _aguardarElementoPorTexto('simple-snack-bar', 'ordem de pesquisa(s) criada com sucesso', 20000);
        if (snack) {
            const fechar = snack.querySelector('.mat-simple-snackbar-action button, button');
            if (fechar) fechar.click();
            console.log('[Argos] snackbar de sucesso reconhecida — fechando');
            await sleep(600);
        } else {
            console.warn('[Argos] snackbar de sucesso não apareceu');
        }

        // 9.4 Fechar a aba ARGOS (a finalização no /detalhe segue via window.closed)
        console.log('[Argos] fluxo concluído — fechando aba ARGOS');
        try { window.close(); } catch (e) { console.warn('[Argos] falha ao fechar aba:', e.message); }
    }

    // Prompt nativo para o usuário informar o valor da execução quando a API
    // não detectar. Funciona no sandbox do Tampermonkey (window.prompt).
    function _promptValor() {
        try {
            if (typeof window.prompt === 'function') {
                return window.prompt('Informar valor sem virgula ou ponto', '');
            }
            if (typeof unsafeWindow !== 'undefined' && unsafeWindow.prompt) {
                return unsafeWindow.prompt('Informar valor sem virgula ou ponto', '');
            }
        } catch (e) {
            console.warn('[Argos] prompt indisponível:', e);
        }
        return null;
    }

    // Aguarda (sem clicar) um elemento cujo texto normalizado contém textoNorm
    async function _aguardarElementoPorTexto(tag, textoNorm, timeout) {
        timeout = timeout || 10000;
        const alvo = normalize(textoNorm);
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const els = Array.from(document.querySelectorAll(tag));
            const el = els.find(e => normalize(e.textContent).includes(alvo));
            if (el) return el;
            await sleep(150);
        }
        return null;
    }

    // Aguarda a aba ARGOS (aberta via window.open) ser fechada pelo fluxo
    async function _aguardarAbaFechar(win, timeout) {
        timeout = timeout || 15 * 60 * 1000;
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            try {
                if (!win || win.closed) return true;
            } catch (e) { return true; }
            await sleep(1000);
        }
        return false;
    }

    // ── Finalização no /detalhe 100% API (sem F5 e sem cliques DOM) ─────────
    async function _atribuirVisibilidadePoloApi(idProc, idDoc, polo) {
        polo = polo || 'ATIVO';
        if (window.PjeActionsApi && typeof window.PjeActionsApi.atribuirVisibilidadePolo === 'function') {
            await window.PjeActionsApi.atribuirVisibilidadePolo(idProc, [idDoc], polo);
            return true;
        }
        const partes = await _getJson(window.location.origin + '/pje-comum-api/api/processos/id/' + idProc + '/partes');
        const lista = (partes && partes[String(polo).toUpperCase()]) || [];
        const pessoas = new Set();
        for (const p of lista) {
            if (p.idPessoa || p.id) pessoas.add(Number(p.idPessoa || p.id));
            for (const rep of (p.representantes || [])) {
                if (rep.idPessoa || rep.id) pessoas.add(Number(rep.idPessoa || rep.id));
            }
        }
        if (!pessoas.size) return false;
        const payload = Array.from(pessoas).map(idPessoa => ({
            terceiro: false,
            visibilidade: true,
            idPessoa,
            idDocumento: Number(idDoc),
        }));
        const url = window.location.origin + '/pje-comum-api/api/processos/id/' + idProc +
            '/documentos/0/sigilo/0/visibilidadesigilo?apenasPessoaComParteENaoParte=true&armazenarHistorico=true';
        const r = await fetch(url, {
            method: 'POST',
            credentials: 'include',
            headers: _headers(),
            body: JSON.stringify(payload),
        });
        if (!r.ok) throw new Error('HTTP ' + r.status + ' ao atribuir visibilidade de sigilo');
        return true;
    }

    async function _obterDocumentoMaisRecenteApi(idProc) {
        let tl = null;
        if (window.PjeActionsApi && typeof window.PjeActionsApi.getTimelineCacheada === 'function') {
            tl = await window.PjeActionsApi.getTimelineCacheada(idProc, { forcar: true });
        } else {
            const qs = new URLSearchParams({
                somenteDocumentosAssinados: 'false',
                buscarMovimentos: 'false',
                buscarDocumentos: 'true',
            });
            tl = await _getJson(window.location.origin + '/pje-comum-api/api/processos/id/' + idProc + '/timeline?' + qs.toString());
        }
        const lista = Array.isArray(tl) ? tl : [];
        return lista.find(d => d && (d.id || d.idDocumento)) || null;
    }

    // Limpa atividades GIGS cuja descrição contenha ARGOS ou convênio(s) via API REST.
    async function _limparGigsArgos(idProcParam) {
        const idProc = idProcParam || _idProcesso();
        if (!idProc) {
            showToast('Argos: ID do processo não encontrado para limpar GIGS', '#dc3545', 3500);
            return 0;
        }
        let removidas = 0;
        try {
            const atividades = await _getJson(window.location.origin + '/pje-gigs-api/api/atividade/processo/' + idProc);
            const lista = Array.isArray(atividades) ? atividades : [];
            const alvos = lista.filter(a => {
                if (!a || !a.id) return false;
                const desc = String(a.descricao || a.observacao || '').trim().toLowerCase();
                return desc.includes('argos') || desc.includes('convênio') || desc.includes('convenio');
            });
            await Promise.all(alvos.map(async a => {
                try {
                    const r = await fetch(window.location.origin + '/pje-gigs-api/api/atividade/' + a.id, {
                        method: 'DELETE',
                        credentials: 'include',
                        headers: _headers(),
                    });
                    if (r.ok) removidas++;
                } catch (e) {
                    console.warn('[Argos] erro ao excluir atividade GIGS', a.id, e.message);
                }
            }));
            console.log('[Argos] GIGS limpeza API concluída — removidas:', removidas);
            if (removidas > 0) {
                showToast('Argos: ' + removidas + ' atividade(s) GIGS removida(s) via API', '#28a745', 3500);
            }
        } catch (e) {
            console.warn('[Argos] GIGS limpeza API erro:', e.message);
        }
        return removidas;
    }

    // Finalização 100% API no /detalhe após o fechamento da aba ARGOS (sem F5):
    // 1) busca o documento mais recente na timeline, 2) atribui visibilidade de
    // sigilo ao polo ativo via API, 3) remove GIGS ARGOS/convênios via API,
    // 4) atualiza timeline/GIGS parcialmente na tela.
    async function _finalizarDetalheViaApi(idProc) {
        console.log('[Argos] finalização API no /detalhe iniciada (processo ' + idProc + ')');
        showToast('Argos: finalizando via API (sigilo + GIGS)...', '#6f42c1', 4000);
        let visOk = false;
        let docMaisRecente = null;
        try {
            // Breve espera para o backend do PJe concluir a juntada da certidão/ordem do Argos
            await sleep(1200);
            docMaisRecente = await _obterDocumentoMaisRecenteApi(idProc);
            const idDoc = docMaisRecente && (docMaisRecente.id || docMaisRecente.idDocumento);
            if (idDoc) {
                visOk = await _atribuirVisibilidadePoloApi(idProc, idDoc, 'ATIVO');
                console.log('[Argos] visibilidade polo ATIVO aplicada via API no doc', idDoc, '→', visOk);
            } else {
                console.warn('[Argos] nenhum documento encontrado na timeline para aplicar sigilo');
            }
        } catch (e) {
            console.warn('[Argos] falha ao aplicar visibilidade via API:', e.message);
        }

        const removidas = await _limparGigsArgos(idProc);

        try {
            window.PjeActionsApi?.invalidarCacheTimeline?.(idProc);
            await window.PjeActionsApi?.atualizarDomParcial?.(['timeline', 'gigs'], idProc);
        } catch (_) {}

        _gmDel(FLUXO_KEY);
        const resumo = `Argos finalizado via API (${visOk ? 'sigilo OK' : 'sigilo não aplicado'} · ${removidas} GIGS removido(s))`;
        console.log('[Argos]', resumo);
        showToast(resumo, '#28a745', 4500);
        return { ok: true, visOk, idDoc: docMaisRecente ? (docMaisRecente.id || docMaisRecente.idDocumento) : null, removidas };
    }

    // ── Configuração do POST de expedição direta no /pje-argos-api ──────────
    // PENDENTE PROBE (ver docs/PROBES_API_PENDENTES.md §2.E):
    // Capturar com PJe Probe o POST disparado ao clicar em "Confirmar" na dialog
    // "Finalizar expedição de ordem de pesquisa(s)" no /argos e preencher aqui.
    const ARGOS_EXPEDIR_API = {
        endpoint: null, // ex.: '/pje-argos-api/api/ordens-pesquisa'
        method: 'POST',
        buildPayload: null,
    };

    const CONVENIOS_FALLBACK = [
        { id: 1, sigla: 'SISBAJUD', nome: 'SISBAJUD' },
        { id: 2, sigla: 'RENAJUD', nome: 'RENAJUD' },
        { id: 3, sigla: 'INFOJUD', nome: 'INFOJUD' },
        { id: 4, sigla: 'ARISP', nome: 'ARISP' },
        { id: 5, sigla: 'SNIPER', nome: 'SNIPER' },
        { id: 6, sigla: 'CNIB', nome: 'CNIB' },
        { id: 7, sigla: 'SERASAJUD', nome: 'SERASAJUD' },
        { id: 8, sigla: 'CENSEC', nome: 'CENSEC' },
        { id: 9, sigla: 'CCS', nome: 'CCS' },
    ];

    async function _carregarConveniosApi() {
        try {
            if (window.PjeArgosPoupa && typeof window.PjeArgosPoupa.buscarConvenios === 'function') {
                const res = await window.PjeArgosPoupa.buscarConvenios();
                if (res && Array.isArray(res.lista) && res.lista.length) return res.lista;
            }
            const data = await _getJson(window.location.origin + '/pje-argos-api/api/convenios');
            if (Array.isArray(data) && data.length) return data;
        } catch (e) {
            console.warn('[Argos] fallback lista de convênios:', e.message);
        }
        return CONVENIOS_FALLBACK;
    }

    async function _expedirOrdemArgosApi(req) {
        if (!ARGOS_EXPEDIR_API.endpoint || typeof ARGOS_EXPEDIR_API.buildPayload !== 'function') {
            const err = new Error('PROBE_PENDENTE');
            err.code = 'PROBE_PENDENTE';
            throw err;
        }
        const payload = ARGOS_EXPEDIR_API.buildPayload(req);
        const url = ARGOS_EXPEDIR_API.endpoint.startsWith('http')
            ? ARGOS_EXPEDIR_API.endpoint
            : (window.location.origin + ARGOS_EXPEDIR_API.endpoint);
        const r = await fetch(url, {
            method: ARGOS_EXPEDIR_API.method || 'POST',
            credentials: 'include',
            headers: _headers(),
            body: JSON.stringify(payload),
        });
        if (!r.ok) {
            const txt = await r.text().catch(() => '');
            throw new Error('HTTP ' + r.status + (txt ? ' — ' + txt.slice(0, 140) : ''));
        }
        try { return await r.json(); } catch (_) { return { ok: true }; }
    }

    function _fmtMoedaBr(n) {
        if (!n || !Number.isFinite(Number(n))) return '';
        return Number(n).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function _fmtDocBr(doc) {
        const d = String(doc || '').replace(/\D/g, '');
        if (d.length === 11) return d.replace(/(\d{3})(\d{3})(\d{3})(\d{2})/, '$1.$2.$3-$4');
        if (d.length === 14) return d.replace(/(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})/, '$1.$2.$3/$4-$5');
        return d || 'sem doc';
    }

    async function _abrirModalRevisaoArgos(dados) {
        const convenios = await _carregarConveniosApi();
        const excluidosSet = new Set((dados.conveniosExcluidos || []).map(c => normalize(c)));
        const docsAlvoSet = new Set((dados.docsAlvo || []).map(d => String(d).replace(/\D/g, '')));
        const partesAlvo = (dados.poloAlvo === 'ATIVO' ? dados.ativo : dados.passivo) || [];
        const executados = docsAlvoSet.size
            ? partesAlvo.filter(p => docsAlvoSet.has(String(p.documento || '').replace(/\D/g, '')))
            : partesAlvo;
        const temCpf = executados.some(p => String(p.documento || '').replace(/\D/g, '').length === 11);

        return new Promise(resolve => {
            const prev = document.getElementById('pjetools-argos-revisao-modal');
            if (prev) prev.remove();

            const overlay = document.createElement('div');
            overlay.id = 'pjetools-argos-revisao-modal';
            overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.62);' +
                'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

            const dlg = document.createElement('div');
            dlg.style.cssText = 'width:580px;max-width:95vw;max-height:90vh;background:#fff;border-radius:12px;' +
                'box-shadow:0 24px 60px rgba(0,0,0,.45);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';

            const hdr = document.createElement('div');
            hdr.style.cssText = 'padding:12px 16px;background:#4c1d95;color:#fff;display:flex;align-items:center;justify-content:space-between;';
            const tit = document.createElement('div');
            tit.textContent = `⚖️ Argos Nova — Revisão (${dados.numero})`;
            tit.style.cssText = 'font:700 14px system-ui;';
            const btnX = document.createElement('button');
            btnX.type = 'button';
            btnX.textContent = '✕';
            btnX.style.cssText = 'background:transparent;border:none;color:#e9d5ff;font-size:16px;cursor:pointer;padding:2px 6px;';
            hdr.append(tit, btnX);

            const body = document.createElement('div');
            body.style.cssText = 'padding:14px 16px;overflow-y:auto;display:flex;flex-direction:column;gap:11px;font-size:12.5px;';

            // Aviso status Probe
            if (!ARGOS_EXPEDIR_API.endpoint) {
                const av = document.createElement('div');
                av.id = 'argos-revisao-aviso-probe';
                av.style.cssText = 'padding:8px 10px;border-radius:7px;background:#fffbeb;border:1px solid #fcd34d;color:#92400e;font-size:11.5px;line-height:1.4;';
                av.innerHTML = '<strong>⚠️ Envio direto 100% API pendente de Probe:</strong> falta capturar 1 vez com o PJe Probe o <code>POST</code> final de "Confirmar" no /argos. Use <strong>"↗️ Abrir no /argos"</strong> abaixo para expedir hoje (a finalização no /detalhe já é 100% API sem F5).';
                body.appendChild(av);
            }

            // Polo ativo + Valor
            const rowTop = document.createElement('div');
            rowTop.style.cssText = 'display:grid;grid-template-columns:1.3fr 1fr;gap:10px;';

            const boxAtivo = document.createElement('div');
            const lblAtivo = document.createElement('label');
            lblAtivo.textContent = 'Polo Ativo (Exequente)';
            lblAtivo.style.cssText = 'display:block;font:700 11px system-ui;color:#475569;margin-bottom:3px;';
            const selAtivo = document.createElement('select');
            selAtivo.id = 'argos-rev-ativo';
            selAtivo.style.cssText = 'width:100%;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;background:#fff;';
            (dados.ativo || []).forEach((a, idx) => {
                const o = document.createElement('option');
                o.value = String(idx);
                o.textContent = `${a.nome} (${_fmtDocBr(a.documento)})`;
                selAtivo.appendChild(o);
            });
            boxAtivo.append(lblAtivo, selAtivo);

            const boxValor = document.createElement('div');
            const lblValor = document.createElement('label');
            lblValor.textContent = 'Valor da Execução (R$)';
            lblValor.style.cssText = 'display:block;font:700 11px system-ui;color:#475569;margin-bottom:3px;';
            const inpValor = document.createElement('input');
            inpValor.id = 'argos-rev-valor';
            inpValor.type = 'text';
            inpValor.placeholder = 'Ex.: 25.400,00';
            inpValor.value = _fmtMoedaBr(dados.valor);
            inpValor.style.cssText = 'width:100%;box-sizing:border-box;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;';
            boxValor.append(lblValor, inpValor);
            rowTop.append(boxAtivo, boxValor);
            body.appendChild(rowTop);

            // Partes alvo
            const boxPartes = document.createElement('div');
            boxPartes.style.cssText = 'padding:8px 10px;border-radius:7px;background:#f8fafc;border:1px solid #e2e8f0;';
            const titP = document.createElement('div');
            titP.textContent = `Partes alvo (${executados.length} — Polo ${dados.poloAlvo || 'PASSIVO'})`;
            titP.style.cssText = 'font:700 11px system-ui;color:#334155;margin-bottom:4px;';
            const listP = document.createElement('div');
            listP.style.cssText = 'display:flex;flex-wrap:wrap;gap:5px;';
            executados.forEach(p => {
                const chip = document.createElement('span');
                chip.textContent = `${p.nome} · ${_fmtDocBr(p.documento)}`;
                chip.style.cssText = 'padding:3px 7px;border-radius:999px;background:#ede9fe;color:#5b21b6;font:600 11px system-ui;';
                listP.appendChild(chip);
            });
            boxPartes.append(titP, listP);
            body.appendChild(boxPartes);

            // Convênios
            const boxConv = document.createElement('div');
            boxConv.style.cssText = 'padding:8px 10px;border-radius:7px;background:#f8fafc;border:1px solid #e2e8f0;';
            const titC = document.createElement('div');
            titC.textContent = 'Convênios para expedição';
            titC.style.cssText = 'font:700 11px system-ui;color:#334155;margin-bottom:6px;';
            const gridC = document.createElement('div');
            gridC.style.cssText = 'display:grid;grid-template-columns:repeat(3,1fr);gap:6px;';

            const convChecks = [];
            convenios.forEach(c => {
                const nomeConv = String(c.sigla || c.nome || c.descricao || '').trim();
                if (!nomeConv) return;
                const normC = normalize(nomeConv);
                const cobertoPoupa = excluidosSet.has(normC);
                const padraoMarcado = !cobertoPoupa && (
                    normC.includes('SISBAJUD') || normC.includes('RENAJUD') ||
                    normC.includes('INFOJUD') || normC.includes('ARISP') ||
                    (temCpf && normC.includes('SNIPER'))
                );
                const lbl = document.createElement('label');
                lbl.style.cssText = `display:flex;align-items:center;gap:6px;padding:5px 7px;border-radius:6px;cursor:pointer;` +
                    `border:1px solid ${cobertoPoupa ? '#99f6e4' : '#cbd5e1'};background:${cobertoPoupa ? '#f0fdfa' : '#fff'};font-size:11.5px;`;
                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.checked = padraoMarcado;
                cb.dataset.convId = String(c.id || '');
                cb.dataset.convNome = nomeConv;
                const sp = document.createElement('span');
                sp.textContent = nomeConv;
                sp.style.cssText = 'font-weight:600;flex:1;';
                lbl.append(cb, sp);
                if (cobertoPoupa) {
                    const bg = document.createElement('span');
                    bg.textContent = '✓ Poupa';
                    bg.style.cssText = 'font:700 9.5px system-ui;color:#0f766e;';
                    lbl.appendChild(bg);
                }
                gridC.appendChild(lbl);
                convChecks.push(cb);
            });
            boxConv.append(titC, gridC);
            body.appendChild(boxConv);

            // Opções pós-expedição
            const boxOpts = document.createElement('div');
            boxOpts.style.cssText = 'display:flex;flex-direction:column;gap:5px;padding:4px 2px;';
            const mkChkOpt = (id, label, checked) => {
                const l = document.createElement('label');
                l.style.cssText = 'display:flex;align-items:center;gap:6px;font:600 12px system-ui;color:#334155;cursor:pointer;';
                const c = document.createElement('input');
                c.id = id;
                c.type = 'checkbox';
                c.checked = checked;
                l.append(c, document.createTextNode(label));
                return { l, c };
            };
            const optSigilo = mkChkOpt('argos-rev-sigilo', 'Atribuir sigilo aos documentos juntados (visível ao Polo Ativo)', true);
            const optGigs = mkChkOpt('argos-rev-gigs', 'Limpar atividades GIGS (Argos / convênios) via API após expedir', true);
            boxOpts.append(optSigilo.l, optGigs.l);
            body.appendChild(boxOpts);

            // Rodapé
            const ftr = document.createElement('div');
            ftr.style.cssText = 'padding:10px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;';
            const btnCanc = document.createElement('button');
            btnCanc.type = 'button';
            btnCanc.textContent = 'Cancelar';
            btnCanc.style.cssText = 'padding:7px 13px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';

            const rightBtns = document.createElement('div');
            rightBtns.style.cssText = 'display:flex;gap:8px;';

            const btnClassico = document.createElement('button');
            btnClassico.id = 'argos-rev-btn-classico';
            btnClassico.type = 'button';
            btnClassico.textContent = '↗️ Abrir no /argos';
            btnClassico.style.cssText = 'padding:7px 13px;border:1px solid #c4b5fd;border-radius:7px;background:#f5f3ff;color:#5b21b6;font:700 12px system-ui;cursor:pointer;';

            const btnApi = document.createElement('button');
            btnApi.id = 'argos-rev-btn-api';
            btnApi.type = 'button';
            btnApi.textContent = ARGOS_EXPEDIR_API.endpoint ? '🚀 Confirmar e Expedir (API)' : '🚀 Expedir via API (falta Probe)';
            btnApi.style.cssText = `padding:7px 14px;border:none;border-radius:7px;background:${ARGOS_EXPEDIR_API.endpoint ? '#6f42c1' : '#94a3b8'};color:#fff;font:700 12px system-ui;cursor:pointer;`;

            rightBtns.append(btnClassico, btnApi);
            ftr.append(btnCanc, rightBtns);

            function coletarEscolha(modo) {
                const idxAtivo = Number(selAtivo.value) || 0;
                const convSelecionados = convChecks.filter(c => c.checked).map(c => ({
                    id: c.dataset.convId ? Number(c.dataset.convId) : null,
                    nome: c.dataset.convNome,
                }));
                const convExcluidosAtual = convChecks.filter(c => !c.checked).map(c => c.dataset.convNome);
                return {
                    modo,
                    ativoEscolhido: (dados.ativo || [])[idxAtivo] || null,
                    valor: _valorParaNumero(inpValor.value),
                    executados,
                    conveniosSelecionados: convSelecionados,
                    conveniosExcluidos: convExcluidosAtual,
                    sigilo: optSigilo.c.checked,
                    limparGigs: optGigs.c.checked,
                };
            }

            function fechar(res) {
                document.removeEventListener('keydown', onKey);
                overlay.remove();
                resolve(res);
            }
            function onKey(e) { if (e.key === 'Escape') fechar(null); }
            document.addEventListener('keydown', onKey);
            btnX.onclick = () => fechar(null);
            btnCanc.onclick = () => fechar(null);
            overlay.addEventListener('click', e => { if (e.target === overlay) fechar(null); });
            btnClassico.onclick = () => fechar(coletarEscolha('classico'));
            btnApi.onclick = () => {
                if (!ARGOS_EXPEDIR_API.endpoint) {
                    showToast('Argos API: falta capturar o POST final de "Confirmar" no /argos com o PJe Probe (use "Abrir no /argos").', '#b45309', 5000);
                    return;
                }
                fechar(coletarEscolha('api'));
            };

            dlg.append(hdr, body, ftr);
            overlay.appendChild(dlg);
            document.body.appendChild(overlay);
        });
    }

    // ── Botão (na página /detalhe) ─────────────────────────────────────────
    window.executarArgos = async function () {
        try {
            // reseta flag de execução anterior (a próxima página re-definirá)
            try { sessionStorage.removeItem(FLAG_CPF_KEY); } catch (e) { /* ignore */ }
            const numero = _numeroProcesso();
            if (!numero) {
                showToast('Argos: número do processo não encontrado nesta página', '#dc3545', 4000);
                return;
            }
            console.log('[Argos] processo:', numero);
            const partes = await _fetchPartes();
            console.log('[Argos] partes via API:', JSON.stringify(partes));

            // Diálogo de seleção de partes (compartilhado com Poupa; exclusão mútua entre polos)
            let docsAlvo = null;
            let poloAlvo = 'PASSIVO';
            let conveniosExcluidos = [];
            if (window.PjeArgosPoupa && typeof window.PjeArgosPoupa.abrirDialogoPartes === 'function') {
                const escolha = await window.PjeArgosPoupa.abrirDialogoPartes(partes, 'Argos Nova — Selecionar Partes');
                if (!escolha) {
                    console.log('[Argos] fluxo Nova cancelado no diálogo de partes');
                    return;
                }
                poloAlvo = escolha.poloSelecionado;
                docsAlvo = escolha.selecionadas.map(p => String(p.documento || '').replace(/\D/g, '')).filter(Boolean);
                const temCpfAlvo = docsAlvo.some(d => d.length === 11);

                // Consulta automática do Poupa antes de abrir a Nova ordem para excluir pesquisas já válidas
                if (docsAlvo.length && typeof window.PjeArgosPoupa.consultarPorDocumentos === 'function') {
                    showToast('Argos Nova: verificando pesquisas reaproveitáveis no Poupa...', '#6f42c1', 8000);
                    try {
                        const relPoupa = await window.PjeArgosPoupa.consultarPorDocumentos(numero, docsAlvo);
                        const elegiveis = (relPoupa && relPoupa.reaproveitaveis && relPoupa.reaproveitaveis.elegiveisArt131) || [];
                        conveniosExcluidos = window.PjeArgosPoupa.calcularConveniosExcluidos(docsAlvo, elegiveis, temCpfAlvo);
                        console.log('[Argos] Poupa pré-checagem — elegíveis:', elegiveis.length, '| excluídos da Nova:', conveniosExcluidos);
                        if (conveniosExcluidos.length) {
                            showToast('Poupa: ' + elegiveis.length + ' válida(s) — excluindo ' + conveniosExcluidos.join(', '), '#0d9488', 5000);
                        } else if (elegiveis.length) {
                            showToast('Poupa: ' + elegiveis.length + ' pesquisa(s) válida(s) parcial(is) encontrada(s)', '#0d9488', 4000);
                        }
                    } catch (errPoupa) {
                        console.warn('[Argos] pré-checagem Poupa falhou (seguindo sem exclusões):', errPoupa);
                    }
                }
            }

            const valor = await _obterValorExecucao();
            const valorInicial = (valor && valor > 0) ? valor : null;

            // Modal próprio de revisão no /detalhe (pré-preenchido via API)
            const revisao = await _abrirModalRevisaoArgos({
                numero,
                valor: valorInicial,
                ativo: partes.ativo,
                passivo: partes.passivo,
                docsAlvo,
                poloAlvo,
                conveniosExcluidos,
            });
            if (!revisao) {
                console.log('[Argos] revisão cancelada pelo usuário');
                return;
            }

            const idProcAtual = _idProcesso();

            // Caminho 100% API (ativo assim que o Probe do POST final for preenchido em ARGOS_EXPEDIR_API)
            if (revisao.modo === 'api') {
                showToast('Argos: expedindo ordem via API...', '#6f42c1', 4000);
                await _expedirOrdemArgosApi({ numero, idProcesso: idProcAtual, ...revisao });
                if (idProcAtual) {
                    await _finalizarDetalheViaApi(idProcAtual);
                }
                return;
            }

            // Fallback clássico: abre /argos preenchido com os dados revisados e finaliza no /detalhe via API
            const dados = {
                numero,
                valor: revisao.valor || valorInicial,
                ativo: revisao.ativoEscolhido ? [revisao.ativoEscolhido] : partes.ativo,
                passivo: partes.passivo,
                docsAlvo,
                poloAlvo,
                conveniosExcluidos: revisao.conveniosExcluidos,
            };
            try { sessionStorage.setItem(KEY, JSON.stringify(dados)); } catch (e) { console.warn('[Argos] sessionStorage indisponível:', e); }
            const url = window.location.origin + '/argos/home-servidor/processos/' + numero;
            console.log('[Argos] abrindo:', url);
            const win = window.open(url, '_blank');
            if (!win) {
                console.warn('[Argos] popup bloqueado?');
                showToast('Argos: popup bloqueado — permita popups para pje.trt2.jus.br', '#dc3545', 5000);
                return;
            }

            // Aguarda a aba ARGOS concluir o fluxo e fechar; então finaliza no /detalhe 100% via API (sem F5).
            await _aguardarAbaFechar(win, 15 * 60 * 1000);
            if (idProcAtual) {
                await _finalizarDetalheViaApi(idProcAtual);
            }
        } catch (e) {
            console.error('[Argos] erro ao obter dados:', e);
            showToast('Argos: erro ao obter dados — ' + e.message, '#dc3545', 5000);
        }
    };

    window.limparGigsArgos = _limparGigsArgos;

    // API pública do módulo
    window.PjeArgos = {
        executar: window.executarArgos,
        fluxo: executarFluxoArgos,
        abrirModalRevisao: _abrirModalRevisaoArgos,
        expedirApiConfig: ARGOS_EXPEDIR_API,
        finalizarViaApi: _finalizarDetalheViaApi,
        _decidirSelecao: _decidirSelecaoExecutados, // helper de teste/debug
        temCpfSelecionado: function () {
            try { return sessionStorage.getItem(FLAG_CPF_KEY) === '1'; } catch (e) { return false; }
        },
        limparGigs: _limparGigsArgos,
    };

    // ── Boot: na página /argos, executa o fluxo se houver dados pendentes ──
    async function _boot() {
        if (/\/processo\/\d+\/detalhe/.test(window.location.href)) {
            _gmDel(FLUXO_KEY);
            return;
        }
        if (!/\/argos\//.test(window.location.href)) return;
        let raw = null;
        try { raw = sessionStorage.getItem(KEY); } catch (e) { /* ignore */ }
        if (!raw) { console.log('[Argos] página /argos sem dados pendentes'); return; }
        try { sessionStorage.removeItem(KEY); } catch (e) { /* ignore */ }
        let dados;
        try { dados = JSON.parse(raw); } catch (e) { console.error('[Argos] dados inválidos no sessionStorage'); return; }
        console.log('[Argos] dados recebidos na página /argos:', dados);
        await waitElementVisible('mat-panel-title, .mat-expansion-panel', 20000);
        await executarFluxoArgos(dados);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { _boot(); });
    } else {
        _boot();
    }
})();
