'use strict';
// lista.check.js v0.3.13

// ── Cache / API helpers (incorporados de lista.timeline.js) ─────
const CACHE_TTL = 5 * 60 * 1000;

function _pjeTlXsrf() {
    const c = document.cookie.split(';').map(s => s.trim())
        .find(s => s.toLowerCase().startsWith('xsrf-token='));
    return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
}
function _pjeTlHeaders() {
    const h = { 'Accept': 'application/json', 'Content-Type': 'application/json', 'X-Grau-Instancia': '1' };
    const x = _pjeTlXsrf(); if (x) h['X-XSRF-TOKEN'] = x;
    return h;
}
function _pjeTlIdProcesso() {
    const m = window.location.pathname.match(/\/processo\/(\d+)/);
    return m ? m[1] : null;
}
function _pjeTlNormData(s) {
    if (!s) return '';
    const m = s.match(/(\d{4})-(\d{2})-(\d{2})/);
    return m ? `${m[3]}/${m[2]}/${m[1].slice(2)}` : s;
}
function _norm(t) {
    return (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}
window.norm = _norm;
function _pjeTlClassApi(item) {
    const titulo = _norm(item.titulo || '');
    const desc = _norm((item.nomeDocumento || '') + ' ' + (item.descricao || ''));
    const low = titulo + ' ' + desc;
    if (low.includes('devolucao de ordem') ||
        low.includes('devolucao de pesquisa') ||
        low.includes('ordem de pesquisa') ||
        low.includes('pesquisa patrimonial') ||
        low.includes('certidao de devolucao') ||
        /\bargos\b/.test(low) ||
        (low.includes('pesquisa') && (titulo.includes('certidao') || desc.includes('certidao') || low.includes('devolucao')))) {
        if (!/(expedicao|expedido)/.test(low)) {
            return 'Certidão devolução pesquisa';
        }
    }
    if (low.includes('certidao de oficial') || low.includes('oficial de justica')) return 'Certidão de oficial de justiça';
    // Mandado de pagamento NÃO é o alvará em si (é a certidão que o expede):
    // não entra na lista, mas fica marcado para a conferência (a descrição
    // traz nome + valor que são batidos em executarPgto).
    if (titulo.includes('mandado de pagamento') || _norm(item.tipo || '').includes('mandado de pagamento')) return 'MandadoPagamento';
    if (low.includes('alvara')) {
        const tipoDoc = _norm(item.tipo || '');
        const tipoPolo = _norm(item.tipoPolo || '');
        const papelDoc = _norm(item.papelUsuarioDocumento || '');
        // Petição/manifestação juntada por parte ou advogado nunca é alvará expedido pelo juízo
        if (tipoPolo === 'ativo' || tipoPolo === 'passivo' || papelDoc === 'advogado') return null;
        // "Expedição"/"expedido" na descrição nunca é alvará a liberar
        if (/(expedicao|expedido)/.test(low)) return null;
        // Anti-falso-positivo pontual: "Manifestação (pedido de alvará)"
        if (titulo.startsWith('manifestacao')) return null;
        // Certidões/comprovantes de mera entrega, envio, remessa, retirada ou recebimento de alvará
        // (ex.: "Entrega alvará à CEF") não são o alvará em si.
        if (/\b(entrega|envio|enviad[oa]|remessa|retirada|recebimento|devolucao|devolvid[oa])\b/.test(low)) return null;
        // Filtro de exclusão: tipo "Planilha" nunca é alvará a liberar.
        // Checa o `low` completo (título + nomeDocumento + descrição), pois
        // o título da API pode vir vazio e "Planilha de Cálculos" chega só
        // na descrição (ex: "Planilha de Cálculos, dedução alvará2").
        if (low.includes('planilha')) return null;
        // Certidão sem anexos que apenas menciona alvará no título (ex.: "Certidão de entrega...")
        const temAnexoAlvara = Array.isArray(item.anexos) && item.anexos.some(ax =>
            _norm((ax.titulo || '') + ' ' + (ax.nomeDocumento || '')).includes('alvara')
        );
        if ((tipoDoc === 'certidao' || titulo.startsWith('certidao')) && !temAnexoAlvara) {
            if (/(cef|caixa|malote|banco|agencia|entrega|envio|cumprimento|mandado)/.test(low)) return null;
        }
        // Qualquer outra menção a "alvará" no tipo+nome+descrição entra
        // (comportamento da v0.2.0, que detectava corretamente — a v0.3.3
        // exigia alvará na descrição E título exato e perdia alvarás reais).
        return 'Alvarás';
    }
    if (low.includes('sobrestamento')) return 'Decisao (Sobrestamento)';
    if (low.includes('serasa') || low.includes('apjur') || low.includes('carta acao')) return 'SerasaAntigo';
    if (low.includes('edital')) return 'Edital';
    return null;
}

window.encontrarElementoPorUid = function (uid, idDoc) {
    if (!uid && !idDoc) return null;
    const itens = document.querySelectorAll('li.tl-item-container');
    const uidLower = uid ? String(uid).toLowerCase() : '';
    const idDocStr = idDoc ? String(idDoc) : '';
    for (const item of itens) {
        // Busca no link de texto (documento principal): "Nome - UID" ou id="doc_<idDoc>"
        const textLink = item.querySelector('a.tl-documento:not([target="_blank"])');
        if (textLink) {
            if (uid) {
                const m = textLink.textContent.trim().match(/\s-\s([A-Za-z0-9]+)$/);
                if (m && m[1].toLowerCase() === uidLower) return item;
            }
            if (idDocStr && (textLink.id === `doc_${idDocStr}` || (textLink.id || '').endsWith(`_${idDocStr}`))) {
                return item;
            }
        }
        // Busca no link de ícone (target="_blank"): href contém uid
        if (uidLower) {
            const iconLink = item.querySelector('a.tl-documento[target="_blank"]');
            if (iconLink) {
                const href = (iconLink.getAttribute('href') || '').toLowerCase();
                if (href.includes(uidLower)) return item;
            }
        }
    }
    return null;
}

// Dispatch seguro — fallback chain: MouseEvent → .click() → initMouseEvent
function safeDispatch(el, type, opts) {
    try { el.dispatchEvent(new MouseEvent(type, opts || {})); return true; }
    catch (e) {
        try { const safeOpts = Object.assign({}, opts || {}); if ('view' in safeOpts) delete safeOpts.view; el.dispatchEvent(new MouseEvent(type, safeOpts)); return true; }
        catch (e2) { try { el.click(); return true; } catch (e3) {} try { const ev = document.createEvent('MouseEvents'); ev.initMouseEvent(type, !!(opts && opts.bubbles), !!(opts && opts.cancelable), window, 0,0,0,0,0,false,false,false,false,0,null); el.dispatchEvent(ev); return true; } catch (e4) {} }
    }
    return false;
}

async function _aguardarCondicao(fn, timeoutMs = 2000, intervaloMs = 100) {
    const limite = Date.now() + timeoutMs;
    while (Date.now() < limite) {
        try {
            const res = fn();
            if (res) return res;
        } catch (e) {}
        await sleep(intervaloMs);
    }
    try { return fn(); } catch (e) { return null; }
}

// Expande a seção de anexos de um container da timeline
async function expandirAnexos(container) {
    try {
        if (!container) return false;
        const _temAnexos = () => container.querySelector('.tl-item-anexo, a.tl-documento[id^="anexo_"]');
        if (_temAnexos()) return true;
        const toggle =
            container.querySelector('button.botao-anexos') ||
            container.querySelector('button[name="mostrarOuOcultarAnexos"]') ||
            container.querySelector('pje-timeline-anexos div[name="mostrarOuOcultarAnexos"]');
        if (!toggle) return false;
        try { toggle.click(); } catch (e) { safeDispatch(toggle, 'click', { bubbles: true, cancelable: true }); }
        return Boolean(await _aguardarCondicao(_temAnexos, 2000, 100));
    } catch (e) {
        return false;
    }
}

window.lerTimelineCompleta = async function () {
    const state = PJeState.lista;
    const agora = Date.now();
    const idProcesso = _pjeTlIdProcesso();
    if (!idProcesso) return [];
    if (state.docs && state.docs.length > 0 && state.idProcesso === idProcesso && (agora - state.readAt) < CACHE_TTL) {
        return state.docs;
    }

    let itensApi = [];
    try {
        const params = new URLSearchParams({
            buscarMovimentos: 'false', buscarDocumentos: 'true', somenteDocumentosAssinados: 'false',
        });
        const url = location.origin + '/pje-comum-api/api/processos/id/' + idProcesso + '/timeline?' + params;
        const resp = await fetch(url, { method: 'GET', credentials: 'include', headers: _pjeTlHeaders() });
        if (resp.ok) itensApi = JSON.parse(await resp.text());
    } catch (e) {
        console.warn('[lerTimeline] API indisponível:', e.message);
    }

    if (!itensApi.length) return [];

    const documentos = [];

    for (const item of itensApi) {
        if (!item.idUnicoDocumento) continue;
        const tipo = _pjeTlClassApi(item);
        if (!tipo) continue;

        const uid = item.idUnicoDocumento;
        const idDoc = item.id ? String(item.id) : null;
        const data = _pjeTlNormData(item.data || item.atualizadoEm || '');
        const elem = encontrarElementoPorUid(uid);
        const iconLink = elem ? elem.querySelector('a.tl-documento[target="_blank"]') : null;
        // Captura href direto do ícone para bypass de UI — abre documento via API
        const iconHref = iconLink ? iconLink.getAttribute('href') : null;

        // Ícone da timeline: alvará só vale para documento interno (gavel).
        // Juntada por polo ativo/passivo/terceiro (fa-user POLO_*) não entra;
        // o label do ícone não importa.
        if (tipo === 'Alvarás' && elem) {
            const icone = elem.querySelector('.tl-icon i');
            if (!icone || !icone.classList.contains('fa-gavel')) continue;
        }

        const anexosApi = Array.isArray(item.anexos) ? item.anexos : [];

        // Certidão (Alvará) com anexo "Documento Diverso (Alvará)":
        // conta apenas o anexo — o documento principal não é listado.
        const ehCertidaoAlvara = tipo === 'Alvarás' && (
            _norm(item.tipo || '') === 'certidao' ||
            _norm(item.titulo || '').startsWith('certidao')
        );
        const anexosAlvara = ehCertidaoAlvara
            ? anexosApi.filter(ax => _norm((ax.titulo || '') + ' ' + (ax.nomeDocumento || '')).includes('alvara'))
            : [];

        // Se é certidão de alvará COM anexo alvará, só o anexo entra na lista.
        // A certidão é apenas um container/índice, não o documento real.
        if (ehCertidaoAlvara && anexosAlvara.length) {
            // Skip a certidão — só os anexos são processados abaixo.
        } else {
            documentos.push({
                tipo, texto: item.titulo || '', id: uid, idDoc, tipoTexto: '',
                desc: (item.nomeDocumento || '') + ' ' + (item.descricao || ''),
                elementoId: elem ? (elem.id || null) : null,
                elementoSel: (elem && elem.id) ? `#${CSS.escape(elem.id)}` : null,
                linkId: iconLink ? (iconLink.id || null) : null,
                iconHref, data, isAnexo: false,
            });
        }

        for (const anexo of anexosApi) {
            const t = _norm((anexo.titulo || '') + ' ' + (anexo.nomeDocumento || '') + ' ' + (anexo.descricao || ''));
            let tipoAnexo = null;
            if (anexosAlvara.includes(anexo)) tipoAnexo = 'Alvarás';
            else if (/serasa|serasajud/.test(t)) tipoAnexo = 'Serasa';
            else if (/cnib|indisp/.test(t)) tipoAnexo = 'CNIB';
            if (!tipoAnexo) continue;
            const uidAnexo = anexo.idUnicoDocumento || `anexo_${uid}_${tipoAnexo}`;
            const elemAnexo = encontrarElementoPorUid(uidAnexo);
            documentos.push({
                tipo: tipoAnexo, texto: anexo.titulo || '', id: uidAnexo,
                idDoc: anexo.id ? String(anexo.id) : null, tipoTexto: '',
                elementoId: elemAnexo ? (elemAnexo.id || null) : null,
                elementoSel: (elemAnexo && elemAnexo.id) ? `#${CSS.escape(elemAnexo.id)}` : null,
                linkId: null,
                data: _pjeTlNormData(anexo.data || anexo.atualizadoEm || '') || data,
                isAnexo: true, parentId: uid,
            });
        }
    }

    state.docs = documentos;
    state.idProcesso = idProcesso;
    state.readAt = agora;
    return documentos;
}

window.invalidarCacheTimeline = function () {
    PJeState.lista.docs = null;
    PJeState.lista.idProcesso = null;
    PJeState.lista.readAt = 0;
}

window.resolverElemento = function (doc) {
    if (doc.elementoSel) return document.querySelector(doc.elementoSel);
    if (doc.elementoId) return document.getElementById(doc.elementoId);
    return null;
}

window.resolverLink = function (doc) {
    if (doc.linkId) return document.getElementById(doc.linkId) ||
        document.querySelector(`a[id="${doc.linkId}"]`);
    return null;
}

// ── Predicados ──────────────────────────────────────────────────
const isCertDevolucao = d => {
    const t = _norm(d.tipo);
    return t.includes('certidao devolucao') || t.includes('pesquisa');
};
const isCertOficial = d => _norm(d.tipo).includes('certidao de oficial');
const isAlvara = d => _norm(d.tipo) === 'alvaras';
const isSobrest = d => d.tipo.toLowerCase().includes('sobrestamento');
const isSerasaAntigo = d => d.tipo === 'SerasaAntigo';

const byDataDesc = (a, b) => {
    const da = (a.data || '').split('/').reverse().join('').padEnd(8, '0');
    const db = (b.data || '').split('/').reverse().join('').padEnd(8, '0');
    return db.localeCompare(da);
};

window.isCertDevolucao = isCertDevolucao;
window.isCertOficial = isCertOficial;
window.isAlvara = isAlvara;
window.isSobrest = isSobrest;
window.isSerasaAntigo = isSerasaAntigo;
window.byDataDesc = byDataDesc;

window.filtrarDocs = function (docs) {
    return docs.filter(d => {
        const tipo = (d.tipo || '').toLowerCase();
        const texto = (d.texto || '').toLowerCase();
        if (tipo === 'edital') return false;
        if (tipo === 'mandadopagamento') return false; // usado só pela conferência (executarPgto)
        if (/expedi[cç][aã]o/.test(tipo) && /ordem/.test(tipo)) return false;
        if (/expedi[cç][aã]o/.test(texto) && /ordem/.test(texto)) return false;
        if ((tipo === 'alvarás') && /(expedi[cç][aã]o|expedid[ao]s?|devolvid[ao]s?|entrega|envio|enviad[ao]s?|remessa|retirada)/.test(texto))
            return false;
        return true;
    });
}

window.construirOrdem = function (docs) {
    const usados = new Set();
    const saida = [];
    const certsDev = docs.filter(d => isCertDevolucao(d) || isCertOficial(d)).sort(byDataDesc);

    for (const cert of certsDev) {
        const anexos = docs
            .filter(x => x.parentId === cert.id && (x.tipo === 'Serasa' || x.tipo === 'CNIB'))
            .sort(byDataDesc);
        if (isCertOficial(cert) && !anexos.length) continue;
        usados.add(cert.id);
        saida.push({ ...cert, _label: 'Pesquisa' });
        for (const ax of anexos) {
            usados.add(ax.id);
            saida.push({ ...ax, _label: ax.tipo });
        }
    }
    docs.filter(isSerasaAntigo).sort(byDataDesc).forEach(s => {
        if (usados.has(s.id)) return;
        usados.add(s.id);
        saida.push({ ...s, _label: 'SerasaAntigo' });
    });
    docs.filter(isAlvara).sort(byDataDesc).forEach(a => {
        if (usados.has(a.id)) return;
        usados.add(a.id);
        saida.push({ ...a, _label: 'Alvarás' });
    });
    docs.filter(isSobrest).sort(byDataDesc).forEach(s => {
        if (usados.has(s.id)) return;
        usados.add(s.id);
        saida.push({ ...s, _label: 'Sobrestamento' });
    });
    docs.filter(d => !usados.has(d.id)).sort(byDataDesc).forEach(o => {
        saida.push({ ...o, _label: o.tipo || 'Documento' });
    });
    return saida;
}

window.renderTabela = function (id, titulo, corBorda, saida, onRowClick) {
    document.getElementById(id)?.remove();
    const c = document.createElement('div');
    c.id = id;
    c.setAttribute('data-pjetools-panel', 'true');  // Marcador para MutationObserver
    c.style.cssText = `position:fixed;bottom:20px;right:20px;z-index:999999999;background:#fff;` +
        `border:2px solid ${corBorda};border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,.18);` +
        `min-width:360px;max-height:60vh;overflow:auto;font-family:sans-serif;` +
        `pointer-events:auto;contain:layout style paint;will-change:transform;`;

    // Header com título e botão fechar
    const hdr = document.createElement('div');
    hdr.style.cssText = `position:sticky;top:0;background:#fff;border-bottom:1px solid #eee;` +
        `display:flex;align-items:center;justify-content:space-between;padding:8px 12px;`;
    hdr.innerHTML = `<span style="font-weight:bold;color:${corBorda};font-size:13px">${titulo}</span>` +
        `<button style="background:#dc3545;color:#fff;border:none;border-radius:50%;` +
        `width:24px;height:24px;cursor:pointer;font-size:14px;line-height:1">✕</button>`;
    const closeBtn = hdr.querySelector('button');
    closeBtn.onclick = (e) => { e.stopPropagation(); c.remove(); };
    c.appendChild(hdr);

    if (!saida.length) {
        const nd = document.createElement('div');
        nd.textContent = 'Nenhum item encontrado';
        nd.style.cssText = 'padding:20px;text-align:center;color:#666;font-style:italic;';
        c.appendChild(nd);
        (document.documentElement || document.body).appendChild(c);
        return;
    }

    // Tabela com event delegation (evita N listeners)
    const tbl = document.createElement('table');
    tbl.id = `${id}_tbl`;
    tbl.style.width = '100%';
    tbl.innerHTML = `<thead><tr>${['Documento', 'Data', 'ID'].map((h, i) =>
        `<th style="padding:6px;font-size:12px;text-align:${i === 0 ? 'left' : i === 1 ? 'center' : 'right'};` +
        `background:#f4f8ff;position:sticky;top:41px">${h}</th>`
    ).join('')
        }</tr></thead><tbody></tbody>`;

    const tbody = tbl.querySelector('tbody');
    saida.forEach((d, idx) => {
        const tr = document.createElement('tr');
        tr.style.cssText = 'cursor:pointer;border-bottom:1px solid #eee;';
        tr.dataset.idx = idx;
        tr.dataset.docId = d.id;
        [
            d._label || d.tipo || 'Documento',
            d.data || '',
            d.id || '',
        ].forEach((val, i) => {
            const td = document.createElement('td');
            td.textContent = val;
            td.style.cssText = `padding:5px 6px;font-size:12px;` +
                `text-align:${i === 0 ? 'left' : i === 1 ? 'center' : 'right'}`;
            tr.appendChild(td);
        });
        tbody.appendChild(tr);
    });

    // ── Restaurar highlights persistentes de visitas anteriores ──
    saida.forEach((d, idx) => {
        if (window._checkVisited && window._checkVisited.has(d.id)) {
            const row = tbody.querySelector(`tr[data-idx="${idx}"]`);
            if (row) row.style.background = '#fff7d6';
        }
    });

    // Event delegation – 1 listener para toda a tabela
    // Single-click imediato: foca + seleciona o documento na timeline, mantendo a tabela aberta e sem colapsar o DOM.
    tbl.addEventListener('click', async ev => {
        const tr = ev.target.closest('tr[data-idx]');
        if (!tr) return;
        ev.stopPropagation();
        ev.preventDefault();

        const doc = saida[parseInt(tr.dataset.idx, 10)];
        if (!doc) return;

        // Destacar linha atual
        tbody.querySelectorAll('tr').forEach(r => {
            const d = saida[parseInt(r.dataset.idx, 10)];
            if (d && window._checkVisited && window._checkVisited.has(d.id)) {
                r.style.background = '#fff7d6';
            } else {
                r.style.background = '';
            }
        });
        tr.style.background = '#fff7d6';

        try {
            await onRowClick(doc);
        } catch (err) {
            console.error('[CHECK] Erro ao executar ação:', err);
        }
    });

    tbl.addEventListener('mouseenter', ev => {
        const tr = ev.target.closest('tr[data-idx]');
        if (!tr) return;
        const doc = saida[parseInt(tr.dataset.idx, 10)];
        const isVisited = doc && window._checkVisited && window._checkVisited.has(doc.id);
        if (tr.style.background !== 'rgb(255, 247, 214)' && !isVisited)
            tr.style.background = '#f0f7ff';
    }, true);
    tbl.addEventListener('mouseleave', ev => {
        const tr = ev.target.closest('tr[data-idx]');
        if (!tr) return;
        const doc = saida[parseInt(tr.dataset.idx, 10)];
        const isVisited = doc && window._checkVisited && window._checkVisited.has(doc.id);
        if (tr.style.background !== 'rgb(255, 247, 214)') {
            tr.style.background = isVisited ? '#fff7d6' : '';
        }
    }, true);

    c.appendChild(tbl);
    
    // SEMPRE garantir que seja adicionado ao document.body
    document.body.appendChild(c);

    // Impedir que cliques/mousedown no painel disparem handlers do Angular
    c.addEventListener('mousedown', e => e.stopPropagation());
    c.addEventListener('click', e => e.stopPropagation());

    // ── Persistência reforçada: MutationObserver + polling ──
    c.dataset.userClosed = 'false';
    let watchdogTimer = null;

    const observer = new MutationObserver(() => {
        if (c.dataset.userClosed === 'true') return;
        if (!document.body.contains(c)) {
            console.warn('[CHECK] Painel removido pelo Angular, restaurando...');
            requestAnimationFrame(() => {
                if (!document.body.contains(c) && c.dataset.userClosed !== 'true') {
                    document.body.appendChild(c);
                }
            });
        }
    });

    // Observer com subtree:true e também observar documentElement como fallback
    observer.observe(document.body, { childList: true, subtree: true });
    observer.observe(document.documentElement, { childList: true, subtree: true });

    // Polling de fallback a cada 600ms (caso o MutationObserver perca o evento)
    watchdogTimer = setInterval(() => {
        if (c.dataset.userClosed === 'true') {
            clearInterval(watchdogTimer);
            observer.disconnect();
            return;
        }
        if (!document.body.contains(c)) {
            console.warn('[CHECK] Watchdog: painel ausente, restaurando...');
            document.body.appendChild(c);
        }
    }, 600);

    // Armazenar observer/watchdog para poder cancelar após fechar
    const originalRemove = c.remove;
    c.remove = function () {
        c.dataset.userClosed = 'true';
        if (watchdogTimer) clearInterval(watchdogTimer);
        observer.disconnect();
        originalRemove.call(this);
    };
}

// ── Estado persistente de seleção ──
window._checkVisited = new Set();

// ── Agrupamento de alvarás por beneficiário e valor ──
// Agrupa alvarás não registrados por beneficiário, somando valores
// e selecionando a data mais recente não registrada
window.agruparAlvarasPorBeneficiario = function (docs) {
    const alvaras = docs.filter(d => d.tipo === 'Alvarás' && !d.isAnexo);
    
    if (!alvaras.length) return [];
    
    // Agrupa por beneficiário (nome do autor/advogado/perito)
    const grupos = {};
    
    alvaras.forEach(alv => {
        // Tenta extrair beneficiário do texto/descrição
        const texto = (alv.texto || '') + ' ' + (alv.desc || '');
        const nomeBeneficiario = extrairNomeBeneficiario(texto);
        
        if (!nomeBeneficiario) return;
        
        if (!grupos[nomeBeneficiario]) {
            grupos[nomeBeneficiario] = {
                nome: nomeBeneficiario,
                valorTotal: 0,
                documentos: [],
                dataMaisRecente: null,
                flags: {}
            };
        }
        
        const grupo = grupos[nomeBeneficiario];
        
        // Extrai valor do alvará
        const valor = extrairValorDoAlvara(texto);
        grupo.valorTotal += valor;
        
        // Adiciona documento ao grupo
        grupo.documentos.push({
            ...alv,
            valorExtrato: valor
        });
        
        // Atualiza data mais recente
        if (!grupo.dataMaisRecente || alv.data > grupo.dataMaisRecente) {
            grupo.dataMaisRecente = alv.data;
        }
    });
    
    // Converte para array e ordena por valor total (maior primeiro)
    return Object.values(grupos).sort((a, b) => b.valorTotal - a.valorTotal);
};

// Extrai nome do beneficiário do texto do alvará
function extrairNomeBeneficiario(texto) {
    if (!texto) return null;
    
    const low = texto.toLowerCase();
    
    // Busca padrão SISCONDJ: "Beneficiário: NOME"
    const matchBeneficiario = texto.match(/beneficiario[.:]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)/i);
    if (matchBeneficiario) return matchBeneficiario[1].trim();
    
    // Se não achou "Beneficiário", tenta autor
    const matchAutor = texto.match(/autor[.:]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)/i);
    if (matchAutor) return matchAutor[1].trim();
    
    // Tenta procurador/advogado
    const matchProcurador = texto.match(/procurador[.:]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)/i);
    if (matchProcurador) return matchProcurador[1].trim();
    
    return null;
}

// Extrai valor monetário do texto do alvará
function extrairValorDoAlvara(texto) {
    if (!texto) return 0;
    
    // Busca padrão: "Valor Total: R$ X.XXX,XX" ou similar
    // Ou "Valor Principal: R$ X.XXX,XX"
    let valor = 0;
    
    // Tenta encontrar "Valor" seguido de número
    const matchValor = texto.match(/valor\s+(?:principal|total|de\s+pagamento)?[.:]?\s*(\d{1,3}\.\d{3}(?:,\d{3})*\.\d{2})/i);
    if (matchValor) {
        valor = parseMoney(matchValor[1]);
        if (valor > 0) return valor;
    }
    
    // Tenta encontrar "Calculado em" com valor anterior
    const matchCalculado = texto.match(/calculado\s+em[.:]?\s*(\d{1,3}\.\d{3}(?:,\d{3})*\.\d{2})/i);
    if (matchCalculado) {
        valor = parseMoney(matchCalculado[1]);
        if (valor > 0) return valor;
    }
    
    return 0;
}

// Parseia valor monetário (formato R$ X.XXX,XX ou X.XXX,XX)
function parseMoney(str) {
    if (!str) return 0;
    
    let text = String(str)
        .replace(/R\$\s*/gi, '')
        .replace(/\./g, '')
        .replace(',', '.')
        .trim();
    
    const number = parseFloat(text);
    return Number.isFinite(number) ? number : 0;
}

// Detecta flags baseados no conteúdo do alvará
function detectarFlags(texto, flags) {
    if (!texto) return;
    
    const low = texto.toLowerCase();
    
    // Autor → flag crédito
    if (/^autor/.test(texto)) {
        flags.credito = true;
    }
    
    // Advogado/Procurador → flag honorários advocatícios
    if (/^procurador/.test(texto) || /advogado/.test(low)) {
        flags.honorariosAdvocaticios = true;
    }
    
    // Perito → flag honorários periciais
    if (/^perito/.test(texto)) {
        flags.honorariosPericiais = true;
    }
    
    // CONTRIB.PREVIDENC. → flag INSS
    if (/contrib\.previdenc\./.test(low)) {
        flags.inss = true;
    }
    
    // Recolher GRU → flag custas
    if (/recolher gru/.test(low)) {
        flags.custas = true;
    }
}

// Mostra resumo dos alvarás agrupados
window.mostrarResumoAlvaras = function (grupos) {
    if (!grupos || !grupos.length) {
        showToast('Nenhum alvará encontrado', '#6c757d', 3000);
        return;
    }
    
    // Cria painel de resumo
    const panelId = 'pjeResumoAlvaras';
    document.getElementById(panelId)?.remove();
    
    const c = document.createElement('div');
    c.id = panelId;
    c.style.cssText = `position:fixed;top:50%;left:50%;transform:translate(-50%, -50%);z-index:999999999;background:#fff;border:2px solid #0078aa;border-radius:8px;padding:20px;min-width:400px;max-width:600px;box-shadow:0 8px 32px rgba(0,0,0,.3);font-family:sans-serif;`;
    
    // Header
    const hdr = document.createElement('div');
    hdr.style.cssText = `display:flex;justify-content:space-between;align-items:center;margin-bottom:15px;`;
    hdr.innerHTML = `<h3 style="margin:0;color:#0078aa;font-size:16px">📋 Resumo de Alvarás (${grupos.length})</h3>` +
        `<button style="background:none;border:none;font-size:20px;cursor:pointer;color:#666">✕</button>`;
    const closeBtn = hdr.querySelector('button');
    closeBtn.onclick = () => c.remove();
    c.appendChild(hdr);
    
    // Lista de grupos
    const lista = document.createElement('div');
    lista.style.cssText = `max-height:300px;overflow:auto;margin-bottom:15px;`;
    
    grupos.forEach(grupo => {
        const div = document.createElement('div');
        div.style.cssText = `border:1px solid #eee;padding:10px;margin-bottom:10px;border-radius:4px;`;
        
        // Nome do beneficiário
        const nomeDiv = document.createElement('div');
        nomeDiv.style.cssText = `font-weight:bold;font-size:14px;margin-bottom:5px;`;
        nomeDiv.textContent = grupo.nome;
        div.appendChild(nomeDiv);
        
        // Flags
        const flagsDiv = document.createElement('div');
        flagsDiv.style.cssText = `font-size:12px;color:#666;margin-bottom:5px;`;
        const flagLabels = [];
        if (grupo.flags.credito) flagLabels.push('Crédito');
        if (grupo.flags.honorariosAdvocaticios) flagLabels.push('Honorários Advocatícios');
        if (grupo.flags.honorariosPericiais) flagLabels.push('Honorários Periciais');
        if (grupo.flags.inss) flagLabels.push('INSS');
        if (grupo.flags.custas) flagLabels.push('Custas');
        flagsDiv.textContent = flagLabels.length ? `Flags: ${flagLabels.join(', ')}` : '';
        div.appendChild(flagsDiv);
        
        // Valor total
        const valorDiv = document.createElement('div');
        valorDiv.style.cssText = `font-size:16px;font-weight:bold;color:#0078aa;margin-bottom:5px;`;
        valorDiv.textContent = `Total: R$ ${grupo.valorTotal.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}`;
        div.appendChild(valorDiv);
        
        // Data mais recente
        const dataDiv = document.createElement('div');
        dataDiv.style.cssText = `font-size:12px;color:#666;`;
        dataDiv.textContent = `Data mais recente: ${grupo.dataMaisRecente || 'Desconhecida'}`;
        div.appendChild(dataDiv);
        
        lista.appendChild(div);
    });
    
    c.appendChild(lista);
    
    // Botões de ação
    const actions = document.createElement('div');
    actions.style.cssText = `display:flex;gap:10px;justify-content:flex-end;`;
    
    const btnConfirmar = document.createElement('button');
    btnConfirmar.textContent = '✅ Confirmar e Conferir';
    btnConfirmar.style.cssText = `padding:8px 16px;background:#0078aa;color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:14px;`;
    btnConfirmar.onclick = () => {
        c.remove();
        // Chama executarPgto para conferência
        if (typeof window.executarPgto === 'function') {
            setTimeout(() => window.executarPgto().catch(err =>
                console.error('Erro ao executar conferir alvarás:', err)
            ), 100);
        }
    };
    
    const btnCancelar = document.createElement('button');
    btnCancelar.textContent = '❌ Cancelar';
    btnCancelar.style.cssText = `padding:8px 16px;background:#dc3545;color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:14px;`;
    btnCancelar.onclick = () => c.remove();
    
    actions.appendChild(btnConfirmar);
    actions.appendChild(btnCancelar);
    c.appendChild(actions);
    
    document.body.appendChild(c);
};

