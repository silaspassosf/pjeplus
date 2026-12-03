'use strict';
// Script/pjeactions/pesquisa_f1.js — Pesquisa e abertura rápida de processos via tecla F1 (portado do +pje)
// Suporta: número completo (20 dígitos ou formatado), número incompleto (ex.: 2349, 1002349-94, 1002349-94.2026),
// nome da parte (ou vários nomes separados por ";"), texto selecionado na página, e lista colorida por fase.

(function () {
    const MODAL_ID = 'pjeactions-f1-modal';
    const PREF_ABA_KEY = 'pjeactions_f1_nova_aba_v1';
    const RE_CNJ_COMPLETO = /\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}/;
    const RE_CNJ_GLOBAL = /\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}/g;

    let _listenerInstalado = false;

    function _getCookie(name) {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith(name.toLowerCase() + '='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }

    async function _fetchJson(path, params) {
        if (window.PjeActionsApi && typeof window.PjeActionsApi.pjeFetch === 'function') {
            const r = await window.PjeActionsApi.pjeFetch(path, params ? { params } : undefined);
            return r && r.data !== undefined ? r.data : null;
        }
        const url = new URL(path, location.origin);
        if (params && typeof params === 'object') {
            for (const [k, v] of Object.entries(params)) {
                if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
            }
        }
        const xsrf = _getCookie('XSRF-TOKEN');
        const headers = { 'Accept': 'application/json', 'X-Grau-Instancia': '1' };
        if (xsrf) headers['X-XSRF-TOKEN'] = xsrf;
        const resp = await fetch(url.toString(), { method: 'GET', credentials: 'include', headers });
        if (!resp.ok) return null;
        return resp.json().catch(() => null);
    }

    function _toast(msg, cor = '#0f172a', ms = 3600) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor, ms);
        } else if (typeof window.showToast === 'function') {
            window.showToast(msg, cor, ms);
        } else {
            console.log('[PjePesquisaF1]', msg);
        }
    }

    function _preferenciaNovaAba() {
        try {
            const v = localStorage.getItem(PREF_ABA_KEY);
            return v === null ? true : v === '1';
        } catch (_) {
            return true;
        }
    }

    function _salvarPreferenciaNovaAba(novaAba) {
        try { localStorage.setItem(PREF_ABA_KEY, novaAba ? '1' : '0'); } catch (_) {}
    }

    function _formatarCnj20(dig20) {
        return `${dig20.slice(0, 7)}-${dig20.slice(7, 9)}.${dig20.slice(9, 13)}.${dig20.slice(13, 14)}.${dig20.slice(14, 16)}.${dig20.slice(16, 20)}`;
    }

    function _normalizarNumeroIncompleto(raw) {
        const s = String(raw || '').trim();
        if (s.includes('-')) {
            let n = s.substring(0, s.indexOf('-')).replace(/\D/g, '');
            n = n.length < 7 ? ('0000000' + n).slice(-7) : n;
            const mDig = s.match(/-\d{2}/);
            const d = mDig ? mDig[0].replace('-', '') : '';
            const mAno = s.match(/\.\d{4}/);
            const a = mAno ? mAno[0] : '';
            return `${n}-${d}${a}`;
        }
        const dig = s.replace(/\D/g, '');
        const n = dig.length < 7 ? ('0000000' + dig).slice(-7) : dig;
        return `${n}-`;
    }

    function _normalizarItemResultado(d) {
        if (!d || typeof d !== 'object') return null;
        const id = d.idProcesso || d.id || null;
        const numero = d.numeroProcessoCompleto || d.numero || d.numeroProcesso || '';
        if (!id && !numero) return null;
        return {
            id: id ? Number(id) : null,
            numero: String(numero).trim(),
            autor: d.autor || d.nomeParteAutora || '',
            reu: d.reu || d.nomeParteRe || '',
            fase: String(d.labelFaseProcessual || d.faseProcessual || '').toUpperCase(),
            tarefa: d.nomeTarefa || d.tarefa || '',
            orgao: d.orgaoJulgador || d.descricaoOrgaoJulgador || '',
        };
    }

    function _extrairListaResposta(data) {
        if (!data) return [];
        const arr = Array.isArray(data)
            ? data
            : (Array.isArray(data.resultado) ? data.resultado : (Array.isArray(data.content) ? data.content : [data]));
        return arr.map(_normalizarItemResultado).filter(Boolean);
    }

    async function pesquisarProcessos(termoRaw) {
        const termo = String(termoRaw || '').trim();
        if (!termo) return [];

        const soNumeros = termo.replace(/\D/g, '');

        // 1) Consulta por nome da parte (sem dígitos ou texto maior que 25 chars sem CNJ completo)
        if (!soNumeros || (termo.length > 25 && !RE_CNJ_COMPLETO.test(termo))) {
            if (termo.length < 4) {
                throw new Error('Informe pelo menos 4 caracteres para pesquisar por nome da parte.');
            }
            const nomes = termo.split(';').map(s => s.trim()).filter(Boolean);
            const acum = [];
            const vistos = new Set();
            for (const nm of nomes) {
                const data = await _fetchJson('/pje-administracao-api/api/consultaprocessosadm', {
                    pagina: 1,
                    tamanhoPagina: 100,
                    nomeParte: nm,
                }).catch(() => null);
                for (const it of _extrairListaResposta(data)) {
                    const k = it.id || it.numero;
                    if (!vistos.has(k)) { vistos.add(k); acum.push(it); }
                }
            }
            return acum;
        }

        // 2) Número completo (CNJ formatado ou 20 dígitos)
        if (RE_CNJ_COMPLETO.test(termo) || soNumeros.length === 20) {
            const cnj = RE_CNJ_COMPLETO.test(termo) ? termo.match(RE_CNJ_COMPLETO)[0] : _formatarCnj20(soNumeros);
            let lista = _extrairListaResposta(
                await _fetchJson('/pje-comum-api/api/processos', { numero: cnj }).catch(() => null)
            );
            if (!lista.length) {
                lista = _extrairListaResposta(
                    await _fetchJson(`/pje-consulta-api/api/processos/dadosbasicos/${encodeURIComponent(cnj)}`).catch(() => null)
                );
            }
            if (!lista.length) {
                lista = _extrairListaResposta(
                    await _fetchJson('/pje-comum-api/api/agrupamentotarefas/processos', { numero: cnj }).catch(() => null)
                );
            }
            return lista;
        }

        // 3) Número incompleto (ex.: 2349, 1002349, 1002349-94, 1002349-94.2026)
        const parcial = _normalizarNumeroIncompleto(termo);
        let lista = _extrairListaResposta(
            await _fetchJson('/pje-comum-api/api/agrupamentotarefas/processos', { numero: parcial }).catch(() => null)
        );
        if (!lista.length) {
            lista = _extrairListaResposta(
                await _fetchJson('/pje-comum-api/api/processos', { numero: parcial }).catch(() => null)
            );
        }
        return lista;
    }

    async function _obterFaseSeFaltar(item) {
        if (item.fase) return item.fase;
        if (!item.id) return '';
        if (window.PjeActionsApi && typeof window.PjeActionsApi.getFaseProcesso === 'function') {
            const f = await window.PjeActionsApi.getFaseProcesso(item.id).catch(() => '');
            return String(f || '').toUpperCase();
        }
        return '';
    }

    function _estiloPorFase(faseRaw) {
        const f = String(faseRaw || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase();
        if (f.includes('CONHEC')) return { cor: '#0284c7', bg: 'rgba(179,229,252,.22)', borda: '#38bdf8', label: 'Conhecimento' };
        if (f.includes('LIQUID')) return { cor: '#15803d', bg: 'rgba(174,213,129,.22)', borda: '#4ade80', label: 'Liquidação' };
        if (f.includes('EXEC')) return { cor: '#475569', bg: 'rgba(148,163,184,.22)', borda: '#94a3b8', label: 'Execução' };
        if (f.includes('ARQUIV')) return { cor: '#7e22ce', bg: 'rgba(186,104,200,.22)', borda: '#c084fc', label: 'Arquivado' };
        return { cor: '#334155', bg: '#f8fafc', borda: '#cbd5e1', label: faseRaw || '' };
    }

    function abrirProcessoPorId(idProcesso, novaAba = _preferenciaNovaAba()) {
        if (!idProcesso) return;
        const url = `${location.origin}/pjekz/processo/${idProcesso}/detalhe`;
        if (novaAba) {
            window.open(url, '_blank', 'noopener');
        } else {
            window.location.href = url;
        }
    }

    function _obterTextoSelecionadoPagina() {
        try {
            const sel = window.getSelection();
            const txt = sel ? String(sel.toString() || '').trim() : '';
            if (!txt || txt.length > 200) return '';
            return txt;
        } catch (_) {
            return '';
        }
    }

    function abrirDialog(termoInicial = '') {
        const prev = document.getElementById(MODAL_ID);
        if (prev) {
            const inpExist = prev.querySelector('#pjeactions-f1-input');
            if (inpExist) { inpExist.focus(); inpExist.select(); }
            return;
        }

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.55);' +
            'display:flex;align-items:flex-start;justify-content:center;padding-top:11vh;font-family:system-ui,-apple-system,sans-serif;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:540px;max-width:94vw;max-height:78vh;background:#fff;border-radius:12px;' +
            'box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:11px 15px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;';
        const tit = document.createElement('div');
        tit.innerHTML = '🔎 Pesquisa Rápida de Processos <span style="font-weight:500;font-size:11px;color:#94a3b8;margin-left:6px;">[F2]</span>';
        tit.style.cssText = 'font:700 13.5px system-ui;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
        hdr.append(tit, btnX);

        const formWrap = document.createElement('div');
        formWrap.style.cssText = 'padding:12px 15px;display:flex;flex-direction:column;gap:8px;border-bottom:1px solid #e2e8f0;background:#f8fafc;';

        const rowInp = document.createElement('div');
        rowInp.style.cssText = 'display:flex;gap:7px;';
        const inp = document.createElement('input');
        inp.id = 'pjeactions-f1-input';
        inp.type = 'text';
        inp.placeholder = 'Número do processo (completo ou parcial) ou nome da parte...';
        inp.value = termoInicial || '';
        inp.style.cssText = 'flex:1;padding:9px 11px;border:1.5px solid #94a3b8;border-radius:8px;font-size:13px;background:#fff;color:#0f172a;outline:none;';
        inp.onfocus = () => { inp.style.borderColor = '#1d4ed8'; };
        inp.onblur = () => { inp.style.borderColor = '#94a3b8'; };

        const btnBuscar = document.createElement('button');
        btnBuscar.id = 'pjeactions-f1-buscar';
        btnBuscar.type = 'button';
        btnBuscar.textContent = 'Pesquisar';
        btnBuscar.style.cssText = 'padding:9px 15px;border:none;border-radius:8px;background:#1d4ed8;color:#fff;font:700 12.5px system-ui;cursor:pointer;';
        rowInp.append(inp, btnBuscar);

        const rowOpts = document.createElement('div');
        rowOpts.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;font:11px system-ui;color:#64748b;';
        const lblAba = document.createElement('label');
        lblAba.style.cssText = 'display:flex;align-items:center;gap:5px;cursor:pointer;color:#334155;font-weight:600;';
        const cbAba = document.createElement('input');
        cbAba.type = 'checkbox';
        cbAba.checked = _preferenciaNovaAba();
        cbAba.onchange = () => _salvarPreferenciaNovaAba(cbAba.checked);
        lblAba.append(cbAba, document.createTextNode('Abrir em nova aba'));
        const dica = document.createElement('span');
        dica.textContent = 'Enter: pesquisar • Esc: fechar';
        rowOpts.append(lblAba, dica);

        formWrap.append(rowInp, rowOpts);

        const resWrap = document.createElement('div');
        resWrap.id = 'pjeactions-f1-resultados';
        resWrap.style.cssText = 'padding:10px 15px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;max-height:48vh;';

        function fechar() {
            document.removeEventListener('keydown', onEsc);
            overlay.remove();
        }
        function onEsc(e) {
            if (e.key === 'Escape') { e.preventDefault(); fechar(); }
        }
        document.addEventListener('keydown', onEsc);
        btnX.onclick = fechar;
        overlay.addEventListener('click', e => { if (e.target === overlay) fechar(); });

        async function executarBusca() {
            const q = inp.value.trim();
            if (!q) {
                inp.focus();
                return;
            }
            btnBuscar.disabled = true;
            btnBuscar.textContent = 'Buscando...';
            resWrap.innerHTML = '<div style="font:12px system-ui;color:#64748b;padding:8px 2px;">⏳ Pesquisando no PJe...</div>';

            try {
                // Suporta múltiplos CNJs colados de uma vez
                const multiplosCnj = q.match(RE_CNJ_GLOBAL);
                if (multiplosCnj && multiplosCnj.length > 1) {
                    const unicos = Array.from(new Set(multiplosCnj));
                    const todos = [];
                    for (const cnj of unicos) {
                        const r = await pesquisarProcessos(cnj);
                        todos.push(...r);
                    }
                    renderResultados(todos, q);
                    return;
                }

                const lista = await pesquisarProcessos(q);
                if (lista.length === 1 && lista[0].id) {
                    const alvo = lista[0];
                    fechar();
                    _toast(`🔎 Abrindo ${alvo.numero || alvo.id}...`, '#15803d', 2600);
                    abrirProcessoPorId(alvo.id, cbAba.checked);
                    return;
                }
                renderResultados(lista, q);
            } catch (err) {
                resWrap.innerHTML = `<div style="font:12px system-ui;color:#b91c1c;padding:8px;background:#fef2f2;border:1px solid #fecaca;border-radius:7px;">⚠️ ${err && err.message ? err.message : String(err)}</div>`;
            } finally {
                btnBuscar.disabled = false;
                btnBuscar.textContent = 'Pesquisar';
            }
        }

        function renderResultados(lista, termo) {
            resWrap.innerHTML = '';
            if (!lista || !lista.length) {
                resWrap.innerHTML = `<div style="font:12px system-ui;color:#b45309;padding:8px;background:#fffbeb;border:1px solid #fde68a;border-radius:7px;">Nenhum processo encontrado para "<b>${termo.replace(/</g, '&lt;')}</b>".</div>`;
                return;
            }

            const bar = document.createElement('div');
            bar.style.cssText = 'display:flex;align-items:center;justify-content:space-between;margin-bottom:2px;';
            const cnt = document.createElement('span');
            cnt.textContent = `${lista.length} processo(s) encontrado(s) — clique para abrir:`;
            cnt.style.cssText = 'font:700 11.5px system-ui;color:#334155;';

            const btnCopiar = document.createElement('button');
            btnCopiar.type = 'button';
            btnCopiar.textContent = '📋 Copiar lista';
            btnCopiar.style.cssText = 'padding:3px 8px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#334155;font:600 11px system-ui;cursor:pointer;';
            btnCopiar.onclick = () => {
                const txt = lista.map(x => x.numero).filter(Boolean).join('\n');
                navigator.clipboard?.writeText(txt).catch(() => {});
                _toast(`📋 ${lista.length} processo(s) copiado(s)!`, '#15803d', 2200);
            };
            bar.append(cnt, btnCopiar);
            resWrap.appendChild(bar);

            for (const item of lista) {
                const est = _estiloPorFase(item.fase);
                const card = document.createElement('div');
                card.style.cssText = `padding:8px 10px;border-radius:7px;border:1px solid #e2e8f0;border-right:10px solid ${est.borda};` +
                    `background:${est.bg};cursor:pointer;transition:filter .12s;display:flex;flex-direction:column;gap:2px;`;
                card.onmouseenter = () => { card.style.filter = 'brightness(.95)'; };
                card.onmouseleave = () => { card.style.filter = 'none'; };
                card.onclick = () => {
                    if (!item.id) return;
                    fechar();
                    abrirProcessoPorId(item.id, cbAba.checked);
                };

                const l1 = document.createElement('div');
                l1.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;';
                const numEl = document.createElement('span');
                numEl.textContent = item.numero || `ID ${item.id}`;
                numEl.style.cssText = 'font:700 12.5px system-ui;color:#0f172a;';
                const faseBadge = document.createElement('span');
                faseBadge.textContent = est.label || '';
                faseBadge.style.cssText = `font:700 10px system-ui;color:${est.cor};`;
                l1.append(numEl, faseBadge);
                card.appendChild(l1);

                if (item.autor || item.reu) {
                    const partesEl = document.createElement('div');
                    partesEl.textContent = `${item.autor || '?'} × ${item.reu || '?'}`;
                    partesEl.style.cssText = 'font:11px system-ui;color:#475569;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                    card.appendChild(partesEl);
                }

                // Hidrata a fase em segundo plano se o endpoint não trouxe
                if (!item.fase && item.id) {
                    _obterFaseSeFaltar(item).then(f => {
                        if (!f) return;
                        const e2 = _estiloPorFase(f);
                        card.style.borderRightColor = e2.borda;
                        card.style.background = e2.bg;
                        faseBadge.textContent = e2.label;
                        faseBadge.style.color = e2.cor;
                    }).catch(() => {});
                }

                resWrap.appendChild(card);
            }
        }

        btnBuscar.onclick = executarBusca;
        inp.addEventListener('keydown', e => {
            if (e.key === 'Enter') {
                e.preventDefault();
                executarBusca();
            }
        });

        dlg.append(hdr, formWrap, resWrap);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
        setTimeout(() => { inp.focus(); inp.select(); }, 20);

        // Se veio texto selecionado (ex.: CNJ), já dispara a busca automaticamente
        if (termoInicial && (RE_CNJ_COMPLETO.test(termoInicial) || /^\d{4,20}$/.test(termoInicial.replace(/\D/g, '')))) {
            executarBusca();
        }
    }

    function _estaEmEditorTexto(target) {
        if (!target || !(target instanceof Element)) return false;
        if (target.classList && target.classList.contains('area-conteudo')) return true;
        if (target.closest && (target.closest('app-ata-editor') || target.closest('.cke_editable') || target.closest('[contenteditable="true"]'))) {
            return true;
        }
        return false;
    }

    function init() {
        if (_listenerInstalado) return;
        _listenerInstalado = true;
        document.addEventListener('keydown', (event) => {
            if (event.key !== 'F2' && event.code !== 'F2') return;
            if (event.ctrlKey || event.altKey || event.metaKey) return;
            if (_estaEmEditorTexto(event.target)) return;
            event.preventDefault();
            event.stopPropagation();
            const sel = _obterTextoSelecionadoPagina();
            abrirDialog(sel);
        }, true);
    }

    window.PjePesquisaF1 = {
        init,
        abrirDialog,
        pesquisarProcessos,
        abrirProcessoPorId,
    };
    window.PjePesquisaF2 = window.PjePesquisaF1;

    if (typeof location !== 'undefined' && /\.jus\.br$/i.test(location.hostname || '')) {
        init();
    }
})();
