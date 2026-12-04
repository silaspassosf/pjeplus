(function () {
    'use strict';
    const HCALC_DEBUG = true;
    const dbg = (...args) => { if (HCALC_DEBUG) console.log('[hcalc]', ...args); };
    const warn = (...args) => console.warn('[hcalc]', ...args);
    const err = (...args) => console.error('[hcalc]', ...args);
    // Proxies para dependencias de hcalc-core.js e hcalc-pdf.js
    const normalizarNomeParaComparacao = n => window.normalizarNomeParaComparacao(n);
    const carregarPDFJSSeNecessario = () => window.carregarPDFJSSeNecessario();
    const processarPlanilhaPDF = (...a) => window.processarPlanilhaPDF(...a);
    const executarPrep = (...a) => window.executarPrep(...a);
    const destacarElementoNaTimeline = (...a) => window.destacarElementoNaTimeline(...a);
    const encontrarItemTimeline = (href) => window.encontrarItemTimeline && window.encontrarItemTimeline(href);
    const expandirAnexos = (item) => window.expandirAnexos && window.expandirAnexos(item);
    const overlayDraftApi = window.hcalcOverlayDraft;
    // Função pública para forçar limpeza de rascunho/estado e permitir carregar nova planilha
    window.hcalcForceClearAndLoadNew = function () {
        try {
            const m = window.location.pathname.match(/processo\/([^/]+)/i);
            const pid = m ? m[1] : null;
            if (pid) {
                const key = `hcalc-overlay-draft:${pid}`;
                localStorage.removeItem(key);
                dbg('[hcalc] removed draft key', key);
            } else {
                Object.keys(localStorage).filter(k => k.startsWith('hcalc-overlay-draft:')).forEach(k => {
                    localStorage.removeItem(k);
                    dbg('[hcalc] removed draft key (no pid)', k);
                });
            }
        } catch (e) { dbg('[hcalc] force clear localStorage failed', e); }

        try {
            if (window.hcalcState) {
                if (typeof window.hcalcState.resetPrep === 'function') {
                    window.hcalcState.resetPrep();
                } else {
                    window.hcalcState = {};
                }
            } else {
                window.hcalcState = {};
            }
            dbg('[hcalc] window.hcalcState cleared');
        } catch (e) { dbg('[hcalc] clearing window.hcalcState failed', e); }

        try { if (typeof window.hcalcDispose === 'function') { window.hcalcDispose(); dbg('[hcalc] called hcalcDispose()'); } } catch (e) { dbg('[hcalc] dispose call failed', e); }

        try { document.querySelectorAll('.hcalc-overlay, [data-hcalc-root], #hcalc-overlay, #homologacao-overlay').forEach(el => el.remove()); } catch (e) { /* ignore */ }
        try { document.querySelectorAll('input[type=file]').forEach(f => { try { f.value = ''; } catch (e) { } }); } catch (e) { /* ignore */ }

        if (typeof window.hcalcInitBotao === 'function') {
            try { window.hcalcInitBotao(); dbg('[hcalc] hcalcInitBotao() re-called'); } catch (e) { dbg('[hcalc] hcalcInitBotao call failed', e); }
        } else {
            dbg('[hcalc] hcalcInitBotao not available to re-init button');
        }
    };
    // ==========================================
    function initializeBotao() {
        if (window.__hcalcBotaoInitialized) {
            dbg('initializeBotao ignorado: botão já inicializado.');
            return;
        }
        dbg('initializeBotao iniciado (FASE A - leve).');
        window.__hcalcBotaoInitialized = true;

        // CSS mínimo — apenas o botão (~200 bytes)
        if (!document.getElementById('hcalc-btn-style')) {
            const s = document.createElement('style');
            s.id = 'hcalc-btn-style';
            s.innerText = `
        #hcalc-floating-wrap {
            position: fixed; bottom: 60px; right: 20px; z-index: 99999;
            display: flex; flex-direction: column; gap: 6px; align-items: stretch;
        }
        #btn-abrir-homologacao {
            background: #00509e; color: white; border: none; border-radius: 6px;
            padding: 10px 18px; font-size: 13px; font-weight: bold; cursor: pointer;
            box-shadow: 0 3px 5px rgba(0,0,0,0.3); width: 100%;
        }
        #btn-abrir-homologacao:hover { background: #003d7a; }`;
            document.head.appendChild(s);
        }

        // Injeta container + botão + input file (sem overlay)
        document.body.insertAdjacentHTML(
            'beforeend',
            `
            <div id="hcalc-floating-wrap">
                <button id="btn-abrir-homologacao" type="button">
                    \uD83E\uDDEE Homologação de Cálculos
                </button>
                <div id="hcalc-uid-row" style="display:flex;gap:4px;margin-top:6px;">
                    <input id="input-planilha-uid" type="text" placeholder="UID da planilha"
                        style="flex:1;font-size:11px;padding:4px 6px;border:1px solid #ccc;border-radius:4px;min-width:0;"
                        title="Cole aqui o idUnicoDocumento da planilha (documentoId da URL)">
                    <button id="btn-planilha-uid" type="button"
                        style="font-size:11px;padding:4px 8px;border:none;border-radius:4px;background:#374151;color:#fff;cursor:pointer;white-space:nowrap;">
                        API &#x21D2;
                    </button>
                </div>
            </div>
            <input
                id="input-planilha-pdf"
                type="file"
                accept="application/pdf"
                style="display:none"
            />
            `
        );

        const btn = document.getElementById('btn-abrir-homologacao');

        if (overlayDraftApi) {
            const restored = overlayDraftApi.restoreStateOnly(warn);
            let rawDraft = (typeof overlayDraftApi.loadRaw === 'function') ? overlayDraftApi.loadRaw(warn) : null;
            dbg('overlayDraft restoreStateOnly ->', restored, 'planilhaCarregada=', window.hcalcState && window.hcalcState.planilhaCarregada, 'rawDraft=', !!rawDraft);
            // fallback: verificar apenas o rascunho do processo atual (isolamento por processo)
            if (!rawDraft) {
                try {
                    const match = window.location.pathname.match(/processo\/([^/]+)/i);
                    const processoId = match ? match[1] : null;
                    if (processoId) {
                        const key = `hcalc-overlay-draft:${processoId}`;
                        try {
                            const val = JSON.parse(localStorage.getItem(key));
                            if (val && val.state) {
                                rawDraft = val;
                                dbg('[hcalc] fallback: found rawDraft for current process key=', key);
                            }
                        } catch (e) { /* ignore parse errors */ }
                    }
                } catch (e) { dbg('[hcalc] fallback localStorage search failed', e); }
            }
            dbg('overlayDraft after fallback rawDraft=', !!rawDraft);

            // Se o restore direto indicou planilha carregada, ajusta para restaurar com destaque
            if (restored && window.hcalcState && window.hcalcState.planilhaCarregada) {
                btn.textContent = '🔁 Restaurar dados anteriores — planilha já lida';
                btn.title = 'Restaurar dados anteriores extraídos da última planilha (já carregada)';
                btn.style.background = '#f59e0b';
                btn.style.color = '#000';
            }

            // Função utilitária para criar/remover botão de limpar rascunho do processo atual
            function ensureClearDraftButton(shouldShow, planilhaCarregadaFlag) {
                let limpar = document.getElementById('btn-limpar-rascunho');
                if (shouldShow) {
                    if (!limpar) {
                        limpar = document.createElement('button');
                        limpar.id = 'btn-limpar-rascunho';
                        limpar.type = 'button';
                        limpar.textContent = '🧹 Limpar dados';
                        limpar.style.background = '#ef4444';
                        limpar.style.color = '#fff';
                        limpar.style.border = 'none';
                        // reduzir largura horizontal do botão vermelho: menos padding e não esticar
                        limpar.style.padding = '6px 8px';
                        limpar.style.alignSelf = 'flex-end';
                        limpar.style.borderRadius = '6px';
                        limpar.style.cursor = 'pointer';
                        limpar.style.fontSize = '12px';
                        limpar.style.fontWeight = 'bold';
                        limpar.style.boxShadow = '0 3px 5px rgba(0,0,0,0.3)';
                        document.getElementById('hcalc-floating-wrap').appendChild(limpar);

                        limpar.addEventListener('click', (e) => {
                            e.preventDefault();
                            if (confirm('Tem certeza que deseja limpar todos os dados salvos deste processo?')) {
                                try {
                                    // Prefer clearRaw on the module or the global helper that always exists
                                    if (overlayDraftApi && typeof overlayDraftApi.clearRaw === 'function') {
                                        overlayDraftApi.clearRaw();
                                    } else if (typeof window.hcalcClearOverlayDraft === 'function') {
                                        window.hcalcClearOverlayDraft();
                                    }
                                } catch (err) { console.warn('[hcalc] falha ao limpar rascunho', err); }
                                try { if (window.hcalcState && typeof window.hcalcState.resetPrep === 'function') window.hcalcState.resetPrep(); } catch (err) { console.warn('[hcalc] resetPrep falhou', err); }

                                // Recarregar a página para garantir a limpeza completa da memória e interface
                                window.location.reload();
                            }
                        });
                    }
                    // atualizar texto do botão principal se planilha carregada
                    if (planilhaCarregadaFlag) {
                        btn.textContent = '🔁 Restaurar dados anteriores — planilha já lida';
                        btn.title = 'Restaurar dados anteriores extraídos da última planilha (já carregada)';
                        btn.style.background = '#f59e0b';
                        btn.style.color = '#000';
                    } else {
                        btn.title = 'Rascunho encontrado (sem planilha carregada)';
                    }
                } else {
                    if (limpar) {
                        try { limpar.remove(); } catch (e) { /* ignore */ }
                    }
                    // reset title if needed
                    btn.title = btn.title && btn.title.indexOf('Rascunho') === 0 ? '' : btn.title;
                }
            }

            // Se houver rascunho salvo (mesmo que restoreStateOnly=false), exibe botão de limpar/recuperar
            if (rawDraft && rawDraft.state) {
                ensureClearDraftButton(true, !!rawDraft.state.planilhaCarregada);
            }

            // Escuta eventos de alteração de rascunho (salvar/limpar) para atualizar botão dinamicamente
            window.addEventListener('hcalc:draft:changed', (ev) => {
                try {
                    const match = window.location.pathname.match(/processo\/([^/]+)/i);
                    const processoId = match ? match[1] : null;
                    if (!processoId) return;
                    const key = `hcalc-overlay-draft:${processoId}`;
                    if (ev.detail && ev.detail.key === key) {
                        if (ev.detail.action === 'save') {
                            // show button
                            const raw = overlayDraftApi.loadRaw && overlayDraftApi.loadRaw(warn);
                            ensureClearDraftButton(!!raw && !!raw.state, raw && raw.state && !!raw.state.planilhaCarregada);
                        } else if (ev.detail.action === 'clear') {
                            // hide button
                            ensureClearDraftButton(false);
                        }
                    }
                } catch (e) { dbg('[hcalc] draft change handler failed', e); }
            });

            // Extra fallback: checar diretamente localStorage para o rascunho do processo atual
            try {
                const m = window.location.pathname.match(/processo\/([^/]+)/i);
                const pid = m ? m[1] : null;
                if (pid) {
                    const directKey = `hcalc-overlay-draft:${pid}`;
                    const rawStr = localStorage.getItem(directKey);
                    if (rawStr) {
                        try {
                            const parsed = JSON.parse(rawStr);
                            ensureClearDraftButton(!!parsed && !!parsed.state, parsed && parsed.state && !!parsed.state.planilhaCarregada);
                            dbg('[hcalc] direct localStorage fallback enabled clear button for key=', directKey);
                        } catch (e) { dbg('[hcalc] direct localStorage parse failed', e); }
                    }
                }
            } catch (e) { dbg('[hcalc] direct localStorage fallback error', e); }
        }

        // Handler do botão API ⇒ (registrado aqui para funcionar sem abrir o overlay)
        // uid = idUnicoDocumento (id curto alfanumérico, ex.: 0015c20). Se omitido,
        // detecta automaticamente a partir do título do documento ativo:
        // <mat-card-title>Id 0015c20 - calculo ...</mat-card-title>
        function detectarIdDocumentoTitulo() {
            const titulos = document.querySelectorAll('mat-card-title, .mat-card-title');
            for (const t of titulos) {
                const txt = (t.textContent || '').trim();
                const m = txt.match(/Id\s+([A-Za-z0-9]+)\s*[-–—]/i);
                if (m) return m[1].trim();
            }
            try {
                const u = new URL(window.location.href);
                const docParam = u.searchParams.get('documentoId') || u.searchParams.get('idDocumento');
                if (docParam && /^[A-Za-z0-9]+$/.test(docParam.trim())) return docParam.trim();
            } catch (e) { /* ignore */ }
            return null;
        }
        function ehPlanilhaCalculoValida(dados) {
            if (!dados || !dados.sucesso) return false;
            const temValor = (v) => v != null && String(v).trim() !== '' && /[1-9]/.test(String(v));
            if (temValor(dados.verbas)) return true;
            const camposMonetarios = [
                dados.fgts,
                dados.inssTotal,
                dados.inssAutor,
                dados.custas,
                dados.honAutor,
                dados.honReu,
                dados.peritoValor,
            ].filter(temValor);
            return camposMonetarios.length >= 2;
        }
        function abrirDialogCarregarPlanilha(motivo) {
            const prev = document.getElementById('hcalc-dialog-carregar-planilha');
            if (prev) prev.remove();

            const backdrop = document.createElement('div');
            backdrop.id = 'hcalc-dialog-carregar-planilha';
            backdrop.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.55);' +
                'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

            const box = document.createElement('div');
            box.style.cssText = 'width:400px;max-width:92vw;background:#fff;border-radius:10px;' +
                'box-shadow:0 20px 50px rgba(0,0,0,.35);overflow:hidden;color:#0f172a;';

            const hdr = document.createElement('div');
            hdr.style.cssText = 'padding:12px 16px;background:#00509e;color:#fff;font-weight:700;font-size:14px;' +
                'display:flex;align-items:center;justify-content:space-between;';
            hdr.textContent = '🧮 Homologação de Cálculos';

            const body = document.createElement('div');
            body.style.cssText = 'padding:16px;font-size:13px;line-height:1.5;color:#334155;';
            const p1 = document.createElement('p');
            p1.style.cssText = 'margin:0 0 8px 0;font-weight:600;color:#0f172a;';
            p1.textContent = motivo || 'O documento ativo na tela não é uma planilha de cálculos.';
            const p2 = document.createElement('p');
            p2.style.cssText = 'margin:0;color:#475569;font-size:12.5px;';
            p2.textContent = 'Carregue o arquivo PDF da planilha a ser homologada ou selecione a planilha na timeline e clique novamente.';
            body.append(p1, p2);

            const ftr = document.createElement('div');
            ftr.style.cssText = 'padding:10px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;' +
                'display:flex;justify-content:flex-end;gap:8px;';

            const btnFechar = document.createElement('button');
            btnFechar.type = 'button';
            btnFechar.textContent = 'Cancelar';
            btnFechar.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;' +
                'color:#334155;font-size:12px;font-weight:600;cursor:pointer;';

            const btnCarregar = document.createElement('button');
            btnCarregar.id = 'hcalc-dialog-btn-carregar';
            btnCarregar.type = 'button';
            btnCarregar.textContent = '📄 Carregar planilha (PDF)';
            btnCarregar.style.cssText = 'padding:7px 14px;border:none;border-radius:6px;background:#00509e;' +
                'color:#fff;font-size:12px;font-weight:700;cursor:pointer;';

            function fechar() {
                document.removeEventListener('keydown', onKey);
                backdrop.remove();
            }
            function onKey(e) {
                if (e.key === 'Escape') fechar();
            }
            document.addEventListener('keydown', onKey);
            backdrop.addEventListener('click', (e) => { if (e.target === backdrop) fechar(); });
            btnFechar.onclick = fechar;
            btnCarregar.onclick = () => {
                fechar();
                const inp = document.getElementById('input-planilha-pdf');
                if (inp) inp.click();
            };

            ftr.append(btnFechar, btnCarregar);
            box.append(hdr, body, ftr);
            backdrop.appendChild(box);
            document.body.appendChild(backdrop);
        }
        window.hcalcEhPlanilhaValida = ehPlanilhaCalculoValida;
        window.hcalcAbrirDialogCarregarPlanilha = abrirDialogCarregarPlanilha;
        async function carregarPlanilhaPorUidBotao(uid) {
            uid = (uid || '').trim();
            if (!uid) uid = detectarIdDocumentoTitulo();
            if (!uid) throw new Error('UID vazio e nenhum título "Id xxxxx - ..." encontrado na página');
            const m = location.pathname.match(/\/processo\/(\d+)/);
            if (!m) throw new Error('ID do processo não encontrado na URL');
            const idProcesso = m[1];
            const getCookie = (name) => {
                const c = document.cookie.split(';').map(s => s.trim())
                    .find(s => s.toLowerCase().startsWith(name.toLowerCase() + '='));
                return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
            };
            const xsrf = getCookie('XSRF-TOKEN');
            const baseHeaders = { 'Accept': 'application/json', 'X-Grau-Instancia': '1' };
            if (xsrf) baseHeaders['X-XSRF-TOKEN'] = xsrf;

            // 1. Resolver uid -> id numérico via timeline (reaproveita cache compartilhado do PJeActions se disponível)
            let timelineData = null;
            if (window.PjeActionsApi && typeof window.PjeActionsApi.getTimelineCacheada === 'function') {
                try {
                    timelineData = await window.PjeActionsApi.getTimelineCacheada(idProcesso);
                } catch (_) { timelineData = null; }
            }
            if (!Array.isArray(timelineData)) {
                const docUrl = `${location.origin}/pje-comum-api/api/processos/id/${idProcesso}/timeline?` +
                    new URLSearchParams({ somenteDocumentosAssinados: 'false', buscarMovimentos: 'false', buscarDocumentos: 'true' });
                const docResp = await fetch(docUrl, { method: 'GET', credentials: 'include', headers: baseHeaders });
                if (!docResp.ok) throw new Error(`HTTP ${docResp.status} ao buscar timeline para uid=${uid}`);
                timelineData = await docResp.json();
            }
            
            let allDocs = [];
            if (Array.isArray(timelineData)) {
                timelineData.forEach(item => {
                    if (item) {
                        allDocs.push(item);
                        if (Array.isArray(item.anexos)) allDocs.push(...item.anexos);
                    }
                });
            }
            const docItem = allDocs.find(d => 
                (d.idUnicoDocumento && String(d.idUnicoDocumento).includes(uid)) ||
                (d.numeroDocumento && String(d.numeroDocumento).includes(uid)) ||
                (d.id && String(d.id) === String(uid)) ||
                (d.idDocumento && String(d.idDocumento) === String(uid))
            );
            const idDoc = docItem ? (docItem.id || docItem.idDocumento) : null;
            if (!idDoc) throw new Error(`Documento "${uid}" não encontrado na timeline`);

            // 2. Buscar conteúdo pelo id numérico
            const pdfHeaders = { 'Accept': '*/*', 'X-Grau-Instancia': '1' };
            if (xsrf) pdfHeaders['X-XSRF-TOKEN'] = xsrf;
            const url = `${location.origin}/pje-comum-api/api/processos/id/${idProcesso}/documentos/id/${idDoc}/conteudo`;
            const resp = await fetch(url, { method: 'GET', credentials: 'include', headers: pdfHeaders });
            if (!resp.ok) throw new Error(`HTTP ${resp.status} ao buscar conteúdo (idDoc=${idDoc})`);
            const buffer = await resp.arrayBuffer();
            if (!buffer || buffer.byteLength < 100) throw new Error('Resposta vazia para idDoc=' + idDoc);
            const headBytes = new Uint8Array(buffer.slice(0, 5));
            const headStr = String.fromCharCode(...headBytes);
            if (headStr !== '%PDF-') {
                const errPdf = new Error('O documento ativo não é um arquivo PDF.');
                errPdf.code = 'NOT_PDF';
                throw errPdf;
            }
            const loaded = await window.carregarPDFJSSeNecessario();
            if (!loaded) throw new Error('PDF.js não disponível');
            const fakeFile = new File([buffer], `Documento_${uid}.pdf`, { type: 'application/pdf' });
            return window.processarPlanilhaPDF(fakeFile);
        }
        // Exposição pública para uso por outros módulos (ex.: sisbpje.js)
        window.carregarPlanilhaPorUidBotao = carregarPlanilhaPorUidBotao;
        window.hcalcDetectarIdDocumento = detectarIdDocumentoTitulo;
        const btnUidEarly = document.getElementById('btn-planilha-uid');
        const inputUidEarly = document.getElementById('input-planilha-uid');
        if (btnUidEarly && inputUidEarly) {
            btnUidEarly.addEventListener('click', async () => {
                // Sem digitação: usa o campo se preenchido; senão auto-detecta pelo título ativo
                const uid = inputUidEarly.value.trim() || detectarIdDocumentoTitulo();
                if (!uid) { alert('Informe o UID da planilha ou abra o documento (título "Id xxxxx - ...") para auto-detecção.'); return; }
                const btnMain = document.getElementById('btn-abrir-homologacao');
                btnUidEarly.disabled = true;
                btnUidEarly.textContent = '⏳';
                if (btnMain) { btnMain.textContent = '⏳ Buscando...'; btnMain.disabled = true; }
                try {
                    const dados = await carregarPlanilhaPorUidBotao(uid);
                    if (!dados || !dados.sucesso) throw new Error(dados && dados.erro ? dados.erro : 'Falha na extração');
                    window.hcalcState.planilhaExtracaoData = dados;
                    window.hcalcState.planilhaCarregada = true;
                    if (window.hcalcAtualizarResumoPlanilha) window.hcalcAtualizarResumoPlanilha(dados);
                    if (window.hcalcAtualizarDropdownsPlanilhas) window.hcalcAtualizarDropdownsPlanilhas();
                    if (btnMain) { btnMain.textContent = '✓ Dados Extraídos (API)'; btnMain.style.background = '#10b981'; btnMain.disabled = false; }
                    btnUidEarly.textContent = '✓';
                    inputUidEarly.value = '';
                    setTimeout(() => {
                        if (btnMain) { btnMain.textContent = 'Gerar Homologação'; btnMain.style.background = '#00509e'; }
                        btnUidEarly.textContent = 'API ⇒';
                        btnUidEarly.disabled = false;
                    }, 2000);
                } catch (e) {
                    console.error('[HCalc] carregarPlanilhaPorUid falhou:', e.message);
                    alert('Erro ao carregar via API: ' + e.message);
                    btnUidEarly.textContent = 'API ⇒';
                    btnUidEarly.disabled = false;
                    if (btnMain) { btnMain.textContent = '🧮 Homologação de Cálculos'; btnMain.disabled = false; }
                }
            });
        }

        // Handler do botão — inicializa overlay lazy na primeira vez e delega ao handler completo
        btn.onclick = async () => {
            if (!window.__hcalcOverlayInitialized) {
                dbg('Primeiro clique: carregando overlay completo (lazy init)...');
                initializeOverlay();
                // initializeOverlay substitui btn.onclick com o handler completo
            }
            if (typeof btn.onclick === 'function') {
                await btn.onclick();
            }
        };
        dbg('Botão flutuante injetado (lazy init ativo).');
    }


    function initializeOverlay() {
        if (window.__hcalcOverlayInitialized) {
            dbg('initializeOverlay ignorado: overlay ja inicializado.');
            return;
        }
        dbg('initializeOverlay iniciado.');
        window.__hcalcOverlayInitialized = true;

        // ==========================================
        // 1. ESTILOS DO OVERLAY E BOTÃO (v1.9 - UI Compacta)
        // ==========================================
        const styles = `
        #homologacao-overlay {
            display: none; position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
            background: transparent; z-index: 100000; justify-content: flex-end; align-items: flex-start;
            font-family: Arial, sans-serif; pointer-events: none;
        }

        #homologacao-modal {
            background: #fff; width: 440px; max-width: 440px; height: 100vh; max-height: 100vh; overflow-y: auto; overflow-x: hidden;
            box-sizing: border-box;
            border-radius: 0; box-shadow: -4px 0 20px rgba(0,0,0,0.25); padding: 8px; margin: 0;
            display: flex; flex-direction: column; gap: 4px; color: #333; pointer-events: all;
        }
        #homologacao-modal *, #homologacao-modal *::before, #homologacao-modal *::after { box-sizing: border-box; }

        .modal-header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #ddd; padding-bottom: 5px; margin-bottom: 2px; gap: 6px; }
        .modal-header h2 { margin: 0; color: #00509e; font-size: 14px; }
        .btn-close { background: #cc0000; color: white; border: none; padding: 3px 8px; cursor: pointer; border-radius: 3px; font-weight: bold; font-size: 11px; }

        fieldset { border: 1px solid #ddd; border-radius: 4px; padding: 5px 6px; margin-bottom: 4px; background: #fff; min-width: 0; }
        legend { background: #00509e; color: white; padding: 2px 6px; border-radius: 3px; font-size: 11px; font-weight: bold; }

        .row { display: flex; gap: 5px; flex-wrap: wrap; margin-bottom: 4px; align-items: center; min-width: 0; }
        .col { display: flex; flex-direction: column; flex: 1 1 110px; min-width: 100px; max-width: 100%; }

        label { font-size: 11px; font-weight: bold; margin-bottom: 2px; color: #555; }
        input[type="text"], input[type="date"] { padding: 5px 6px; border: 1px solid #aaa; border-radius: 3px; font-size: 12px; max-width: 100%; min-width: 0; }
        textarea { padding: 5px 6px; border: 1px solid #aaa; border-radius: 3px; font-size: 11.5px; resize: vertical; font-family: Arial, sans-serif; max-width: 100%; }
        select { padding: 5px 6px; border: 1px solid #aaa; border-radius: 3px; font-size: 12px; max-width: 100%; min-width: 0; }

        .hidden { display: none !important; }
        /* Destaque para o campo atual da coleta */
        .highlight { border: 2px solid #ff9800 !important; background: #fffde7 !important; box-shadow: 0 0 6px rgba(255,152,0,0.4); }

        /* Badges para partes detectadas (v1.9) */
        .partes-badges { display: flex; flex-wrap: wrap; gap: 5px; margin: 6px 0; }
        .badge {
            display: inline-block;
            padding: 4px 10px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 600;
            white-space: nowrap;
        }
        .badge-blue { background: #e0f2fe; color: #0369a1; border: 1px solid #bae6fd; }
        .badge-gray { background: #f3f4f6; color: #6b7280; border: 1px solid #e5e7eb; }
        .badge-green { background: #d1fae5; color: #047857; border: 1px solid #a7f3d0; }

        .btn-action { background: #28a745; color: white; border: none; padding: 8px 12px; border-radius: 3px; cursor: pointer; font-weight: bold; font-size: 13px; }
        .btn-action:hover { background: #218838; }
        .btn-gravar { background: #00509e; width: 100%; padding: 12px; font-size: 16px; margin-top: 10px; }

        /* Compactar espaçamento interno para caber na tela */
        #homologacao-modal fieldset { padding: 8px 10px; margin-bottom: 6px; }
        #homologacao-modal .row { margin-bottom: 6px; gap: 8px; }
        #homologacao-modal input[type=text],
        #homologacao-modal input[type=date],
        #homologacao-modal select,
        #homologacao-modal textarea { padding: 5px 7px; font-size: 12px; }
        #homologacao-modal label { font-size: 11px; margin-bottom: 2px; }
        #homologacao-modal legend { font-size: 12px; padding: 3px 8px; }
        #homologacao-modal .btn-gravar { padding: 10px; font-size: 15px; margin-top: 10px; }

        /* Estilos do Card de Resumo da Planilha (FASE 1) */
        #resumo-extracao-card {
            width: 260px;
            background: #f8f9fa;
            border: 2px solid #10b981;
            border-radius: 8px;
            padding: 0;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
            pointer-events: all;
            align-self: flex-start;
            margin-right: 8px;
            overflow: hidden;
            flex-shrink: 0;
        }
        #resumo-extracao-card h4 {
            margin: 0;
            padding: 12px 14px;
            border-bottom: 1px solid #10b981;
            cursor: pointer;
            user-select: none;
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 14px;
            color: #fff;
            background: #10b981;
        }
        #resumo-extracao-card h4:hover { background: #059669; }
        #resumo-body {
            padding: 10px 12px;
            display: none;
        }
        #resumo-conteudo { display: flex; flex-direction: column; gap: 6px; }
        .resumo-item {
            padding: 4px 6px;
            background: white;
            border-radius: 4px;
            border: 1px solid #e5e7eb;
            font-size: 12px;
        }
        .resumo-item strong { color: #ea580c; }
        #btn-reload-planilha {
            margin-top: 8px;
            width: 100%;
            padding: 6px 10px;
            font-size: 11px;
            border-radius: 4px;
            border: 1px solid #f97316;
            background: #fff;
            color: #f97316;
            cursor: pointer;
        }
        #btn-reload-planilha:hover { background: #fff7ed; }
        #btn-force-clear-overlay {
            width: 100%;
            padding: 8px 10px;
            font-size: 12px;
            border-radius: 4px;
            border: none;
            background: #ef4444;
            color: #fff;
            cursor: pointer;
        }
        #btn-force-clear-overlay:hover { background: #dc2626; }
        #btn-reload-planilha:hover { background: #10b981; color: white; }

        /* Recursos com anexos — integrado de rec.js v1.0 */
        .rec-recurso-card {
            padding: 8px 10px; margin-bottom: 6px;
            border: 1px solid #e5e7eb; border-radius: 5px;
            background: white; cursor: pointer; transition: all 0.2s;
        }
        .rec-recurso-card:hover { background: #f0f9ff; border-color: #3b82f6; }
        .rec-tipo-badge {
            display: inline-block; padding: 1px 7px; border-radius: 3px;
            font-size: 10px; font-weight: 700; color: white;
            background: #3b82f6; margin-right: 6px;
        }
        .rec-anexos-lista { margin-top: 6px; padding-top: 5px; border-top: 1px solid #e5e7eb; display: none; }
        .rec-recurso-card.expandido .rec-anexos-lista { display: block; }
        .rec-anexo-item {
            display: flex; align-items: center; gap: 6px;
            padding: 3px 4px; border-radius: 3px; cursor: pointer;
            font-size: 11px; transition: background 0.15s;
        }
        .rec-anexo-item:hover { background: #f3f4f6; }
        .rec-anexo-badge {
            padding: 1px 5px; border-radius: 2px;
            font-size: 10px; font-weight: 600; color: white; white-space: nowrap;
        }
        .rec-anexo-id {
            font-size: 10px; background: #f3f4f6;
            padding: 1px 4px; border-radius: 2px;
            font-family: monospace; color: #374151; user-select: all;
        }
        .rec-seta-toggle { font-size: 10px; color: #9ca3af; margin-left: auto; }
    `;
        if (!document.getElementById('hcalc-overlay-style')) {
            const styleSheet = document.createElement('style');
            styleSheet.id = 'hcalc-overlay-style';
            styleSheet.innerText = styles;
            document.head.appendChild(styleSheet);
        }

        // ==========================================
        // 2. HTML DO OVERLAY (ESTRUTURA)
        // ==========================================
        const htmlModal = `
    <div id="homologacao-overlay">
        <!-- Card de Resumo da Planilha Extraída (à esquerda) -->
        <div id="resumo-extracao-card" style="display:none">
            <h4 id="resumo-toggle">
                <span>📋 Planilha Carregada</span>
                <span id="resumo-seta">▶</span>
            </h4>
            <div id="resumo-body">
                <div id="resumo-conteudo"></div>
                <button id="btn-reload-planilha" type="button">🔄 Recarregar PDF</button>
            </div>
        </div>
       
        <div id="homologacao-modal">
            <div class="modal-header">
                <h2>Assistente de Homologação</h2>
                <div style="display:flex; gap:6px; align-items:center;">
                    <button class="btn-close" id="btn-minimizar" type="button" style="background:#475569;" title="Minimizar para recuperar depois">— Minimizar</button>
                    <button class="btn-close" id="btn-fechar" type="button">X Fechar</button>
                </div>
            </div>



            <!-- SEÇÃO 1 e 2: BASE E PARTE -->
            <fieldset>
                <legend>Cálculo Base e Autoria</legend>
                <div class="row" style="margin-bottom: 8px;">
                    <div class="col">
                        <label><input type="checkbox" id="chk-cumprimento"> Cumprimento de sentença?</label>
                    </div>
                </div>
                <div id="card-processo-principal" class="hidden" style="margin-bottom: 8px; padding: 8px; border: 1px solid #f59e0b; border-left: 4px solid #d97706; border-radius: 5px; background: #fffbeb;">
                    <div style="display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 4px;">
                        <strong style="font-size: 12px; color: #92400e;">🔗 Processo Principal (Relacionado)</strong>
                        <button type="button" id="btn-recarregar-principal" style="padding: 2px 8px; font-size: 10px; border: 1px solid #d97706; background: #fff; color: #92400e; border-radius: 3px; cursor: pointer;">🔄 Recarregar</button>
                    </div>
                    <div id="principal-seletor-wrap" class="hidden" style="margin-bottom: 6px;">
                        <select id="principal-processo-select" style="width: 100%; font-size: 11px; padding: 4px;"></select>
                    </div>
                    <div id="card-processo-principal-status" style="font-size: 11px; color: #78350f;"></div>
                    <div id="card-processo-principal-body" style="margin-top: 6px;"></div>
                </div>
                <div class="row" style="align-items: flex-start; gap: 12px;">
                    <div class="col" style="flex: 0 0 115px; max-width: 115px;">
                        <label>Origem do Cálculo</label>
                        <select id="calc-origem" style="width: 100%;">
                            <option value="pjecalc" selected>PJeCalc</option>
                            <option value="outros">Outros</option>
                        </select>
                    </div>
                    <div class="col" style="flex: 1 1 auto; display: flex; flex-direction: column; gap: 6px;">
                        <div style="display: flex; flex-direction: row; flex-wrap: wrap; align-items: flex-end; gap: 12px;">
                            <div style="flex: 0 0 190px; max-width: 190px;">
                                <label style="display: block;">Autor do Cálculo</label>
                                <select id="calc-autor" style="width: 100%;">
                                    <option value="autor" selected>Reclamante (Autor)</option>
                                    <option value="reclamada">Reclamada</option>
                                    <option value="perito">Perito</option>
                                </select>
                            </div>
                            <div id="col-pjc" style="display: flex; align-items: center; padding-bottom: 5px;">
                                <label style="margin: 0; display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; cursor: pointer;"><input type="checkbox" id="calc-pjc" style="margin: 0;"> Arquivo PJC</label>
                            </div>
                            <div class="hidden" id="col-esclarecimentos" style="flex: 1 1 160px;">
                                <label><input type="checkbox" id="calc-esclarecimentos" checked> Esclarecimentos do Perito?</label>
                                <input type="text" id="calc-peca-perito" placeholder="Id da Peça">
                            </div>
                        </div>
                        <div id="row-concordancia" style="display: flex; flex-direction: row; flex-wrap: nowrap; align-items: center; gap: 12px; margin-top: 2px;">
                            <span style="font-size: 12px; font-weight: 600; white-space: nowrap;">Concordância:</span>
                            <label style="margin: 0; display: inline-flex; align-items: center; gap: 4px; font-weight: normal; white-space: nowrap; cursor: pointer;"><input type="radio" name="calc-concordancia" id="calc-conc-expressa" value="expressa" style="margin: 0;"> Expressa</label>
                            <label style="margin: 0; display: inline-flex; align-items: center; gap: 4px; font-weight: normal; white-space: nowrap; cursor: pointer;"><input type="radio" name="calc-concordancia" id="calc-conc-tacita" value="tacita" checked style="margin: 0;"> Tácita</label>
                            <label id="lbl-concordancia-ambas" style="margin: 0; display: inline-flex; align-items: center; gap: 4px; font-weight: normal; white-space: nowrap; cursor: pointer;"><input type="radio" name="calc-concordancia" id="calc-conc-ambas" value="ambas" style="margin: 0;"> Ambas</label>
                        </div>
                    </div>
                </div>
            </fieldset>

            <!-- SEÇÃO 3: ATUALIZAÇÃO -->
            <fieldset>
                <legend>Atualização</legend>
                <div class="row">
                    <div class="col">
                        <label>Índice de Atualização</label>
                        <select id="calc-indice">
                            <option value="adc58" selected>SELIC / IPCA-E (ADC 58)</option>
                            <option value="tr">TR / IPCA-E (Casos Antigos)</option>
                        </select>
                    </div>
                </div>
            </fieldset>

            <!-- SEÇÃO 5: DADOS COPIADOS DA PLANILHA (ÚNICO FIELDSET) -->
            <fieldset>
                <legend>Dados Copiados da Planilha</legend>

                <div style="padding: 8px; border: 1px dashed #d9d9d9; border-radius: 4px; margin-bottom: 6px; background: #fff;">
                    <label style="display:block; margin-bottom: 5px; color:#00509e; font-size: 12px;">1) Identificação, Datas, Principal e FGTS</label>
                    <div class="row">
                        <div class="col" style="flex: 0 0 140px;">
                            <label>Id da Planilha</label>
                            <input type="text" id="val-id" class="coleta-input" placeholder="Id #XXXX">
                        </div>
                        <div class="col" style="flex: 0 0 140px;">
                            <label>Data da Atualização</label>
                            <input type="text" id="val-data" class="coleta-input" placeholder="DD/MM/AAAA">
                        </div>
                        <div class="col" style="flex: 1;">
                            <label>Crédito Principal (ou Total)</label>
                            <input type="text" id="val-credito" class="coleta-input" placeholder="R$ Crédito Principal">
                        </div>
                    </div>
                    <div class="row row-fgts-block" style="align-items: flex-start; margin-top: 6px;">
                        <div class="col" style="flex: 0 0 140px;">
                            <label style="font-size: 11px; font-weight: bold; margin-bottom: 3px; color: #555; display: block;">FGTS</label>
                            <label style="display: flex; align-items: center; gap: 6px; margin: 0; font-size: 12px; height: 28px;">
                                <input type="checkbox" id="calc-fgts" checked> Apurado separado?
                            </label>
                            <div id="row-fgts-valor" style="margin-top: 6px;">
                                <label style="font-size: 11px; font-weight: bold; margin-bottom: 3px; color: #555; display: block;">Valor FGTS Separado</label>
                                <input type="text" id="val-fgts" class="coleta-input" placeholder="R$ FGTS" style="width: 140px; box-sizing: border-box;">
                            </div>
                        </div>
                        <div class="col" id="fgts-opcoes" style="flex: 1; padding-top: 17px;">
                            <div style="display: flex; flex-direction: column; gap: 8px;">
                                <div id="fgts-radios" style="display: flex; align-items: center; gap: 12px;">
                                    <label style="font-size: 11px; font-weight: bold; margin: 0; color: #555;">Situação:</label>
                                    <label style="display: flex; align-items: center; gap: 4px; margin: 0; font-size: 12px;"><input type="radio" name="fgts-tipo" value="devido" checked> Devido</label>
                                    <label style="display: flex; align-items: center; gap: 4px; margin: 0; font-size: 12px;"><input type="radio" name="fgts-tipo" value="depositado"> Já depositado e com guias</label>
                                </div>
                                <label style="display: flex; align-items: center; gap: 6px; margin: 0; font-size: 12px;">
                                    <input type="checkbox" id="calc-fgts-alvara"> Dispensa imotivada? (Alvará)
                                </label>
                            </div>
                        </div>
                    </div>
                    <div class="row hidden" id="col-juros-val">
                        <div class="col">
                            <label>Juros</label>
                            <input type="text" id="val-juros" placeholder="R$ Juros">
                        </div>
                        <div class="col">
                            <label>Data de Ingresso</label>
                            <input type="date" id="data-ingresso">
                        </div>
                    </div>
                </div>

                <div style="padding: 8px; border: 1px dashed #d9d9d9; border-radius: 4px; margin-bottom: 6px; background: #fff;">
                    <label style="display:block; margin-bottom: 5px; color:#00509e; font-size: 12px;">2) INSS (Autor e Reclamada) e IR</label>
                    <div class="row" style="margin-bottom: 0;">
                        <div class="col">
                            <label>INSS - Desconto (Reclamante)</label>
                            <input type="text" id="val-inss-rec" class="coleta-input" placeholder="R$ INSS Reclamante (Desconto)">
                        </div>
                        <div class="col">
                            <label>INSS - Total da Empresa (Reclamada)</label>
                            <input type="text" id="val-inss-total" class="coleta-input" placeholder="R$ INSS Total / Reclamada">
                        </div>
                    </div>
                    <div class="row" style="margin-top: 5px;">
                        <div class="col">
                            <label><input type="checkbox" id="ignorar-inss"> Não há INSS</label>
                            <small style="color: #666; display: block;">*INSS Reclamada = Subtração automática se PJeCalc marcado.</small>
                        </div>
                        <div class="col">
                            <label>Imposto de Renda</label>
                            <select id="irpf-tipo" style="margin-bottom: 5px; width: 100%;">
                                <option value="isento" selected>Não há</option>
                                <option value="informar">Informar Valores</option>
                            </select>
                            <div id="irpf-campos" class="hidden" style="display:flex; gap: 5px;">
                                <input type="text" id="val-irpf-base" placeholder="Base (R$)" style="flex:1;">
                                <input type="text" id="val-irpf-meses" placeholder="Meses" style="flex:1;">
                            </div>
                        </div>
                    </div>
                </div>

                <div style="padding: 8px; border: 1px dashed #d9d9d9; border-radius: 4px; margin-bottom: 6px; background: #fff;">
                    <label style="display:block; margin-bottom: 5px; color:#00509e; font-size: 12px;">3) Honorários Advocatícios</label>
                    <div class="row" style="margin-bottom: 0; align-items: flex-start;">

                        <!-- Coluna AUTOR -->
                        <div class="col" style="flex: 1; min-width: 160px;">
                            <label>Honorários Adv Autor</label>
                            <input type="text" id="val-hon-autor" class="coleta-input highlight" placeholder="R$ Honorários Autor">
                            <label style="font-size: 11px; margin-top: 4px; display: block;">
                                <input type="checkbox" id="ignorar-hon-autor"> Não há honorários autor
                            </label>
                        </div>

                        <!-- Coluna RÉU -->
                        <div class="col" style="flex: 1; min-width: 160px;">
                            <label>
                                <input type="checkbox" id="chk-hon-reu" style="margin-right: 5px;">Não há Honorários Adv Réu
                            </label>
                            <div id="hon-reu-campos" class="hidden" style="margin-top: 6px;">
                                <label style="font-size: 11px; display: block; margin-bottom: 6px;">
                                    <input type="checkbox" id="chk-hon-reu-suspensiva" checked> Condição Suspensiva
                                </label>
                                <div style="display: flex; gap: 8px; flex-direction: column; margin-bottom: 6px;">
                                    <label style="font-size: 11px;">
                                        <input type="radio" name="rad-hon-reu-tipo" value="percentual" checked> Percentual
                                    </label>
                                    <label style="font-size: 11px;">
                                        <input type="radio" name="rad-hon-reu-tipo" value="valor"> Valor Informado
                                    </label>
                                </div>
                                <div id="hon-reu-perc-campo" style="margin-bottom: 4px;">
                                    <input type="text" id="val-hon-reu-perc" class="coleta-input" value="5%" placeholder="%" style="width: 80px;">
                                </div>
                                <div id="hon-reu-valor-campo" class="hidden" style="margin-bottom: 4px;">
                                    <input type="text" id="val-hon-reu" class="coleta-input" placeholder="R$ Honorários Réu" style="width: 140px;">
                                </div>
                            </div>
                        </div>

                    </div>
                </div>

                <div style="padding: 8px; border: 1px dashed #d9d9d9; border-radius: 4px; background: #fff;">
                    <label style="display:block; margin-bottom: 5px; color:#00509e; font-size: 12px;">4) Custas</label>
                    <div class="row" style="margin-bottom: 5px;">
                        <div class="col" style="flex: 0 0 140px;">
                            <label>Valor</label>
                            <input type="text" id="val-custas" class="coleta-input" placeholder="R$ Custas">
                        </div>
                        <div class="col" style="flex: 0 0 140px;">
                            <label>Status</label>
                            <select id="custas-status">
                                <option value="devidas" selected>Devidas</option>
                                <option value="pagas">Já Pagas</option>
                                <option value="recurso" class="hidden">Pagas em razão de recurso</option>
                            </select>
                        </div>
                        <div class="col" style="flex: 0 0 140px;">
                            <label>Origem</label>
                            <select id="custas-origem">
                                <option value="sentenca" selected>Sentença</option>
                                <option value="planilha">Planilha</option>
                                <option value="acordao">Acórdão</option>
                            </select>
                        </div>
                    </div>
                    <div class="row" style="margin-bottom: 0;">
                        <div class="col" id="custas-data-col" style="flex: 1;">
                            <label>Data Custas <small style="color: #666;">(vazio = mesma planilha)</small></label>
                            <input type="text" id="custas-data-origem" class="coleta-input" placeholder="DD/MM/AAAA">
                        </div>
                        <div class="col hidden" id="custas-acordao-col" style="flex: 1;">
                            <label>Acórdão</label>
                            <select id="custas-acordao-select">
                                <option value="">Selecione o acórdão</option>
                            </select>
                        </div>
                    </div>
                </div>
            </fieldset>

            <!-- SEÇÃO 6: DECISÕES E HONORÁRIOS PERICIAIS -->
            <fieldset style="border:none; padding:0; margin: 15px 0 5px 0;">
                <legend>Decisões</legend>
            </fieldset>
            <fieldset style="border: none; padding: 0 0 8px 0; margin: 0 0 8px 0;">
                <div id="link-sentenca-acordao-container"></div>
            </fieldset>

            <!-- SEÇÃO 7B: HONORÁRIOS PERICIAIS (auto-esconde se não detectar perito) -->
            <fieldset id="fieldset-pericia-conh" class="hidden">
                <legend>Honorários Periciais <span id="link-sentenca-container"></span></legend>
                <div class="row">
                    <div class="col">
                        <label><input type="checkbox" id="chk-perito-conh"> Honorários Periciais (Conhecimento)</label>
                        <div id="perito-conh-campos" class="hidden" style="margin-top: 5px; display: flex; flex-wrap: wrap; gap: 6px;">
                            <input type="text" id="val-perito-nome" placeholder="Nome do Perito" style="flex: 1 1 180px;">
                            <select id="perito-tipo-pag" style="flex: 1 1 170px;">
                                <option value="reclamada" selected>Pago pela Reclamada (Valor)</option>
                                <option value="trt">Pago pelo TRT (Autor Sucumbente)</option>
                            </select>
                            <input type="text" id="val-perito-valor" placeholder="R$ Valor ou ID TRT" style="flex: 1 1 130px;">
                            <input type="text" id="val-perito-data" placeholder="Data da Sentença" style="flex: 1 1 120px;">
                        </div>
                    </div>
                </div>
                <div class="row hidden" id="row-perito-contabil">
                    <div class="col">
                        <label>Honorários Periciais (Contábil - Rogério)</label>
                        <div id="perito-contabil-campos" style="margin-top: 5px; display: flex; gap: 10px;">
                            <input type="text" id="val-perito-contabil-valor" placeholder="Valor dos honorários contábeis">
                        </div>
                    </div>
                </div>
            </fieldset>

            <!-- SEÇÃO 7: RESPONSABILIDADE -->
            <fieldset style="border:none; padding:0; margin: 15px 0 5px 0;">
                <legend>Responsabilidade</legend>
            </fieldset>

            <!-- CONFERÊNCIA DE ACÓRDÃO (novo card) -->
            <fieldset style="border:none; padding: 0 0 8px 0; margin: 0 0 8px 0;">
                <div id="conferencia-acordao-container" class="hidden">
                    <label style="font-weight:bold; color:#5b21b6;">Conferência Pós-Acórdão:</label>
                    <div id="conferencia-acordao-body" style="margin-top:6px; font-size:12px; color:#374151"></div>
                </div>
            </fieldset>
            <fieldset id="resp-principais-fieldset" style="border: 1px solid #cbd5e1; border-radius: 4px; padding: 8px; margin-bottom: 10px;">
                <div class="row" style="margin-bottom: 0;">
                    <div class="col">
                        <label style="font-weight: bold; color: #00509e; font-size: 13px;">A) Devedora Principal</label>
                        <small style="color:#666; display:block; margin-bottom:6px;">A primeira da lista é a Devedora Principal (automática).</small>
                        <div id="resp-principais-dinamico-container" style="margin-top:6px; padding:0; display:flex; flex-direction:column; gap:6px;"></div>
                        <div style="margin-top: 8px; display: flex; align-items: center; gap: 6px;">
                            <button type="button" class="btn-action" id="btn-add-principal" style="padding: 4px 12px; font-size: 11px;">+ Adicionar principal</button>
                        </div>
                        <small id="resp-principais-note" style="color:#666; display:block; margin-top:6px;">Marque Rec. Judicial/Falência por empresa na lista acima.</small>
                    </div>
                </div>
            </fieldset>

            <div id="resp-extras-header-container" class="hidden" style="margin-top: 15px; margin-bottom: 5px;">
                <label style="font-weight: bold; color: #00509e; font-size: 13px;">B) Demais Reclamadas</label>
            </div>
            <div id="resp-extras-reclamadas-container"></div>

            <!-- Custas já foram movidas para o card 4 acima -->

            <!-- SEÇÃO 8: DEPÓSITOS -->
            <fieldset id="fieldset-deposito">
                <legend>Depósitos</legend>
                <div class="row">
                    <label id="label-chk-deposito"><input type="checkbox" id="chk-deposito"> Há Depósito Recursal?</label>
                    <label style="margin-left: 20px;"><input type="checkbox" id="chk-pag-antecipado"> Pagamento Antecipado</label>
                </div>

                <!-- CUMPRIMENTO DE SENTENÇA: processo principal + depósitos simplificados -->
                <div id="cumprimento-campos" class="hidden" style="margin-top: 8px; padding: 8px; border: 1px dashed #f59e0b; border-radius: 4px; background: #fffbeb;">
                    <div style="margin-top: 6px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap;">
                        <label style="font-size: 12px;"><input type="checkbox" id="chk-cumprimento-depositos" checked> Informar depósitos do principal</label>
                        <button type="button" id="btn-add-deposito-cumprimento" class="btn-action" style="padding: 4px 12px; font-size: 11px;">+ Adicionar Depósito do Principal</button>
                    </div>
                    <div id="cumprimento-depositos-container" style="margin-top: 6px;"></div>
                </div>

                <!-- CONTAINER DE DEPÓSITOS RECURSAIS (dinâmico) -->
                <div id="deposito-campos" class="hidden">
                    <div id="depositos-container"></div>
                    <button type="button" id="btn-add-deposito" class="btn-action" style="margin-top: 8px; padding: 4px 12px; font-size: 11px;">+ Adicionar Depósito Recursal</button>
                </div>

                <!-- CONTAINER DE PAGAMENTOS ANTECIPADOS (dinâmico) -->
                <div id="pag-antecipado-campos" class="hidden">
                    <div id="pagamentos-container"></div>
                    <button type="button" id="btn-add-pagamento" class="btn-action" style="margin-top: 8px; padding: 4px 12px; font-size: 11px;">+ Adicionar Pagamento</button>
                </div>
            </fieldset>

            <!-- SEÇÃO 9: INTIMAÇÕES -->
            <fieldset id="fieldset-intimacoes">
                <legend>Intimações</legend>
                <div id="lista-intimacoes-container">
                    <small style="color:#666; font-style:italic;">Aguardando leitura das partes...</small>
                </div>
                <div id="links-editais-container" class="hidden" style="margin-top: 10px; border-top: 1px dashed #ccc; padding-top: 10px;">
                    <label style="font-weight:bold; font-size:12px; color:#5b21b6;">Editais Detectados na Timeline:</label>
                    <div id="links-editais-lista"></div>
                </div>
            </fieldset>

            <button class="btn-action btn-gravar" id="btn-gravar">GRAVAR DECISÃO (Copiar p/ PJe)</button>
        </div>
    </div>
    `;
        // Check robusto: Remover overlay antigo se existir (previne duplicação)
        const existingOverlay = document.getElementById('homologacao-overlay');
        if (existingOverlay) {
            dbg('Overlay já existe, removendo versão antiga antes de recriar');
            existingOverlay.remove();
        }

        // Inserir HTML limpo
        document.body.insertAdjacentHTML('beforeend', htmlModal);
        dbg('Overlay HTML inserido no DOM.');

        // Heurística leve: tentar detectar Id de planilha em anchors/codes visíveis
        try {
            if (!window.hcalcState) window.hcalcState = {};
            if (!window.hcalcState.planilhaExtracaoData) {
                const rx = /Documento_([A-Za-z0-9]+)\.pdf/i;
                const candidates = Array.from(document.querySelectorAll('a, code, span'));
                for (const el of candidates) {
                    try {
                        const txt = (el.textContent || el.innerText || '') + ' ' + (el.getAttribute && el.getAttribute('title') || '');
                        const m = txt.match(rx);
                        if (m) {
                            window.hcalcState.planilhaExtracaoData = { idPlanilha: m[1], sucesso: true };
                            window.hcalcState.planilhaCarregada = true;
                            dbg('[hcalc] detectIdFromPage -> found planilha id=', m[1]);
                            // Atualizar resumo visual se API disponível
                            if (typeof window.hcalcAtualizarResumoPlanilha === 'function') {
                                window.hcalcAtualizarResumoPlanilha(window.hcalcState.planilhaExtracaoData);
                            }
                            // Atualizar botão visual se presente
                            const b = document.getElementById('btn-abrir-homologacao');
                            if (b) { b.textContent = '✓ Dados Extraídos'; b.style.background = '#10b981'; }
                            break;
                        }
                    } catch (e) { /* ignore per-item */ }
                }
            }
        } catch (e) { dbg('[hcalc] detectIdFromPage failed', e); }

        // Registrar listener do botão de limpeza forçada
        try {
            const btnForce = document.getElementById('btn-force-clear-overlay');
            if (btnForce) {
                btnForce.addEventListener('click', (ev) => {
                    ev.preventDefault();
                    if (confirm('Limpar rascunho e carregar nova planilha? Esta ação removerá o rascunho salvo para este processo.')) {
                        try {
                            if (typeof window.hcalcForceClearAndLoadNew === 'function') {
                                window.hcalcForceClearAndLoadNew();
                            } else {
                                dbg('[hcalc] hcalcForceClearAndLoadNew não disponível');
                            }
                        } catch (e) { dbg('[hcalc] erro ao executar forceClear', e); }
                    }
                });
                dbg('[hcalc] btn-force-clear-overlay listener registrado');
            }
        } catch (e) { dbg('[hcalc] falha ao registrar listener btn-force-clear-overlay', e); }

        // Toggle colapso/expansão do card de resumo
        const resumoToggle = document.getElementById('resumo-toggle');
        const resumoBody = document.getElementById('resumo-body');
        const resumoSeta = document.getElementById('resumo-seta');
        if (resumoToggle && resumoBody) {
            resumoToggle.addEventListener('click', () => {
                const aberto = resumoBody.style.display !== 'none';
                resumoBody.style.display = aberto ? 'none' : 'block';
                if (resumoSeta) resumoSeta.textContent = aberto ? '▶' : '▼';
            });
        }

        if (!document.getElementById('homologacao-overlay')) {
            err('Falha apos insercao: homologacao-overlay nao encontrado.');
            return;
        }

        // ==========================================
        // Bind no input file (FASE 4 do MD) - será definido abaixo após declaração de funções
        // ==========================================

        // ==========================================
        // 3. LÓGICA DE INTERFACE E EVENTOS (TOGGLES)
        // ==========================================
        const $ = (id) => document.getElementById(id);
        const modalEl = $('homologacao-modal');
        dbg('Binding de eventos iniciado.');

        function aplicarResponsabilidadeAutomatica(prep) {
            const passivo = window.hcalcPartesData?.passivo || [];
            if (!prep || !prep.sentenca || passivo.length === 0) return;

            const draftIsRestoring = overlayDraftApi && typeof overlayDraftApi.isRestoring === 'function'
                ? overlayDraftApi.isRestoring()
                : false;
            const hasSavedDraft = overlayDraftApi && typeof overlayDraftApi.loadRaw === 'function'
                ? !!overlayDraftApi.loadRaw(warn)
                : false;
            if (draftIsRestoring || hasSavedDraft) return;

            if (responsabilidadesController && typeof responsabilidadesController.addPrincipal === 'function') {
                const principalContainer = $('resp-principais-dinamico-container');
                if (principalContainer && principalContainer.children.length === 0 && passivo[0]) {
                    responsabilidadesController.addPrincipal(passivo[0].nome);
                }
            }

            if (passivo.length > 1 && responsabilidadesController && typeof responsabilidadesController.inicializarBoxesReclamadasExtras === 'function') {
                responsabilidadesController.inicializarBoxesReclamadasExtras(passivo);
            }

            const extrasHeader = $('resp-extras-header-container');
            if (extrasHeader) extrasHeader.classList.toggle('hidden', passivo.length <= 1);

            const detalhe = prep.sentenca.responsabilidadeDetalhe || {};
            const tiposPorNome = new Map();
            (detalhe.extrasSubsidiarias || []).forEach((nome) => tiposPorNome.set(nome, 'subsidiaria'));
            (detalhe.extrasSolidarias || []).forEach((nome) => tiposPorNome.set(nome, 'solidaria'));

            if (tiposPorNome.size === 0 && prep.sentenca.responsabilidade === 'solidaria') {
                passivo.slice(1).forEach((parte) => tiposPorNome.set(parte.nome, 'solidaria'));
            }

            passivo.slice(1).forEach((parte, extraIdx) => {
                let box = document.querySelector(`#resp-extras-reclamadas-container .resp-extra-box[data-nome="${CSS.escape(parte.nome)}"]`);
                if (!box && responsabilidadesController && typeof responsabilidadesController.criarBoxReclamadaExtra === 'function') {
                    responsabilidadesController.criarBoxReclamadaExtra(parte.nome, extraIdx + 1);
                    box = document.querySelector(`#resp-extras-reclamadas-container .resp-extra-box[data-nome="${CSS.escape(parte.nome)}"]`);
                }
                if (!box) return;

                const tipo = tiposPorNome.get(parte.nome);
                if (!tipo) return;

                const boxIdx = box.dataset.idx;
                const radio = box.querySelector(`input[name="rad-resp-extra-${boxIdx}"][value="${tipo}"]`);
                if (radio && !radio.checked) {
                    radio.checked = true;
                    radio.dispatchEvent(new Event('change', { bubbles: true }));
                }

                if (tipo === 'subsidiaria') {
                    const chkIntegral = box.querySelector(`#chk-resp-extra-integral-${boxIdx}`);
                    const chkDiverso = box.querySelector(`#chk-resp-extra-diverso-${boxIdx}`);
                    if (chkDiverso && chkDiverso.checked) {
                        chkDiverso.checked = false;
                        chkDiverso.dispatchEvent(new Event('change', { bubbles: true }));
                    } else if (chkIntegral && !chkIntegral.checked) {
                        chkIntegral.checked = true;
                        chkIntegral.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }
            });
        }

        // Dispatch seguro: tenta MouseEvent com opções, se falhar remove `view` ou cai para `el.click()`
        function safeDispatch(el, type, opts) {
            try { el.dispatchEvent(new MouseEvent(type, opts || {})); return true; }
            catch (e) {
                try { const safeOpts = Object.assign({}, opts || {}); if ('view' in safeOpts) delete safeOpts.view; el.dispatchEvent(new MouseEvent(type, safeOpts)); return true; }
                catch (e2) { try { el.click(); return true; } catch (e3) {} try { const ev = document.createEvent('MouseEvents'); ev.initMouseEvent(type, !!(opts && opts.bubbles), !!(opts && opts.cancelable), window, 0,0,0,0,0,false,false,false,false,0,null); el.dispatchEvent(ev); return true; } catch (e4) {} }
            }
            return false;
        }

        function atualizarResumoPlanilha(dados) {
            const resumoCard = $('resumo-extracao-card');
            const resumoConteudo = $('resumo-conteudo');
            if (!resumoCard || !resumoConteudo || !dados) return;

            resumoCard.style.display = 'block';
            resumoConteudo.innerHTML = `
                <div class="resumo-item"><strong>ID:</strong> ${dados.idPlanilha || 'N/A'}</div>
                <div class="resumo-item"><strong>Crédito:</strong> R$ ${dados.verbas || '0,00'}</div>
                ${dados.fgts ? `<div class="resumo-item"><strong>FGTS:</strong> R$ ${dados.fgts}</div>` : ''}
                <div class="resumo-item"><strong>INSS Total:</strong> R$ ${dados.inssTotal || '0,00'}</div>
                <div class="resumo-item"><strong>INSS Rec:</strong> R$ ${dados.inssAutor || '0,00'}</div>
                ${dados.custas ? `<div class="resumo-item"><strong>Custas:</strong> R$ ${dados.custas}</div>` : ''}
                <div class="resumo-item"><strong>Data:</strong> ${dados.dataAtualizacao || 'N/A'}</div>
                ${dados.periodoCalculo ? `<div class="resumo-item"><strong>Período:</strong> ${dados.periodoCalculo}</div>` : ''}
                ${dados.irpfIsento === false ? `<div class="resumo-item" style="color:#b45309"><strong>IRPF:</strong> Tributável</div>` : ''}
            `;
        }

        window.hcalcAtualizarResumoPlanilha = atualizarResumoPlanilha;
        window.hcalcAtualizarDropdownsPlanilhas = () => {
            if (responsabilidadesController && typeof responsabilidadesController.atualizarDropdownsPlanilhas === 'function') {
                responsabilidadesController.atualizarDropdownsPlanilhas();
            }
        };
        // Máscara de valor NNN.NNN.NNN,CC para campos monetários
        const maskValorHandlers = new WeakMap();
        const aplicarMascaraValor = (input) => {
            if (maskValorHandlers.has(input)) return;
            const handler = (e) => {
                const el = e.target;
                let digitos = el.value.replace(/\D/g, ''); // Remove tudo que não é dígito
                if (digitos.length === 0) { el.value = ''; return; }
                digitos = digitos.padStart(3, '0'); // Trata como centavos (últimos 2 dígitos)
                let inteiros = digitos.slice(0, -2).replace(/^0+(?=\d)/, '') || '0';
                const centavos = digitos.slice(-2);
                el.value = inteiros.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + centavos;
            };
            maskValorHandlers.set(input, handler);
            input.addEventListener('input', handler);
        };
        const removerMascaraValor = (input) => {
            const handler = maskValorHandlers.get(input);
            if (handler) {
                input.removeEventListener('input', handler);
                maskValorHandlers.delete(input);
            }
        };

        // Aplicar máscara de valor aos campos monetários
        ['val-credito', 'val-fgts', 'val-juros', 'val-inss-rec', 'val-inss-total',
         'val-irpf-base', 'val-hon-autor', 'val-hon-reu', 'val-custas',
         'val-perito-contabil-valor'].forEach(id => {
            const campo = $(id);
            if (campo) aplicarMascaraValor(campo);
        });

        // val-perito-valor: máscara só quando "Pago pela Reclamada (Valor)" estiver selecionado
        const peritoTipoPagEl = $('perito-tipo-pag');
        const peritoValorEl = $('val-perito-valor');
        if (peritoTipoPagEl && peritoValorEl) {
            const atualizarMascaraPeritoValor = () => {
                if (peritoTipoPagEl.value === 'reclamada') {
                    aplicarMascaraValor(peritoValorEl);
                } else {
                    removerMascaraValor(peritoValorEl);
                }
            };
            peritoTipoPagEl.addEventListener('change', atualizarMascaraPeritoValor);
            atualizarMascaraPeritoValor();
        }

        const draftController = overlayDraftApi.createController({
            $, modalEl, warn, atualizarResumoPlanilha, adicionarLinhaPeridoDiverso,
            adicionarDepositoRecursal, adicionarPagamentoAntecipado,
            aplicarEstiloRecuperacaoJudicial, atualizarDropdownsPlanilhas,
            updateHighlight, adicionarDepositoCumprimento
        });
        const queueOverlayDraftSave = draftController.queueSave;
        const restoreOverlayDraft = draftController.restore;
        const depositosController = window.hcalcOverlayDepositos.createController({
            $, queueOverlayDraftSave, aplicarMascaraValor
        });
        const responsabilidadesController = window.hcalcOverlayResponsabilidades.createController({
            $,
            queueOverlayDraftSave,
            carregarPDFJSSeNecessario,
            processarPlanilhaPDF
        });
        
        draftController.setResponsabilidadesApi({
            addPrincipal: responsabilidadesController.addPrincipal,
            addSubsInt: responsabilidadesController.addSubsInt,
            addSolInt: responsabilidadesController.addSolInt,
            criarBoxReclamadaExtra: responsabilidadesController.criarBoxReclamadaExtra
        });

        const responsabilidadesTextoApi = window.hcalcOverlayResponsabilidades.createTextApi({
            $,
            bold
        });

        // Atualiza marcações quando a condição "Devedora Única" muda
        window.addEventListener('hcalc:devedora-unica-changed', (ev) => {
            try {
                const unica = ev && ev.detail && ev.detail.unica;
                const note = document.getElementById('resp-principais-note');
                if (note) {
                    note.textContent = unica ? 'Devedora Única detectada — opções subsidiárias/solidárias desabilitadas.' : 'Marque Rec. Judicial/Falência por empresa na lista acima.';
                }

                // Atualizar títulos de depósitos existentes e aplicar visibilidade/lock
                try {
                    const deps = window.hcalcState?.depositosRecursais || [];
                    deps.forEach(d => {
                        try {
                            const title = document.getElementById(`dep-title-${d.idx}`);
                            if (title) {
                                const reclamadasNow = window.hcalcPartesData?.passivo?.map(r => r.nome) || [];
                                title.textContent = `Depósito Recursal #${d.idx + 1}` + (reclamadasNow.length === 1 ? ' (Única)' : '');
                            }
                            if (typeof window.hcalcAtualizarVisibilidadeDepositoPrincipal === 'function') {
                                window.hcalcAtualizarVisibilidadeDepositoPrincipal(d.idx);
                            }
                        } catch (inner) { /* ignore per-dep */ }
                    });
                } catch (ex) { /* ignore */ }

                // Mostrar/ocultar resumo 'Devedora Única' e sincronizar checkbox Rec. Judicial
                try {
                    let respFieldset = null;
                    const candidate = document.getElementById('resp-subsidiarias') || document.getElementById('resp-solidarias') || document.getElementById('resp-principais-fieldset');
                    if (candidate) respFieldset = candidate.closest('fieldset');
                    if (!respFieldset) {
                        Array.from(document.querySelectorAll('fieldset')).forEach(f => {
                            const lg = f.querySelector('legend');
                            if (lg && /Responsabilidade/i.test(lg.textContent)) respFieldset = f;
                        });
                    }

                    const existingSummary = document.getElementById('resp-unica-summary');
                    if (unica) {
                        // criar/atualizar summary
                        const nome = window.hcalcPartesData?.passivo?.[0]?.nome || '(reclamada)';
                        if (!existingSummary) {
                            const s = document.createElement('div');
                            s.id = 'resp-unica-summary';
                            s.style.cssText = 'padding:8px;margin-bottom:8px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;';
                            const containerRef = document.getElementById('resp-principais-fieldset');
                            if (containerRef && containerRef.parentElement) containerRef.parentElement.insertBefore(s, containerRef);
                        }
                        const sum = document.getElementById('resp-unica-summary');
                        if (sum) {
                            const recChecked = document.getElementById('resp-rec-judicial-unica')?.checked ? 'checked' : '';
                            sum.innerHTML = `<strong style="color:#b45309;">Devedora Única:</strong> <span style="margin-left:8px;font-weight:600">${nome}</span> <label style="margin-left:12px;font-size:12px"><input type="checkbox" id="resp-unica-summary-rec" ${recChecked}> Rec. Judicial/Falência</label>`;
                            const chk = document.getElementById('resp-unica-summary-rec');
                            if (chk) {
                                chk.onchange = (e) => {
                                    const target = document.getElementById('resp-rec-judicial-unica');
                                    if (target) { target.checked = e.target.checked; target.dispatchEvent(new Event('change', { bubbles: true })); }
                                };
                            }
                        }
                        if (respFieldset) respFieldset.classList.add('hidden');

                        // Garantir selects de depósitos travados/selecionados
                        try {
                            const nome = window.hcalcPartesData?.passivo?.[0]?.nome;
                            if (nome) {
                                Array.from(document.querySelectorAll('[id^="dep-depositante-"]')).forEach(s => { try { s.value = nome; s.disabled = true; } catch(e){} });
                            }
                        } catch (e) { /* ignore */ }
                    } else {
                        if (existingSummary) existingSummary.remove();
                        if (respFieldset) respFieldset.classList.remove('hidden');
                        // reabilitar selects de depósitos
                        Array.from(document.querySelectorAll('[id^="dep-depositante-"]')).forEach(s => { try { s.disabled = false; } catch(e){} });
                    }
                } catch (e) { /* ignore */ }

            } catch (e) { /* ignore */ }
        });

        // ==========================================
        const partesController = window.hcalcOverlayPartes.createController({
            $,
            normalizarNomeParaComparacao,
            aplicarEstiloRecuperacaoJudicial
        });
        const isNomeRogerio = partesController.isNomeRogerio;
        partesController.scheduleRefreshDetectedPartes();

        // Aguarda os dados das partes carregarem para atualizar dropdowns e injetar a Principal
        window.addEventListener('hcalc:partes-refreshed', () => {
            try {
                const passivo = window.hcalcPartesData?.passivo || [];

                // 1. Atualiza os dropdowns vazios agora que temos os dados
                if (responsabilidadesController && typeof responsabilidadesController.atualizarDropdownsPlanilhas === 'function') {
                    responsabilidadesController.atualizarDropdownsPlanilhas();
                }

                // 2. Injeta a primeira reclamada como Principal automaticamente
                if (passivo.length > 0 && responsabilidadesController && typeof responsabilidadesController.addPrincipal === 'function') {
                    const container = document.getElementById('resp-principais-dinamico-container');
                    const draftIsRestoring = overlayDraftApi && typeof overlayDraftApi.isRestoring === 'function' ? overlayDraftApi.isRestoring() : false;

                    // Só injeta se estiver vazio e não estiver restaurando um rascunho
                    if (container && container.children.length === 0 && !draftIsRestoring) {
                        responsabilidadesController.addPrincipal(passivo[0].nome);
                    }
                    if (passivo.length > 1 && !draftIsRestoring && typeof responsabilidadesController.inicializarBoxesReclamadasExtras === 'function') {
                        responsabilidadesController.inicializarBoxesReclamadasExtras(passivo);
                    }
                }

                // Se o checkbox de depósitos já estiver marcado (ex.: prep marcou antes das partes chegarem),
                // garantir que os depósitos sejam preenchidos agora que as partes estão disponíveis.
                try {
                    const chkDep = document.getElementById('chk-deposito');
                    if (chkDep && chkDep.checked && typeof preencherDepositosAutomaticos === 'function') {
                        preencherDepositosAutomaticos();
                    }
                } catch (e) { /* ignore */ }
            } catch (e) { console.error('[hcalc] Erro no auto-add principal:', e); }
        });

        // ==========================================
        // FASE 1: Sistema de Fases do Botão
        // ==========================================
        $('btn-abrir-homologacao').onclick = async () => {
            const btn = $('btn-abrir-homologacao');
            const overlayExistente = $('homologacao-overlay');
            if (overlayExistente && overlayExistente.dataset.minimizado === 'true') {
                overlayExistente.dataset.minimizado = 'false';
                overlayExistente.style.display = 'flex';
                overlayExistente.style.pointerEvents = 'all';
                const modal = $('homologacao-modal');
                if (modal) {
                    modal.style.opacity = '1';
                    modal.style.pointerEvents = 'all';
                    modal.dataset.ghost = 'false';
                }
                try { window.pjeActionsDockAcoplarOverlay?.((modal && modal.offsetWidth) || 630); } catch (_) {}
                dbg('Overlay restaurado a partir do estado minimizado.');
                return;
            }

            dbg('btn-abrir-homologacao clicked - intent: restaurar rascunho (sem abrir seletor)');
            mostrarCardProgressoHcalc('Preparando homologação...', 15);

            // Valida se o sistema tem dados extraídos ou um rascunho salvo COM dados reais antes de prosseguir
            const raw = overlayDraftApi && typeof overlayDraftApi.loadRaw === 'function' ? overlayDraftApi.loadRaw(warn) : null;
            const sf = raw && raw.staticFields ? raw.staticFields : {};
            const draftTemDadosPlanilha = !!(
                (raw && raw.state && raw.state.planilhaCarregada && raw.state.planilhaExtracaoData && (raw.state.planilhaExtracaoData.verbas || raw.state.planilhaExtracaoData.idPlanilha)) ||
                (sf['val-credito'] && String(sf['val-credito'].value || '').trim()) ||
                (sf['val-id'] && String(sf['val-id'].value || '').trim())
            );
            const hasDraft = draftTemDadosPlanilha;
            const hasPlanilha = window.hcalcState && window.hcalcState.planilhaCarregada && window.hcalcState.planilhaExtracaoData;

            if (!hasDraft && !hasPlanilha) {
                const uidAtivo = (typeof window.hcalcDetectarIdDocumento === 'function') ? window.hcalcDetectarIdDocumento() : null;
                if (!uidAtivo) {
                    fecharCardProgressoHcalc();
                    if (typeof window.hcalcAbrirDialogCarregarPlanilha === 'function') {
                        window.hcalcAbrirDialogCarregarPlanilha('Nenhum documento ativo foi detectado na tela.');
                    } else {
                        try { document.getElementById('input-planilha-pdf').click(); } catch (e) {}
                    }
                    return;
                }

                btn.textContent = `⏳ Lendo Id ${uidAtivo}...`;
                btn.disabled = true;
                mostrarCardProgressoHcalc(`Lendo planilha ativa (Id ${uidAtivo}) via API...`, 35);
                try {
                    const dados = await window.carregarPlanilhaPorUidBotao(uidAtivo);
                    const valida = (typeof window.hcalcEhPlanilhaValida === 'function') ? window.hcalcEhPlanilhaValida(dados) : Boolean(dados && dados.sucesso);
                    if (!valida) {
                        throw new Error(`O documento ativo (Id ${uidAtivo}) não é uma planilha de cálculos válida.`);
                    }
                    window.hcalcState.planilhaExtracaoData = dados;
                    window.hcalcState.planilhaCarregada = true;
                    if (window.hcalcAtualizarResumoPlanilha) window.hcalcAtualizarResumoPlanilha(dados);
                    if (typeof atualizarDropdownsPlanilhas === 'function') atualizarDropdownsPlanilhas();
                    if (window.hcalcClearOverlayDraft) window.hcalcClearOverlayDraft();
                    btn.textContent = '⏳ Abrindo Homologação...';
                    dbg('Planilha ativa extraída via API com sucesso; seguindo direto para FASE 3:', uidAtivo);
                } catch (errAuto) {
                    dbg('Leitura automática do documento ativo falhou ou não é planilha:', errAuto && errAuto.message);
                    fecharCardProgressoHcalc();
                    window.hcalcState.planilhaCarregada = false;
                    btn.textContent = '🧮 Homologação de Cálculos';
                    btn.disabled = false;
                    const msgMotivo = (errAuto && errAuto.code === 'NOT_PDF')
                        ? `O documento ativo na tela (Id ${uidAtivo}) não é um PDF de planilha de cálculos.`
                        : `O documento ativo na tela (Id ${uidAtivo}) não é uma planilha de cálculos válida.`;
                    if (typeof window.hcalcAbrirDialogCarregarPlanilha === 'function') {
                        window.hcalcAbrirDialogCarregarPlanilha(msgMotivo);
                    } else {
                        try { document.getElementById('input-planilha-pdf').click(); } catch (e) {}
                    }
                    return;
                } finally {
                    btn.disabled = false;
                    if (!window.hcalcState.planilhaCarregada) {
                        btn.textContent = '🧮 Homologação de Cálculos';
                    }
                }
            }
            
            // ATENÇÃO: O script agora segue a execução para forçar o executarPrep() a extrair recursos e Links,
            // e o draft será restaurado adequadamente depois que a UI estiver montada.

            dbg('FASE 3: Clique em Gerar Homologação');
            mostrarCardProgressoHcalc('Consultando partes, timeline, sentença e acórdãos...', 60);
            try {
                const peritosConh = window.hcalcPeritosConhecimentoDetectados || [];
                const partesData = window.hcalcPartesData || {};
                const prep = await executarPrep(partesData, peritosConh);
                mostrarCardProgressoHcalc('Preenchendo campos do painel de homologação...', 88);

                window.hcalcLastPrepResult = prep;
                console.log('[INICIALIZAÇÃO] executarPrep retornou prep:', {
                    depositosCount: Array.isArray(prep?.depositos) ? prep.depositos.length : 0,
                    depositosSample: (prep?.depositos || []).slice(0,5)
                });
                window.hcalcPrepResult = prep;

                window.hcalcTimelineData = {
                    sentenca: prep.sentenca.data ? { data: prep.sentenca.data, href: prep.sentenca.href } : null,
                    acordaos: prep.acordaos,
                    editais: prep.editais
                };

                const labelDeposito = $('label-chk-deposito');
                if (labelDeposito) {
                    // Riscar apenas se não houver acórdão E também não houver depósito válido encontrado
                    labelDeposito.style.textDecoration = (prep.acordaos.length === 0 && prep.depositos.length === 0) ? 'line-through' : 'none';
                }

                const linkSentencaContainer = $('link-sentenca-container');
                if (linkSentencaContainer) {
                    linkSentencaContainer.innerHTML = '';
                    if (prep.sentenca.data) {
                        const info = [];
                        if (prep.sentenca.custas) info.push(`Custas: R$${prep.sentenca.custas}`);
                        if (prep.sentenca.responsabilidade) info.push(`Resp: ${prep.sentenca.responsabilidade}`);
                        if (prep.pericia.peritosComAjJt.length > 0) {
                            info.push(`Hon.Periciais: ${prep.pericia.peritosComAjJt.length} AJ-JT detectado(s)`);
                        } else if (prep.sentenca.honorariosPericiais.length > 0) {
                            info.push(`Hon.Periciais: ${prep.sentenca.honorariosPericiais.map(h => 'R$' + h.valor + (h.trt ? ' (TRT)' : '')).join(', ')}`);
                        }

                        linkSentencaContainer.innerHTML = `<span style="font-size:12px; color:#16a34a;">Sentença: ${prep.sentenca.data}${info.length ? ' | ' + info.join(' | ') : ''}</span>`;
                    }
                }

                const linkSentencaAcordaoContainer = $('link-sentenca-acordao-container');
                if (linkSentencaAcordaoContainer) {
                    linkSentencaAcordaoContainer.innerHTML = '';

                    if (prep.sentenca.href) {
                        const sentencaLink = document.createElement('a');
                        sentencaLink.href = '#';
                        sentencaLink.innerHTML = `<i class="fas fa-crosshairs"></i> Sentença${prep.sentenca.data ? ' - ' + prep.sentenca.data : ''}`;
                        sentencaLink.style.cssText = 'display:block; color:#16a34a; font-size:12px; margin-bottom:5px; text-decoration:none; font-weight:600; cursor:pointer;';
                        sentencaLink.addEventListener('click', (e) => {
                            e.preventDefault();
                            destacarElementoNaTimeline(prep.sentenca.href);
                        });
                        linkSentencaAcordaoContainer.appendChild(sentencaLink);
                    }

                    if (prep.acordaos.length > 0) {
                        prep.acordaos.forEach((acordao, i) => {
                            if (acordao.href) {
                                const lbl = prep.acordaos.length > 1 ? `Acórdão ${i + 1}` : 'Acórdão';
                                const a = document.createElement('a');
                                a.href = '#';
                                a.innerHTML = `<i class="fas fa-crosshairs"></i> ${lbl}${acordao.data ? ' - ' + acordao.data : ''}`;
                                a.style.cssText = 'display:block; color:#00509e; font-size:12px; margin-top:5px; text-decoration:none; cursor:pointer;';
                                a.addEventListener('click', (e) => {
                                    e.preventDefault();
                                    destacarElementoNaTimeline(acordao.href);
                                });
                                linkSentencaAcordaoContainer.appendChild(a);
                            }
                        });

                        // RECURSOS COM ANEXOS (integrado de rec.js v1.0)
                        if (prep.depositos.length > 0) {
                            renderizarCardsRecursos(linkSentencaAcordaoContainer, prep.depositos, {
                                externo: false,
                                titulo: `Recursos das Reclamadas (${prep.depositos.length})`
                            });
                        }
                    } else {
                        // Aviso quando não há acórdão
                        const avisoDiv = document.createElement('div');
                        avisoDiv.style.cssText = 'margin-top:8px; padding:8px; background:#fef2f2; border:1px solid #ef4444; border-radius:4px;';
                        avisoDiv.innerHTML = `<span style="font-size:12px; color:#dc2626; font-weight:600;">⚠ Não há Acórdão</span>`;
                        linkSentencaAcordaoContainer.appendChild(avisoDiv);
                    }
                }

                // Preencher card de Conferência de Acórdão
                try {
                    const conf = prep.conferenciaAcordao || null;
                    const confContainer = $('conferencia-acordao-container');
                    const confBody = $('conferencia-acordao-body');
                    if (conf && confBody && confContainer) {
                        confContainer.classList.remove('hidden');
                        const lines = [];
                        lines.push(`<div><strong>Status:</strong> ${conf.ok ? '✅ OK' : '❌ Não OK'}</div>`);
                        if (conf.despacho) {
                            lines.push(`<div><strong>Despacho:</strong> ${conf.despacho.data ? conf.despacho.data : ''} ${conf.despacho.uid ? ' (uid: ' + conf.despacho.uid + ')' : ''}</div>`);
                        }
                        if (conf.analise) {
                            const a = conf.analise;
                            lines.push(`<div style="margin-top:6px"><strong>Análise:</strong></div>`);
                            lines.push(`<div>Sentença mantida: ${a.mantidaSentenca ? '✅' : '❌'}</div>`);
                            lines.push(`<div>Exclusão de reclamadas: ${Array.isArray(a.exclusaoReclamadas) && a.exclusaoReclamadas.length ? a.exclusaoReclamadas.join(', ') : 'nenhuma'}</div>`);
                            lines.push(`<div>Rearbitramento de custas: ${a.rearbitramentoCustas ? '✅' : '❌'}</div>`);
                            lines.push(`<div>CTPS anotação: ${a.ctpsAnotacao ? '✅' : '❌'}</div>`);
                            lines.push(`<div>FGTS depósito: ${a.fgtsDeposito ? '✅' : '❌'}</div>`);
                        }
                        confBody.innerHTML = lines.join('');
                    } else if (confContainer && confBody) {
                        confContainer.classList.add('hidden');
                        confBody.innerHTML = '';
                    }
                } catch (e) { console.warn('[hcalc] falha ao preencher conferenciaAcordao:', e); }

                // Preencher custas e acórdãos (função compartilhada com processo relacionado)
                aplicarCustasDoPrep(prep, { isCumprimento: !!window.hcalcState.cumprimentoSentenca });

                // Depósitos recursais (função compartilhada com processo relacionado)
                aplicarDepositosDoPrep(prep, {
                    isCumprimento: !!window.hcalcState.cumprimentoSentenca,
                    force: false
                });

                // Editais — exibir como texto informativo (sem links clicáveis)
                const editaisContainer = $('links-editais-container');
                const editaisLista = $('links-editais-lista');
                if (editaisContainer && editaisLista) {
                    editaisLista.innerHTML = '';
                    if (prep.editais.length > 0) {
                        editaisContainer.classList.remove('hidden');
                        editaisLista.innerHTML = prep.editais.map((e, i) =>
                            `<span style="display:inline-block; margin-right:10px; color:#374151; font-size:12px;">` +
                            `Edital ${i + 1}${e.data ? ' (' + e.data + ')' : ''}` +
                            `</span>`
                        ).join('');
                    } else {
                        editaisContainer.classList.add('hidden');
                    }
                }

                // ==========================================
                // REGRAS AUTO-PREENCHIMENTO (prep sobrepõe defaults)
                // ==========================================

                // REGRA 2: Perito conhecimento + TRT / AJ-JT match
                const peritoTipoEl = $('perito-tipo-pag');
                const peritoValorEl = $('val-perito-valor');
                const peritoDataEl = $('val-perito-data');
                const peritosAjJtReais = (prep.pericia.peritosComAjJt || []).filter(p => p && p.origem !== 'planilha_juntada');
                if (peritosAjJtReais.length > 0) {
                    // Perito casou com AJ-JT — pago pelo TRT
                    const match = peritosAjJtReais[0];
                    if (peritoTipoEl) peritoTipoEl.value = 'trt';
                    if (peritoValorEl) peritoValorEl.value = match.idAjJt || '';
                } else if (prep.sentenca.honorariosPericiais.length > 0 && (!(window.hcalcPeritosConhecimentoDetectados || []).length)) {
                    // Honorários periciais na sentença (casos antigos onde o perito
                    // não aparece na busca de partes). Preenche campos e marca a
                    // seção de perícia para permitir edição manual adicional.
                    const hon = prep.sentenca.honorariosPericiais[0];
                    if (hon.trt && peritoTipoEl) {
                        peritoTipoEl.value = 'trt';
                    }
                    // Sempre preencher valor se detectado
                    if (peritoValorEl && !peritoValorEl.value) {
                        peritoValorEl.value = 'R$' + hon.valor;
                    }

                    // Marcar a checkbox e expor campos de perícia de conhecimento
                    const chkPeritoConh = $('chk-perito-conh');
                    if (chkPeritoConh) {
                        chkPeritoConh.checked = true;
                        chkPeritoConh.dispatchEvent(new Event('change', { bubbles: true }));
                    }

                    // Preencher o campo de nomes com um marcador informando
                    // que foi detectado na sentença; o usuário pode editar
                    // ou acrescentar nomes manualmente separados por '|'.
                    const peritoNomeEl = $('val-perito-nome');
                    const etiqueta = prep.sentenca.honorariosPericiais
                        .map(h => (h.nome ? h.nome : 'Detectado em sentença — revisar'))
                        .join(' | ');
                    if (peritoNomeEl && !peritoNomeEl.value) {
                        peritoNomeEl.value = etiqueta;
                    }

                    // Atualiza a variável detectada global para que o gerador
                    // de decisão utilize esse nome automaticamente.
                    try {
                        window.hcalcPeritosConhecimentoDetectados = etiqueta.split('|').map(s => s.trim()).filter(Boolean);
                    } catch (e) {
                        console.warn('[hcalc] falha ao setar peritos detectados:', e);
                    }
                }
                // Data da sentença no campo de data do perito
                if (prep.sentenca.data && peritoDataEl && !peritoDataEl.value) {
                    peritoDataEl.value = prep.sentenca.data;
                }

                // REGRA 3 e 4: Responsabilidade (subsidiária / solidária)
                const respTipoEl = $('resp-tipo');
                const respSubOpcoes = $('resp-sub-opcoes');
                const passivo = window.hcalcPartesData?.passivo || [];
                if (prep.sentenca.responsabilidade && respTipoEl) {
                    if (prep.sentenca.responsabilidade === 'subsidiaria') {
                        respTipoEl.value = 'subsidiarias';
                        if (respSubOpcoes) respSubOpcoes.classList.remove('hidden');
                    } else if (prep.sentenca.responsabilidade === 'solidaria') {
                        respTipoEl.value = 'solidarias';
                        if (respSubOpcoes) respSubOpcoes.classList.add('hidden');
                    }
                } else if (passivo.length <= 1 && respTipoEl) {
                    respTipoEl.value = 'unica';
                    if (respSubOpcoes) respSubOpcoes.classList.add('hidden');
                }
                aplicarResponsabilidadeAutomatica(prep);

                // REGRA 5: Custas — já aplicadas por aplicarCustasDoPrep acima

                // REGRA 6: hsusp → Honorários Adv. Réu com condição suspensiva
                const chkHonReu = $('chk-hon-reu');
                const honReuCampos = $('hon-reu-campos');
                if (prep.sentenca.hsusp) {
                // Desmarcar "Não há" e forçar suspensiva quando sentença tem condição suspensiva
                if (chkHonReu) chkHonReu.checked = false;
                if (honReuCampos) honReuCampos.classList.remove('hidden');

                const radSusp = document.querySelector('input[name="rad-hon-reu"][value="suspensiva"]');
                if (radSusp) radSusp.checked = true;
            }
            // else: manter default do HTML (chk-hon-reu desmarcado = campos visíveis)

                // REGRA 7: Arquivo .PJC acompanha cálculo (detectado via API de cálculos do processo)
                const pjcEl = $('calc-pjc');
                if (pjcEl && !pjcEl.disabled) {
                    pjcEl.checked = !!prep.temCalculoPje;
                    console.log('[hcalc] .PJC detectado via API de cálculos:', prep.temCalculoPje, '-> calc-pjc.checked =', pjcEl.checked);
                }
                // Restaura rascunho ANTES de aplicar dados recém-extraídos da planilha,
                // para que um rascunho vazio salvo durante a inicialização não apague os valores da planilha
                restoreOverlayDraft();

                // ==========================================
                // PREENCHER COM DADOS DA PLANILHA (PRIORIDADE)
                // ==========================================
                if (window.hcalcState.planilhaExtracaoData) {
                    const dados = window.hcalcState.planilhaExtracaoData;
                    dbg('Preenchendo campos do overlay com planilhaExtracaoData:', dados);

                    if (dados.idPlanilha && $('val-id')) $('val-id').value = dados.idPlanilha;
                    if (dados.verbas && $('val-credito')) $('val-credito').value = dados.verbas;

                    // FGTS: preencher valor + ajustar checkbox
                    if ($('val-fgts') && $('calc-fgts')) {
                        const temFgts = dados.fgts && dados.fgts !== '0,00' && dados.fgts !== '0';

                        if (temFgts) {
                            $('val-fgts').value = dados.fgts;
                            $('calc-fgts').checked = true;
                        } else {
                            // Sem FGTS detectado → desmarcar checkbox (que vem marcado por padrão)
                            $('calc-fgts').checked = false;
                        }
                        $('calc-fgts').dispatchEvent(new Event('change', { bubbles: true }));
                    }

                    // INSS: preencher valores + ajustar checkbox se não há nenhum
                    if (dados.inssTotal && $('val-inss-total')) $('val-inss-total').value = dados.inssTotal;
                    if (dados.inssAutor && $('val-inss-rec')) $('val-inss-rec').value = dados.inssAutor;

                    // Verificar se não há INSS nenhum
                    const semInssTotal = !dados.inssTotal || dados.inssTotal === '0,00' || dados.inssTotal === '0';
                    const semInssAutor = !dados.inssAutor || dados.inssAutor === '0,00' || dados.inssAutor === '0';

                    if (semInssTotal && semInssAutor && $('ignorar-inss')) {
                        $('ignorar-inss').checked = true;
                        $('ignorar-inss').dispatchEvent(new Event('change', { bubbles: true }));
                    }

                    // Custas: usa a mesma função compartilhada (planilha vs sentença da fonte atual)
                    if (dados.custas) {
                        aplicarCustasDoPrep(prep, { isCumprimento: !!window.hcalcState.cumprimentoSentenca });
                    }

                    if (dados.dataAtualizacao && $('val-data')) $('val-data').value = dados.dataAtualizacao;
                    if (dados.honAutor && $('val-hon-autor')) $('val-hon-autor').value = dados.honAutor;

                    // Perito: preencher nome + valor + data da planilha quando detectados na planilha
                    if (dados.peritoValor) {
                        if ($('perito-tipo-pag')) {
                            $('perito-tipo-pag').value = 'reclamada';
                            $('perito-tipo-pag').dispatchEvent(new Event('change', { bubbles: true }));
                        }
                        if ($('val-perito-valor')) $('val-perito-valor').value = 'R$' + dados.peritoValor;
                        if (dados.dataAtualizacao && $('val-perito-data')) $('val-perito-data').value = dados.dataAtualizacao;
                    }
                    if (dados.peritoNome && $('val-perito-nome')) $('val-perito-nome').value = dados.peritoNome;
                    if (dados.peritoNome || dados.peritoValor) {
                        const chkPeritoConh = $('chk-perito-conh');
                        if (chkPeritoConh && !chkPeritoConh.checked) {
                            chkPeritoConh.checked = true;
                            chkPeritoConh.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                        const peritoConhCampos = $('perito-conh-campos');
                        if (peritoConhCampos) peritoConhCampos.classList.remove('hidden');
                        const fieldsetPericiaConh = $('fieldset-pericia-conh');
                        if (fieldsetPericiaConh) fieldsetPericiaConh.classList.remove('hidden');
                    }

                    // Honorários da reclamada: preencher valor + marcar checkbox automaticamente
                    if (dados.honReu && $('val-hon-reu')) {
                        $('val-hon-reu').value = dados.honReu;

                        // Marcar radio "com valor" se existir
                        const radComValor = document.querySelector('input[name="rad-hon-reu-tipo"][value="valor"], input[name="hon-reu-tipo"][value="valor"]');
                        if (radComValor) {
                            radComValor.checked = true;
                            radComValor.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                    }

                    // Aplicar IRPF se tributável
                    if (dados.irpfIsento === false) {
                        const irpfTipoEl = document.getElementById('irpf-tipo');
                        if (irpfTipoEl && irpfTipoEl.options.length > 1) {
                            irpfTipoEl.value = irpfTipoEl.options[1].value; // primeiro != 'isento'
                            irpfTipoEl.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                    }

                    // Auto-selecionar origem como PJeCalc
                    if ($('calc-origem')) $('calc-origem').value = 'pjecalc';
                }

                // Mostrar card colapsado se planilha foi carregada (Fase 3)
                const resumoCard = $('resumo-extracao-card');
                if (resumoCard && window.hcalcState.planilhaExtracaoData) {
                    resumoCard.style.display = 'block';
                    // Preencher conteúdo do card
                    const dados = window.hcalcState.planilhaExtracaoData;
                    const resumoConteudo = $('resumo-conteudo');
                    if (resumoConteudo) {
                        resumoConteudo.innerHTML = `
                            <div class="resumo-item"><strong>ID:</strong> ${dados.idPlanilha || 'N/A'}</div>
                            <div class="resumo-item"><strong>Crédito:</strong> R$ ${dados.verbas || '0,00'}</div>
                            ${dados.fgts ? `<div class="resumo-item"><strong>FGTS:</strong> R$ ${dados.fgts}</div>` : ''}
                            <div class="resumo-item"><strong>INSS Total:</strong> R$ ${dados.inssTotal || '0,00'}</div>
                            <div class="resumo-item"><strong>INSS Rec:</strong> R$ ${dados.inssAutor || '0,00'}</div>
                            ${dados.custas ? `<div class="resumo-item"><strong>Custas:</strong> R$ ${dados.custas}</div>` : ''}
                            <div class="resumo-item"><strong>Data:</strong> ${dados.dataAtualizacao || 'N/A'}</div>
                            ${dados.periodoCalculo ? `<div class="resumo-item"><strong>Período:</strong> ${dados.periodoCalculo}</div>` : ''}
                            ${dados.irpfIsento === false ? `<div class="resumo-item" style="color:#b45309"><strong>IRPF:</strong> Tributável</div>` : ''}
                        `;
                    }
                }

                // Preencher esclarecimentos do perito Rogério (Apresentação de Esclarecimentos ao Laudo Pericial + Rogério)
                if (prep && prep.esclarecimentosRogerio && prep.esclarecimentosRogerio.uid) {
                    const colEscl = $('col-esclarecimentos');
                    const chkEscl = $('calc-esclarecimentos');
                    const inpPecaPerito = $('calc-peca-perito');
                    if (colEscl) colEscl.classList.remove('hidden');
                    if (chkEscl) chkEscl.checked = true;
                    if (inpPecaPerito) {
                        inpPecaPerito.classList.remove('hidden');
                        inpPecaPerito.value = prep.esclarecimentosRogerio.uid;
                    }
                    dbg('Esclarecimentos do perito Rogério preenchidos:', prep.esclarecimentosRogerio.uid);
                }

                // Salva o rascunho atualizado já com os dados preenchidos da planilha
                try { saveOverlayDraft(); } catch (e) {}

                // Se cumprimento de sentença já veio marcado do rascunho, carrega o card do processo principal
                if ($('chk-cumprimento')?.checked) {
                    window.hcalcState.cumprimentoSentenca = true;
                    carregarDadosProcessoRelacionado({ forceReload: false, preservarManuais: true });
                }

                // Garante que calc-pjc reflita a detecção da API caso não esteja bloqueado pelo perito Rogério
                const pjcElFinal = $('calc-pjc');
                if (pjcElFinal && !pjcElFinal.disabled) {
                    pjcElFinal.checked = !!prep.temCalculoPje;
                }

                const ovEl = $('homologacao-overlay');
                if (ovEl) {
                    ovEl.style.justifyContent = 'flex-end';
                    ovEl.style.alignItems = 'flex-start';
                    ovEl.style.display = 'flex';
                }
                fecharCardProgressoHcalc();
                const modalEl = $('homologacao-modal');
                try { window.pjeActionsDockAcoplarOverlay?.((modalEl && modalEl.offsetWidth) || 630); } catch (_) {}
                if (btn) { btn.textContent = '🧮 Homologação de Cálculos'; btn.disabled = false; }
                dbg('Overlay exibido para o usuario.');

                updateHighlight();
            } catch (e) {
                fecharCardProgressoHcalc();
                err('Erro no handler do botao Gerar Homologacao:', e);
                alert('Erro ao abrir assistente. Verifique o console (F12).');
                return;
            }
        };

        // ==========================================
        // FASE 2: Handler do Input File (Carregar Planilha) - UNIFICADO
        // ==========================================
        const fileInput = document.getElementById('input-planilha-pdf');
        if (fileInput && !fileInput._hcalcBound) {
            fileInput._hcalcBound = true;
            fileInput.addEventListener('change', async (e) => {
                const file = e.target.files[0];
                if (!file) return;

                const btn = $('btn-abrir-homologacao');
                btn.textContent = '⏳ Processando...';
                btn.disabled = true;

                try {
                    // Configurar PDF.js (primeira vez)
                    const loaded = await carregarPDFJSSeNecessario();
                    if (!loaded) {
                        throw new Error('PDF.js não disponível');
                    }

                    // Processar planilha
                    const dados = await processarPlanilhaPDF(file);

                    if (dados.sucesso) {
                        // Salvar no state
                        window.hcalcState.planilhaExtracaoData = dados;
                        window.hcalcState.planilhaCarregada = true;
                        dbg('Planilha processada e salva em state:', dados);

                        // Atualizar card/resumo
                        if (window.hcalcAtualizarResumoPlanilha) {
                            window.hcalcAtualizarResumoPlanilha(dados);
                        }

                        // Atualizar dropdowns de linhas extras com a planilha principal recém-carregada
                        atualizarDropdownsPlanilhas();

                        // Atualizar botão
                        btn.textContent = '✓ Dados Extraídos';
                        btn.style.background = '#10b981';
                        btn.disabled = false;

                        // Limpar o rascunho em FASE 2 para impedir que campos vazios do DOM sejam salvos e sobreponham a Fase 3
                        if (window.hcalcClearOverlayDraft) {
                            window.hcalcClearOverlayDraft();
                        }

                        dbg('Planilha extraída:', dados);

                        // Já executa a homologação automaticamente após carregar o PDF
                        btn.textContent = '🧮 Homologação de Cálculos';
                        btn.style.background = '#00509e';
                        setTimeout(() => {
                            if (typeof btn.onclick === 'function') btn.onclick();
                        }, 150);
                    } else {
                        throw new Error(dados.erro || 'Erro desconhecido');
                    }
                } catch (error) {
                    console.error('[HCalc] Erro ao processar PDF:', error.message);
                    alert('Erro ao processar PDF: ' + error.message);
                    btn.textContent = '🧮 Homologação de Cálculos';
                    btn.disabled = false;
                    window.hcalcState.planilhaCarregada = false;
                }
            });
        }

        $('btn-reload-planilha').onclick = () => {
            const inputFile = $('input-planilha-pdf');
            inputFile.click();
        };

        $('btn-minimizar').onclick = (e) => {
            e.preventDefault();
            const overlay = $('homologacao-overlay');
            if (overlayDraftApi && typeof overlayDraftApi.save === 'function') {
                try { overlayDraftApi.save(); } catch (errSave) { /* noop */ }
            }
            overlay.dataset.minimizado = 'true';
            overlay.style.display = 'none';
            overlay.style.pointerEvents = 'none';
            dbg('Overlay minimizado pelo usuário (estado preservado para recuperação).');
        };

        $('btn-fechar').onclick = (e) => {
            e.preventDefault();  // Previne scroll indesejado
            const modal = $('homologacao-modal');
            const overlay = $('homologacao-overlay');
            modal.style.opacity = '1';
            modal.style.pointerEvents = 'all';
            modal.dataset.ghost = 'false';
            overlay.dataset.minimizado = 'false';
            overlay.style.display = 'none';
            overlay.style.pointerEvents = 'none';
            // LIMPAR REFERÊNCIAS DOM: v1.8 usa método centralizado
            window.hcalcState.resetPrep();
            console.log('[hcalc] Estado resetado via hcalcState.resetPrep()');
        };
        $('homologacao-overlay').onclick = null;

        function atualizarVisibilidadeConcordancia() {
            const autorVal = $('calc-autor') ? $('calc-autor').value : 'autor';
            const lblAmbas = $('lbl-concordancia-ambas');
            const radAmbas = $('calc-conc-ambas');
            const radTacita = $('calc-conc-tacita');
            const esconderAmbas = autorVal === 'reclamada';
            if (lblAmbas) lblAmbas.classList.toggle('hidden', esconderAmbas);
            if (esconderAmbas && radAmbas && radAmbas.checked && radTacita) {
                radTacita.checked = true;
            }
        }

        $('calc-origem').onchange = (e) => { $('col-pjc').classList.toggle('hidden', e.target.value !== 'pjecalc'); };
        $('calc-autor').onchange = (e) => {
            $('col-esclarecimentos').classList.toggle('hidden', e.target.value !== 'perito');
            atualizarVisibilidadeConcordancia();
        };
        atualizarVisibilidadeConcordancia();
        $('calc-esclarecimentos').onchange = (e) => { $('calc-peca-perito').classList.toggle('hidden', !e.target.checked); };

        $('calc-fgts').onchange = (e) => {
            const isChecked = e.target.checked;
            $('fgts-opcoes').classList.toggle('hidden', !isChecked);
            $('row-fgts-valor').classList.toggle('hidden', !isChecked);
            updateHighlight();
        };
        $('calc-indice').onchange = (e) => { $('col-juros-val').classList.toggle('hidden', e.target.value !== 'tr'); };
        $('ignorar-hon-autor').onchange = (e) => { $('val-hon-autor').classList.toggle('hidden', e.target.checked); updateHighlight(); };
        $('ignorar-inss').onchange = (e) => {
            $('val-inss-rec').classList.toggle('hidden', e.target.checked);
            $('val-inss-total').classList.toggle('hidden', e.target.checked);
            updateHighlight();
        };
        $('irpf-tipo').onchange = (e) => { $('irpf-campos').classList.toggle('hidden', e.target.value === 'isento'); };

        responsabilidadesController.initEventHandlers();

        // Garantir visibilidade correta dos fieldsets integrais: ambos PAI e FILHO devem estar marcados
        function enforceIntegralVisibility() {
            try {
                if ($('resp-subsidiarias-integral-fieldset')) {
                    const isSubAtiva = $('resp-subsidiarias') && $('resp-subsidiarias').checked;
                    const isSubIntAtiva = $('resp-sub-integral') && $('resp-sub-integral').checked;
                    $('resp-subsidiarias-integral-fieldset').classList.toggle('hidden', !(isSubAtiva && isSubIntAtiva));
                }

                if ($('resp-solidarias-integral-fieldset')) {
                    const isSolAtiva = $('resp-solidarias') && $('resp-solidarias').checked;
                    const isSolIntAtiva = $('resp-sol-integral') && $('resp-sol-integral').checked;
                    $('resp-solidarias-integral-fieldset').classList.toggle('hidden', !(isSolAtiva && isSolIntAtiva));
                }
            } catch (e) { /* ignore */ }
        }

        // Escutar mudanças relevantes para manter sincronização (pais e filhos)
        ['resp-subsidiarias','resp-sub-integral','resp-solidarias','resp-sol-integral'].forEach(id => {
            const el = $(id);
            if (el) el.addEventListener('change', enforceIntegralVisibility);
        });

        // Estado inicial
        enforceIntegralVisibility();

        function aplicarEstiloRecuperacaoJudicial() {
            return responsabilidadesController.aplicarEstiloRecuperacaoJudicial();
        }

        function atualizarDropdownsPlanilhas() {
            return responsabilidadesController.atualizarDropdownsPlanilhas();
        }

        function adicionarLinhaPeridoDiverso() {
            return responsabilidadesController.adicionarLinhaPeridoDiverso();
        }

        $('chk-hon-reu').onchange = (e) => {
            // Lógica invertida: marcado = "Não há" = esconde campos
            $('hon-reu-campos').classList.toggle('hidden', e.target.checked);
        };

        // Controlar exibição de campo percentual vs valor
        document.querySelectorAll('input[name="rad-hon-reu-tipo"]').forEach(radio => {
            radio.addEventListener('change', (e) => {
                const isPercentual = e.target.value === 'percentual';
                $('hon-reu-perc-campo').classList.toggle('hidden', !isPercentual);
                $('hon-reu-valor-campo').classList.toggle('hidden', isPercentual);
            });
        });

        $('chk-perito-conh').onchange = (e) => { $('perito-conh-campos').classList.toggle('hidden', !e.target.checked); };

        // CORREÇÃO 4: Event listener simplificado - guard interno em preencherDepositosAutomaticos
        $('chk-deposito').onchange = (e) => {
            // Toggle visibilidade
            $('deposito-campos').classList.toggle('hidden', !e.target.checked);

            // Preencher automaticamente se marcado (safe: tem guard para jaTemCampos)
            if (e.target.checked) {
                preencherDepositosAutomaticos();
            }
        };

        // ==========================================
        // FUNÇÕES COMPARTILHADAS: CARD DE RECURSOS, CUSTAS, DEPÓSITOS E PROCESSO PRINCIPAL
        // ==========================================

        function renderizarCardsRecursos(containerEl, depositos, opts = {}) {
            if (!containerEl || !Array.isArray(depositos) || depositos.length === 0) return;
            const externo = !!opts.externo;
            const titulo = opts.titulo || `Recursos das Reclamadas (${depositos.length})`;
            const recDiv = document.createElement('div');
            recDiv.style.cssText = 'margin-top:8px; padding:6px; background:#fffde7; border:1px solid #fbbf24; border-radius:4px;';
            recDiv.innerHTML = `<strong style="font-size:11px;color:#92400e">📎 ${titulo}</strong>`;

            const corBadge = { 'Depósito': '#10b981', 'Garantia': '#f59e0b', 'Custas': '#ef4444', 'Anexo': '#6b7280' };

            depositos.forEach((dep, depIdx) => {
                const card = document.createElement('div');
                card.className = 'rec-recurso-card';
                card.dataset.href = dep.href || '';

                let anexosHtml = '';
                if (dep.anexos && dep.anexos.length > 0) {
                    anexosHtml = `<div class="rec-anexos-lista">` +
                        dep.anexos.map((ax, axIdx) =>
                            `<div class="rec-anexo-item" data-dep-idx="${depIdx}" data-ax-idx="${axIdx}">
                            <span class="rec-anexo-badge" style="background:${corBadge[ax.tipo] || '#6b7280'}">${ax.tipo}</span>
                            <code class="rec-anexo-id">${ax.id || 'sem id'}</code>
                            <span style="font-size:10px;color:#6b7280;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:120px" title="${ax.texto}">${(ax.texto || '').substring(0, 40)}</span>
                        </div>`
                        ).join('') +
                        `</div>`;
                }

                card.innerHTML = `
                <div style="display:flex;align-items:center;gap:6px;margin-bottom:3px">
                    <span class="rec-tipo-badge">${dep.tipo || 'RO'}</span>
                    <span style="font-size:11px;color:#92400e;font-weight:600;flex:1">${dep.depositante || 'Parte não identificada'}</span>
                    ${dep.polo ? `<span style="font-size:9px;background:${dep.polo === 'PASSIVO' ? '#dc2626' : '#2563eb'};color:#fff;padding:1px 4px;border-radius:3px;margin-left:4px;font-weight:600">${dep.polo}</span>` : ''}
                    <span style="font-size:10px;color:#6b7280">${dep.data || 'sem data'}</span>
                    ${dep.anexos && dep.anexos.length > 0 ? `<span class="rec-seta-toggle">▶ ${dep.anexos.length} anexo${dep.anexos.length > 1 ? 's' : ''}</span>` : ''}
                </div>
                ${anexosHtml}`;

                card.addEventListener('click', e => {
                    const axItem = e.target.closest('.rec-anexo-item');
                    if (axItem) {
                        e.stopPropagation();
                        const axIdx = parseInt(axItem.dataset.axIdx, 10);
                        const ax = dep.anexos[axIdx];
                        if (!ax) return;

                        if (externo) {
                            const urlAnexo = (dep.idProcesso && ax.id)
                                ? `${location.origin}/pjekz/processo/${dep.idProcesso}/detalhe?documentoId=${ax.id}`
                                : dep.href;
                            if (urlAnexo) window.open(urlAnexo, '_blank', 'noopener');
                            return;
                        }

                        if (dep.href) try { destacarElementoNaTimeline(dep.href); } catch (e2) { console.error('[hcalc]', e2); }
                        setTimeout(async () => {
                            try {
                                const item = encontrarItemTimeline(dep.href);
                                if (item) {
                                    await expandirAnexos(item);
                                    const links = item.querySelectorAll('a.tl-documento[id^="anexo_"]');
                                    let alvo = null;
                                    if (ax.id) {
                                        alvo = Array.from(links).find(l => l.textContent.includes(ax.id));
                                    }
                                    alvo = alvo || links[axIdx] || links[0];
                                    if (alvo) safeDispatch(alvo, 'click', { bubbles: true, cancelable: true });
                                } else if (ax.elemento && ax.elemento.isConnected) {
                                    safeDispatch(ax.elemento, 'click', { bubbles: true, cancelable: true });
                                }
                            } catch (e3) { console.error('[hcalc] Erro ao clicar no anexo:', e3); }
                        }, 600);
                        return;
                    }

                    card.classList.toggle('expandido');
                    const seta = card.querySelector('.rec-seta-toggle');
                    if (seta) seta.textContent = card.classList.contains('expandido')
                        ? `\u25bc ${dep.anexos.length} anexo${dep.anexos.length > 1 ? 's' : ''}`
                        : `\u25b6 ${dep.anexos.length} anexo${dep.anexos.length > 1 ? 's' : ''}`;
                    if (!externo && dep.href) {
                        try { destacarElementoNaTimeline(dep.href); } catch (e2) { console.error('[hcalc]', e2); }
                    }
                });

                recDiv.appendChild(card);
            });

            containerEl.appendChild(recDiv);
        }

        function aplicarCustasDoPrep(prepFonte, opts = {}) {
            const prep = prepFonte || { sentenca: {}, acordaos: [], depositos: [], recursosPassivo: [] };
            const isCumprimento = !!opts.isCumprimento;
            const preservarManuais = !!opts.preservarManuais;
            const limparSeVazio = !!opts.limparSeVazio;

            // Povoar select de acórdãos da fonte (processo ativo ou processo principal relacionado)
            const custasAcordaoSelect = $('custas-acordao-select');
            if (custasAcordaoSelect) {
                const valorAnterior = custasAcordaoSelect.value;
                custasAcordaoSelect.innerHTML = '<option value="">Selecione o acórdão</option>';
                (prep.acordaos || []).forEach((acordao, i) => {
                    const opt = document.createElement('option');
                    opt.value = i;
                    opt.textContent = `Acórdão ${i + 1}${acordao.data ? ' - ' + acordao.data : ''}`;
                    opt.dataset.data = acordao.data || '';
                    opt.dataset.id = acordao.id || '';
                    custasAcordaoSelect.appendChild(opt);
                });
                if (preservarManuais && valorAnterior) {
                    custasAcordaoSelect.value = valorAnterior;
                }
            }

            if (preservarManuais) return;

            const custasPlanilha = window.hcalcState.planilhaExtracaoData?.custas || '';
            const custasSentenca = prep.sentenca?.custas || '';
            const dataSentenca = prep.sentenca?.data || '';
            const temCustasPlanilha = !!custasPlanilha;
            const temRecursoPassivo =
                (Array.isArray(prep.recursosPassivo) && prep.recursosPassivo.length > 0) ||
                (Array.isArray(prep.depositos) && prep.depositos.some(d => d && d.polo === 'PASSIVO'));

            if (temCustasPlanilha && $('val-custas')) {
                $('val-custas').value = custasPlanilha;
                const valorPlanilha = parseMoney(custasPlanilha || '0');
                const valorSentenca = parseMoney(custasSentenca || '0');
                const temCustasSentenca = !!custasSentenca;
                const custasDiferentes = temCustasSentenca && Math.abs(valorPlanilha - valorSentenca) > 0.0001;
                const origemPlanilha = !temCustasSentenca || custasDiferentes;

                if ($('custas-origem')) {
                    $('custas-origem').value = origemPlanilha ? 'planilha' : 'sentenca';
                    $('custas-origem').dispatchEvent(new Event('change', { bubbles: true }));
                }
                if (origemPlanilha) {
                    if (window.hcalcState.planilhaExtracaoData?.dataAtualizacao && $('custas-data-origem')) {
                        $('custas-data-origem').value = window.hcalcState.planilhaExtracaoData.dataAtualizacao;
                    }
                } else if (dataSentenca && $('custas-data-origem')) {
                    $('custas-data-origem').value = dataSentenca;
                }
            } else if (custasSentenca && $('val-custas')) {
                $('val-custas').value = custasSentenca;
                if ($('custas-origem')) {
                    $('custas-origem').value = 'sentenca';
                    $('custas-origem').dispatchEvent(new Event('change', { bubbles: true }));
                }
                if (dataSentenca && $('custas-data-origem')) {
                    $('custas-data-origem').value = dataSentenca;
                }
            } else if (limparSeVazio) {
                if ($('val-custas')) $('val-custas').value = '';
                if ($('custas-data-origem')) $('custas-data-origem').value = '';
                if ($('custas-origem')) {
                    $('custas-origem').value = 'sentenca';
                    $('custas-origem').dispatchEvent(new Event('change', { bubbles: true }));
                }
            }

            const custasStatusEl = $('custas-status');
            if (custasStatusEl) {
                if (isCumprimento) {
                    if (temCustasPlanilha) {
                        custasStatusEl.value = 'devidas';
                    } else if (temRecursoPassivo) {
                        custasStatusEl.value = 'recurso';
                    } else {
                        custasStatusEl.value = 'devidas';
                    }
                } else {
                    custasStatusEl.value = temRecursoPassivo ? 'pagas' : 'devidas';
                }
            }
        }

        function preencherDepositosCumprimentoDoPrep(prepFonte) {
            const container = $('cumprimento-depositos-container');
            if (!container) return;
            const depositos = Array.isArray(prepFonte?.depositos) ? prepFonte.depositos : [];
            container.innerHTML = '';
            if (depositos.length === 0) {
                if ($('chk-cumprimento-depositos')?.checked) {
                    adicionarDepositoCumprimento();
                }
                return;
            }
            depositos.forEach((deposito) => {
                const idx = adicionarDepositoCumprimento();
                if (idx === undefined) return;
                const anexoEscolhido = depositosController.escolherAnexoDeposito(deposito);
                const tipoEl = $(`cumprimento-deposito-tipo-${idx}`);
                const parteEl = $(`cumprimento-deposito-parte-${idx}`);
                if (tipoEl && anexoEscolhido) {
                    tipoEl.value = anexoEscolhido.tipo === 'Depósito' ? 'bb' : 'garantia';
                }
                if (parteEl && deposito.depositante) {
                    depositosController.selecionarDepositanteNoSelect(parteEl, deposito.depositante);
                }
            });
        }

        function aplicarDepositosDoPrep(prepFonte, opts = {}) {
            const prep = prepFonte || { acordaos: [], depositos: [] };
            const isCumprimento = !!opts.isCumprimento;
            const force = !!opts.force;
            const preservarManuais = !!opts.preservarManuais;

            const acordaosLen = Array.isArray(prep.acordaos) ? prep.acordaos.length : 0;
            const depositosLen = Array.isArray(prep.depositos) ? prep.depositos.length : 0;

            const labelDeposito = $('label-chk-deposito');
            if (labelDeposito) {
                labelDeposito.style.textDecoration = (acordaosLen === 0 && depositosLen === 0) ? 'line-through' : 'none';
            }

            const fieldsetDep = $('fieldset-deposito');
            if (fieldsetDep) {
                if (isCumprimento || acordaosLen > 0 || depositosLen > 0) {
                    fieldsetDep.classList.remove('hidden');
                } else {
                    fieldsetDep.classList.add('hidden');
                }
            }

            if (preservarManuais) return;

            const chkDep = $('chk-deposito');
            if (depositosLen > 0) {
                preencherDepositosAutomaticos({ prep, force: force || isCumprimento });
                if (chkDep) {
                    chkDep.checked = true;
                    $('deposito-campos')?.classList.remove('hidden');
                }
            } else if (force) {
                preencherDepositosAutomaticos({ prep, force: true });
                if (chkDep) {
                    chkDep.checked = false;
                    $('deposito-campos')?.classList.add('hidden');
                }
            }

            if (isCumprimento && $('chk-cumprimento-depositos')?.checked) {
                preencherDepositosCumprimentoDoPrep(prep);
            }
        }

        function renderizarCardProcessoPrincipal(rel, prepRel, listaRelacionados) {
            const card = $('card-processo-principal');
            const seletorWrap = $('principal-seletor-wrap');
            const seletor = $('principal-processo-select');
            const statusEl = $('card-processo-principal-status');
            const bodyEl = $('card-processo-principal-body');
            if (!card || !statusEl || !bodyEl) return;

            card.classList.remove('hidden');
            bodyEl.innerHTML = '';

            if (seletorWrap && seletor) {
                if (Array.isArray(listaRelacionados) && listaRelacionados.length > 1) {
                    seletorWrap.classList.remove('hidden');
                    seletor.innerHTML = '';
                    listaRelacionados.forEach((item) => {
                        const opt = document.createElement('option');
                        opt.value = item.id;
                        opt.textContent = `${item.numero || ('ID ' + item.id)}${item.faseProcessual ? ' — ' + item.faseProcessual : ''}${item.autuadoEm ? ' (' + item.autuadoEm + ')' : ''}`;
                        if (rel && String(item.id) === String(rel.id)) opt.selected = true;
                        seletor.appendChild(opt);
                    });
                } else {
                    seletorWrap.classList.add('hidden');
                }
            }

            if (!rel) {
                statusEl.innerHTML = '<span style="color:#b91c1c;">⚠ Nenhum processo relacionado encontrado via API para este feito.</span>';
                return;
            }

            const urlPrincipal = `${location.origin}/pjekz/processo/${rel.id}/detalhe`;
            const metaParts = [rel.faseProcessual, rel.descricaoOrgaoJulgador, rel.autuadoEm ? `Autuado em ${rel.autuadoEm}` : '']
                .filter(Boolean)
                .join(' · ');
            statusEl.innerHTML = `
                <div>
                    <a href="${urlPrincipal}" target="_blank" rel="noopener" style="font-weight:700; color:#00509e; text-decoration:underline;">
                        ${rel.numero || ('Processo #' + rel.id)}
                    </a>
                    <span style="margin-left:6px; font-size:10px; background:#fef3c7; color:#92400e; padding:1px 5px; border-radius:3px; border:1px solid #f59e0b;">Custas &amp; Depósitos daqui</span>
                </div>
                ${metaParts ? `<div style="font-size:10px; color:#78350f; margin-top:2px;">${metaParts}</div>` : ''}
                ${rel.descricaoAssunto ? `<div style="font-size:10px; color:#6b7280; margin-top:1px;">${rel.descricaoAssunto}</div>` : ''}
            `;

            if (!prepRel) return;

            // Resumo de Sentença e Acórdãos do Processo Principal
            const resumoLinhas = [];
            if (prepRel.sentenca?.data || prepRel.sentenca?.custas) {
                const linkSent = prepRel.sentenca.href
                    ? `<a href="${prepRel.sentenca.href}" target="_blank" rel="noopener" style="color:#15803d; font-weight:600;">Sentença${prepRel.sentenca.data ? ' - ' + prepRel.sentenca.data : ''}</a>`
                    : `<strong style="color:#15803d;">Sentença${prepRel.sentenca.data ? ' - ' + prepRel.sentenca.data : ''}</strong>`;
                const custasTxt = prepRel.sentenca.custas ? ` | Custas: <strong>R$ ${prepRel.sentenca.custas}</strong>` : ' | Custas não detectadas';
                resumoLinhas.push(`<div style="font-size:11px; margin-bottom:3px;">${linkSent}${custasTxt}</div>`);
            } else {
                resumoLinhas.push(`<div style="font-size:11px; color:#9ca3af; margin-bottom:3px;">Sentença não encontrada no processo principal.</div>`);
            }

            if (Array.isArray(prepRel.acordaos) && prepRel.acordaos.length > 0) {
                const linksAc = prepRel.acordaos.map((ac, i) => {
                    const lbl = prepRel.acordaos.length > 1 ? `Acórdão ${i + 1}` : 'Acórdão';
                    const txt = `${lbl}${ac.data ? ' - ' + ac.data : ''}`;
                    return ac.href
                        ? `<a href="${ac.href}" target="_blank" rel="noopener" style="color:#00509e; margin-right:8px;">${txt}</a>`
                        : `<span style="margin-right:8px;">${txt}</span>`;
                }).join('');
                resumoLinhas.push(`<div style="font-size:11px; margin-bottom:3px;">${linksAc}</div>`);
            }

            const resumoDiv = document.createElement('div');
            resumoDiv.innerHTML = resumoLinhas.join('');
            bodyEl.appendChild(resumoDiv);

            if (Array.isArray(prepRel.depositos) && prepRel.depositos.length > 0) {
                renderizarCardsRecursos(bodyEl, prepRel.depositos, {
                    externo: true,
                    titulo: `Recursos das Reclamadas no Principal (${prepRel.depositos.length})`
                });
            } else {
                const semDep = document.createElement('div');
                semDep.style.cssText = 'font-size:11px; color:#6b7280; font-style:italic; margin-top:4px;';
                semDep.textContent = 'Nenhum recurso com depósito/garantia encontrado no processo principal.';
                bodyEl.appendChild(semDep);
            }
        }

        let cumprimentoLoadSeq = 0;
        async function carregarDadosProcessoRelacionado(opts = {}) {
            const seq = ++cumprimentoLoadSeq;
            const forceReload = !!opts.forceReload;
            const preservarManuais = !!opts.preservarManuais;
            const idSelecionado = opts.idProcessoSelecionado ? String(opts.idProcessoSelecionado) : null;

            const card = $('card-processo-principal');
            const statusEl = $('card-processo-principal-status');
            const bodyEl = $('card-processo-principal-body');
            if (card) card.classList.remove('hidden');
            if (statusEl) statusEl.textContent = '⏳ Buscando processo principal relacionado via API...';
            if (bodyEl) bodyEl.innerHTML = '';

            try {
                if (typeof window.hcalcBuscarProcessosRelacionados !== 'function' ||
                    typeof window.hcalcExecutarPrepRelacionado !== 'function') {
                    throw new Error('Funções de processo relacionado não disponíveis em hcalc-prep.js');
                }

                let lista = Array.isArray(window.hcalcState.processosRelacionados) && window.hcalcState.processosRelacionados.length > 0 && !forceReload
                    ? window.hcalcState.processosRelacionados
                    : null;

                if (!lista) {
                    const busca = await window.hcalcBuscarProcessosRelacionados();
                    if (seq !== cumprimentoLoadSeq || !$('chk-cumprimento')?.checked) return;
                    lista = busca.relacionados || [];
                    window.hcalcState.processosRelacionados = lista;
                }

                if (!lista || lista.length === 0) {
                    window.hcalcState.processoPrincipal = null;
                    window.hcalcState.prepRelacionado = null;
                    renderizarCardProcessoPrincipal(null, null, []);
                    aplicarCustasDoPrep(null, { isCumprimento: true, preservarManuais, limparSeVazio: !preservarManuais });
                    aplicarDepositosDoPrep(null, { isCumprimento: true, force: !preservarManuais, preservarManuais });
                    return;
                }

                const alvo = (idSelecionado && lista.find(r => String(r.id) === idSelecionado))
                    || (window.hcalcState.processoPrincipal && !idSelecionado && lista.find(r => String(r.id) === String(window.hcalcState.processoPrincipal.id)))
                    || lista[0];

                window.hcalcState.processoPrincipal = alvo;
                if (statusEl) {
                    statusEl.textContent = `⏳ Lendo sentença, custas e depósitos do principal ${alvo.numero || alvo.id}...`;
                }

                if (!window.hcalcState.prepRelacionadoPorId) window.hcalcState.prepRelacionadoPorId = {};
                let prepRel = (!forceReload && window.hcalcState.prepRelacionadoPorId[alvo.id])
                    ? window.hcalcState.prepRelacionadoPorId[alvo.id]
                    : null;

                if (!prepRel) {
                    prepRel = await window.hcalcExecutarPrepRelacionado(alvo.id, window.hcalcPartesData);
                    if (seq !== cumprimentoLoadSeq || !$('chk-cumprimento')?.checked) return;
                    window.hcalcState.prepRelacionadoPorId[alvo.id] = prepRel;
                }

                window.hcalcState.prepRelacionado = prepRel;
                renderizarCardProcessoPrincipal(alvo, prepRel, lista);
                aplicarCustasDoPrep(prepRel, { isCumprimento: true, preservarManuais, limparSeVazio: !preservarManuais });
                aplicarDepositosDoPrep(prepRel, { isCumprimento: true, force: !preservarManuais, preservarManuais });
                queueOverlayDraftSave();
            } catch (e) {
                if (seq !== cumprimentoLoadSeq) return;
                err('[hcalc] Falha ao carregar processo principal relacionado:', e);
                if (statusEl) {
                    statusEl.innerHTML = `<span style="color:#b91c1c;">⚠ Erro ao consultar processo relacionado: ${e.message || e}</span>`;
                }
            }
        }

        // Cumprimento de sentença: processo principal + depósitos simplificados (só Tipo e Partes)
        let proximoDepositoCumprimento = 0;
        function adicionarDepositoCumprimento() {
            const idx = proximoDepositoCumprimento++;
            const container = $('cumprimento-depositos-container');
            const reclamadas = window.hcalcPartesData?.passivo?.map(parte => parte.nome) || [];
            if (!container) return;

            const optionsHtml = ['<option value="">-- Selecione Reclamada --</option>']
                .concat(reclamadas.map(nome => `<option value="${nome}">${nome}</option>`))
                .join('');
            const deposito = document.createElement('div');
            deposito.id = `cumprimento-deposito-${idx}`;
            deposito.className = 'cumprimento-deposito-item';
            deposito.style.cssText = 'border:1px solid #ddd;padding:8px;margin-bottom:8px;border-radius:4px;background:#f9f9f9;';
            deposito.innerHTML = `
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                    <strong style="font-size:11px;color:#92400e;">Depósito do Principal #${idx + 1}</strong>
                    <button type="button" class="btn-remover-cumprimento" style="padding:2px 8px;font-size:10px;color:#dc2626;background:#fee;border:1px solid #fca;border-radius:3px;cursor:pointer;">X Remover</button>
                </div>
                <div class="row">
                    <select id="cumprimento-deposito-tipo-${idx}">
                        <option value="bb" selected>Banco do Brasil</option>
                        <option value="sif">CEF (SIF)</option>
                        <option value="garantia">Seguro Garantia</option>
                    </select>
                    <select id="cumprimento-deposito-parte-${idx}">${optionsHtml}</select>
                </div>
                <div style="margin-top: 8px;">
                    <label style="font-size: 12px;"><input type="checkbox" id="chk-cumprimento-depositos-transferidos-${idx}"> Depósitos já transferidos</label>
                    <div id="cumprimento-transferidos-campos-${idx}" class="hidden" style="margin-top: 6px;">
                        <div class="row">
                            <input type="text" id="cumprimento-id-transferencia-${idx}" placeholder="Id da Transferência">
                        </div>
                        <div class="row" style="margin-top: 5px;">
                            <label style="font-size: 11px;"><input type="radio" name="cumprimento-tipo-liberacao-${idx}" value="direta" checked> Liberação direta</label>
                            <label style="font-size: 11px; margin-left: 12px;"><input type="radio" name="cumprimento-tipo-liberacao-${idx}" value="detalhada"> Liberação detalhada</label>
                        </div>
                    </div>
                </div>`;
            container.appendChild(deposito);
            deposito.querySelector(`#chk-cumprimento-depositos-transferidos-${idx}`).onchange = (event) => {
                deposito.querySelector(`#cumprimento-transferidos-campos-${idx}`).classList.toggle('hidden', !event.target.checked);
            };
            deposito.querySelector('.btn-remover-cumprimento').onclick = () => deposito.remove();
            return idx;
        }
        $('btn-add-deposito-cumprimento').onclick = adicionarDepositoCumprimento;
        const btnRecarregarPrincipal = $('btn-recarregar-principal');
        if (btnRecarregarPrincipal) {
            btnRecarregarPrincipal.addEventListener('click', () => {
                const idSel = $('principal-processo-select')?.value || window.hcalcState.processoPrincipal?.id;
                carregarDadosProcessoRelacionado({ forceReload: true, idProcessoSelecionado: idSel, preservarManuais: false });
            });
        }
        const principalSelectEl = $('principal-processo-select');
        if (principalSelectEl) {
            principalSelectEl.addEventListener('change', (e) => {
                if (e.target.value) {
                    carregarDadosProcessoRelacionado({ forceReload: false, idProcessoSelecionado: e.target.value, preservarManuais: false });
                }
            });
        }
        const chkCumprimento = $('chk-cumprimento');
        const fieldsetDeposito = $('fieldset-deposito');
        const camposCumprimento = $('cumprimento-campos');
        const chkCumprimentoDepositos = $('chk-cumprimento-depositos');
        const containerCumprimentoDepositos = $('cumprimento-depositos-container');
        const atualizarCumprimento = (event) => {
            const marcado = event.currentTarget.checked;
            const restaurando = !!(overlayDraftApi && typeof overlayDraftApi.isRestoring === 'function' && overlayDraftApi.isRestoring());
            window.hcalcState.cumprimentoSentenca = marcado;
            if (marcado) fieldsetDeposito.classList.remove('hidden');
            camposCumprimento.classList.toggle('hidden', !marcado);
            const cardPrincipal = $('card-processo-principal');
            if (cardPrincipal) cardPrincipal.classList.toggle('hidden', !marcado);

            const recursoOption = $('custas-status').querySelector('option[value="recurso"]');
            recursoOption.classList.toggle('hidden', !marcado);
            dbg('[hcalc] Cumprimento de sentença alterado:', marcado, 'restaurando=', restaurando);

            if (restaurando) {
                if (marcado && chkCumprimentoDepositos.checked && containerCumprimentoDepositos.children.length === 0) {
                    adicionarDepositoCumprimento();
                }
                return;
            }

            if (marcado) {
                // Busca o processo relacionado via API e preenche card, custas e depósitos com as mesmas funções
                carregarDadosProcessoRelacionado({ forceReload: false, preservarManuais: false });
            } else {
                cumprimentoLoadSeq++;
                // Ao desmarcar cumprimento, volta custas e depósitos para o processo ativo
                const prepAtivo = window.hcalcLastPrepResult || null;
                if (prepAtivo) {
                    aplicarCustasDoPrep(prepAtivo, { isCumprimento: false, limparSeVazio: true });
                    aplicarDepositosDoPrep(prepAtivo, { isCumprimento: false, force: true });
                } else if ($('custas-status').value === 'recurso') {
                    $('custas-status').value = 'devidas';
                }
            }
        };
        chkCumprimento.addEventListener('change', atualizarCumprimento);
        chkCumprimentoDepositos.onchange = (e) => {
            if (e.target.checked && containerCumprimentoDepositos.children.length === 0) {
                if (window.hcalcState.cumprimentoSentenca && window.hcalcState.prepRelacionado) {
                    preencherDepositosCumprimentoDoPrep(window.hcalcState.prepRelacionado);
                } else {
                    adicionarDepositoCumprimento();
                }
            }
        };

        $('chk-pag-antecipado').onchange = (e) => {
            $('pag-antecipado-campos').classList.toggle('hidden', !e.target.checked);
            if (e.target.checked && window.hcalcState.pagamentosAntecipados.length === 0) {
                adicionarPagamentoAntecipado(); // Adiciona primeiro pagamento automaticamente
            }
        };

        // Event listeners para radios de tipo de liberação
        document.querySelectorAll('input[name="lib-tipo"]').forEach(radio => {
            radio.addEventListener('change', (e) => {
                const valor = e.target.value;
                $('lib-remanescente-campos').classList.toggle('hidden', valor !== 'remanescente');
                $('lib-devolucao-campos').classList.toggle('hidden', valor !== 'devolucao');
            });
        });

        document.getElementsByName('rad-intimacao').forEach((rad) => {
            rad.onchange = (e) => { $('intimacao-mandado-campos').classList.toggle('hidden', e.target.value === 'diario'); };
        });

        // ==========================================
        // ==========================================
        // FUNÇÕES DE GERENCIAMENTO DE MÚLTIPLOS DEPÓSITOS
        // ==========================================

        function preencherDepositosAutomaticos(opts) {
            return depositosController.preencherDepositosAutomaticos(opts);
        }

        function adicionarDepositoRecursal() {
            return depositosController.adicionarDepositoRecursal();
        }

        function atualizarVisibilidadeDepositoPrincipal(idx) {
            return depositosController.atualizarVisibilidadeDepositoPrincipal(idx);
        }

        function adicionarPagamentoAntecipado() {
            return depositosController.adicionarPagamentoAntecipado();
        }

        window.hcalcAtualizarVisibilidadeDepositoPrincipal = atualizarVisibilidadeDepositoPrincipal;

        // Bind dos botões de adicionar
        $('btn-add-deposito').onclick = adicionarDepositoRecursal;
        $('btn-add-pagamento').onclick = adicionarPagamentoAntecipado;

        // Máscara de data DD/MM/YYYY para campos de data
        const aplicarMascaraData = (input) => {
            input.addEventListener('input', (e) => {
                let valor = e.target.value.replace(/\D/g, ''); // Remove não-dígitos
                if (valor.length >= 2) {
                    valor = valor.slice(0, 2) + '/' + valor.slice(2);
                }
                if (valor.length >= 5) {
                    valor = valor.slice(0, 5) + '/' + valor.slice(5);
                }
                e.target.value = valor.slice(0, 10); // Limita a DD/MM/YYYY
            });
        };

        // Aplicar máscara aos campos de data
        ['val-data', 'custas-data-origem', 'val-perito-data'].forEach(id => {
            const campo = $(id);
            if (campo) aplicarMascaraData(campo);
        });

        // Toggle origem custas: Sentença vs Acórdão
        $('custas-origem').onchange = (e) => {
            const isAcordao = e.target.value === 'acordao';
            $('custas-data-col').classList.toggle('hidden', isAcordao);
            $('custas-acordao-col').classList.toggle('hidden', !isAcordao);
        };

        const ordemCopiaLabels = {
            'val-id': '1) Id da Planilha',
            'val-data': '1) Data da Atualização',
            'val-credito': '1) Crédito Principal',
            'val-fgts': '1) FGTS Separado',
            'val-inss-rec': '2) INSS - Desconto Reclamante',
            'val-inss-total': '2) INSS - Total Empresa',
            'val-hon-autor': '3) Honorários do Autor',
            'val-custas': '4) Custas'
        };

        window.hcalcPeritosDetectados = [];
        window.hcalcPeritosConhecimentoDetectados = [];


        function atualizarStatusProximoCampo(nextInputId = null) {
            // Função simplificada - status removido da interface
            // Mantida para compatibilidade com código existente
        }

        // Timeline functions moved to prep.js
        // readTimelineBasic / extractDataFromTimelineItem / getTimelineItems
        // now handled by window.executarPrep()

        // ==========================================
        // 4. LÓGICA DE NAVEGAÇÃO "COLETA INTELIGENTE"
        // ==========================================
        const orderSequence = [
            'val-id', 'val-data', 'val-credito', 'val-fgts',
            'val-inss-rec', 'val-inss-total', 'val-hon-autor', 'val-custas'
        ];

        function updateHighlight(currentId = null) {
            orderSequence.forEach((id) => $(id).classList.remove('highlight'));
            const visibleInputs = orderSequence.filter((id) => !$(id).classList.contains('hidden'));
            if (visibleInputs.length === 0) return;
            let nextIndex = 0;
            if (currentId) {
                const currentIndex = visibleInputs.indexOf(currentId);
                if (currentIndex !== -1 && currentIndex < visibleInputs.length - 1) {
                    nextIndex = currentIndex + 1;
                } else if (currentIndex === visibleInputs.length - 1) {
                    return;
                }
            }
            const nextInputId = visibleInputs[nextIndex];
            $(nextInputId).classList.add('highlight');
            $(nextInputId).focus();
            atualizarStatusProximoCampo(nextInputId);
        }

        orderSequence.forEach((id) => {
            const el = $(id);
            el.addEventListener('paste', () => {
                setTimeout(() => {
                    el.value = el.value.trim();
                    updateHighlight(id);
                }, 10);
            });
            el.addEventListener('focus', () => {
                orderSequence.forEach((i) => $(i).classList.remove('highlight'));
                el.classList.add('highlight');
            });
        });

        // ==========================================
        // 5. FUNÇÕES AUXILIARES DE CÁLCULO E TEXTO
        function parseMoney(str) {
            if (!str) return 0;
            str = str.replace(/[R$\s]/g, '').replace(/\./g, '').replace(',', '.');
            const num = parseFloat(str);
            return isNaN(num) ? 0 : num;
        }

        function formatMoney(num) {
            return num.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }).replace(/\s/g, '');
        }

        function normalizeMoneyInput(val) {
            if (!val || val === '[VALOR]') return val;
            const parsed = parseMoney(val);
            if (parsed === 0 && !/^\s*0/.test(val)) return val;
            return formatMoney(parsed);
        }

        function bold(text) { return `<strong>${text}</strong>`; }
        function u(text) { return `<u>${text}</u>`; }

        const decisaoController = window.hcalcOverlayDecisao.createController({
            $,
            dbg,
            logError: err,
            parseMoney,
            formatMoney,
            normalizeMoneyInput,
            bold,
            u,
            isNomeRogerio,
            responsabilidadesTextoApi
        });

        // ==========================================
        // 6. GERADOR DE DECISÃO HTML (O CORE)
        // ==========================================
        $('btn-gravar').onclick = decisaoController.handleGravar;

        dbg('initializeOverlay finalizado com sucesso.');
    }

    // Card inferior de progresso até o overlay aparecer
    function mostrarCardProgressoHcalc(etapa, pct = 20) {
        try {
            if (!document.getElementById('hcalc-progress-style')) {
                const st = document.createElement('style');
                st.id = 'hcalc-progress-style';
                st.textContent = '@keyframes hcalcSpin{to{transform:rotate(360deg)}}';
                document.head.appendChild(st);
            }
            let card = document.getElementById('hcalc-progress-card');
            if (!card) {
                card = document.createElement('div');
                card.id = 'hcalc-progress-card';
                card.style.cssText = [
                    'position:fixed', 'bottom:18px', 'right:18px', 'z-index:2147483645',
                    'width:320px', 'max-width:calc(100vw - 36px)',
                    'background:#0f172a', 'color:#f8fafc',
                    'border:1px solid #334155', 'border-radius:10px',
                    'box-shadow:0 12px 32px rgba(15,23,42,.45)',
                    'padding:12px 14px', 'font-family:system-ui,-apple-system,sans-serif',
                    'pointer-events:none'
                ].join(';');
                card.innerHTML = `
                    <div style="display:flex;align-items:center;gap:9px;margin-bottom:7px;">
                        <span style="width:15px;height:15px;border:2px solid #38bdf8;border-top-color:transparent;border-radius:50%;display:inline-block;flex:0 0 auto;animation:hcalcSpin .75s linear infinite;"></span>
                        <span style="font-size:12px;font-weight:700;letter-spacing:.2px;flex:1;">🧮 Homologação de Cálculos</span>
                        <span id="hcalc-progress-pct" style="font-size:11px;font-weight:700;color:#38bdf8;">0%</span>
                    </div>
                    <div id="hcalc-progress-msg" style="font-size:11.5px;color:#cbd5e1;line-height:1.35;margin-bottom:8px;">Iniciando...</div>
                    <div style="width:100%;height:5px;background:#1e293b;border-radius:999px;overflow:hidden;">
                        <div id="hcalc-progress-bar" style="height:100%;width:0%;background:linear-gradient(90deg,#0284c7,#38bdf8);transition:width .25s ease;"></div>
                    </div>
                `;
                document.body.appendChild(card);
            }
            const p = Math.max(5, Math.min(100, Number(pct) || 0));
            const msgEl = card.querySelector('#hcalc-progress-msg');
            const pctEl = card.querySelector('#hcalc-progress-pct');
            const barEl = card.querySelector('#hcalc-progress-bar');
            if (msgEl && etapa) msgEl.textContent = etapa;
            if (pctEl) pctEl.textContent = p + '%';
            if (barEl) barEl.style.width = p + '%';
            card.style.display = 'block';
        } catch (_) {}
    }

    function fecharCardProgressoHcalc() {
        try {
            const card = document.getElementById('hcalc-progress-card');
            if (card) card.remove();
        } catch (_) {}
    }

    window.hcalcMostrarProgresso = mostrarCardProgressoHcalc;
    window.hcalcFecharProgresso = fecharCardProgressoHcalc;

    // Expor API pública para o userscript loader
    window.hcalcInitBotao = initializeBotao;
    window.hcalcExecutarIntegrado = function (opts = {}) {
        mostrarCardProgressoHcalc('Inicializando módulo de homologação...', 12);
        if (!window.__hcalcBotaoInitialized || !document.getElementById('btn-abrir-homologacao')) {
            window.__hcalcBotaoInitialized = false;
            initializeBotao();
        }
        const wrap = document.getElementById('hcalc-floating-wrap');
        if (wrap && opts.ocultarFlutuante) {
            wrap.style.display = 'none';
        }
        const btn = document.getElementById('btn-abrir-homologacao');
        if (btn && typeof btn.onclick === 'function') {
            return btn.onclick();
        }
    };
})();