function _encontrarContainerScrollTimeline(elem) {
    let cur = elem && elem.parentElement;
    while (cur && cur !== document.body && cur !== document.documentElement) {
        const style = window.getComputedStyle(cur);
        const oy = style.overflowY;
        const rolavel = (oy === 'auto' || oy === 'scroll' || oy === 'overlay') && cur.scrollHeight > cur.clientHeight + 2;
        if (rolavel) return cur;
        cur = cur.parentElement;
    }
    return null;
}

// Rola APENAS o container interno da timeline — evita scrollIntoView() que desloca
// containers externos (overflow:hidden / body) e faz o cabeçalho do PJe sumir.
function _scrollElementoNaTimeline(elem, smooth = true) {
    if (!elem) return false;
    const container = _encontrarContainerScrollTimeline(elem);
    if (!container) return false;
    const cRect = container.getBoundingClientRect();
    const eRect = elem.getBoundingClientRect();
    const targetTop = Math.max(
        0,
        container.scrollTop + (eRect.top - cRect.top) - (container.clientHeight / 2) + (eRect.height / 2)
    );
    if (typeof container.scrollTo === 'function') {
        container.scrollTo({ top: targetTop, behavior: smooth ? 'smooth' : 'auto' });
    } else {
        container.scrollTop = targetTop;
    }
    return true;
}

