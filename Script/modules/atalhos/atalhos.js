'use strict';

window.CHANNEL_NAME = 'maispje_expediente_worker';

// ─── DETECÇÃO DE MODO ────────────────────────────────────────────
const isWorkerTab = /\/comunicacoesprocessuais\/minutas/.test(window.location.href)
    && new URLSearchParams(window.location.search).get('maispje_worker') === '1';

const isMainTab = /\/detalhe/.test(window.location.href);

const isPainelGlobal = /\/painel\/global\//.test(window.location.href);

// ─── INICIALIZAÇÃO ───────────────────────────────────────────────
window.initAtalhos = function () {
    if (isWorkerTab) {
        console.log('[WORKER] Flag detectada. Aguardando página carregar...');
        window.addEventListener('load', () => {
            setTimeout(() => {
                console.log('[WORKER] Página carregada. Iniciando fluxo...');
                window.runWorker();
            }, 2000);
        });
        return;
    }

    if (isMainTab) {
        console.log('[MAISPJE_ATALHOS] Modo principal ativado.');
        initMain();
    }

    if (isPainelGlobal) {
        console.log('[MAISPJE_ATALHOS] Painel Global detectado.');
        if (typeof injetarBotaoLivresPainelGlobal === 'function') {
            injetarBotaoLivresPainelGlobal();
        }
    }
}

function initMain() {
    const reg = PJeState.atalhos.registry;

    // Garante channel único (fechar anterior se existir)
    if (PJeState.atalhos.channel) {
        try { PJeState.atalhos.channel.close(); } catch (e) { }
    }
    const channel = new BroadcastChannel(CHANNEL_NAME);
    PJeState.atalhos.channel = channel;
    reg.channel(channel);

    // Escutar resposta do worker
    // Prefer registry-based binding. Se não existir, usar fallback direto no channel/document.
    if (reg && typeof reg.on === 'function') {
        reg.on(channel, 'message', async event => {
            if (event.data?.type === 'WORKER_DONE') {
                console.log('[MAIN] Worker concluiu. Limpeza + hover...');
                showToast('F7: Expediente concluído. Limpando...', '#ff9800');
                await startCleanupIfNeeded();
                showToast('F7: Movimentar -> ag pz-', '#673ab7');
                await hoverAndClickTarget('#maisPJe_bt_detalhes_movimentar', 'ag pz-');
            }
            if (event.data?.type === 'WORKER_ERROR') {
                showToast(`F7 Worker erro: ${event.data.message}`, '#f44336');
            }
        });
    } else {
        // Fallback direto: some environments (scripts) não expõem o registry
        channel.addEventListener('message', async (event) => {
            const data = event.data || {};
            if (data.type === 'WORKER_DONE') {
                console.log('[MAIN][FALLBACK] Worker concluiu. Limpeza + hover...');
                showToast('F7: Expediente concluído. Limpando...', '#ff9800');
                await startCleanupIfNeeded();
                showToast('F7: Movimentar -> ag pz-', '#673ab7');
                await hoverAndClickTarget('#maisPJe_bt_detalhes_movimentar', 'ag pz-');
            }
            if (data.type === 'WORKER_ERROR') {
                showToast(`F7 Worker erro: ${data.message}`, '#f44336');
            }
        });

        // Fallback para teclas (document) caso registry.on não esteja presente
        document.addEventListener('keydown', async e => {
            if (e.key === 'F6') {
                e.preventDefault();
                showToast('F6: Iniciando limpeza...', '#ff9800');
                await startCleanupIfNeeded();
            } else if (e.key === 'F7') {
                e.preventDefault();
                showToast('F7: Abrindo aba de expediente...', '#673ab7');
                await runExpedienteFlow();
            } else if (e.key === 'F8') {
                e.preventDefault();
                const allowedF8 = /https:\/\/pje\.trt2\.jus\.br\/pjekz\/gigs\/relatorios\/atividades/.test(window.location.href);
                if (!allowedF8) {
                    showToast('F8: atalho disponível apenas em Gigs → Relatórios → Atividades.', '#f44336');
                    return;
                }
                showToast('F8: Iniciando arquivamento (varrendo tabela da página)...', '#607d8b');
                try {
                    let linhas = buscarLinhasDoTipo();
                    if (!linhas || linhas.length === 0) {
                        showToast('F8: Nenhuma linha com "Escolher/Tipo" encontrada na página.', '#f44336');
                        return;
                    }
                    for (let i = 0; i < linhas.length; i++) {
                        const row = linhas[i];
                        const resumo = (row.textContent || '').trim().split('\n').map(s => s.trim()).filter(Boolean).slice(0,2).join(' | ');
                        showToast(`F8: Processando linha ${i+1}/${linhas.length}: ${resumo}`, '#607d8b');
                        await processRowArquivamento(row);
                        await sleep(800);
                    }
                    showToast('F8: Arquivamento em todas as linhas concluído.', '#4caf50');
                } catch (err) {
                    console.error('[F8] Erro:', err);
                    showToast(`F8 erro: ${err.message || err}`, '#f44336');
                }
            }
        });
    }

    // Teclas F6 / F7
    reg.on(document, 'keydown', async e => {
            if (e.key === 'F6') {
            e.preventDefault();
            showToast('F6: Iniciando limpeza...', '#ff9800');
            await startCleanupIfNeeded();
        } else if (e.key === 'F7') {
            e.preventDefault();
            showToast('F7: Abrindo aba de expediente...', '#673ab7');
            await runExpedienteFlow();
        } else if (e.key === 'F8') {
            e.preventDefault();
            const allowedF8 = /https:\/\/pje\.trt2\.jus\.br\/pjekz\/gigs\/relatorios\/atividades/.test(window.location.href);
            if (!allowedF8) {
                showToast('F8: atalho disponível apenas em Gigs → Relatórios → Atividades.', '#f44336');
                return;
            }
            showToast('F8: Iniciando arquivamento (varrendo tabela da página)...', '#607d8b');
            try {
                // Buscar todas as linhas com a coluna Tarefa que apresentam ação "Escolher"/"Tipo"
                let linhas = buscarLinhasDoTipo();
                if (!linhas || linhas.length === 0) {
                    showToast('F8: Nenhuma linha com "Escolher/Tipo" encontrada na página.', '#f44336');
                    return;
                }

                // Processar sequencialmente cada linha encontrada
                for (let i = 0; i < linhas.length; i++) {
                    const row = linhas[i];
                    const resumo = (row.textContent || '').trim().split('\n').map(s => s.trim()).filter(Boolean).slice(0,2).join(' | ');
                    showToast(`F8: Processando linha ${i+1}/${linhas.length}: ${resumo}`, '#607d8b');
                    await processRowArquivamento(row);
                    await sleep(800);
                }

                showToast('F8: Arquivamento em todas as linhas concluído.', '#4caf50');
            } catch (err) {
                console.error('[F8] Erro:', err);
                showToast(`F8 erro: ${err.message || err}`, '#f44336');
            }
        }
    });
}

// ─── ATALHO F8 / ARQUIVAMENTO ───────────────────────────────────
async function lerTabelaTxt() {
    const candidates = [
        `${location.origin}/tabela.txt`,
        `${location.pathname.replace(/\/.*/, '')}/tabela.txt`,
        './tabela.txt',
        '/tabela.txt'
    ];
    for (const url of candidates) {
        try {
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) continue;
            const text = await res.text();
            const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
            if (lines.length) return lines;
        } catch (e) { /* tentar próximo */ }
    }
    // fallback: tentar ler de um elemento na página (se existir)
    const el = document.getElementById('tabela-txt-content');
    if (el) return el.textContent.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    return [];
}

function esperarElementoInWindow(win, selector, timeout = 5000) {
    return new Promise((resolve) => {
        const start = Date.now();
        const iv = setInterval(() => {
            try {
                if (!win || win.closed) { clearInterval(iv); resolve(null); return; }
                const el = win.document.querySelector(selector);
                if (el && el.offsetParent !== null) { clearInterval(iv); resolve(el); return; }
            } catch (e) {
                // cross-origin or not ready
            }
            if (Date.now() - start > timeout) { clearInterval(iv); resolve(null); }
        }, 200);
    });
}

async function performArquivamentoFlow(processoId) {
    // localizar linha com processoId
    const row = Array.from(document.querySelectorAll('tr')).find(r => r.textContent.includes(processoId));
    if (!row) { showToast('Linha do processo não encontrada na página.', '#f44336'); return; }

    // tentar encontrar botão 'Escolher' na coluna tarefa
    let escolherBtn = row.querySelector('button[title*="Escolher"], button[mattooltip*="Escolher"], a[title*="Escolher"], .escolher-tipo');
    if (!escolherBtn) {
        // procurar qualquer botão/anchor na mesma linha com texto 'Escolher' ou 'Tipo'
        escolherBtn = Array.from(row.querySelectorAll('button, a, span')).find(el => {
            const t = (el.textContent || '').trim().toLowerCase();
            return t === 'escolher' || t.includes('escolher') || t.includes('tipo');
        });
    }
    if (!escolherBtn) { showToast('Botão de escolher tipo não encontrado na linha.', '#f44336'); return; }

    // se for anchor com href, abrir via window.open para ter controle
    let newWin = null;
    const href = escolherBtn.href || escolherBtn.getAttribute('data-href') || escolherBtn.getAttribute('href');
    if (href) {
        newWin = window.open(href, '_blank');
    } else {
        // dispatch click e tentar capturar última janela aberta
        const before = Array.from(window.open ? [] : []);
        escolherBtn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
        // tentativa: procurar janela recentemente aberta (same-origin behavior may allow)
        // esperar e try to get a handle via window.open with current target if a link exists inside
        await sleep(300);
        // fallback: se a clicar não retornou, tentar encontrar link dentro do row
        const link = row.querySelector('a[target="_blank"], a');
        if (link && link.href) newWin = window.open(link.href, '_blank');
    }

    if (!newWin) { showToast('Não foi possível abrir nova aba (controle). Tente abrir manualmente.', '#f44336'); return; }

    // aguardar carga (mesmo-origin)
    for (let i = 0; i < 40; i++) {
        try {
            if (newWin.document && (newWin.document.readyState === 'complete' || newWin.document.readyState === 'interactive')) break;
        } catch (e) { /* cross-origin */ }
        await sleep(200);
    }

    // foco na nova aba
    try { newWin.focus(); } catch (e) { }

    // clicar ícone de arquivo
    const icone = await esperarElementoInWindow(newWin, 'i.fas.fa-archive.icone-app', 8000);
    if (!icone) { showToast('Ícone de arquivar não encontrado na aba.', '#f44336'); return; }
    try {
        icone.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    } catch (e) { icone.click(); }
    await sleep(1000);

    // clicar no botão 'Assinar'
    const btnAssinar = await esperarElementoInWindow(newWin, 'button span.mat-button-wrapper', 8000);
    let assinarBtn = null;
    if (btnAssinar) {
        assinarBtn = Array.from(newWin.document.querySelectorAll('button')).find(b => b.textContent.trim().toLowerCase().includes('assinar'));
    }
    if (!assinarBtn) {
        showToast('Botão Assinar não encontrado na aba.', '#f44336');
        return;
    }
    try { assinarBtn.click(); } catch (e) { assinarBtn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); }
    showToast('F8: Arquivamento iniciado e Assinar clicado.', '#4caf50');
}