window._scrollElementoNaTimeline = _scrollElementoNaTimeline;

// Clica no link do documento na timeline para SELECIONAR/abrir no visualizador
// sem deixar o browser deslocar wrappers externos (hash #documento / focus scroll)
// nem colapsar o cabeçalho do PJe, e garantindo que os painéis do Check fiquem abertos.
function _clicarSelecionarTimelineSemColapsar(linkAlvo, elemTimeline) {
    if (!linkAlvo) return false;
    const tlContainer = _encontrarContainerScrollTimeline(elemTimeline || linkAlvo);
    const tlScrollAntes = tlContainer ? tlContainer.scrollTop : 0;

    // Captura scrollTop de todos os ancestrais externos (acima do container da timeline)
    const externos = [];
    let cur = tlContainer ? tlContainer.parentElement : (elemTimeline && elemTimeline.parentElement);
    while (cur && cur !== document.documentElement) {
        externos.push({ el: cur, top: cur.scrollTop, left: cur.scrollLeft });
        cur = cur.parentElement;
    }
    const winX = window.scrollX || 0;
    const winY = window.scrollY || 0;

    const restaurarExternos = () => {
        if ((window.scrollX || 0) !== winX || (window.scrollY || 0) !== winY) {
            window.scrollTo(winX, winY);
        }
        for (const item of externos) {
            if (item.el.scrollTop !== item.top) item.el.scrollTop = item.top;
            if (item.el.scrollLeft !== item.left) item.el.scrollLeft = item.left;
        }
        // Mantém o item da timeline centralizado se algum foco o deslocou
        if (elemTimeline && tlContainer && Math.abs(tlContainer.scrollTop - tlScrollAntes) > tlContainer.clientHeight) {
            _scrollElementoNaTimeline(elemTimeline, false);
        }
    };

    try {
        if (typeof linkAlvo.focus === 'function') {
            linkAlvo.focus({ preventScroll: true });
        }
    } catch (e) {}

    try {
        linkAlvo.click();
    } catch (e) {
        safeDispatch(linkAlvo, 'click', { bubbles: true, cancelable: true });
    }

    // Restaura imediatamente, no próximo frame e após breve assentamento do Angular
    restaurarExternos();
    requestAnimationFrame(restaurarExternos);
    setTimeout(restaurarExternos, 80);
    setTimeout(restaurarExternos, 250);
    return true;
}

function _destacarItemTimeline(elem, docId) {
    if (!elem) return;
    // Limpa borda forte de item anteriormente ativo, mantendo marca suave de visitado
    document.querySelectorAll('li.tl-item-container[data-pje-checked="active"]').forEach(prev => {
        if (prev !== elem) {
            prev.dataset.pjeChecked = 'visited';
            prev.style.border = '1px solid #fcd34d';
            prev.style.background = '#fffbeb';
        }
    });
    elem.style.transition = 'border-color 0.2s ease, background-color 0.2s ease';
    elem.style.border = '2px solid #f59e0b';
    elem.style.background = '#fef3c7';
    elem.dataset.pjeChecked = 'active';
    if (docId && window._checkVisited) window._checkVisited.add(docId);
}

async function onCheckRowClick(doc) {
    // ── CAMINHO 1: Documento principal — foca (scroll isolado) E seleciona na timeline ──
    if (!doc.isAnexo) {
        const elem = resolverElemento(doc) || encontrarElementoPorUid(doc.id, doc.idDoc);
        if (elem) {
            _scrollElementoNaTimeline(elem, false);
            _destacarItemTimeline(elem, doc.id);

            const textLink = elem.querySelector('a.tl-documento:not([target="_blank"])');
            if (textLink) {
                _clicarSelecionarTimelineSemColapsar(textLink, elem);
            }

            // Expande anexos se houver, sem mexer no layout externo
            setTimeout(() => expandirAnexos(elem), 350);
        }
        return;
    }

    // ── CAMINHO 2: Anexo (Serasa / CNIB / Alvará anexo) ──────────────────────────
    if (doc.isAnexo && doc.parentId) {
        const parentItem = encontrarElementoPorUid(doc.parentId);
        if (!parentItem) {
            console.warn('[CHECK] Parent nao encontrado para anexo:', doc.id);
            return;
        }

        _scrollElementoNaTimeline(parentItem, false);
        await expandirAnexos(parentItem);
        await sleep(300);

        const anexoLinks = parentItem.querySelectorAll('.tl-item-anexo a.tl-documento:not([target="_blank"]), a.tl-documento[id^="anexo_"]:not([target="_blank"]), .tl-item-anexo a.tl-documento, a.tl-documento[id^="anexo_"]');
        let alvo = null;
        if (doc.id) {
            const uidLower = doc.id.toLowerCase();
            alvo = Array.from(anexoLinks).find(l =>
                (l.getAttribute('href') || '').toLowerCase().includes(uidLower) ||
                (l.textContent || '').toLowerCase().includes(uidLower)
            );
        }
        alvo = alvo || anexoLinks[0];
        if (!alvo) {
            console.warn('[CHECK] Link do anexo nao encontrado:', doc.id);
            return;
        }

        _scrollElementoNaTimeline(alvo, false);
        _destacarItemTimeline(parentItem, doc.id);
        _clicarSelecionarTimelineSemColapsar(alvo, parentItem);
        return;
    }

    // ── CAMINHO 3: Fallback DOM ──────────
    const elem = resolverElemento(doc) || encontrarElementoPorUid(doc.id, doc.idDoc);
    if (!elem) {
        console.warn('[CHECK] Elemento nao encontrado para doc:', doc.id);
        return;
    }

    _scrollElementoNaTimeline(elem, false);
    _destacarItemTimeline(elem, doc.id);
    const textLink = elem.querySelector('a.tl-documento:not([target="_blank"])');
    if (textLink) _clicarSelecionarTimelineSemColapsar(textLink, elem);
    setTimeout(() => expandirAnexos(elem), 350);
}