// Retorna todas as linhas da tabela de atividades cuja coluna de tarefa tem ação 'Escolher' ou 'Tipo'
function buscarLinhasDoTipo() {
    try {
        const rows = Array.from(document.querySelectorAll('pje-gigs-atividades table tbody tr'));
        const out = [];
        for (const row of rows) {
            if (row.style.display === 'none') continue;
            // procurar botão/elemento que represente a ação 'Escolher' ou 'Tipo'
            const escolher = row.querySelector('button[title*="Escolher"], button[mattooltip*="Escolher"], .escolher-tipo, a[title*="Escolher"]');
            if (escolher) out.push(row);
            else {
                // heurística: coluna tarefa contendo texto 'Escolher' ou 'Tipo'
                const txt = (row.textContent || '').toLowerCase();
                if (txt.includes('escolher') || txt.includes('tipo')) out.push(row);
            }
        }
        return out;
    } catch (e) {
        return [];
    }
}

// Executa o fluxo de arquivamento para a linha fornecida: abre, clica arquivar, assina e fecha
async function processRowArquivamento(row) {
    // localizar botão 'Escolher' preferencialmente
    let escolherBtn = row.querySelector('button[title*="Escolher"], button[mattooltip*="Escolher"], .escolher-tipo, a[title*="Escolher"]');
    if (!escolherBtn) {
        escolherBtn = Array.from(row.querySelectorAll('button, a, span')).find(el => {
            const t = (el.textContent || '').trim().toLowerCase();
            return t === 'escolher' || t.includes('escolher') || t.includes('tipo');
        });
    }
    if (!escolherBtn) { showToast('F8: botão Escolher não encontrado na linha.', '#f44336'); return; }

    // abrir nova aba/controlar janela
    let newWin = null;
    const href = escolherBtn.href || escolherBtn.getAttribute('data-href') || escolherBtn.getAttribute('href');
    if (href) {
        newWin = window.open(href, '_blank');
    } else {
        escolherBtn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
        await sleep(300);
        const link = row.querySelector('a[target="_blank"], a');
        if (link && link.href) newWin = window.open(link.href, '_blank');
    }

    if (!newWin) { showToast('F8: Não foi possível abrir nova aba para arquivamento.', '#f44336'); return; }

    // aguardar carregamento (mesmo-origin quando possível)
    for (let i = 0; i < 40; i++) {
        try {
            if (newWin.document && (newWin.document.readyState === 'complete' || newWin.document.readyState === 'interactive')) break;
        } catch (e) { /* cross-origin */ }
        await sleep(200);
    }

    try { newWin.focus(); } catch (e) { }

    // clicar ícone arquivar
    const icone = await esperarElementoInWindow(newWin, 'i.fas.fa-archive.icone-app', 8000);
    if (!icone) { showToast('F8: Ícone de arquivar não encontrado na aba.', '#f44336'); try { newWin.close(); } catch (e) {} return; }
    try { icone.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); } catch (e) { icone.click(); }
    await sleep(1000);

    // clicar Assinar
    const btnAssinar = await esperarElementoInWindow(newWin, 'button span.mat-button-wrapper', 8000);
    let assinarBtn = null;
    if (btnAssinar) {
        assinarBtn = Array.from(newWin.document.querySelectorAll('button')).find(b => b.textContent.trim().toLowerCase().includes('assinar'));
    }
    if (!assinarBtn) { showToast('F8: Botão Assinar não encontrado na aba.', '#f44336'); try { newWin.close(); } catch (e) {} return; }
    try { assinarBtn.click(); } catch (e) { assinarBtn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); }
    showToast('F8: Arquivamento iniciado e Assinar clicado.', '#4caf50');

    // fechar aba após ação
    await sleep(800);
    try { newWin.close(); } catch (e) { }
}

// ─── LER TABELA DIRETAMENTE DA PÁGINA (GIGS → RELATÓRIOS → ATIVIDADES) ───
async function lerTabelaDaPagina() {
    try {
        const rows = Array.from(document.querySelectorAll('pje-gigs-atividades table tbody tr'));
        const results = [];
        for (const row of rows) {
            if (row.style.display === 'none') continue;
            const text = (row.textContent || '').trim();
            if (!text) continue;
            // Tentar extrair um identificador de processo semelhante às linhas de tabela.txt
            // Procurar por sequência de dígitos e caracteres comuns (.-/)
            const m = text.match(/[0-9\.\-\/]{5,}/);
            if (m && m[0]) {
                results.push(m[0].trim());
            } else {
                // fallback: usar primeira célula textual da linha
                const firstCell = row.querySelector('td');
                if (firstCell && firstCell.textContent.trim()) results.push(firstCell.textContent.trim());
            }
        }
        return results;
    } catch (e) {
        return [];
    }
}

// ─── MODO WORKER ─────────────────────────────────────────────────
window.runWorker = async function () {
    const channel = new BroadcastChannel(CHANNEL_NAME);

    try {
        // ── ETAPA 1: SALVAR ──────────────────────────────────────
        showToast('Worker: Buscando botão Salvar...', '#2196f3');
        console.log('[WORKER] Buscando btnSalvarExpedientes...');

        const btnSalvar = await esperarBotaoPorAttrName('btnSalvarExpedientes', 15000);
        if (!btnSalvar) {
            console.warn('[WORKER] Botão Salvar não encontrado. Botões na página:');
            document.querySelectorAll('button').forEach(b =>
                console.warn(`  → name="${b.getAttribute('name')}" attr.name="${b.getAttribute('attr.name')}" texto="${b.textContent.trim().substring(0, 60)}"`)
            );
            notificarErro(channel, 'Timeout — botão Salvar não apareceu');
            return;
        }

        console.log('[WORKER] ✅ Salvar encontrado:', btnSalvar.outerHTML.substring(0, 120));

        if (btnSalvar.disabled) {
            console.warn('[WORKER] Salvar está disabled. Aguardando habilitar...');
            const ativo = await esperarBotaoHabilitado('btnSalvarExpedientes', 5000);
            if (!ativo) { notificarErro(channel, 'Botão Salvar permaneceu desabilitado'); return; }
        }

        showToast('Worker: Salvando...', '#2196f3');
        btnSalvar.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
        console.log('[WORKER] Click Salvar disparado.');

        await sleep(2000);

        // ── ETAPA 2: ASSINAR ─────────────────────────────────────
        showToast('Worker: Buscando botão Assinar...', '#2196f3');
        console.log('[WORKER] Buscando btnFinalizarExpedientes...');

        const btnAssinar = await esperarBotaoPorAttrName('btnFinalizarExpedientes', 15000);
        if (!btnAssinar) {
            console.warn('[WORKER] Botão Assinar não encontrado. Botões na página:');
            document.querySelectorAll('button').forEach(b =>
                console.warn(`  → name="${b.getAttribute('name')}" attr.name="${b.getAttribute('attr.name')}" texto="${b.textContent.trim().substring(0, 60)}"`)
            );
            notificarErro(channel, 'Timeout — botão Assinar não apareceu');
            return;
        }

        console.log('[WORKER] ✅ Assinar encontrado:', btnAssinar.outerHTML.substring(0, 120));
        showToast('Worker: Assinando...', '#2196f3');
        btnAssinar.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
        console.log('[WORKER] Click Assinar disparado.');

        await sleep(3000);

        // ── ETAPA 3: NOTIFICAR E FECHAR ──────────────────────────
        console.log('[WORKER] ✅ Concluído. Notificando aba principal...');
        showToast('Worker: Concluído! Fechando...', '#4caf50');
        channel.postMessage({ type: 'WORKER_DONE' });

        await sleep(400);
        window.close();

    } catch (err) {
        console.error('[WORKER] Erro inesperado:', err);
        notificarErro(channel, err.message || 'Erro desconhecido');
    }
}

function notificarErro(channel, message) {
    showToast(`Worker erro: ${message}`, '#f44336');
    channel.postMessage({ type: 'WORKER_ERROR', message });
}

// ─── HELPERS DE BOTÃO ────────────────────────────────────────────
function esperarBotaoPorAttrName(attrNameValue, timeout = 15000) {
    return new Promise((resolve) => {
        const start = Date.now();
        const interval = setInterval(() => {
            const btn = encontrarBotaoPorAttrName(attrNameValue);
            if (btn) { clearInterval(interval); resolve(btn); }
            if (Date.now() - start > timeout) { clearInterval(interval); resolve(null); }
        }, 300);
    });
}

function esperarBotaoHabilitado(attrNameValue, timeout = 5000) {
    return new Promise((resolve) => {
        const start = Date.now();
        const interval = setInterval(() => {
            const btn = encontrarBotaoPorAttrName(attrNameValue);
            if (btn && !btn.disabled) { clearInterval(interval); resolve(btn); }
            if (Date.now() - start > timeout) { clearInterval(interval); resolve(null); }
        }, 300);
    });
}

function encontrarBotaoPorAttrName(attrNameValue) {
    let btn = document.querySelector(`button[name="${attrNameValue}"]`);
    if (btn) return btn;
    for (let b of document.querySelectorAll('button')) {
        if (b.getAttribute('name') === attrNameValue ||
            b.getAttribute('attr.name') === attrNameValue) return b;
        const wrapper = b.querySelector('span.mat-button-wrapper');
        if (wrapper) {
            const txt = wrapper.textContent.trim().toLowerCase();
            if (attrNameValue === 'btnSalvarExpedientes' && txt === 'salvar') return b;
            if (attrNameValue === 'btnFinalizarExpedientes' && txt.includes('assinar')) return b;
        }
    }
    return null;
}

// ─── FUNÇÕES AUXILIARES ──────────────────────────────────────────
function playSound() {
    try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.connect(gain); gain.connect(ctx.destination);
        osc.type = 'sine'; osc.frequency.value = 880;
        gain.gain.setValueAtTime(0.1, ctx.currentTime);
        osc.start(ctx.currentTime); osc.stop(ctx.currentTime + 0.1);
    } catch (e) { console.error('Audio falhou', e); }
}

function esperarElemento(selector, timeout = 3000) {
    return new Promise((resolve) => {
        const start = Date.now();
        const interval = setInterval(() => {
            const el = document.querySelector(selector);
            if (el && el.offsetParent !== null) { clearInterval(interval); resolve(el); }
            if (Date.now() - start > timeout) { clearInterval(interval); resolve(null); }
        }, 100);
    });
}

// ─── GIGS CLEANUP ────────────────────────────────────────────────
async function runCleanup() {
    const runner = new AsyncRunner();
    await runner.run(async (signal) => {
        let actionsDone = 0;
        let hasMore = true;

        // Etapa 1: Limpar responsáveis (Silas Passos) sem excluir a linha
        while (hasMore && !signal.aborted) {
            hasMore = false;
            for (const row of document.querySelectorAll('pje-gigs-atividades table tbody tr')) {
                if (signal.aborted) break;
                if (row.style.display === 'none') continue;

                const inputResp = row.querySelector('input[mattooltip="Inserir/Alterar responsável"]');
                if (!inputResp) continue;

                const val = (inputResp.value || '').toLowerCase();
                const aria = (inputResp.getAttribute('aria-label') || '').toLowerCase();

                if (val.includes('silas passos') || aria.includes('silas passos')) {
                    inputResp.click();
                    await sleep(300);

                    inputResp.value = '';
                    inputResp.dispatchEvent(new Event('input', { bubbles: true }));
                    inputResp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Backspace', bubbles: true }));
                    await sleep(400);

                    let responsavelLimpo = false;
                    for (const opt of document.querySelectorAll('mat-option')) {
                        if (opt.textContent.includes('SEM RESPONSÁVEL')) {
                            opt.click();
                            await sleep(500);
                            responsavelLimpo = true;
                            actionsDone++;
                            break;
                        }
                    }

                    if (responsavelLimpo) {
                        hasMore = true;
                        break; // Reinicia o loop pois o DOM pode ter sido atualizado
                    }
                }
            }
        }

        // Etapa 2: Deletar itens próprios (xs, silas, Dom.E) com prazo vencido/sem prazo
        hasMore = true;
        while (hasMore && !signal.aborted) {
            hasMore = false;
            for (const row of document.querySelectorAll('pje-gigs-atividades table tbody tr')) {
                if (signal.aborted) break;
                if (row.style.display === 'none') continue;

                const desc = row.querySelector('td .descricao')?.textContent.trim();
                if (!desc) continue;
                const prazo = row.querySelector('pje-gigs-alerta-prazo .prazo');
                if (!prazo) continue;
                if (prazo.querySelector('i.fa-clock.far.success')) continue;

                const isVencida = prazo.querySelector('i.danger.fa-clock.far');
                const isSemPrazo = prazo.querySelector('i.fa.fa-pen.atividade-sem-prazo');
                const hasXsOrSilas = desc.toLowerCase().includes('xs') || desc.toLowerCase().includes('silas');
                const hasDomE = desc.includes('Dom.E');

                if (!((isVencida && hasXsOrSilas) || (isSemPrazo && (hasXsOrSilas || hasDomE)))) continue;

                const btnExcluir = row.querySelector('button[mattooltip="Excluir Atividade"]');
                if (!btnExcluir) continue;

                btnExcluir.click();
                await sleep(800);

                let btnSim = null;
                for (let b of document.querySelectorAll('button[color="primary"]')) {
                    if (b.querySelector('span.mat-button-wrapper')?.textContent.trim() === 'Sim') {
                        btnSim = b; break;
                    }
                }
                if (!btnSim) {
                    for (let b of document.querySelectorAll('button')) {
                        if (b.textContent.includes('Sim')) { btnSim = b; break; }
                    }
                }

                if (btnSim) {
                    btnSim.click();
                    actionsDone++;
                    await sleep(1000);
                    hasMore = true;
                    break; // Reinicia o loop após excluir
                }
            }
        }

        if (actionsDone > 0) {
            playSound();
            showToast(`Limpeza: ${actionsDone} ações concluídas!`, '#4caf50');
        } else {
            showToast('Nenhuma atividade para limpar.', '#2196f3');
        }
    });
}

// Ensure cleanup runs exclusively and callers can await shared promise
function startCleanupIfNeeded() {
    if (!PJeState.atalhos) PJeState.atalhos = {};
    if (PJeState.atalhos._cleanupPromise) return PJeState.atalhos._cleanupPromise;
    PJeState.atalhos._cleanupPromise = (async () => {
        try {
            await runCleanup();
        } finally {
            PJeState.atalhos._cleanupPromise = null;
        }
    })();
    return PJeState.atalhos._cleanupPromise;
}

// ─── EXPEDIENTE FLOW ─────────────────────────────────────────────
async function runExpedienteFlow() {
    const match = window.location.href.match(/\/processo\/([^/]+)\/detalhe/);
    if (!match) {
        showToast('F7: Não foi possível extrair ID do processo!', '#f44336');
        return;
    }
    const processId = match[1];
    const workerUrl = `https://pje.trt2.jus.br/pjekz/processo/${processId}/comunicacoesprocessuais/minutas?maispje_worker=1`;
    console.log(`[F7] Abrindo aba worker: ${workerUrl}`);
    window.open(workerUrl, '_blank');
    showToast('F7: Aba aberta. Aguardando worker...', '#2196f3');
}