window._selecionarDocTimeline = onCheckRowClick;

// ── Destaque colorido de certidões de pesquisa na timeline ──────
function _injetarEstiloPesquisaTimeline() {
    if (document.getElementById('pjetools-pesquisa-timeline-style')) return;
    const style = document.createElement('style');
    style.id = 'pjetools-pesquisa-timeline-style';
    style.textContent = `
        li.tl-item-container.pjetools-certidao-pesquisa,
        li.tl-item-container.pjetools-certidao-pesquisa mat-card {
            background: linear-gradient(90deg, #f3e8ff 0%, #ede9fe 100%) !important;
            border-left: 5px solid #7c3aed !important;
            box-shadow: inset 0 0 0 1px rgba(124, 58, 237, 0.28) !important;
            border-radius: 4px !important;
        }
        li.tl-item-container.pjetools-certidao-pesquisa a.tl-documento:not([target="_blank"]) {
            color: #5b21b6 !important;
            font-weight: 700 !important;
        }
    `;
    (document.head || document.documentElement).appendChild(style);
}

function _textoEhCertidaoPesquisa(texto) {
    const low = _norm(texto || '');
    if (!low) return false;
    if (/(expedicao|expedido)/.test(low)) return false;
    return (
        low.includes('devolucao de ordem') ||
        low.includes('devolucao de pesquisa') ||
        low.includes('ordem de pesquisa') ||
        low.includes('pesquisa patrimonial') ||
        low.includes('certidao de devolucao') ||
        /\bargos\b/.test(low) ||
        (low.includes('pesquisa') && (low.includes('certidao') || low.includes('devolucao')))
    );
}

window.destacarCertidoesPesquisaTimeline = function (docs) {
    _injetarEstiloPesquisaTimeline();
    let destacados = 0;
    const marcados = new Set();

    const aplicar = (el) => {
        if (!el || marcados.has(el)) return;
        marcados.add(el);
        el.classList.add('pjetools-certidao-pesquisa');
        el.dataset.pjePesquisaHighlight = 'true';
        destacados++;
    };

    if (Array.isArray(docs) && docs.length) {
        const paisComCnibSerasa = new Set(
            docs
                .filter(d => d.isAnexo && (d.tipo === 'CNIB' || d.tipo === 'Serasa') && d.parentId)
                .map(d => d.parentId)
        );
        for (const d of docs) {
            if (d.isAnexo) continue;
            if (isCertDevolucao(d) || (isCertOficial(d) && paisComCnibSerasa.has(d.id))) {
                const el = resolverElemento(d) || encontrarElementoPorUid(d.id, d.idDoc);
                aplicar(el);
            }
        }
    }

    // Varredura complementar no DOM (cobre renderizações parciais ou uso antes do Check)
    document.querySelectorAll('li.tl-item-container').forEach(item => {
        if (marcados.has(item)) return;
        const link = item.querySelector('a.tl-documento:not([target="_blank"])');
        if (link && _textoEhCertidaoPesquisa(link.textContent)) {
            aplicar(item);
        }
    });

    return destacados;
};