// Compatibilidade: assinatura antiga (selector do gatilho, label do alvo).
// Agora só delega para o motor genérico — tenta PJeActions API antes do DOM +PJe.
async function hoverAndClickTarget(menuSelector, buttonLabel) {
    const icone = String(menuSelector || '')
        .replace(/^#maisPJe_bt_detalhes_/, '')
        .replace(/^#/, '');

    const r = await acionarMaisPJe(icone, buttonLabel);
    if (r && r.ok && !r.viaApi) showToast(`Ação disparada: ${buttonLabel}`, '#4caf50');
    return r;
}

// ─── MOTOR GENÉRICO: BOTÕES DA MAIS PJE ─────────────────────────
//
// Aciona qualquer botão da barra "Detalhes" da extensão maisPJe fazendo
// hover no ícone certo e clicando no botão pedido.
//
//   const alvo = await maisPJe.hover('concluso').clicar('parcela');
//
// O hover SEMPRE é um dos botões de #maisPJe_bt_detalhes_base (os "ícones"):
//   concluso, movimentar, guardarDados, gigs, anexarDocumentos, bndt,
//   abrirCalculos, intimacaoEExpediente, Expedientes, Lembretes, pagamento,
//   retificarAutuacao, DomicilioEletronico
//
// `clicar` aceita:
//   - o nome/id/aria-label do próprio ícone ("movimentar", "Pagamento")
//   - o texto de um item do menu que abre no hover ("parcela", "ag pz-")
//
// O casamento segue o mesmo critério da extensão (gigs-plugin.js:4112):
// aria-label exato, id, ou o texto do elemento. Depois cai para "contém",
// que é o que permite achar "parcela" dentro de "Parcelas".

const MAISPJE_BASE = '#maisPJe_bt_detalhes_base';

// showToast vem de core/utils.js; se por algum motivo não estiver lá, cai
// para console — o motor não pode quebrar por causa de aviso.
function _maisPjeAviso(msg, cor) {
    if (typeof showToast === 'function') { showToast(msg, cor); }
    else { console.log('[maisPje]', msg); }
}

// Aliases curtos -> sufixo do id em #maisPJe_bt_detalhes_<sufixo>.
const MAISPJE_ICONES = {
    concluso: 'concluso',
    movimentar: 'movimentar',
    movimento: 'movimentar',
    guardar: 'guardarDados',
    guardarDados: 'guardarDados',
    gigs: 'gigs',
    anexar: 'anexarDocumentos',
    anexarDocumentos: 'anexarDocumentos',
    bndt: 'bndt',
    calculos: 'abrirCalculos',
    abrirCalculos: 'abrirCalculos',
    intimacao: 'intimacaoEExpediente',
    intimacaoEExpediente: 'intimacaoEExpediente',
    expedientes: 'Expedientes',
    lembretes: 'Lembretes',
    pagamento: 'pagamento',
    retificar: 'retificarAutuacao',
    retificarAutuacao: 'retificarAutuacao',
    domicilio: 'DomicilioEletronico',
    DomicilioEletronico: 'DomicilioEletronico'
};

function _maisPjeDispatcher() {
    // Tenta MouseEvent com `view`; se falhar, repete sem `view`; por último
    // tenta .click(). Alguns ambientes rejeitam a construção com view.
    return function (el, type, opts) {
        try { el.dispatchEvent(new MouseEvent(type, opts || {})); return true; }
        catch (e) {
            try {
                const safeOpts = Object.assign({}, opts || {});
                if ('view' in safeOpts) delete safeOpts.view;
                el.dispatchEvent(new MouseEvent(type, safeOpts));
                return true;
            } catch (e2) { try { el.click(); return true; } catch (e3) { } }
        }
        return false;
    };
}

// Resolve o ícone: aceita alias ("concluso"), id completo ou o aria-label.
function _maisPjeIcone(nome) {
    const base = document.querySelector(MAISPJE_BASE);
    if (!base) return null;

    const sufixo = MAISPJE_ICONES[nome] || nome;

    return base.querySelector('#maisPJe_bt_detalhes_' + sufixo)
        || base.querySelector('button[aria-label="' + String(nome).replace(/"/g, '\\"') + '"]')
        // último caso: o ícone cujo aria-label começa pelo nome (sem o " ▼")
        || Array.from(base.querySelectorAll('button[aria-label]')).find(b => {
            const rotulo = (b.getAttribute('aria-label') || '').toLowerCase();
            return rotulo && !rotulo.includes('expandir') && rotulo.includes(String(nome).toLowerCase());
        })
        || null;
}

// Procura o alvo pelo nome dentro do container (ou do documento, se o
// container não abriu). Mesmo critério da extensão, mais o "contém".
//
// IMPORTANTE: devolve sempre o BOTÃO, nunca um filho dele. Os botões da
// extensão são montados como
//     <button id=N name="Siscon"><span class="mat-button-wrapper">Siscon</span></button>
// e o onclick vive no <button>. Se a busca por texto devolvesse o <span>,
// clicar nele não aciona nada — foi o que acontecia com "Siscon".
function _maisPjeAcharAlvo(nome, container) {
    const alvo = String(nome).trim();
    const alvoLower = alvo.toLowerCase();
    const escopo = container || document;

    // Só elementos que podem RECEBER o clique. Sem 'li' nem 'i'.
    const candidatos = Array.from(escopo.querySelectorAll('button, a, div, span'));

    // 1) nome exato: aria-label, name ou id
    const exato = candidatos.find(el => {
        const rotulo = (el.getAttribute('aria-label') || '').toLowerCase();
        const name = (el.getAttribute('name') || '').toLowerCase();
        const id = (el.id || '').toLowerCase();
        return rotulo === alvoLower || name === alvoLower || id.endsWith(alvoLower);
    });
    if (exato) return exato;

    // 2) texto exato (o elemento folha, para não pegar um ancestral)
    const porTexto = candidatos.find(el =>
        (el.textContent || '').trim().toLowerCase() === alvoLower && el.children.length === 0);
    if (porTexto) return porTexto;

    // 3) contém, preferindo o elemento mais interno
    const contem = candidatos.filter(el =>
        (el.textContent || '').toLowerCase().includes(alvoLower));
    if (contem.length) {
        return contem.sort((a, b) => a.querySelectorAll('*').length - b.querySelectorAll('*').length)[0];
    }
    return null;
}

// Sobe do elemento achado até o <button>/<a> que de fato tem o handler.
// O onclick da extensão está no botão; o texto está no span interno.
function _maisPjeBotaoDe(el) {
    if (!el) return null;
    if (el.closest) {
        const bt = el.closest('button, a');
        if (bt) return bt;
    }
    return el;
}

// Dispara um clique completo e seguro no elemento (ou no seu botão ancestral).
// Envia a sequência completa de eventos (mouseover, mouseenter, pointerdown,
// mousedown, pointerup, mouseup, click) evitando o disparo duplo que cancelava
// a ação quando wrapper e botão eram ambos clicados.
function _maisPjeClicar(el) {
    if (!el) return false;
    const botao = _maisPjeBotaoDe(el) || el;
    const safeDispatch = _maisPjeDispatcher();
    const dispatchOpts = { bubbles: true, cancelable: true, view: window };

    try { if (typeof botao.focus === 'function') botao.focus(); } catch (e) {}

    safeDispatch(botao, 'mouseover',  dispatchOpts);
    safeDispatch(botao, 'mouseenter', dispatchOpts);
    safeDispatch(botao, 'pointerdown', dispatchOpts);
    safeDispatch(botao, 'mousedown',  dispatchOpts);
    safeDispatch(botao, 'pointerup',   dispatchOpts);
    safeDispatch(botao, 'mouseup',    dispatchOpts);

    let clicou = false;
    try {
        if (typeof botao.click === 'function') {
            botao.click();
            clicou = true;
        }
    } catch (e) {
        console.warn('[maisPje] Falha em botao.click():', e);
    }

    if (!clicou) {
        safeDispatch(botao, 'click', dispatchOpts);
    }

    return true;
}

/**
 * Motor genérico dos botões da maisPJe.
 *
 *   await maisPje.hover('concluso').clicar('parcela')
 *   await maisPje.hover('movimentar').clicar('ag pz-')
 *   await maisPje.clicar('Pagamento')          // sem hover explícito
 *
 * Retorna { ok, icone, alvo, container }.
 */
function maisPjeHover(icone, opcoes) {
    const opts = opcoes || {};
    const api = {
        /** Clica em `nome`, tentando primeiro o gancho direto PJeActions API (sem DOM +PJe). */
        async clicar(nome) {
            // Gancho API-first com pjeactions.user.js (página principal via unsafeWindow)
            if (opts.forcarDom !== true) {
                try {
                    const _pageWin = (typeof unsafeWindow !== 'undefined' ? unsafeWindow : window);
                    const pjeApi = _pageWin && _pageWin.PjeActionsApi;
                    if (pjeApi && typeof pjeApi.executarPorNome === 'function') {
                        const rApi = await pjeApi.executarPorNome(icone, nome, { silencioso: opts.silencioso });
                        if (rApi && rApi.ok) {
                            return { ok: true, viaApi: true, icone, alvo: rApi.item || nome, container: null };
                        }
                        if (rApi && !rApi.naoEncontrada) {
                            console.warn('[maisPje][API-BRIDGE] Fallback para DOM +PJe:', rApi.erro);
                        }
                    }
                } catch (eApi) {
                    console.warn('[maisPje][API-BRIDGE] Fallback para DOM +PJe:', eApi);
                }
            }

            const wait = (ms) => new Promise(r => setTimeout(r, ms));

            const triggerEl = _maisPjeIcone(icone);
            if (!triggerEl) {
                const msg = `maisPje: ícone "${icone}" não encontrado`;
                if (opts.silencioso !== true) _maisPjeAviso(msg, '#f44336');
                return { ok: false, erro: msg, icone };
            }

            const safeDispatch = _maisPjeDispatcher();
            const dispatchOpts = { bubbles: true, cancelable: true, view: window };

            // ── Daqui para baixo é o ORIGINAL, linha por linha ──────────
            // (atalhos.js, hoverAndClickTarget, versão 76e6e03)
            safeDispatch(triggerEl, 'mouseover',  dispatchOpts);
            safeDispatch(triggerEl, 'mouseenter', dispatchOpts);
            safeDispatch(triggerEl, 'mousemove',  dispatchOpts);

            const container = await esperarElemento('maispjecontaineraa', 3000);
            if (!container) {
                const msg = 'Timeout: Menu MaisPJe não abriu!';
                if (opts.silencioso !== true) _maisPjeAviso(msg, '#f44336');
                return { ok: false, erro: msg, icone, container: null };
            }

            // A extensão monta os botões ~500ms depois. O original espera 250
            // e já acha porque movimento é rápido; aqui o menu do Anexar é
            // maior, então esperamos o botão aparecer dentro deste container.
            //
            // If o alvo não estiver neste container, espera até aparecer —
            // pode ser que o menu ainda esteja sendo montado.
            let alvo = null;
            const fimEspera = Date.now() + 5000;
            while (Date.now() < fimEspera) {
                const botaoNoContainer = _maisPjeAcharAlvo(nome, container);
                if (botaoNoContainer) { alvo = botaoNoContainer; break; }
                await wait(100);
            }

            // Se não achou no container, tenta na barra (hover A, clique B).
            if (!alvo) {
                const barra = document.querySelector(MAISPJE_BASE);
                if (barra) alvo = _maisPjeAcharAlvo(nome, barra);
            }

            if (alvo) {
                alvo.style.border = '2px solid red';
                alvo.style.boxShadow = '0 0 10px red';
                await wait(150);

                const botao = _maisPjeBotaoDe(alvo) || alvo;
                _maisPjeClicar(botao);

                setTimeout(() => {
                    try {
                        alvo.style.border = '';
                        alvo.style.boxShadow = '';
                    } catch (e) {}
                }, 1000);

                if (opts.silencioso !== true) {
                    _maisPjeAviso(`Ação disparada: ${nome}`, '#4caf50');
                }
                return { ok: true, icone, alvo: botao, container };
            }

            const msg = `Botão não encontrado: ${nome}`;
            if (opts.silencioso !== true) _maisPjeAviso(msg, '#f44336');
            return { ok: false, erro: msg, icone, container };
            // ── fim do original ─────────────────────────────────────────
        }
    };
    return api;
}

/**
 * Atalho: hover no ícone e clique no alvo.
 *   await acionarMaisPJe('concluso', 'parcela');
 */
async function acionarMaisPJe(icone, alvo, opcoes) {
    return await maisPjeHover(icone, opcoes).clicar(alvo);
}

window.maisPje = {
    hover: maisPjeHover,
    acionar: acionarMaisPJe,
    clicar: _maisPjeClicar,
    icones: MAISPJE_ICONES,
    selectorBase: MAISPJE_BASE
};



// ─── PAINEL GLOBAL: SELEÇÃO LIVRES + ATIVIDADE XS1 (FLUXO PRAZO) ──

/**
 * Varre a tabela de processos (tr.cdk-drag) e seleciona os processos livres:
 * - Sem prazo (td:nth-child(9) time vazio ou ausente)
 * - Sem comentário (sem i.fa-comment)
 * - Sem campo de texto preenchido (sem input[matinput] com valor)
 * - Sem lupa de pesquisa na coluna 3 (sem td:nth-child(3) i.fa-search)
 * 
 * Marca visualmente a linha com #ffccd2 e clica no checkbox caso desmarcado.
 * Retorna a quantidade de processos selecionados.
 */
function selecionarProcessosLivres() {
    try {
        const linhas = document.querySelectorAll('tr.cdk-drag');
        let selecionados = 0;

        linhas.forEach(function (linha) {
            const prazo = linha.querySelector('td:nth-child(9) time');
            const prazoVazio = !prazo || !prazo.textContent.trim();
            const hasComment = linha.querySelector('i.fa-comment') !== null;
            const inputField = linha.querySelector('input[matinput]');
            const campoPreenchido = inputField && inputField.value.trim();
            const temLupa = linha.querySelector('td:nth-child(3) i.fa-search') !== null;

            if (prazoVazio && !hasComment && !campoPreenchido && !temLupa) {
                const chkInput = linha.querySelector('mat-checkbox input[type="checkbox"]');
                const matCheckbox = linha.querySelector('mat-checkbox');
                const jaMarcado = (chkInput && chkInput.checked) || (matCheckbox && matCheckbox.classList.contains('mat-checkbox-checked'));

                if (!jaMarcado) {
                    if (chkInput) {
                        chkInput.click();
                    } else if (matCheckbox) {
                        matCheckbox.click();
                    }
                }
                linha.style.backgroundColor = '#ffccd2';
                selecionados++;
            }
        });

        return selecionados;
    } catch (e) {
        console.error('[LIVRES_XS1] Erro ao selecionar processos livres:', e);
        return -1;
    }
}

/**
 * Executa o fluxo completo idêntico ao ciclo de Prazo/loop_orquestrador:
 * 1. Seleciona processos livres
 * 2. Clica no botão tag verde de ações em lote
 * 3. Clica na opção "Atividade" do menu
 * 4. Preenche observação com "xs1"
/**
 * Helper para setar valor nativo em inputs/textareas e disparar eventos Angular
 */
function setNativeInputValue(element, value) {
    if (!element) return;
    const proto = element instanceof HTMLTextAreaElement
        ? window.HTMLTextAreaElement.prototype
        : window.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
    if (setter) {
        setter.call(element, value);
    } else {
        element.value = value;
    }
    element.dispatchEvent(new Event('input', { bubbles: true }));
    element.dispatchEvent(new Event('change', { bubbles: true }));
    element.dispatchEvent(new Event('blur', { bubbles: true }));
}

/**
 * Seleciona a opção "Prazo" no mat-autocomplete do campo tipoAtividade
 */
async function selecionarTipoAtividadePrazo(modalContainer, wait) {
    const inputTipo = modalContainer.querySelector('input[formcontrolname="tipoAtividade"]') ||
                      document.querySelector('input[formcontrolname="tipoAtividade"]') ||
                      modalContainer.querySelector('input[data-placeholder*="Tipo de Atividade"]');
    if (!inputTipo) {
        console.warn('[LIVRES_XS1] Campo tipoAtividade não encontrado no modal.');
        return false;
    }

    inputTipo.focus();
    inputTipo.click();
    await wait(200);

    const buscarOpcaoPrazo = () => {
        const options = Array.from(document.querySelectorAll('mat-option, .mat-option, [role="option"]'));
        return options.find(opt => {
            const txt = (opt.textContent || '').trim().toLowerCase();
            return txt === 'prazo' || txt.includes('prazo');
        });
    };

    let optionPrazo = buscarOpcaoPrazo();
    if (!optionPrazo) {
        setNativeInputValue(inputTipo, 'Prazo');
        inputTipo.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
        await wait(300);

        for (let t = 0; t < 25; t++) {
            optionPrazo = buscarOpcaoPrazo();
            if (optionPrazo) break;
            await wait(150);
        }
    }

    if (optionPrazo) {
        if (typeof optionPrazo.scrollIntoView === 'function') {
            optionPrazo.scrollIntoView({ block: 'nearest' });
        }
        optionPrazo.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
        optionPrazo.click();
        console.log('[LIVRES_XS1] Opção "Prazo" selecionada no autocomplete.');
        await wait(300);
        return true;
    } else {
        console.warn('[LIVRES_XS1] Opção "Prazo" não encontrada no autocomplete.');
        return false;
    }
}

/**
 * Preenche o campo Dias Úteis (Prazo -1)
 */
async function preencherPrazoDias(modalContainer, valor, wait) {
    const inputDias = modalContainer.querySelector('input[formcontrolname="dias"]') ||
                      modalContainer.querySelector('input[data-placeholder*="Dias Úteis"]') ||
                      modalContainer.querySelector('input[formcontrolname="prazo"]') ||
                      document.querySelector('input[formcontrolname="dias"]');
    if (inputDias) {
        inputDias.focus();
        setNativeInputValue(inputDias, String(valor));
        console.log(`[LIVRES_XS1] Campo dias preenchido com: ${valor}`);
        await wait(200);
        return true;
    }
    console.warn('[LIVRES_XS1] Campo dias/prazo não encontrado.');
    return false;
}

/**
 * Preenche o campo de Observação (ex: "xs1")
 */
async function preencherObservacao(modalContainer, valor, wait) {
    const textareaObs = modalContainer.querySelector('textarea[formcontrolname="observacao"]') ||
                        modalContainer.querySelector('textarea[data-placeholder="Observação"]') ||
                        document.querySelector('textarea[formcontrolname="observacao"]') ||
                        modalContainer.querySelector('textarea');
    if (textareaObs) {
        textareaObs.focus();
        setNativeInputValue(textareaObs, valor);
        console.log(`[LIVRES_XS1] Campo observação preenchido com: ${valor}`);
        await wait(200);
        return true;
    }
    console.warn('[LIVRES_XS1] Campo observação não encontrado.');
    return false;
}

/**
 * Clica no botão Salvar do modal
 */
async function clicarBotaoSalvar(modalContainer, wait) {
    let btnSalvar = modalContainer.querySelector('button[data-cy="salvar"]') ||
                    modalContainer.querySelector('button[color="primary"][type="submit"]');
    if (!btnSalvar) {
        const botoes = Array.from(modalContainer.querySelectorAll('button'));
        btnSalvar = botoes.find(b => {
            const txt = (b.textContent || '').trim().toLowerCase();
            return txt === 'salvar' || txt.includes('salvar');
        });
    }
    if (!btnSalvar) {
        console.error('[LIVRES_XS1] Botão Salvar não encontrado no modal.');
        return false;
    }

    if (btnSalvar.disabled) {
        console.warn('[LIVRES_XS1] Botão Salvar desabilitado, aguardando validação...');
        await wait(500);
    }

    btnSalvar.click();
    console.log('[LIVRES_XS1] Botão Salvar clicado.');
    return true;
}

/**
 * Executa o fluxo completo do botão "Livres (xs1)":
 * 1. Seleciona os processos livres
 * 2. Clica no botão de tag de ações em lote
 * 3. Seleciona "Atividade"
 * 4. Seleciona Tipo de Atividade = "Prazo" via autocomplete
 * 5. Preenche Dias Úteis com -1
 * 6. Preenche Observação com "xs1"
 * 7. Clica em "Salvar"
 */
async function executarLivresXs1() {
    const notify = (msg, cor, dur) => {
        if (typeof showToast === 'function') {
            showToast(msg, cor, dur);
        } else {
            console.log(`[LIVRES_XS1] ${msg}`);
        }
    };
    const wait = (ms) => typeof sleep === 'function' ? sleep(ms) : new Promise(r => setTimeout(r, ms));

    try {
        notify('Buscando processos livres na tabela...', '#2196f3', 2000);
        await wait(300);

        const selecionados = selecionarProcessosLivres();
        console.log(`[LIVRES_XS1] Total de livres selecionados: ${selecionados}`);

        if (selecionados === 0) {
            notify('Nenhum processo livre encontrado na página.', '#ff9800', 4000);
            return;
        }
        if (selecionados < 0) {
            notify('Erro ao inspecionar a tabela de processos.', '#f44336', 4000);
            return;
        }

        notify(`${selecionados} processo(s) selecionado(s). Abrindo atividade...`, '#2196f3', 2500);
        await wait(600);

        // 1. Localizar botão tag verde
        let tagVerde = document.querySelector('i.fa.fa-tag.icone.texto-verde') ||
                       document.querySelector('i.fa-tag.texto-verde') ||
                       document.querySelector('button i.fa-tag')?.closest('button') ||
                       document.querySelector('i.fa-tag');

        if (!tagVerde) {
            const icones = Array.from(document.querySelectorAll('i')).filter(i => i.className && i.className.includes('fa-tag'));
            if (icones.length > 0) tagVerde = icones[0];
        }

        if (!tagVerde) {
            notify('Erro: Botão de Tag (Atividade em lote) não encontrado!', '#f44336', 5000);
            console.error('[LIVRES_XS1] Botão tag verde não encontrado no DOM.');
            return;
        }

        const btnTag = tagVerde.closest('button') || tagVerde;
        btnTag.click();
        console.log('[LIVRES_XS1] Botão tag clicado.');
        await wait(600);

        // 2. Localizar item "Atividade" no menu suspenso
        let btnAtividade = null;
        for (let tent = 0; tent < 20; tent++) {
            const itensMenu = document.querySelectorAll('.mat-menu-panel button, button.mat-menu-item, div[role="menu"] button');
            for (const b of itensMenu) {
                const txt = (b.textContent || '').trim().toLowerCase();
                if (txt.includes('atividade')) {
                    btnAtividade = b;
                    break;
                }
            }
            if (btnAtividade) break;
            await wait(200);
        }

        if (!btnAtividade) {
            notify('Erro: Item "Atividade" não encontrado no menu!', '#f44336', 5000);
            console.error('[LIVRES_XS1] Opção Atividade não localizada no menu.');
            return;
        }

        btnAtividade.click();
        console.log('[LIVRES_XS1] Item Atividade clicado. Aguardando modal...');
        await wait(800);

        // 3. Aguardar modal/formulário de cadastro de atividades
        let modalContainer = null;
        for (let tent = 0; tent < 30; tent++) {
            modalContainer = document.querySelector('pje-gigs-cadastro-atividades') ||
                             document.querySelector('mat-dialog-container form') ||
                             document.querySelector('mat-dialog-container') ||
                             document.querySelector("textarea[formcontrolname='observacao']")?.closest('.mat-dialog-container');
            if (modalContainer && modalContainer.offsetParent !== null) break;
            await wait(200);
        }

        if (!modalContainer) {
            notify('Erro: Formulário de atividade não apareceu!', '#f44336', 5000);
            console.error('[LIVRES_XS1] Modal de atividade não encontrado.');
            return;
        }

        notify('Configurando Tipo de Atividade = "Prazo"...', '#2196f3', 2000);
        // 4. Selecionar tipo de atividade = "Prazo" via autocomplete
        await selecionarTipoAtividadePrazo(modalContainer, wait);

        // 5. Preencher Dias Úteis = -1
        await preencherPrazoDias(modalContainer, -1, wait);

        // 6. Preencher Observação = "xs1"
        await preencherObservacao(modalContainer, 'xs1', wait);

        await wait(300);

        // 7. Clicar no botão Salvar
        const salvou = await clicarBotaoSalvar(modalContainer, wait);
        if (!salvou) {
            notify('Erro: Não foi possível acionar o botão Salvar!', '#f44336', 5000);
            return;
        }

        if (typeof playSound === 'function') {
            try { playSound(); } catch (e) {}
        }
        notify(`✅ ${selecionados} processo(s) livre(s) marcado(s) com atividade xs1 (Prazo: -1)!`, '#4caf50', 6000);

    } catch (err) {
        console.error('[LIVRES_XS1] Erro na execução:', err);
        notify(`Erro ao processar: ${err.message || err}`, '#f44336', 6000);
    }
}

/**
 * Injeta o botão "Livres (xs1)" no Painel Global KZ
 * (ex: https://pje.trt2.jus.br/pjekz/painel/global/14/lista-processos)
 */
function injetarBotaoLivresPainelGlobal() {
    const isGlobal = /\/painel\/global\/(?:14|\d+|todos)\/lista-processos/.test(window.location.href) ||
                     window.location.href.includes('/pjekz/painel/global/');
    if (!isGlobal) {
        const btnAntigo = document.getElementById('pjetools-btn-livres-xs1');
        if (btnAntigo) btnAntigo.remove();
        return;
    }

    if (document.getElementById('pjetools-btn-livres-xs1')) return;

    const btn = document.createElement('button');
    btn.id = 'pjetools-btn-livres-xs1';
    btn.type = 'button';
    btn.innerHTML = '<span style="margin-right:6px;font-size:14px;">⚡</span><span>Livres (xs1)</span>';
    btn.title = 'Selecionar processos livres e aplicar atividade xs1 (Fluxo PRAZO)';
    btn.style.cssText = `
        position: fixed;
        top: 65px;
        right: 25px;
        z-index: 99999;
        background: linear-gradient(135deg, #1b5e20, #2e7d32);
        color: #ffffff;
        border: 2px solid #a5d6a7;
        border-radius: 20px;
        padding: 7px 16px;
        font-size: 13px;
        font-weight: bold;
        font-family: Roboto, "Helvetica Neue", sans-serif;
        cursor: pointer;
        box-shadow: 0 4px 12px rgba(0,0,0,0.3);
        transition: all 0.2s ease-in-out;
        user-select: none;
        display: flex;
        align-items: center;
    `;

    btn.addEventListener('mouseenter', () => {
        btn.style.transform = 'scale(1.05)';
        btn.style.boxShadow = '0 6px 16px rgba(0,0,0,0.35)';
        btn.style.background = 'linear-gradient(135deg, #2e7d32, #388e3c)';
    });
    btn.addEventListener('mouseleave', () => {
        btn.style.transform = 'scale(1)';
        btn.style.boxShadow = '0 4px 12px rgba(0,0,0,0.3)';
        btn.style.background = 'linear-gradient(135deg, #1b5e20, #2e7d32)';
    });

    btn.addEventListener('click', async (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (btn.disabled) return;

        btn.disabled = true;
        const htmlOriginal = btn.innerHTML;
        btn.innerHTML = '<span style="margin-right:6px;">⏳</span><span>Executando...</span>';
        btn.style.opacity = '0.85';

        try {
            await executarLivresXs1();
        } finally {
            btn.innerHTML = htmlOriginal;
            btn.style.opacity = '1';
            btn.disabled = false;
        }
    });

    document.body.appendChild(btn);
    console.log('[ATALHOS] Botão "Livres (xs1)" inserido no Painel Global.');
}

/**
 * Monitora navegação SPA e mutações no DOM para manter o botão presente
 * apenas nas rotas do painel global de processos.
 */
function iniciarMonitorPainelGlobal() {
    if (window.__pjeAtalhosMonitorIniciado) return;
    window.__pjeAtalhosMonitorIniciado = true;

    // Tentativa imediata
    setTimeout(injetarBotaoLivresPainelGlobal, 1000);

    // Observa mutações de rota ou renderização assíncrona do Angular
    const observer = new MutationObserver(() => {
        injetarBotaoLivresPainelGlobal();
    });
    observer.observe(document.body, { childList: true, subtree: true });

    // Observa navegação SPA via histórico
    window.addEventListener('popstate', () => {
        setTimeout(injetarBotaoLivresPainelGlobal, 500);
    });
    window.addEventListener('hashchange', () => {
        setTimeout(injetarBotaoLivresPainelGlobal, 500);
    });
}

// Inicializa o monitor no carregamento do arquivo
iniciarMonitorPainelGlobal();

// Exposição pública de APIs
window.selecionarProcessosLivres = selecionarProcessosLivres;
window.executarLivresXs1 = executarLivresXs1;
window.injetarBotaoLivresPainelGlobal = injetarBotaoLivresPainelGlobal;


// ═══════════════════════════════════════════════════════════════════════════
// ═══ ABRIR PROCESSO DIRETO INICIO ═══ (bloco delimitado: o teste injeta exatamente isto)
// Replica o que o botão "+PJe → Consultar Processo no PJe" da extensão PJe Atual faz:
//   1. descobre o id interno do processo pela API PÚBLICA do PJe
//      GET {pje}/pje-consulta-api/api/processos/dadosbasicos/{numero}?guia=...
//      header X-Grau-Instancia: 1 (1º grau) ou 2 (2º grau) → [{id, numero, classe, ...}]
//   2. abre {pje}/pjekz/processo/{id}/detalhe e ATIVA a aba nova
// Funciona de QUALQUER origem do @match (SISBAJUD, BCB, eCarta…): usa GM_xmlhttpRequest
// porque a API do PJe não devolve CORS. Se o id não vier, cai na consulta processual por
// número — e nunca rejeita: quem chama (ex.: "Extrair dados") não pode quebrar por isso.
(function () {
    if (window.Atalhos && window.Atalhos.abrir_processo_direto) return;

    const PJE = 'https://pje.trt2.jus.br';
    const API = PJE + '/pje-consulta-api/api/processos/dadosbasicos/';
    const GUIA = 'pjeplus_abrir_processo_direto';
    const VERSAO = '2.7.0';
    const RE_COMPLETO = /\d{7}-?\d{2}\.?\d{4}\.?\d{1}\.?\d{2}\.?\d{4}/;

    // ── nº completo (NNNNNNN-DD.AAAA.J.TR.OOOO) a partir de texto solto ──
    function numeroCompleto(entrada) {
        if (!entrada) return null;
        const m = String(entrada).match(RE_COMPLETO);
        if (!m) return null;
        const d = m[0].replace(/\D+/g, '');
        if (d.length !== 20) return null;
        return d.slice(0, 7) + '-' + d.slice(7, 9) + '.' + d.slice(9, 13) + '.' +
            d.slice(13, 14) + '.' + d.slice(14, 16) + '.' + d.slice(16, 20);
    }

    // ── GET JSON com GM_xmlhttpRequest (sem CORS) e fetch como reserva ──
    function xhrJSON(url, headers) {
        return new Promise(function (resolve) {
            const h = headers || {};
            try {
                if (typeof GM_xmlhttpRequest === 'function') {
                    GM_xmlhttpRequest({
                        method: 'GET', url: url, headers: h, timeout: 15000,
                        onload: function (r) {
                            let dados = null;
                            try { dados = JSON.parse(r.responseText || 'null'); } catch (e) { }
                            resolve({ status: r.status, dados: dados });
                        },
                        onerror: function () { resolve({ status: 0, dados: null }); },
                        ontimeout: function () { resolve({ status: -1, dados: null }); }
                    });
                    return;
                }
            } catch (e) { }
            try {
                fetch(url, { credentials: 'include', headers: h })
                    .then(function (r) {
                        return r.text().then(function (t) {
                            let d = null;
                            try { d = JSON.parse(t || 'null'); } catch (e) { }
                            resolve({ status: r.status, dados: d });
                        });
                    })
                    .catch(function () { resolve({ status: 0, dados: null }); });
            } catch (e) {
                resolve({ status: 0, dados: null });
            }
        });
    }

    function primeiroRegistro(dados) {
        if (!dados) return null;
        const lista = Array.isArray(dados) ? dados : [dados];
        for (let i = 0; i < lista.length; i++) {
            if (lista[i] && lista[i].id) return lista[i];
        }
        return null;
    }

    // ── id interno: tenta 1º grau e, se vier vazio, 2º grau ──────────
    async function buscarId(numero, grau) {
        const graus = grau ? [grau] : [1, 2];
        let ultimo = 0;
        for (let i = 0; i < graus.length; i++) {
            const r = await xhrJSON(
                API + encodeURIComponent(numero) + '?guia=' + GUIA,
                { 'Accept': 'application/json', 'X-Grau-Instancia': String(graus[i]) }
            );
            ultimo = r.status;
            const reg = primeiroRegistro(r.dados);
            if (reg) return { id: reg.id, registro: reg, grau: graus[i], status: r.status };
        }
        return { id: null, status: ultimo };
    }

    // rota: 'detalhe' (padrão) | 'anexar' (tela de anexar documento)
    function urlProcesso(id, rota) {
        return PJE + '/pjekz/processo/' + id + '/' + (rota === 'anexar' ? 'documento/anexar' : 'detalhe');
    }

    // ── abre a aba e tenta trazê-la para frente ─────────────────────
    // GM_openInTab({active:true}) é o que funciona no Firefox: window.focus() de script é
    // bloqueado por dom.disable_window_flip=true.
    function abrirAba(url, focar) {
        const ativa = focar !== false;
        try {
            if (typeof GM_openInTab === 'function') {
                return Promise.resolve(GM_openInTab(url, { active: ativa, insert: true, setParent: true }));
            }
        } catch (e) { }
        let w = null;
        try {
            w = window.open(url, '_blank');
            if (w && ativa) { try { w.focus(); } catch (e) { } }
        } catch (e) { }
        return Promise.resolve(w);
    }

    // numero: '1000478-63.2025.5.02.0703' (aceita com/sem pontuação, ou o texto da página)
    // opcoes: { grau: 1|2, focar: true, rota: 'detalhe'|'anexar', rotas: ['detalhe','anexar'],
    //           limparGigsTeimosinha: false }
    async function abrir_processo_direto(numero, opcoes) {
        const opts = Object.assign({ focar: true, rota: 'detalhe' }, opcoes || {});
        try {
            const alvo = numeroCompleto(numero)
                || numeroCompleto((document.body && document.body.innerText) || '')
                || numeroCompleto(location.href);
            if (!alvo) {
                return { ok: false, motivo: 'sem número completo (NNNNNNN-DD.AAAA.J.TR.OOOO)' };
            }

            const achado = await buscarId(alvo, opts.grau);

            if (!achado.id) {
                const urlConsulta = PJE + '/consultaprocessual/detalhe-processo/' + alvo;
                await abrirAba(urlConsulta, opts.focar);
                return {
                    ok: false, numero: alvo, aberto: true, url: urlConsulta, status: achado.status,
                    motivo: 'id não encontrado na API pública — abri a consulta processual por número'
                };
            }

            // ── rotas: 1 aba (rota) ou várias (rotas), ex.: ['detalhe', 'anexar'] ──
            const rotas = (Array.isArray(opts.rotas) && opts.rotas.length)
                ? opts.rotas.slice()
                : [opts.rota || 'detalhe'];

            // O marcador da limpeza de GIGS vai na aba /detalhe (mesma origem, com
            // cookie/XSRF do PJe); se não houver /detalhe, vai na primeira.
            const iMarcador = Math.max(0, rotas.indexOf('detalhe'));

            const urls = [];
            let aba = null;
            for (let i = 0; i < rotas.length; i++) {
                const marcador = opts.limparGigsTeimosinha && i === iMarcador;
                const u = urlProcesso(achado.id, rotas[i]) + (marcador ? '?pjetools=gigs-teimosinha' : '');
                urls.push(u);
                // foca só a primeira aba; as demais abrem em segundo plano
                aba = await abrirAba(u, i === 0 ? opts.focar : false);
                console.log('%c[abrir_processo_direto] ' + achado.registro.classe + ' ' + alvo +
                    ' → ' + u, 'font-weight:bold;color:#1976d2');
            }

            return {
                ok: true, numero: alvo, id: achado.id, grau: achado.grau, versao: VERSAO,
                rota: rotas[0], rotas: rotas, urls: urls, url: urls[0], aba: !!aba,
                focou: opts.focar !== false, gigs: { via: 'aba PJe', marcador: !!opts.limparGigsTeimosinha }
            };
        } catch (e) {
            return { ok: false, motivo: 'erro: ' + e };
        }
    }

    window.Atalhos = window.Atalhos || {};
    window.Atalhos.abrir_processo_direto = abrir_processo_direto;
    window.Atalhos.abrir_processo_direto_versao = VERSAO;
    window.abrir_processo_direto = abrir_processo_direto;
    console.log('[abrir_processo_direto] módulo v' + VERSAO + ' carregado em ' + location.host);
})();
// ═══ ABRIR PROCESSO DIRETO FIM ═══


// ═══════════════════════════════════════════════════════════════════════════
// ═══ FILTROS FAVORITOS ATIVIDADES INICIO ═══
// Barra de filtros favoritos de 1 clique em /pjekz/gigs/relatorios/atividades
// (estilo +PJe: salva/aplica estatísticas, selects múltiplos, datas e descrição).
(function () {
    'use strict';

    const STORAGE_KEY = 'pjeactions_filtros_favoritos_atividades_v1';
    const CONTAINER_ID = 'pjeactions-container-filtros-atividades';
    const ROTA_ATIVIDADES_RE = /\/gigs\/relatorios\/atividades\b/i;

    let aplicandoFiltro = false;
    let favoritoAtivoNome = null;

    function normTxt(s) {
        return String(s || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/\s+/g, ' ')
            .trim()
            .toLowerCase();
    }

    function sleep(ms) {
        return new Promise(r => setTimeout(r, ms));
    }

    function carregarFavoritos() {
        try {
            let raw = null;
            if (typeof GM_getValue === 'function') {
                raw = GM_getValue(STORAGE_KEY, null);
            }
            if (raw === null || raw === undefined) {
                raw = localStorage.getItem(STORAGE_KEY);
            }
            if (!raw) return [];
            const parsed = (typeof raw === 'string') ? JSON.parse(raw) : raw;
            return Array.isArray(parsed) ? parsed : [];
        } catch (e) {
            console.warn('[FiltrosFavoritos] Erro ao carregar:', e);
            return [];
        }
    }

    function salvarFavoritos(lista) {
        const json = JSON.stringify(lista || []);
        try {
            if (typeof GM_setValue === 'function') {
                GM_setValue(STORAGE_KEY, json);
            }
        } catch (e) { /* fallback abaixo */ }
        try {
            localStorage.setItem(STORAGE_KEY, json);
        } catch (e) { /* silencioso */ }
    }

    function obterIconesEstatisticas() {
        const root = document.querySelector('pje-gigs-relatorio-atividades-filtros-estatisticas');
        if (!root) return [];
        const els = Array.from(root.querySelectorAll(
            'i.icone-clicavel, i.icone-filtro-impedimento, button.icone-clicavel'
        ));
        return els.map((el) => {
            const label = (el.getAttribute('aria-label') || el.getAttribute('mattooltip') || '').trim();
            const isBtnForaUnidade = el.tagName === 'BUTTON' && el.classList.contains('icone-clicavel');
            const ativo = isBtnForaUnidade
                ? (!el.classList.contains('filtro-desabilitado') || el.classList.contains('filtros-ativos'))
                : (el.classList.contains('filtros-ativos') || el.classList.contains('filtro-ativo'));
            return { el, label, ativo };
        }).filter(item => item.label);
    }

    function lerChipsPorPrefixo() {
        const mapa = {};
        const chips = Array.from(document.querySelectorAll('mat-chip-list.componente-filtros mat-chip'));
        for (const chip of chips) {
            // Remove texto do botão "X" de fechar chip
            const clone = chip.cloneNode(true);
            clone.querySelectorAll('button, mat-icon, .mat-chip-remove').forEach(n => n.remove());
            const txt = (clone.textContent || '').replace(/\s+/g, ' ').trim();
            const idx = txt.indexOf(':');
            if (idx > 0) {
                const chave = txt.slice(0, idx).trim();
                const valor = txt.slice(idx + 1).trim();
                if (chave && valor) {
                    const kNorm = normTxt(chave);
                    if (!mapa[kNorm]) mapa[kNorm] = [];
                    if (!mapa[kNorm].includes(valor)) mapa[kNorm].push(valor);
                }
            }
        }
        return mapa;
    }

    function capturarFiltroAtual() {
        const estatisticas = {};
        for (const item of obterIconesEstatisticas()) {
            estatisticas[item.label] = !!item.ativo;
        }

        const chipsMapa = lerChipsPorPrefixo();
        const selects = {};
        const selectEls = Array.from(document.querySelectorAll('pje-gigs-relatorio-atividades-filtros pje-filtro-select'));
        for (const comp of selectEls) {
            const nome = (comp.getAttribute('nomefiltro') || '').trim();
            if (!nome) continue;
            const kNorm = normTxt(nome);
            // 1. Tenta ler pelos chips aplicados (lista completa mesmo com múltiplos itens)
            let vals = chipsMapa[kNorm] ? chipsMapa[kNorm].slice() : [];
            // 2. Fallback: texto exibido no mat-select (quando não resumido com "(+N)")
            if (!vals.length) {
                const valEl = comp.querySelector('.mat-select-value-text');
                const txt = valEl ? (valEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
                if (txt && !/\(\+\d+/.test(txt)) {
                    vals = txt.split(/\s*,\s*/).map(v => v.trim()).filter(Boolean);
                }
            }
            if (vals.length) {
                selects[nome] = vals;
            }
        }

        const inputs = {};
        const labelsInput = ['Filtro data de', 'Filtro data até', 'Descrição da Atividade'];
        for (const aria of labelsInput) {
            const inp = document.querySelector(`pje-gigs-relatorio-atividades-filtros input[aria-label="${aria}"]`);
            if (inp && String(inp.value || '').trim()) {
                inputs[aria] = String(inp.value).trim();
            }
        }

        return { estatisticas, selects, inputs };
    }

    function resumirFiltro(dados) {
        if (!dados) return '';
        const partes = [];
        if (dados.estatisticas) {
            const ativos = Object.keys(dados.estatisticas).filter(k => dados.estatisticas[k]);
            if (ativos.length) partes.push(ativos.join(', '));
        }
        if (dados.inputs) {
            for (const [k, v] of Object.entries(dados.inputs)) {
                if (v) partes.push(`${k}: ${v}`);
            }
        }
        if (dados.selects) {
            for (const [k, arr] of Object.entries(dados.selects)) {
                if (Array.isArray(arr) && arr.length) partes.push(`${k}: ${arr.join(', ')}`);
            }
        }
        return partes.join(' | ') || 'Sem filtros ativos';
    }

    function setInputValueAngular(input, valor) {
        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
        if (setter) {
            setter.call(input, valor);
        } else {
            input.value = valor;
        }
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.dispatchEvent(new Event('change', { bubbles: true }));
        input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
        input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
        input.dispatchEvent(new Event('blur', { bubbles: true }));
    }

    async function aguardarOpcoesMatSelect(timeoutMs) {
        const limite = Date.now() + (timeoutMs || 2000);
        while (Date.now() < limite) {
            const opts = Array.from(document.querySelectorAll('.cdk-overlay-pane mat-option'));
            if (opts.length > 0) return opts;
            await sleep(80);
        }
        return [];
    }

    async function fecharOverlayMatSelect() {
        const backdrop = document.querySelector('.cdk-overlay-backdrop.cdk-overlay-backdrop-showing');
        if (backdrop) {
            backdrop.click();
            await sleep(150);
            return;
        }
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
        await sleep(150);
    }

    async function aplicarFiltroFavorito(fav) {
        if (!fav || !fav.dados || aplicandoFiltro) return false;
        aplicandoFiltro = true;
        favoritoAtivoNome = fav.nome;
        renderizarBarraFavoritos();

        try {
            // 1. Limpa filtros atuais
            const btnLimpar = document.querySelector('pje-gigs-relatorio-atividades-filtros button[aria-label="Limpar Filtro"]')
                || document.querySelector('button[aria-label="Limpar Filtro"]');
            if (btnLimpar) {
                btnLimpar.click();
                await sleep(300);
            }

            // 2. Ajusta ícones de estatística (clica apenas nos que divergirem do estado desejado)
            const estAlvo = fav.dados.estatisticas || {};
            if (Object.keys(estAlvo).length > 0) {
                const iconesAtuais = obterIconesEstatisticas();
                for (const item of iconesAtuais) {
                    if (Object.prototype.hasOwnProperty.call(estAlvo, item.label)) {
                        const desejado = !!estAlvo[item.label];
                        if (item.ativo !== desejado) {
                            item.el.click();
                            await sleep(140);
                        }
                    }
                }
            }

            // 3. Preenche inputs de texto / data
            const inputsAlvo = fav.dados.inputs || {};
            for (const [aria, valor] of Object.entries(inputsAlvo)) {
                if (!valor) continue;
                const inp = document.querySelector(`pje-gigs-relatorio-atividades-filtros input[aria-label="${aria}"]`);
                if (inp) {
                    inp.focus();
                    setInputValueAngular(inp, valor);
                    await sleep(150);
                }
            }

            // 4. Seleciona opções nos mat-select múltiplos
            const selectsAlvo = fav.dados.selects || {};
            for (const [nomeFiltro, valores] of Object.entries(selectsAlvo)) {
                if (!Array.isArray(valores) || !valores.length) continue;
                const comp = Array.from(document.querySelectorAll('pje-gigs-relatorio-atividades-filtros pje-filtro-select'))
                    .find(el => normTxt(el.getAttribute('nomefiltro')) === normTxt(nomeFiltro));
                const matSelect = comp ? comp.querySelector('mat-select') : null;
                if (!matSelect) continue;

                matSelect.click();
                const opcoes = await aguardarOpcoesMatSelect(2000);
                const alvosNorm = new Set(valores.map(normTxt));
                for (const opt of opcoes) {
                    const txtOpt = normTxt(opt.textContent || '');
                    if (alvosNorm.has(txtOpt)) {
                        if (opt.getAttribute('aria-selected') !== 'true') {
                            opt.click();
                            await sleep(80);
                        }
                    }
                }
                await fecharOverlayMatSelect();
                await sleep(120);
            }

            if (typeof showToast === 'function') {
                showToast(`Filtro "${fav.nome}" aplicado.`, '#1976d2');
            }
            return true;
        } catch (e) {
            console.error('[FiltrosFavoritos] Erro ao aplicar favorito:', e);
            if (typeof showToast === 'function') {
                showToast(`Erro ao aplicar filtro "${fav.nome}".`, '#f44336');
            }
            return false;
        } finally {
            aplicandoFiltro = false;
            renderizarBarraFavoritos();
        }
    }

    function criarBotaoFavorito(fav) {
        const ativo = favoritoAtivoNome === fav.nome;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'pjeactions_filtrofavorito_' + normTxt(fav.nome).replace(/[^a-z0-9]+/g, '_');
        btn.title = `${resumirFiltro(fav.dados)}\n(Clique para aplicar | Clique direito ou × para excluir)`;
        btn.style.cssText = [
            'position: relative',
            'cursor: pointer',
            'margin: 3px 4px',
            'padding: 5px 8px',
            `background-color: ${ativo ? 'rgb(0, 120, 170)' : 'rgb(187, 187, 187)'}`,
            `border: 1px solid ${ativo ? 'rgb(102, 174, 204)' : 'white'}`,
            `outline: ${ativo ? 'rgb(0, 111, 157)' : 'darkgray'} solid 1px`,
            'border-radius: 3px',
            `color: ${ativo ? '#ffffff' : 'rgb(30, 30, 30)'}`,
            'font-size: 12px',
            'font-weight: 500',
            'display: inline-flex',
            'align-items: center',
            'gap: 6px',
            'line-height: 1.2'
        ].join(';');

        const spanNome = document.createElement('span');
        spanNome.textContent = fav.nome;
        btn.appendChild(spanNome);

        const btnX = document.createElement('span');
        btnX.textContent = '×';
        btnX.title = `Remover "${fav.nome}"`;
        btnX.style.cssText = 'font-weight:bold;opacity:0.65;padding:0 2px;font-size:13px;line-height:1;';
        btnX.addEventListener('mouseenter', () => { btnX.style.opacity = '1'; });
        btnX.addEventListener('mouseleave', () => { btnX.style.opacity = '0.65'; });
        btnX.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            removerFavorito(fav.nome);
        });
        btn.appendChild(btnX);

        btn.addEventListener('click', (e) => {
            e.preventDefault();
            aplicarFiltroFavorito(fav);
        });

        btn.addEventListener('contextmenu', (e) => {
            e.preventDefault();
            removerFavorito(fav.nome);
        });

        return btn;
    }

    function salvarFiltroAtualComPrompt() {
        const dados = capturarFiltroAtual();
        const resumo = resumirFiltro(dados);
        const nome = window.prompt(
            `Salvar filtro atual como favorito:\n(${resumo})\n\nDigite um nome curto (ex: gigs, xs1, xsp):`,
            ''
        );
        if (!nome || !nome.trim()) return false;
        const nomeLimpo = nome.trim();
        const lista = carregarFavoritos();
        const idx = lista.findIndex(f => normTxt(f.nome) === normTxt(nomeLimpo));
        const registro = { nome: nomeLimpo, dados, atualizadoEm: new Date().toISOString() };
        if (idx >= 0) {
            lista[idx] = registro;
        } else {
            lista.push(registro);
        }
        salvarFavoritos(lista);
        favoritoAtivoNome = nomeLimpo;
        renderizarBarraFavoritos();
        if (typeof showToast === 'function') {
            showToast(`Filtro favorito "${nomeLimpo}" salvo!`, '#2e7d32');
        }
        return true;
    }

    function removerFavorito(nome) {
        if (!window.confirm(`Remover filtro favorito "${nome}"?`)) return false;
        const lista = carregarFavoritos().filter(f => normTxt(f.nome) !== normTxt(nome));
        salvarFavoritos(lista);
        if (favoritoAtivoNome && normTxt(favoritoAtivoNome) === normTxt(nome)) {
            favoritoAtivoNome = null;
        }
        renderizarBarraFavoritos();
        if (typeof showToast === 'function') {
            showToast(`Filtro "${nome}" removido.`, '#ff9800');
        }
        return true;
    }

    function renderizarBarraFavoritos() {
        if (!ROTA_ATIVIDADES_RE.test(window.location.href)) {
            const velho = document.getElementById(CONTAINER_ID);
            if (velho) velho.remove();
            return;
        }

        const root = document.querySelector('pje-gigs-relatorio-atividades');
        const cardTabela = root ? root.querySelector('mat-card.card-tabela') : null;
        if (!root || !cardTabela) return;

        let container = document.getElementById(CONTAINER_ID);
        if (!container) {
            container = document.createElement('div');
            container.id = CONTAINER_ID;
            container.style.cssText = 'margin: 4px 0px 10px 15px; display: flex; flex-wrap: wrap; align-items: center; gap: 2px;';
            root.insertBefore(container, cardTabela);
        }

        container.innerHTML = '';

        const favoritos = carregarFavoritos();
        for (const fav of favoritos) {
            container.appendChild(criarBotaoFavorito(fav));
        }

        const btnSalvar = document.createElement('button');
        btnSalvar.type = 'button';
        btnSalvar.id = 'pjeactions_salvar_filtro_favorito';
        btnSalvar.textContent = '★ Salvar filtro';
        btnSalvar.title = 'Salva a combinação atual de filtros de /atividades como botão favorito';
        btnSalvar.style.cssText = [
            'cursor: pointer',
            'margin: 3px 6px',
            'padding: 5px 9px',
            'background-color: rgb(0, 120, 170)',
            'border: 1px solid rgb(102, 174, 204)',
            'outline: rgb(0, 111, 157) solid 1px',
            'border-radius: 3px',
            'color: rgb(255, 232, 164)',
            'font-size: 12px',
            'font-weight: 600',
            'line-height: 1.2'
        ].join(';');
        btnSalvar.addEventListener('click', (e) => {
            e.preventDefault();
            salvarFiltroAtualComPrompt();
        });
        container.appendChild(btnSalvar);
    }

    function iniciarMonitorFiltrosFavoritosAtividades() {
        if (window.__pjeAtalhosFiltrosFavInit) return;
        window.__pjeAtalhosFiltrosFavInit = true;

        setTimeout(renderizarBarraFavoritos, 800);

        let debounceTimer = null;
        const obs = new MutationObserver(() => {
            if (!ROTA_ATIVIDADES_RE.test(window.location.href)) {
                const c = document.getElementById(CONTAINER_ID);
                if (c) c.remove();
                return;
            }
            if (!document.getElementById(CONTAINER_ID)) {
                clearTimeout(debounceTimer);
                debounceTimer = setTimeout(renderizarBarraFavoritos, 250);
            }
        });
        obs.observe(document.body, { childList: true, subtree: true });

        window.addEventListener('popstate', () => setTimeout(renderizarBarraFavoritos, 500));
        window.addEventListener('hashchange', () => setTimeout(renderizarBarraFavoritos, 500));
    }

    iniciarMonitorFiltrosFavoritosAtividades();

    window.Atalhos = window.Atalhos || {};
    window.Atalhos.filtrosFavoritosAtividades = {
        listar: carregarFavoritos,
        capturarAtual: capturarFiltroAtual,
        salvarAtual: salvarFiltroAtualComPrompt,
        aplicar: aplicarFiltroFavorito,
        remover: removerFavorito,
        renderizar: renderizarBarraFavoritos
    };
})();
// ═══ FILTROS FAVORITOS ATIVIDADES FIM ═══