function _iniciarObserverDestaquePesquisa() {
    if (window._pjetoolsPesquisaObsAtivo) return;
    window._pjetoolsPesquisaObsAtivo = true;
    let timer = null;
    const agendar = () => {
        if (timer) clearTimeout(timer);
        timer = setTimeout(() => {
            timer = null;
            if (document.querySelector('li.tl-item-container')) {
                window.destacarCertidoesPesquisaTimeline();
            }
        }, 350);
    };
    const root = document.body || document.documentElement;
    if (root) {
        const obs = new MutationObserver(agendar);
        obs.observe(root, { childList: true, subtree: true });
    }
    agendar();
}

function _encontrarRowAnexoComCheckbox(link, paiEl) {
    if (!link) return null;
    const itemAnexo = link.closest('.tl-item-anexo');
    if (itemAnexo && itemAnexo.querySelector('mat-checkbox, input[type="checkbox"]')) {
        return itemAnexo;
    }
    let cur = link.parentElement;
    while (cur && cur !== paiEl && cur !== document.body) {
        if (cur.querySelector('mat-checkbox, input[type="checkbox"]')) {
            return cur;
        }
        cur = cur.parentElement;
    }
    return itemAnexo || link.closest('li') || link.parentElement;
}

function _marcarCheckboxAnexo(row) {
    if (!row) return { encontrado: false, marcadoAgora: false };
    const matCb = row.querySelector('mat-checkbox');
    const cb = row.querySelector('mat-checkbox input[type="checkbox"], input[type="checkbox"]');
    if (!cb && !matCb) return { encontrado: false, marcadoAgora: false };

    const estaMarcado = () => Boolean(
        (cb && cb.checked) ||
        (matCb && matCb.classList.contains('mat-checkbox-checked'))
    );
    if (estaMarcado()) return { encontrado: true, marcadoAgora: false, jaMarcado: true };

    // Não usar scrollIntoView aqui: pode deslocar o cabeçalho do PJe
    const clickAlvo = row.querySelector('mat-checkbox label, span.mat-checkbox-inner-container') || matCb || cb;
    clickAlvo.click();
    if (!estaMarcado() && cb && clickAlvo !== cb) {
        cb.click();
    }
    return { encontrado: true, marcadoAgora: estaMarcado() };
}

async function _ativarMultiplaSelecaoTimeline() {
    const _estaAtiva = () => Boolean(
        document.querySelector('button[aria-label="Ocultar múltipla seleção."]') ||
        document.querySelector('li.tl-item-container mat-checkbox, li.tl-item-container input[type="checkbox"]')
    );
    if (_estaAtiva()) return true;

    const btnExibir = document.querySelector('button[aria-label="Exibir múltipla seleção."]');
    const icone = !btnExibir && document.querySelector(
        'i.icone-sozinho.fa-check-square, i.far.fa-check-square, i.fa-check-square, .fa-check-square'
    );
    const alvo = btnExibir || (icone && (icone.closest('button') || icone));
    if (!alvo) return false;

    alvo.click();
    return Boolean(await _aguardarCondicao(_estaAtiva, 2500, 100));
}

// Abre o painel nativo de seleção de documentos e marca CNIB + Serasa de pesquisas
window.autoSelecionarPesquisaCheck = async function (docsPreCarregados) {
    // 1) Garantir múltipla seleção ativa (sem desativar caso já esteja aberta)
    const multiOk = await _ativarMultiplaSelecaoTimeline();
    if (!multiOk) {
        showToast('Ícone de múltipla seleção (check-square) não encontrado', '#dc3545', 3000);
        return 0;
    }

    // 2) Usar a timeline já lida para saber exatamente quais pesquisas têm CNIB/Serasa
    const docs = Array.isArray(docsPreCarregados) && docsPreCarregados.length
        ? docsPreCarregados
        : await lerTimelineCompleta();

    window.destacarCertidoesPesquisaTimeline(docs);

    const pares = [];
    const pais = docs.filter(d => !d.isAnexo && (/pesquisa/i.test(d.tipo || d.texto || '') || isCertDevolucao(d) || isCertOficial(d)));
    for (const pai of pais) {
        const anexos = docs.filter(d => d.isAnexo && d.parentId === pai.id && (d.tipo === 'CNIB' || d.tipo === 'Serasa'));
        if (anexos.length) {
            pares.push({ pai, anexos });
        }
    }
    if (!pares.length) {
        showToast('Nenhuma pesquisa com anexo CNIB ou Serasa encontrada', '#6c757d', 3000);
        return 0;
    }

    let marcados = 0;
    let jaMarcados = 0;
    const rowsProcessadas = new Set();

    for (const { pai, anexos } of pares) {
        const paiEl = resolverElemento(pai) || encontrarElementoPorUid(pai.id, pai.idDoc);
        if (!paiEl) {
            console.warn('[autoSelecionarPesquisaCheck] Pai não encontrado no DOM:', pai.id);
            continue;
        }
        await expandirAnexos(paiEl);
        await _aguardarCondicao(
            () => paiEl.querySelector('.tl-item-anexo mat-checkbox, .tl-item-anexo input[type="checkbox"], a.tl-documento[id^="anexo_"]'),
            1200,
            100
        );

        const rowsAnexo = Array.from(paiEl.querySelectorAll('.tl-item-anexo'));
        const anexoLinks = rowsAnexo.length
            ? []
            : Array.from(new Set(paiEl.querySelectorAll('a.tl-documento[id^="anexo_"]')));

        for (const anexo of anexos) {
            const uidLower = String(anexo.id || '').toLowerCase();
            const isUidSintetico = uidLower.startsWith('anexo_');
            const tipoEhCnib = anexo.tipo === 'CNIB';
            const matchTipoTexto = (txt) => tipoEhCnib ? /cnib|indisp/.test(txt) : /serasa|serasajud/.test(txt);

            let row = null;
            if (rowsAnexo.length) {
                const livres = rowsAnexo.filter(r => !rowsProcessadas.has(r));
                if (uidLower && !isUidSintetico) {
                    row = livres.find(r => {
                        const hrefs = Array.from(r.querySelectorAll('a')).map(a => (a.getAttribute('href') || '').toLowerCase()).join(' ');
                        return hrefs.includes(uidLower) || (r.textContent || '').toLowerCase().includes(uidLower);
                    });
                }
                if (!row) {
                    row = livres.find(r => matchTipoTexto(_norm(r.textContent || '')));
                }
            } else {
                const candidatosNaoUsados = anexoLinks.filter(l => {
                    const r = _encontrarRowAnexoComCheckbox(l, paiEl);
                    return !r || !rowsProcessadas.has(r);
                });
                let link = null;
                if (uidLower && !isUidSintetico) {
                    link = candidatosNaoUsados.find(l =>
                        (l.getAttribute('href') || '').toLowerCase().includes(uidLower) ||
                        (l.textContent || '').toLowerCase().includes(uidLower)
                    );
                }
                if (!link) {
                    link = candidatosNaoUsados.find(l => {
                        const r = _encontrarRowAnexoComCheckbox(l, paiEl);
                        return matchTipoTexto(_norm((l.textContent || '') + ' ' + (r ? r.textContent : '')));
                    });
                }
                if (link) row = _encontrarRowAnexoComCheckbox(link, paiEl);
            }

            if (!row || rowsProcessadas.has(row)) {
                console.warn('[autoSelecionarPesquisaCheck] Linha do anexo não encontrada:', anexo.id);
                continue;
            }
            rowsProcessadas.add(row);

            const resCb = _marcarCheckboxAnexo(row);
            if (resCb.marcadoAgora) {
                marcados++;
            } else if (resCb.jaMarcado) {
                jaMarcados++;
            } else if (!resCb.encontrado) {
                console.warn('[autoSelecionarPesquisaCheck] Checkbox não encontrado para:', anexo.id);
            }
        }
    }

    const totalSel = marcados + jaMarcados;
    showToast(
        marcados
            ? `AutoCheck: ${marcados} anexo(s) CNIB/Serasa marcado(s)`
            : jaMarcados
                ? `AutoCheck: ${jaMarcados} anexo(s) CNIB/Serasa já selecionado(s)`
                : 'AutoCheck: nenhum anexo CNIB/Serasa marcado',
        totalSel ? '#28a745' : '#dc3545',
        3000
    );
    return marcados;
};

if (typeof document !== 'undefined') {
    _iniciarObserverDestaquePesquisa();
}

window.executarCheck = async function () {
    const docs = await lerTimelineCompleta();
    window.destacarCertidoesPesquisaTimeline(docs);
    const filtrados = filtrarDocs(docs);
    const saida = construirOrdem(filtrados);
    renderTabela('listaDocsExecucaoSimples', '📋 Relatório de Medidas', '#007bff',
        saida, onCheckRowClick);

    // Execução automática após gerar a tabela
    setTimeout(() => {
        window.autoSelecionarPesquisaCheck(docs).catch(e => console.error('[CHECK] Erro autocheck', e));
    }, 300);

    // Adicionar botões no topo (header) da lista gerada pelo check
    const panel = document.getElementById('listaDocsExecucaoSimples');
    if (panel) {
        const hdr = panel.querySelector('div'); // header criado por renderTabela
        if (hdr) {
            const closeBtn = hdr.querySelector('button');

            // Botão Auto-check CNIB/Serasa
            const existingAuto = panel.querySelector('#maisPje_btn_autocheck');
            if (existingAuto) existingAuto.remove();
            const btnAuto = document.createElement('button');
            btnAuto.id = 'maisPje_btn_autocheck';
            btnAuto.textContent = '☑️ CNIB+Serasa';
            btnAuto.title = 'Selecionar automaticamente CNIB + Serasa de pesquisas';
            btnAuto.style.cssText = 'margin-left:8px;padding:6px 10px;background:#17a2b8;color:#fff;border:none;cursor:pointer;' +
                'border-radius:4px;font-size:12px;pointer-events:auto;z-index:999999999;';
            btnAuto.onclick = async (e) => {
                e.stopPropagation();
                e.preventDefault();
                try { await window.autoSelecionarPesquisaCheck(); }
                catch (err) { console.error('[CHECK] Erro no auto-check:', err); }
            };
            if (closeBtn) hdr.insertBefore(btnAuto, closeBtn);
            else hdr.appendChild(btnAuto);

            // Botão Conferir alvarás
            const existing = panel.querySelector('#maisPje_btn_conferir_alvaras');
            if (existing) existing.remove();
            const btn = document.createElement('button');
            btn.id = 'maisPje_btn_conferir_alvaras';
            btn.textContent = 'Conferir alvarás';
            btn.title = 'Conferir alvarás';
            btn.style.cssText = 'margin-left:8px;padding:6px 10px;background:#0078aa;color:#fff;border:none;cursor:pointer;' +
                'border-radius:4px;font-size:12px;pointer-events:auto;z-index:999999999;';
            btn.onclick = async (e) => {
                e.stopPropagation();
                e.preventDefault();
                try {
                    if (typeof window.executarPgto === 'function') {
                        await window.executarPgto();
                    } else {
                        showToast('Módulo de conferência de alvarás indisponível', '#dc3545', 3000);
                    }
                } catch (err) {
                    console.error('Erro ao executar conferência de alvarás:', err);
                }
            };

            // Inserir antes do botão fechar (último botão no header)
            if (closeBtn) hdr.insertBefore(btn, closeBtn);
            else hdr.appendChild(btn);
        }
    }
}

window.executarBaixarAutomatico = async function (saida) {
    const serasaCnib = (saida || []).filter(d =>
        (d.tipo === 'Serasa' || d.tipo === 'CNIB') && d.isAnexo
    );
    if (!serasaCnib.length) { alert('Nenhum Serasa/CNIB para baixar'); return; }

    const idProcesso = _pjeTlIdProcesso();
    const origin = location.origin;

    for (let i = 0; i < serasaCnib.length; i++) {
        const item = serasaCnib[i];
        try {
            const parentItem = encontrarElementoPorUid(item.parentId);
            if (parentItem) {
                await expandirAnexos(parentItem);
                await sleep(400);

                const anexoLinks = parentItem.querySelectorAll('a.tl-documento[id^="anexo_"]');
                let alvo = null;
                if (item.id) {
                    const uidLower = item.id.toLowerCase();
                    alvo = Array.from(anexoLinks).find(l =>
                        (l.getAttribute('href') || '').toLowerCase().includes(uidLower) ||
                        (l.textContent || '').toLowerCase().includes(uidLower)
                    );
                }
                alvo = alvo || anexoLinks[0];
                if (alvo) {
                    // Abrir diretamente via href (bypass dispatchEvent / UI)
                    const anexoHref = alvo.getAttribute('href');
                    if (anexoHref) {
                        window.open(anexoHref, '_blank');
                    }
                }
                await sleep(600);
            }

            // Abrir certificado (via href do ícone se disponivel)
            const certSels = ['i.fa.fa-certificate.fa-lg', '.fa-certificate',
                'button[title*="certificado"]', 'button[title*="Certificado"]'];
            for (const sel of certSels) {
                const ic = document.querySelector(sel);
                if (ic) {
                    const btn = ic.closest('button') || ic;
                    safeDispatch(btn, 'click', { bubbles: true });
                    await sleep(600);
                    break;
                }
            }

            // Marcar linha como baixada
            const tbl = document.getElementById('listaDocsExecucaoSimples_tbl');
            if (tbl) {
                const row = tbl.querySelector(`tr[data-doc-id="${CSS.escape(item.id)}"]`);
                if (row) row.style.background = '#ff4444';
            }
            await sleep(400);
        } catch (e) { console.error('[CHECK] Erro baixar:', e); }
    }

    invalidarCacheTimeline();
}

