'use strict';
// Script/pjeactions/ui_dock.js — Dock modular (grupos livres + acaoTipo por botão) + Editor Individual + Gerenciador JSON

(function () {
    const DOCK_ID = 'pjeactions-dock-root';
    const MODAL_ID = 'pjeactions-editor-modal';
    const TOAST_ID = 'pjeactions-toast';
    const POS_KEY = 'pjeactions_dock_pos_v1';

    const TIPOS_ACAO = [
        { value: 'despacho', label: 'Despacho / Decisão (Minuta + Intimações + Mov.)', vinculoPrefix: 'Despacho' },
        { value: 'autogigs', label: 'GIGS / Comentário / Lembrete', vinculoPrefix: 'AutoGigs' },
        { value: 'anexar', label: 'Anexar Documento / Certidão', vinculoPrefix: 'Anexar' },
        { value: 'comunicacao', label: 'Comunicação Processual / PEC', vinculoPrefix: 'Comunicação' },
        { value: 'movimento', label: 'Movimentar Tarefa / Fluxo', vinculoPrefix: 'Movimento' },
        { value: 'ferramentas', label: 'Ferramentas API (Partes, 100% Digital, PJe-Calc, BNDT)', vinculoPrefix: 'Ferramentas' },
        { value: 'variados', label: 'Utilitários / Outros (Timeline, Página)', vinculoPrefix: 'Variados' },
    ];

    const LABEL_TIPO = Object.fromEntries(TIPOS_ACAO.map(t => [t.value, t.vinculoPrefix]));

    function _norm(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase();
    }

    function _sim(v) {
        return ['sim', 'true', '1', 's', 'yes'].includes(_norm(v));
    }

    function _corTexto(hex) {
        const h = String(hex || '#1e293b').replace('#', '');
        if (h.length !== 6) return '#ffffff';
        const r = parseInt(h.slice(0, 2), 16);
        const g = parseInt(h.slice(2, 4), 16);
        const b = parseInt(h.slice(4, 6), 16);
        return (r * 0.299 + g * 0.587 + b * 0.114) > 165 ? '#111827' : '#ffffff';
    }

    function _normalizarHex(cor) {
        const s = String(cor || '').trim();
        return /^#[0-9a-fA-F]{6}$/.test(s) ? s.toLowerCase() : '#0080ff';
    }

    function _slugId(nome) {
        const s = _norm(nome).replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
        return s || ('grupo_' + Math.random().toString(36).slice(2, 7));
    }

    function mostrarToast(msg, cor = '#0f172a', ms = 4200) {
        let el = document.getElementById(TOAST_ID);
        if (!el) {
            el = document.createElement('div');
            el.id = TOAST_ID;
            el.style.cssText = 'position:fixed;bottom:18px;left:50%;transform:translateX(-50%);z-index:2147483647;' +
                'padding:9px 16px;border-radius:8px;color:#fff;font:600 12px/1.4 system-ui,sans-serif;' +
                'box-shadow:0 8px 28px rgba(0,0,0,.32);max-width:85vw;white-space:pre-wrap;pointer-events:auto;';
            document.body.appendChild(el);
        }
        el.style.background = cor;
        el.textContent = msg;
        clearTimeout(el._timer);
        if (ms > 0) el._timer = setTimeout(() => el.remove(), ms);
    }

    function _visivelNaFase(item, faseAtual, mostrarTodos) {
        if (mostrarTodos) return true;
        const v = _norm(item.visibilidade || 'sim');
        if (!v || v === 'sim') return true;
        if (v === 'nao') return false;
        if (faseAtual === 'todas') return true;
        return v === faseAtual;
    }

    function _tooltip(item) {
        const tipoLbl = LABEL_TIPO[item.acaoTipo] || item.acaoTipo || '';
        const linhas = [`${item.nm_botao}${tipoLbl ? ` [${tipoLbl}]` : ''} (botão direito: configurar)`];
        if (item.tipo) linhas.push(`Tipo: ${item.tipo}`);
        if (item.modelo) linhas.push(`Modelo: ${item.modelo}`);
        if (item.descricao) linhas.push(`Desc: ${item.descricao}`);
        if (item.observacao) linhas.push(`Obs: ${item.observacao}`);
        if (item.destino) linhas.push(`Destino: ${item.destino}`);
        if (item.id && (item.acaoTipo === 'ferramentas' || item.acaoTipo === 'variados')) linhas.push(`Ação API: ${item.id}`);
        if (item.prazo) linhas.push(`Prazo: ${item.prazo}`);
        if (item.comandosEspeciais) linhas.push(`Cmd: ${item.comandosEspeciais}`);
        if (item.vinculo && _norm(item.vinculo) !== 'nenhum') linhas.push(`Vínculo: ${item.vinculo}`);
        return linhas.join('\n');
    }

    function _parseCmd(str) {
        const out = {};
        const m = String(str || '').match(/\[([^\]]+)\]/);
        if (!m) return out;
        for (const p of m[1].split(';')) {
            const idx = p.indexOf(':');
            if (idx === -1) continue;
            const k = _norm(p.slice(0, idx));
            const v = p.slice(idx + 1).trim();
            if (k) out[k] = v;
        }
        return out;
    }

    function _novoItemPadrao(acaoTipo) {
        const t = _norm(acaoTipo || 'despacho');
        switch (t) {
            case 'despacho':
                return {
                    acaoTipo: 'despacho',
                    nm_botao: 'Novo Despacho',
                    tipo: 'Despacho',
                    descricao: 'Despacho',
                    sigilo: 'nao',
                    modelo: '',
                    juiz: '',
                    responsavel: '',
                    assinar: 'nao',
                    cor: '#0080ff',
                    vinculo: 'Nenhum',
                    visibilidade: 'sim',
                    comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Todos;perito:não;domicilio:não;enviarpec:não;movimento:nenhum;]',
                };
            case 'autogigs':
                return {
                    acaoTipo: 'autogigs',
                    nm_botao: 'Novo GIGS',
                    tipo: 'prazo',
                    tipo_atividade: 'Prazo',
                    prazo: '1',
                    responsavel: '',
                    responsavel_processo: '',
                    observacao: '',
                    salvar: 'sim',
                    cor: '#008040',
                    vinculo: 'Nenhum',
                    visibilidade: 'sim',
                };
            case 'anexar':
                return {
                    acaoTipo: 'anexar',
                    nm_botao: 'Novo Anexo',
                    tipo: 'Certidão',
                    descricao: '',
                    sigilo: 'não',
                    modelo: '',
                    assinar: 'não',
                    cor: '#ff8000',
                    vinculo: 'Nenhum',
                    visibilidade: 'sim',
                };
            case 'comunicacao':
                return {
                    acaoTipo: 'comunicacao',
                    nm_botao: 'Nova PEC',
                    tipo: 'Intimação',
                    subtipo: 'Intimação',
                    tipo_prazo: 'Dias Úteis',
                    prazo: '5',
                    descricao: 'Intimação',
                    sigilo: 'nao',
                    modelo: '',
                    salvar: 'nao',
                    cor: '#ff8000',
                    vinculo: 'Nenhum',
                    fluxo: 'nao',
                    visibilidade: 'sim',
                    comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;trt:não;autoridade:não;]',
                };
            case 'movimento':
                return {
                    acaoTipo: 'movimento',
                    nm_botao: 'Novo Mov.',
                    destino: 'Aguardando Prazo',
                    chip: '',
                    responsavel: '',
                    cor: '#b22222',
                    vinculo: 'Nenhum',
                    visibilidade: 'sim',
                };
            case 'ferramentas':
                return {
                    acaoTipo: 'ferramentas',
                    id: 'Guardar Dados Partes',
                    nm_botao: 'Nova Ferramenta',
                    cor: '#0f766e',
                    visibilidade: 'sim',
                };
            default:
                return {
                    acaoTipo: 'variados',
                    id: 'Atualizar Timeline',
                    nm_botao: 'Novo Utilitário',
                    cor: '#0284c7',
                    visibilidade: 'sim',
                };
        }
    }

    // ── Helpers de formulário reutilizáveis ──────────────────────────────────
    function _mkField(label, inputEl, fullWidth = false) {
        const wrap = document.createElement('div');
        wrap.style.cssText = `display:flex;flex-direction:column;gap:3px;${fullWidth ? 'grid-column:1 / -1;' : ''}`;
        const lbl = document.createElement('label');
        lbl.textContent = label;
        lbl.style.cssText = 'font:600 11px/1.2 system-ui,sans-serif;color:#334155;';
        wrap.append(lbl, inputEl);
        return wrap;
    }

    function _mkInput(val, opts = {}) {
        const el = document.createElement(opts.textarea ? 'textarea' : 'input');
        if (!opts.textarea) el.type = opts.type || 'text';
        el.value = val != null ? String(val) : '';
        if (opts.placeholder) el.placeholder = opts.placeholder;
        if (opts.rows) el.rows = opts.rows;
        el.style.cssText = 'padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font:12px/1.35 system-ui,sans-serif;color:#0f172a;background:#fff;width:100%;box-sizing:border-box;';
        if (opts.datalist) {
            const dlId = 'pjeact-dl-' + Math.random().toString(36).slice(2, 8);
            const dl = document.createElement('datalist');
            dl.id = dlId;
            for (const opt of opts.datalist) {
                const o = document.createElement('option');
                o.value = opt;
                dl.appendChild(o);
            }
            el.setAttribute('list', dlId);
            el._datalistEl = dl;
        }
        return el;
    }

    function _mkSelect(val, options) {
        const sel = document.createElement('select');
        sel.style.cssText = 'padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font:12px/1.35 system-ui,sans-serif;color:#0f172a;background:#fff;width:100%;';
        const valNorm = _norm(val);
        let matched = false;
        for (const opt of options) {
            const o = document.createElement('option');
            o.value = opt.value;
            o.textContent = opt.label;
            if (_norm(opt.value) === valNorm) {
                o.selected = true;
                matched = true;
            }
            sel.appendChild(o);
        }
        if (!matched && val) {
            const o = document.createElement('option');
            o.value = String(val);
            o.textContent = `${val} (atual)`;
            o.selected = true;
            sel.appendChild(o);
        }
        return sel;
    }

    function _mkColorField(val) {
        const box = document.createElement('div');
        box.style.cssText = 'display:flex;gap:6px;align-items:center;';
        const picker = document.createElement('input');
        picker.type = 'color';
        picker.value = _normalizarHex(val);
        picker.style.cssText = 'width:36px;height:30px;padding:0;border:1px solid #cbd5e1;border-radius:6px;cursor:pointer;';
        const txt = _mkInput(_normalizarHex(val));
        txt.style.flex = '1';
        picker.addEventListener('input', () => { txt.value = picker.value; });
        txt.addEventListener('input', () => { if (/^#[0-9a-fA-F]{6}$/.test(txt.value)) picker.value = txt.value; });
        box.append(picker, txt);
        box.getValue = () => txt.value.trim() || '#0080ff';
        return box;
    }

    function _abrirModalEscolherVinculo(numeroVinculo, cfgWork) {
        return new Promise(resolve => {
            const ID_VINC = 'pjeactions-escolher-vinculo-modal';
            const prev = document.getElementById(ID_VINC);
            if (prev) prev.remove();

            const overlay = document.createElement('div');
            overlay.id = ID_VINC;
            overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.62);' +
                'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';

            const dlg = document.createElement('div');
            dlg.style.cssText = 'width:680px;max-width:95vw;height:74vh;max-height:580px;background:#fff;' +
                'border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.45);display:flex;flex-direction:column;overflow:hidden;';

            const hdr = document.createElement('div');
            hdr.style.cssText = 'padding:10px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:8px;';
            const tit = document.createElement('div');
            tit.textContent = `🔗 Escolher Vínculo ${numeroVinculo}`;
            tit.style.cssText = 'font:700 13.5px system-ui;';
            const btnX = document.createElement('button');
            btnX.type = 'button';
            btnX.textContent = '✕';
            btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
            hdr.append(tit, btnX);

            const barBusca = document.createElement('div');
            barBusca.style.cssText = 'padding:8px 12px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;gap:8px;';
            const inpBusca = document.createElement('input');
            inpBusca.type = 'search';
            inpBusca.placeholder = 'Buscar ação por nome, modelo ou categoria...';
            inpBusca.style.cssText = 'flex:1;padding:6px 10px;border:1px solid #cbd5e1;border-radius:7px;font:12.5px system-ui;outline:none;';
            barBusca.appendChild(inpBusca);

            // Monta catálogo de categorias e opções
            const categorias = (cfgWork.grupos || []).map(g => ({
                id: g.id,
                nome: g.nome,
                opcoes: (g.itens || []).map(it => {
                    const pref = LABEL_TIPO[it.acaoTipo] || g.nome;
                    return {
                        value: `${pref}|${it.nm_botao}`,
                        nome: it.nm_botao || '(sem nome)',
                        pref,
                        cor: _normalizarHex(it.cor),
                        catNome: g.nome,
                        busca: _norm(`${it.nm_botao || ''} ${pref} ${g.nome} ${it.modelo || ''} ${it.descricao || ''} ${it.observacao || ''}`),
                    };
                }),
            }));
            categorias.push({
                id: '__atualizar_pagina__',
                nome: 'Atualizar Página',
                opcoes: [{
                    value: 'Atualizar Pagina|Atualizar Pagina',
                    nome: 'Atualizar Página',
                    pref: 'Atualizar Pagina',
                    cor: '#0369a1',
                    catNome: 'Sistema',
                    busca: 'atualizar pagina refresh sistema',
                }],
            });

            let catAtivaId = categorias[0] ? categorias[0].id : '';
            let selecionado = null;

            const corpo = document.createElement('div');
            corpo.style.cssText = 'flex:1;display:flex;min-height:0;overflow:hidden;';

            const colCats = document.createElement('div');
            colCats.style.cssText = 'width:195px;min-width:165px;border-right:1px solid #e2e8f0;background:#f8fafc;overflow-y:auto;padding:6px;display:flex;flex-direction:column;gap:3px;';

            const colOps = document.createElement('div');
            colOps.style.cssText = 'flex:1;overflow-y:auto;padding:8px;display:flex;flex-direction:column;gap:4px;background:#fff;';

            corpo.append(colCats, colOps);

            const ftr = document.createElement('div');
            ftr.style.cssText = 'padding:10px 14px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;align-items:center;justify-content:space-between;gap:8px;';
            const lblSel = document.createElement('div');
            lblSel.style.cssText = 'font:600 12px system-ui;color:#475569;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
            const ftrBtns = document.createElement('div');
            ftrBtns.style.cssText = 'display:flex;gap:8px;flex-shrink:0;';
            const btnCanc = document.createElement('button');
            btnCanc.type = 'button';
            btnCanc.textContent = 'Cancelar';
            btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
            const btnSalvarVinc = document.createElement('button');
            btnSalvarVinc.type = 'button';
            btnSalvarVinc.textContent = `💾 Salvar Vínculo ${numeroVinculo}`;
            btnSalvarVinc.style.cssText = 'padding:7px 16px;border:none;border-radius:7px;background:#15803d;color:#fff;font:700 12px system-ui;cursor:pointer;';
            ftrBtns.append(btnCanc, btnSalvarVinc);
            ftr.append(lblSel, ftrBtns);

            function atualizarFooter() {
                if (selecionado) {
                    lblSel.textContent = `Selecionado: ${selecionado.nome} (${selecionado.pref})`;
                    btnSalvarVinc.disabled = false;
                    btnSalvarVinc.style.opacity = '1';
                } else {
                    lblSel.textContent = 'Selecione uma ação à direita';
                    btnSalvarVinc.disabled = true;
                    btnSalvarVinc.style.opacity = '.5';
                }
            }

            function render() {
                const q = _norm(inpBusca.value);
                colCats.innerHTML = '';
                for (const c of categorias) {
                    const b = document.createElement('button');
                    b.type = 'button';
                    const ativa = !q && c.id === catAtivaId;
                    b.style.cssText = `display:flex;align-items:center;justify-content:space-between;gap:6px;width:100%;text-align:left;` +
                        `padding:7px 9px;border-radius:6px;border:1px solid ${ativa ? '#2563eb' : 'transparent'};` +
                        `background:${ativa ? '#eff6ff' : 'transparent'};color:${ativa ? '#1d4ed8' : '#334155'};` +
                        `font:${ativa ? '700' : '600'} 12px system-ui;cursor:pointer;`;
                    const spN = document.createElement('span');
                    spN.textContent = c.nome;
                    spN.style.cssText = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
                    const spQ = document.createElement('span');
                    spQ.textContent = String(c.opcoes.length);
                    spQ.style.cssText = 'font:600 10.5px system-ui;color:#64748b;';
                    b.append(spN, spQ);
                    b.onclick = () => {
                        catAtivaId = c.id;
                        if (inpBusca.value) inpBusca.value = '';
                        render();
                    };
                    colCats.appendChild(b);
                }

                colOps.innerHTML = '';
                const listaOps = q
                    ? categorias.flatMap(c => c.opcoes).filter(o => o.busca.includes(q))
                    : ((categorias.find(c => c.id === catAtivaId) || categorias[0] || { opcoes: [] }).opcoes);

                if (!listaOps.length) {
                    const vazio = document.createElement('div');
                    vazio.textContent = 'Nenhuma ação encontrada.';
                    vazio.style.cssText = 'padding:18px;text-align:center;color:#64748b;font:12px system-ui;';
                    colOps.appendChild(vazio);
                } else {
                    for (const op of listaOps) {
                        const row = document.createElement('button');
                        row.type = 'button';
                        const isSel = selecionado && selecionado.value === op.value;
                        row.style.cssText = `display:flex;align-items:center;gap:8px;width:100%;text-align:left;padding:7px 10px;` +
                            `border-radius:7px;border:1.5px solid ${isSel ? '#1d4ed8' : '#e2e8f0'};` +
                            `background:${isSel ? '#eff6ff' : '#fff'};cursor:pointer;font:600 12px system-ui;color:#0f172a;`;
                        const dot = document.createElement('span');
                        dot.style.cssText = `width:10px;height:10px;border-radius:50%;flex-shrink:0;background:${op.cor};`;
                        const nm = document.createElement('span');
                        nm.textContent = op.nome;
                        nm.style.cssText = 'flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
                        const tg = document.createElement('span');
                        tg.textContent = q ? `${op.catNome} · ${op.pref}` : op.pref;
                        tg.style.cssText = 'font:500 10.5px system-ui;color:#64748b;white-space:nowrap;';
                        row.append(dot, nm, tg);
                        row.onclick = () => {
                            selecionado = op;
                            render();
                        };
                        row.ondblclick = () => {
                            selecionado = op;
                            fechar(op.value);
                        };
                        colOps.appendChild(row);
                    }
                }
                atualizarFooter();
            }

            function fechar(val) {
                document.removeEventListener('keydown', onKey);
                overlay.remove();
                resolve(val);
            }
            function onKey(e) {
                if (e.key === 'Escape') fechar(null);
            }
            document.addEventListener('keydown', onKey);
            btnX.onclick = () => fechar(null);
            btnCanc.onclick = () => fechar(null);
            overlay.addEventListener('click', e => { if (e.target === overlay) fechar(null); });
            btnSalvarVinc.onclick = () => { if (selecionado) fechar(selecionado.value); };
            inpBusca.addEventListener('input', render);

            render();
            dlg.append(hdr, barBusca, corpo, ftr);
            overlay.append(dlg);
            document.body.appendChild(overlay);
            setTimeout(() => inpBusca.focus(), 30);
        });
    }

    function _mkVinculoBuilder(valorInicial, cfgWork, onAutoSave) {
        const wrap = document.createElement('div');
        wrap.style.cssText = 'grid-column:1 / -1;border:1px solid #e2e8f0;border-radius:8px;padding:10px;background:#f8fafc;display:flex;flex-direction:column;gap:8px;';

        const head = document.createElement('div');
        head.textContent = '🔗 Vínculos encadeados (executados após esta ação)';
        head.style.cssText = 'font:700 11.5px system-ui;color:#1e293b;';

        const listaArea = document.createElement('div');
        listaArea.style.cssText = 'display:flex;flex-wrap:wrap;align-items:center;gap:6px;';

        let partes = String(valorInicial || '')
            .split(',')
            .map(s => s.trim())
            .filter(s => s && _norm(s) !== 'nenhum');

        function valorAtual() {
            return partes.length ? partes.join(',') + ',Nenhum' : 'Nenhum';
        }

        function nomeExibicao(p) {
            const idx = p.indexOf('|');
            return idx >= 0 ? p.slice(idx + 1).trim() : p;
        }

        function renderLista() {
            listaArea.innerHTML = '';

            partes.forEach((p, idx) => {
                const card = document.createElement('span');
                card.title = p;
                card.style.cssText = 'display:inline-flex;align-items:center;gap:6px;background:#dbeafe;color:#1e3a8a;' +
                    'border:1px solid #93c5fd;padding:5px 10px;border-radius:7px;font:700 11.5px system-ui;';

                const txt = document.createElement('span');
                txt.textContent = `Vínculo ${idx + 1} - ${nomeExibicao(p)}`;

                const rm = document.createElement('button');
                rm.type = 'button';
                rm.textContent = '×';
                rm.title = `Remover Vínculo ${idx + 1}`;
                rm.style.cssText = 'border:none;background:transparent;color:#1e3a8a;cursor:pointer;font-weight:700;font-size:14px;line-height:1;padding:0 2px;';
                rm.onclick = () => {
                    partes = partes.filter((_, j) => j !== idx);
                    renderLista();
                    if (typeof onAutoSave === 'function') onAutoSave(`🗑️ Vínculo ${idx + 1} removido e ação salva!`);
                };

                card.append(txt, rm);
                listaArea.appendChild(card);
            });

            const proxNum = partes.length + 1;
            const btnAdd = document.createElement('button');
            btnAdd.type = 'button';
            btnAdd.textContent = `➕ Adicionar Vínculo ${proxNum}`;
            btnAdd.style.cssText = 'background:#1d4ed8;color:#fff;border:none;border-radius:7px;padding:6px 11px;font:600 11.5px system-ui;cursor:pointer;white-space:nowrap;';
            btnAdd.onclick = async () => {
                const escolhido = await _abrirModalEscolherVinculo(proxNum, cfgWork);
                if (!escolhido) return;
                partes.push(escolhido);
                renderLista();
                if (typeof onAutoSave === 'function') onAutoSave(`🔗 Vínculo ${proxNum} adicionado e ação salva!`);
            };
            listaArea.appendChild(btnAdd);
        }

        renderLista();
        wrap.append(head, listaArea);
        wrap.getValue = valorAtual;
        return wrap;
    }

    /**
     * Renderiza o formulário completo de um único botão dentro de `container`.
     * Suporta trocar de Categoria (Grupo) e de Tipo de Ação livremente.
     */
    function montarFormularioItem(container, cfgWork, grpIdx, itemIdx, callbacks) {
        container.innerHTML = '';
        const grupos = cfgWork.grupos || [];
        const grupoAtual = grupos[grpIdx];
        if (!grupoAtual || !Array.isArray(grupoAtual.itens) || itemIdx < 0 || itemIdx >= grupoAtual.itens.length) {
            const msg = document.createElement('div');
            msg.textContent = 'Selecione uma ação ou clique em "➕ Novo Botão" para criar.';
            msg.style.cssText = 'color:#64748b;font-size:13px;padding:24px 8px;';
            container.appendChild(msg);
            return;
        }

        let rascunho = JSON.parse(JSON.stringify(grupoAtual.itens[itemIdx]));
        let tipoAtual = _norm(rascunho.acaoTipo || 'despacho');
        let grupoDestinoIdx = grpIdx;

        function renderInterno() {
            container.innerHTML = '';
            const arr = grupoAtual.itens;

            const formHead = document.createElement('div');
            formHead.style.cssText = 'display:flex;align-items:center;gap:6px;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid #e2e8f0;flex-wrap:wrap;';

            const previewBtn = document.createElement('span');
            const corAtual = _normalizarHex(rascunho.cor);
            previewBtn.textContent = rascunho.nm_botao || '(sem nome)';
            previewBtn.style.cssText = `background:${corAtual};color:${_corTexto(corAtual)};padding:6px 12px;border-radius:6px;font:700 12px system-ui;margin-right:auto;`;

            function mkActBtn(txt, bg, title, fn) {
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = txt;
                b.title = title || '';
                b.style.cssText = `background:${bg};color:#fff;border:none;border-radius:6px;padding:6px 9px;font:600 11.5px system-ui;cursor:pointer;`;
                b.onclick = fn;
                return b;
            }

            formHead.append(
                previewBtn,
                mkActBtn('⬆️', '#475569', 'Mover para cima/esquerda na ordem', () => {
                    if (itemIdx <= 0) return;
                    [arr[itemIdx - 1], arr[itemIdx]] = [arr[itemIdx], arr[itemIdx - 1]];
                    callbacks.onMutate(grpIdx, itemIdx - 1);
                }),
                mkActBtn('⬇️', '#475569', 'Mover para baixo/direita na ordem', () => {
                    if (itemIdx >= arr.length - 1) return;
                    [arr[itemIdx + 1], arr[itemIdx]] = [arr[itemIdx], arr[itemIdx + 1]];
                    callbacks.onMutate(grpIdx, itemIdx + 1);
                }),
                mkActBtn('⧉ Duplicar', '#0284c7', 'Duplicar este botão', () => {
                    const copia = JSON.parse(JSON.stringify(arr[itemIdx]));
                    copia.nm_botao = (copia.nm_botao || 'Ação') + ' (cópia)';
                    arr.splice(itemIdx + 1, 0, copia);
                    callbacks.onMutate(grpIdx, itemIdx + 1, '✅ Ação duplicada!');
                }),
                mkActBtn('🗑️ Excluir', '#dc2626', 'Excluir este botão', () => {
                    if (!window.confirm(`Excluir a ação "${arr[itemIdx].nm_botao}"?`)) return;
                    arr.splice(itemIdx, 1);
                    callbacks.onMutate(grpIdx, Math.max(0, Math.min(itemIdx, arr.length - 1)), '🗑️ Ação excluída.', true);
                })
            );

            const grid = document.createElement('div');
            grid.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:10px 12px;';

            const campos = {};
            const datalists = [];

            function addField(key, label, el, full = false) {
                campos[key] = el;
                if (el._datalistEl) datalists.push(el._datalistEl);
                grid.appendChild(_mkField(label, el, full));
            }

            // Seletores modulares: Categoria (Grupo) + Tipo de Ação
            const selGrupo = _mkSelect(String(grupoDestinoIdx), grupos.map((g, idx) => ({ value: String(idx), label: g.nome })));
            selGrupo.addEventListener('change', () => { grupoDestinoIdx = Number(selGrupo.value); });
            grid.appendChild(_mkField('📁 Categoria (Aba no Dock)', selGrupo));

            const selTipoAcao = _mkSelect(tipoAtual, TIPOS_ACAO.map(t => ({ value: t.value, label: t.label })));
            selTipoAcao.addEventListener('change', () => {
                const novoTipo = selTipoAcao.value;
                const base = _novoItemPadrao(novoTipo);
                // Preserva nome, cor, visibilidade e vínculos ao trocar o tipo de ação
                rascunho = Object.assign(base, {
                    nm_botao: (campos.nm_botao && campos.nm_botao.value) || rascunho.nm_botao,
                    cor: (campos.cor && campos.cor.getValue()) || rascunho.cor,
                    visibilidade: (campos.visibilidade && campos.visibilidade.value) || rascunho.visibilidade || 'sim',
                    vinculo: rascunho.vinculo || 'Nenhum',
                    acaoTipo: novoTipo,
                });
                tipoAtual = novoTipo;
                renderInterno();
            });
            grid.appendChild(_mkField('⚡ Tipo de Ação', selTipoAcao));

            // Campos comuns
            addField('nm_botao', 'Nome do botão *', _mkInput(rascunho.nm_botao));
            addField('cor', 'Cor do botão', _mkColorField(rascunho.cor));
            addField('visibilidade', 'Visibilidade / Fase', _mkSelect(rascunho.visibilidade || 'sim', [
                { value: 'sim', label: 'Sempre visível (sim)' },
                { value: 'nao', label: 'Oculto (apenas vínculo / modo Todos)' },
                { value: 'conhecimento', label: 'Somente Conhecimento' },
                { value: 'liquidacao', label: 'Somente Liquidação' },
                { value: 'execucao', label: 'Somente Execução' },
            ]));

            let cmdBuilder = null;
            let vinculoBuilder = null;

            // Campos específicos por acaoTipo
            if (tipoAtual === 'despacho') {
                addField('tipo', 'Tipo de Conclusão / Ato', _mkInput(rascunho.tipo, {
                    datalist: ['Despacho', 'Homologação de C', 'Homologação de Acordo', 'Sobrestamento', 'Sobrestamento /', 'IDPJ', 'BACEN /', 'Extinção da', 'Admiss', 'Decisão geral'],
                }));
                addField('modelo', 'Nome do Modelo PJe *', _mkInput(rascunho.modelo, { placeholder: 'Ex.: xsmeios, hccl., xreiteracalcrcte' }));
                addField('descricao', 'Descrição do Documento', _mkInput(rascunho.descricao));
                addField('sigilo', 'Sigilo', _mkSelect(rascunho.sigilo || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));
                addField('assinar', 'Assinar (flag)', _mkSelect(rascunho.assinar || 'nao', [{ value: 'nao', label: 'Não (apenas minutar)' }, { value: 'sim', label: 'Sim' }]));
                addField('abrirConferencia', 'Aba pós-salvo', _mkSelect(rascunho.abrirConferencia || '', [
                    { value: '', label: 'Padrão (só se não enviar p/ assinar)' },
                    { value: 'nao', label: 'Nunca abrir aba (100% API)' },
                    { value: 'sim', label: 'Sempre abrir aba de conferência' },
                ]));
                addField('juiz', 'Juiz (opcional)', _mkInput(rascunho.juiz));
                addField('responsavel', 'Responsável (opcional)', _mkInput(rascunho.responsavel));

                const cmdMap = _parseCmd(rascunho.comandosEspeciais);
                const boxCmd = document.createElement('div');
                boxCmd.style.cssText = 'grid-column:1 / -1;border:1px solid #e2e8f0;border-radius:8px;padding:10px;background:#f8fafc;display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;';
                const hCmd = document.createElement('div');
                hCmd.textContent = '⚡ Comandos Especiais (Intimações / Prazo / Perito / Domicílio / PEC / Movimento)';
                hCmd.style.cssText = 'grid-column:1 / -1;font:700 11.5px system-ui;color:#1e293b;';

                const cIntimar = _mkSelect(cmdMap.intimar || 'sim', [{ value: 'sim', label: 'Sim' }, { value: 'não', label: 'Não' }]);
                const cPrazo = _mkInput(cmdMap.prazo !== undefined ? cmdMap.prazo : '5', { placeholder: 'Ex.: 5, 8, 15, 0' });
                const cDest = _mkSelect(cmdMap.destinatario || 'Todos', [
                    { value: 'Todos', label: 'Todos' },
                    { value: 'Polo Ativo', label: 'Polo Ativo' },
                    { value: 'Polo Passivo', label: 'Polo Passivo' },
                    { value: 'Polo Ativo + Polo Passivo', label: 'Polo Ativo + Polo Passivo' },
                ]);
                const cPerito = _mkSelect(cmdMap.perito || 'não', [{ value: 'não', label: 'Não (padrão)' }, { value: 'sim', label: 'Sim' }]);
                const cDomicilio = _mkSelect(cmdMap.domicilio || 'não', [{ value: 'não', label: 'Não (padrão)' }, { value: 'sim', label: 'Sim' }]);
                const cPec = _mkSelect(cmdMap.enviarpec || 'não', [{ value: 'não', label: 'Não' }, { value: 'sim', label: 'Sim' }]);
                const cMov = _mkInput(cmdMap.movimento || 'nenhum', {
                    placeholder: 'Ex.: nenhum, 272, 276, 466, (219),(7637),POLO ATIVO',
                    datalist: ['nenhum', '272', '276', '466', '11382', '50142', '(196),(595)', '(196),(7642)', '(196),(7635)', '(219),(7637),POLO ATIVO', '(220),(7637),POLO ATIVO', '(1059),(69)'],
                });
                if (cMov._datalistEl) datalists.push(cMov._datalistEl);
                const cbSemConclusao = document.createElement('input');
                cbSemConclusao.type = 'checkbox';
                cbSemConclusao.checked = _sim(cmdMap.semconclusao);
                const lblSemConc = document.createElement('label');
                lblSemConc.style.cssText = 'grid-column:1 / -1;display:inline-flex;align-items:center;gap:6px;font:600 11.5px system-ui;color:#1e293b;cursor:pointer;padding:2px 0;';
                lblSemConc.append(cbSemConclusao, 'Sem conclusão? (pergunta ao acionar: Modelo completo ou apenas trecho após "Vistos")');
                const cRaw = _mkInput(rascunho.comandosEspeciais || '');

                function syncDespCmd() {
                    const extra = cbSemConclusao.checked ? 'semconclusao:sim;' : '';
                    cRaw.value = `[intimar:${cIntimar.value};prazo:${cPrazo.value.trim()};destinatario:${cDest.value};perito:${cPerito.value};domicilio:${cDomicilio.value};enviarpec:${cPec.value};movimento:${cMov.value.trim() || 'nenhum'};${extra}]`;
                }
                [cIntimar, cPrazo, cDest, cPerito, cDomicilio, cPec, cMov].forEach(el => el.addEventListener('input', syncDespCmd));
                [cIntimar, cDest, cPerito, cDomicilio, cPec, cbSemConclusao].forEach(el => el.addEventListener('change', syncDespCmd));

                boxCmd.append(
                    hCmd,
                    _mkField('Intimar?', cIntimar),
                    _mkField('Prazo (dias)', cPrazo),
                    _mkField('Destinatário', cDest),
                    _mkField('Selecionar Perito?', cPerito),
                    _mkField('Selecionar Domicílio Eletrônico?', cDomicilio),
                    _mkField('Enviar para PEC?', cPec),
                    _mkField('Movimento(s)', cMov, true),
                    lblSemConc,
                    _mkField('String comandosEspeciais (editável)', cRaw, true)
                );
                grid.appendChild(boxCmd);
                cmdBuilder = () => cRaw.value.trim();
            } else if (tipoAtual === 'autogigs') {
                addField('tipo', 'Tipo GIGS', _mkSelect(rascunho.tipo || 'prazo', [
                    { value: 'prazo', label: 'Prazo (atividade)' },
                    { value: 'comentario', label: 'Comentário' },
                    { value: 'lembrete', label: 'Lembrete (post-it)' },
                    { value: 'preparo', label: 'Preparo' },
                ]));
                addField('tipo_atividade', 'Tipo Atividade / Título Lembrete', _mkInput(rascunho.tipo_atividade || 'Prazo'));
                addField('prazo', 'Prazo (dias, -1, dd/mm/aaaa ou LOCAL)', _mkInput(rascunho.prazo));
                addField('salvar', 'Salvar automaticamente?', _mkSelect(rascunho.salvar || 'sim', [{ value: 'sim', label: 'Sim' }, { value: 'nao', label: 'Não' }]));
                addField('responsavel', 'Responsável (nome/parcial)', _mkInput(rascunho.responsavel));
                addField('responsavel_processo', 'Responsável do Processo', _mkInput(rascunho.responsavel_processo));
                addField('observacao', 'Observação / Texto', _mkInput(rascunho.observacao, { textarea: true, rows: 3 }), true);
            } else if (tipoAtual === 'anexar') {
                const modoInicial = (_norm(rascunho.modo) === 'pdf' || _norm(rascunho.tipoArquivo) === 'pdf' || _norm(rascunho.modelo) === 'pdf') ? 'pdf' : 'modelo';
                rascunho.modo = modoInicial;
                const selModo = _mkSelect(modoInicial, [
                    { value: 'modelo', label: '📝 Modelo PJe (Editor HTML)' },
                    { value: 'pdf', label: '📄 PDF Direto (Upload do PC)' },
                ]);
                addField('modo', 'Modo de Anexar (Toggle PDF / Modelo)', selModo, true);
                addField('tipo', 'Tipo de Documento', _mkInput(rascunho.tipo || 'Certidão', {
                    datalist: ['Certidão', 'Planilha de a', 'Extrato Bancário', 'Ofício', 'Mandado'],
                }));
                const inpModeloAnx = _mkInput(modoInicial === 'pdf' ? 'PDF' : rascunho.modelo, { placeholder: 'Ex.: xs carta, xteim' });
                addField('modelo', 'Nome do Modelo PJe', inpModeloAnx);
                const wrapModeloAnx = inpModeloAnx.closest('div');
                const syncModoAnx = () => {
                    const ehPdf = selModo.value === 'pdf';
                    rascunho.modo = ehPdf ? 'pdf' : 'modelo';
                    rascunho.tipoArquivo = ehPdf ? 'PDF' : 'HTML';
                    if (ehPdf) {
                        rascunho.modelo = 'PDF';
                        inpModeloAnx.value = 'PDF';
                        inpModeloAnx.disabled = true;
                        if (wrapModeloAnx) wrapModeloAnx.style.opacity = '0.55';
                    } else {
                        if (_norm(inpModeloAnx.value) === 'pdf') {
                            inpModeloAnx.value = '';
                            rascunho.modelo = '';
                        }
                        inpModeloAnx.disabled = false;
                        if (wrapModeloAnx) wrapModeloAnx.style.opacity = '1';
                    }
                };
                selModo.addEventListener('change', syncModoAnx);
                syncModoAnx();
                addField('descricao', 'Descrição / Título (vazio = nome do PDF)', _mkInput(rascunho.descricao));
                addField('sigilo', 'Sigilo / Visibilidade', _mkSelect(rascunho.sigilo || 'não', [
                    { value: 'não', label: 'Não sigiloso' },
                    { value: 'sim', label: 'Sigiloso (sem visibilidade extra)' },
                    { value: 'sim[Polo Ativo]', label: 'Sigiloso + Visibilidade Polo Ativo' },
                    { value: 'sim[Polo Passivo]', label: 'Sigiloso + Visibilidade Polo Passivo' },
                ]));
                addField('assinar', 'Assinar (flag)', _mkSelect(rascunho.assinar || 'não', [{ value: 'não', label: 'Não' }, { value: 'sim', label: 'Sim' }]));
            } else if (tipoAtual === 'comunicacao') {
                addField('tipo', 'Tipo de Expediente', _mkSelect(rascunho.tipo || 'Intimação', [
                    { value: 'Intimação', label: 'Intimação' },
                    { value: 'Notificação Inicial', label: 'Notificação Inicial' },
                    { value: 'Mandado', label: 'Mandado' },
                    { value: 'Edital', label: 'Edital' },
                    { value: 'Ofício', label: 'Ofício' },
                ]));
                addField('subtipo', 'Subtipo Documento', _mkSelect(rascunho.subtipo || 'Intimação', [
                    { value: 'Intimação', label: 'Intimação' },
                    { value: 'Notificação', label: 'Notificação' },
                    { value: 'Mandado', label: 'Mandado' },
                    { value: 'Edital', label: 'Edital' },
                    { value: 'Ofício', label: 'Ofício' },
                ]));
                addField('tipo_prazo', 'Tipo de Prazo', _mkSelect(rascunho.tipo_prazo || 'Dias Úteis', [
                    { value: 'Dias Úteis', label: 'Dias Úteis' },
                    { value: 'Dias Corridos', label: 'Dias Corridos' },
                    { value: 'Sem Prazo', label: 'Sem Prazo' },
                ]));
                addField('prazo', 'Prazo (dias)', _mkInput(rascunho.prazo || '5'));
                addField('modelo', 'Nome do Modelo PJe *', _mkInput(rascunho.modelo));
                addField('descricao', 'Descrição', _mkInput(rascunho.descricao));
                addField('sigilo', 'Sigilo', _mkSelect(rascunho.sigilo || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));
                addField('salvar', 'Salvar automaticamente?', _mkSelect(rascunho.salvar || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));
                addField('fluxo', 'Fluxo', _mkSelect(rascunho.fluxo || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));

                const cmdMap = _parseCmd(rascunho.comandosEspeciais);
                const boxCmd = document.createElement('div');
                boxCmd.style.cssText = 'grid-column:1 / -1;border:1px solid #e2e8f0;border-radius:8px;padding:10px;background:#f8fafc;display:flex;flex-direction:column;gap:8px;';
                const hCmd = document.createElement('div');
                hCmd.textContent = '⚡ Comandos Especiais PEC (Polos, Extrator de Destinatários e Flags)';
                hCmd.style.cssText = 'font:700 11.5px system-ui;color:#1e293b;';

                const rowExtrator = document.createElement('div');
                rowExtrator.style.cssText = 'display:grid;grid-template-columns:1.4fr 1fr;gap:8px;';
                const selModoDest = _mkSelect(cmdMap.destinatarios || '', [
                    { value: '', label: 'Padrão (todos do(s) polo(s) marcados)' },
                    { value: 'escolher', label: 'ESCOLHER (lista de partes com checkbox e qtd.)' },
                    { value: 'informado_decisao', label: 'Informado na Decisão (cruza CPF/nome)' },
                    { value: 'informado_despacho', label: 'Informado no Despacho (cruza CPF/nome)' },
                    { value: 'informado_sentenca', label: 'Informado na Sentença (cruza CPF/nome)' },
                    { value: 'informado_sentenca_suscitados', label: 'Sentença — Padrão Suscitados (IDPJ)' },
                    { value: 'informado_decisao_suscitados', label: 'Decisão — Padrão Suscitados (IDPJ)' },
                    { value: 'informado_despacho_suscitados', label: 'Despacho — Padrão Suscitados (IDPJ)' },
                    { value: 'primeiro', label: 'Apenas o 1º destinatário do polo' },
                    { value: 'somente_domicilio', label: 'Somente Domicílio Eletrônico' },
                    { value: 'sem_domicilio', label: 'Somente sem Domicílio (Correio)' },
                    { value: 'ultimas_cartas', label: 'Últimas cartas (em breve)' },
                ]);
                const inpProx = _mkInput(cmdMap.proximidade || '', { placeholder: 'Opcional (ex.: suscitad, socio)' });

                const rowFlags = document.createElement('div');
                rowFlags.style.cssText = 'display:flex;flex-wrap:wrap;gap:12px;';
                const flags = ['ativo', 'passivo', 'terceiros', 'assinar', 'trt', 'autoridade'];
                const checks = {};
                const cRaw = _mkInput(rascunho.comandosEspeciais || '');

                function syncPecCmd() {
                    const parts = flags.map(f => `${f}:${checks[f].checked ? 'sim' : 'não'}`);
                    if (selModoDest.value) parts.push(`destinatarios:${selModoDest.value}`);
                    if (inpProx.value.trim()) parts.push(`proximidade:${inpProx.value.trim()}`);
                    cRaw.value = `[${parts.join(';')};]`;
                }
                selModoDest.addEventListener('change', syncPecCmd);
                inpProx.addEventListener('input', syncPecCmd);
                for (const f of flags) {
                    const lbl = document.createElement('label');
                    lbl.style.cssText = 'display:inline-flex;align-items:center;gap:4px;font:600 11.5px system-ui;cursor:pointer;';
                    const cb = document.createElement('input');
                    cb.type = 'checkbox';
                    cb.checked = _sim(cmdMap[f]);
                    cb.addEventListener('change', syncPecCmd);
                    checks[f] = cb;
                    lbl.append(cb, f);
                    rowFlags.appendChild(lbl);
                }
                rowExtrator.append(
                    _mkField('Origem / Extrator de Destinatários', selModoDest),
                    _mkField('Termo de proximidade (opcional)', inpProx)
                );
                boxCmd.append(hCmd, rowExtrator, rowFlags, cRaw);
                grid.appendChild(boxCmd);
                cmdBuilder = () => cRaw.value.trim();
            } else if (tipoAtual === 'movimento') {
                addField('destino', 'Tarefa / Destino *', _mkInput(rascunho.destino, {
                    datalist: [
                        'Iniciar execução',
                        'Aguardando Prazo',
                        'Aguardando Audiência',
                        'Arquivar [Arquivo]',
                        'Arquivar [Arquivar carta]',
                        'Remeter ao',
                        'encaminhar ao ce',
                        'Sobrestamento[Execução Frustada 15/09/2025]',
                        'Sobrestamento[declaração incidente 10/08/2024]',
                    ],
                }), true);
                addField('chip', 'Chip (opcional)', _mkInput(rascunho.chip));
                addField('responsavel', 'Responsável (opcional)', _mkInput(rascunho.responsavel));
            } else {
                addField('id', 'Ação Interna API', _mkSelect(rascunho.id || 'Atualizar Timeline', [
                    { value: 'Guardar Dados Partes', label: 'Guardar Dados das Partes (API + Clipboard)' },
                    { value: 'Juizo 100 Digital', label: '100% Digital — Alternar (API)' },
                    { value: 'Juizo 100 Digital On', label: '100% Digital — Ativar (API)' },
                    { value: 'Abrir PJeCalc', label: 'Abrir PJe-Calc (copia CNJ)' },
                    { value: 'Atualizacao Rapida', label: 'Atualização Rápida PJe-Calc' },
                    { value: 'Incluir BNDT', label: 'Incluir BNDT (API)' },
                    { value: 'Excluir BNDT', label: 'Excluir BNDT (API)' },
                    { value: 'Abrir BNDT', label: 'Abrir Tela BNDT' },
                    { value: 'Aplicar Sigilo', label: 'Aplicar Sigilo + Visib. Autor (1º doc)' },
                    { value: 'Atualizar Timeline', label: 'Atualizar Timeline' },
                    { value: 'Atualizar Pagina', label: 'Atualizar Página' },
                    { value: 'Fechar Pagina', label: 'Fechar Página' },
                ]), true);
            }

            function salvarAcaoInterna(msgPersonalizada, fecharModal) {
                const nome = (campos.nm_botao.value || '').trim();
                if (!nome) {
                    mostrarToast('❌ Informe o nome do botão.', '#b91c1c', 3000);
                    return;
                }
                const atualizado = Object.assign({}, rascunho, { acaoTipo: tipoAtual });
                for (const [k, el] of Object.entries(campos)) {
                    atualizado[k] = typeof el.getValue === 'function' ? el.getValue() : el.value;
                }
                if (cmdBuilder) atualizado.comandosEspeciais = cmdBuilder();
                if (vinculoBuilder) atualizado.vinculo = vinculoBuilder.getValue();

                let finalGrpIdx = grpIdx;
                let finalItemIdx = itemIdx;
                if (grupoDestinoIdx !== grpIdx && grupos[grupoDestinoIdx]) {
                    arr.splice(itemIdx, 1);
                    grupos[grupoDestinoIdx].itens.push(atualizado);
                    finalGrpIdx = grupoDestinoIdx;
                    finalItemIdx = grupos[grupoDestinoIdx].itens.length - 1;
                    callbacks.onMutate(
                        finalGrpIdx,
                        finalItemIdx,
                        msgPersonalizada || `✅ "${atualizado.nm_botao}" movida para "${grupos[finalGrpIdx].nome}" e salva!`,
                        fecharModal
                    );
                } else {
                    arr[itemIdx] = atualizado;
                    callbacks.onMutate(
                        finalGrpIdx,
                        finalItemIdx,
                        msgPersonalizada || `✅ Ação "${atualizado.nm_botao}" salva!`,
                        fecharModal
                    );
                }
            }

            vinculoBuilder = _mkVinculoBuilder(rascunho.vinculo, cfgWork, msg => salvarAcaoInterna(msg, false));
            grid.appendChild(vinculoBuilder);

            const footer = document.createElement('div');
            footer.style.cssText = 'margin-top:14px;padding-top:12px;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap;';

            if (callbacks.extraFooterBtns) {
                for (const b of callbacks.extraFooterBtns) footer.appendChild(b);
            }

            const btnSalvar = document.createElement('button');
            btnSalvar.type = 'button';
            btnSalvar.textContent = '💾 Salvar Ação';
            btnSalvar.style.cssText = 'background:#15803d;color:#fff;border:none;border-radius:8px;padding:8px 18px;font:700 12.5px system-ui;cursor:pointer;';

            btnSalvar.onclick = () => salvarAcaoInterna(null, true);

            campos.nm_botao.addEventListener('input', () => { previewBtn.textContent = campos.nm_botao.value || '(sem nome)'; });
            campos.cor.addEventListener('input', () => {
                const c = _normalizarHex(campos.cor.getValue());
                previewBtn.style.background = c;
                previewBtn.style.color = _corTexto(c);
            });

            footer.appendChild(btnSalvar);
            container.append(formHead, grid, ...datalists, footer);
        }

        renderInterno();
    }

    // ═══════════════════════════════════════════════════════════════════════
    // MODAL INDIVIDUAL (botão direito em qualquer botão do dock)
    // ═══════════════════════════════════════════════════════════════════════
    function abrirModalBotaoIndividual(getCfg, setCfg, onSaved, grpIdx, itemIdx) {
        const antigo = document.getElementById(MODAL_ID);
        if (antigo) antigo.remove();

        let cfgWork = JSON.parse(JSON.stringify(getCfg()));
        let curGrp = grpIdx;
        let curIdx = itemIdx;

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483645;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:680px;max-width:95vw;max-height:86vh;background:#fff;' +
            'border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;';

        const topbar = document.createElement('div');
        topbar.style.cssText = 'padding:10px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;gap:8px;';
        const titulo = document.createElement('div');
        const nomeIni = ((cfgWork.grupos[curGrp] || {}).itens || [])[curIdx]?.nm_botao || 'Ação';
        titulo.textContent = `✏️ Configurar Botão — ${nomeIni}`;
        titulo.style.cssText = 'font:700 13.5px system-ui;margin-right:auto;';

        const btnGerenciar = document.createElement('button');
        btnGerenciar.type = 'button';
        btnGerenciar.textContent = '⚙️ Gerenciar Tudo';
        btnGerenciar.style.cssText = 'background:#334155;color:#fff;border:none;border-radius:6px;padding:6px 10px;font:600 11.5px system-ui;cursor:pointer;';
        btnGerenciar.onclick = () => {
            overlay.remove();
            abrirModalGerenciador(getCfg, setCfg, onSaved, { grpIdx: curGrp, itemIdx: curIdx });
        };

        const btnClose = document.createElement('button');
        btnClose.type = 'button';
        btnClose.textContent = '✕ Fechar';
        btnClose.style.cssText = 'background:#475569;color:#fff;border:none;border-radius:6px;padding:6px 10px;font:600 11.5px system-ui;cursor:pointer;';
        btnClose.onclick = () => overlay.remove();

        topbar.append(titulo, btnGerenciar, btnClose);

        const bodyBox = document.createElement('div');
        bodyBox.style.cssText = 'flex:1;overflow-y:auto;padding:14px 16px;';

        dlg.append(topbar, bodyBox);
        overlay.append(dlg);
        document.body.appendChild(overlay);
        overlay.addEventListener('click', e => { if (e.target === overlay) overlay.remove(); });

        function render() {
            const g = cfgWork.grupos[curGrp];
            const it = g && g.itens[curIdx];
            if (!it) {
                overlay.remove();
                return;
            }
            titulo.textContent = `✏️ Configurar Botão — ${it.nm_botao} (${g.nome})`;
            montarFormularioItem(bodyBox, cfgWork, curGrp, curIdx, {
                onMutate(novoGrp, novoIdx, msg, fecharSeSalvo) {
                    cfgWork = window.PjeActionsConfig.save(cfgWork);
                    setCfg(cfgWork);
                    curGrp = novoGrp;
                    curIdx = novoIdx;
                    onSaved(cfgWork.grupos[curGrp]?.id);
                    if (msg) mostrarToast(msg, '#15803d', 3000);
                    if (fecharSeSalvo && msg && (msg.includes('salva') || msg.includes('excluída'))) {
                        overlay.remove();
                    } else {
                        render();
                    }
                },
            });
        }

        render();
    }

    // ═══════════════════════════════════════════════════════════════════════
    // MODAL GERENCIADOR COMPLETO (Categorias + Botões + JSON Import/Export)
    // ═══════════════════════════════════════════════════════════════════════
    function abrirModalGerenciador(getCfg, setCfg, onSaved, focoInicial) {
        const antigo = document.getElementById(MODAL_ID);
        if (antigo) antigo.remove();

        let cfgWork = JSON.parse(JSON.stringify(getCfg()));
        let curGrpIdx = (focoInicial && typeof focoInicial.grpIdx === 'number') ? focoInicial.grpIdx : 0;
        if (curGrpIdx < 0 || curGrpIdx >= cfgWork.grupos.length) curGrpIdx = 0;
        let curItemIdx = (focoInicial && typeof focoInicial.itemIdx === 'number') ? focoInicial.itemIdx : 0;
        let buscaLista = '';

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483645;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:1020px;max-width:96vw;height:86vh;max-height:780px;background:#fff;' +
            'border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;';

        const topbar = document.createElement('div');
        topbar.style.cssText = 'padding:10px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;gap:7px;flex-wrap:wrap;';

        const titulo = document.createElement('div');
        titulo.textContent = '⚙️ PJeActions — Gerenciador Modular (Categorias & Botões)';
        titulo.style.cssText = 'font:700 13.5px/1.2 system-ui,sans-serif;margin-right:auto;';

        const fileInput = document.createElement('input');
        fileInput.type = 'file';
        fileInput.accept = '.json,application/json';
        fileInput.style.display = 'none';

        function mkTopBtn(txt, bg, title) {
            const b = document.createElement('button');
            b.type = 'button';
            b.textContent = txt;
            b.title = title || '';
            b.style.cssText = `background:${bg};color:#fff;border:none;border-radius:6px;padding:6px 10px;font:600 11.5px/1 system-ui;cursor:pointer;`;
            return b;
        }

        const btnImportFile = mkTopBtn('📂 Importar JSON (+PJe / Modular)', '#2563eb', 'Importa arquivo .json (PJeActions modular ou backup do +PJe) sobrescrevendo a config atual');
        const btnPasteJson = mkTopBtn('📋 Colar JSON', '#334155', 'Colar JSON de backup (+PJe ou PJeActions modular)');
        const btnExportJson = mkTopBtn('💾 Exportar JSON', '#0f766e', 'Baixa sua configuração completa em JSON simples');
        const btnReset = mkTopBtn('↺ Padrão', '#b91c1c', 'Restaura a configuração padrão embutida');
        const btnClose = mkTopBtn('✕ Fechar', '#475569', 'Fechar gerenciador');

        topbar.append(titulo, fileInput, btnImportFile, btnPasteJson, btnExportJson, btnReset, btnClose);

        // Barra de categorias + controles de categoria
        const catRow = document.createElement('div');
        catRow.style.cssText = 'display:flex;align-items:center;background:#f1f5f9;border-bottom:1px solid #cbd5e1;padding:4px 8px;gap:6px;';

        const catTabs = document.createElement('div');
        catTabs.style.cssText = 'flex:1;display:flex;gap:3px;overflow-x:auto;padding-bottom:2px;';

        const catCtrl = document.createElement('div');
        catCtrl.style.cssText = 'display:flex;gap:4px;flex-shrink:0;';

        function mkMiniBtn(txt, bg, title, fn) {
            const b = document.createElement('button');
            b.type = 'button';
            b.textContent = txt;
            b.title = title || '';
            b.style.cssText = `background:${bg};color:#fff;border:none;border-radius:5px;padding:4px 7px;font:600 11px system-ui;cursor:pointer;`;
            b.onclick = fn;
            return b;
        }

        const btnNovaCat = mkMiniBtn('+ Categoria', '#15803d', 'Criar nova categoria/aba personalizada', () => {
            const nome = window.prompt('Nome da nova categoria/aba:');
            if (!nome || !nome.trim()) return;
            let id = _slugId(nome);
            while (cfgWork.grupos.some(g => g.id === id)) id += '_1';
            cfgWork.grupos.push({ id, nome: nome.trim(), itens: [] });
            curGrpIdx = cfgWork.grupos.length - 1;
            curItemIdx = 0;
            persistir(`✅ Categoria "${nome.trim()}" criada!`);
            renderTudo();
        });

        const btnRenCat = mkMiniBtn('✏️', '#475569', 'Renomear categoria selecionada', () => {
            const g = cfgWork.grupos[curGrpIdx];
            if (!g) return;
            const novo = window.prompt('Novo nome da categoria:', g.nome);
            if (!novo || !novo.trim()) return;
            g.nome = novo.trim();
            persistir(`✅ Categoria renomeada para "${g.nome}".`);
            renderTudo();
        });

        const btnLeftCat = mkMiniBtn('◀', '#475569', 'Mover aba para esquerda', () => {
            if (curGrpIdx <= 0) return;
            [cfgWork.grupos[curGrpIdx - 1], cfgWork.grupos[curGrpIdx]] = [cfgWork.grupos[curGrpIdx], cfgWork.grupos[curGrpIdx - 1]];
            curGrpIdx -= 1;
            persistir();
            renderTudo();
        });

        const btnRightCat = mkMiniBtn('▶', '#475569', 'Mover aba para direita', () => {
            if (curGrpIdx >= cfgWork.grupos.length - 1) return;
            [cfgWork.grupos[curGrpIdx + 1], cfgWork.grupos[curGrpIdx]] = [cfgWork.grupos[curGrpIdx], cfgWork.grupos[curGrpIdx + 1]];
            curGrpIdx += 1;
            persistir();
            renderTudo();
        });

        const btnDelCat = mkMiniBtn('🗑️', '#dc2626', 'Excluir categoria selecionada', () => {
            if (cfgWork.grupos.length <= 1) {
                mostrarToast('⚠️ É preciso manter pelo menos 1 categoria.', '#b45309', 3000);
                return;
            }
            const g = cfgWork.grupos[curGrpIdx];
            if (!g) return;
            if (g.itens.length > 0) {
                const mover = window.confirm(
                    `A categoria "${g.nome}" possui ${g.itens.length} botão(ões).\n\n` +
                    `Clique OK para MOVER esses botões para a 1ª categoria restante e excluir "${g.nome}", ` +
                    `ou Cancelar para abortar.`
                );
                if (!mover) return;
                const destino = cfgWork.grupos[curGrpIdx === 0 ? 1 : 0];
                destino.itens.push(...g.itens);
            } else if (!window.confirm(`Excluir a categoria vazia "${g.nome}"?`)) {
                return;
            }
            cfgWork.grupos.splice(curGrpIdx, 1);
            curGrpIdx = Math.max(0, Math.min(curGrpIdx, cfgWork.grupos.length - 1));
            curItemIdx = 0;
            persistir(`🗑️ Categoria "${g.nome}" removida.`);
            renderTudo();
        });

        catCtrl.append(btnNovaCat, btnRenCat, btnLeftCat, btnRightCat, btnDelCat);
        catRow.append(catTabs, catCtrl);

        // Corpo 2 colunas
        const main = document.createElement('div');
        main.style.cssText = 'flex:1;display:flex;min-height:0;overflow:hidden;';

        const colLeft = document.createElement('div');
        colLeft.style.cssText = 'width:295px;min-width:240px;border-right:1px solid #e2e8f0;display:flex;flex-direction:column;background:#f8fafc;';

        const leftTools = document.createElement('div');
        leftTools.style.cssText = 'padding:8px;border-bottom:1px solid #e2e8f0;display:flex;gap:5px;';
        const inpFiltro = document.createElement('input');
        inpFiltro.type = 'search';
        inpFiltro.placeholder = 'Filtrar nesta aba...';
        inpFiltro.style.cssText = 'flex:1;padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;';
        const btnNova = document.createElement('button');
        btnNova.type = 'button';
        btnNova.textContent = '➕ Novo';
        btnNova.title = 'Criar novo botão nesta categoria (qualquer Tipo de Ação)';
        btnNova.style.cssText = 'background:#15803d;color:#fff;border:none;border-radius:6px;padding:5px 9px;font:600 11.5px system-ui;cursor:pointer;';
        leftTools.append(inpFiltro, btnNova);

        const listBox = document.createElement('div');
        listBox.style.cssText = 'flex:1;overflow-y:auto;padding:6px;display:flex;flex-direction:column;gap:4px;';
        colLeft.append(leftTools, listBox);

        const colRight = document.createElement('div');
        colRight.style.cssText = 'flex:1;overflow-y:auto;padding:14px 16px;background:#fff;';

        main.append(colLeft, colRight);
        dlg.append(topbar, catRow, main);
        overlay.append(dlg);
        document.body.appendChild(overlay);

        function persistir(msgToast) {
            cfgWork = window.PjeActionsConfig.save(cfgWork);
            setCfg(cfgWork);
            onSaved(cfgWork.grupos[curGrpIdx]?.id);
            if (msgToast) mostrarToast(msgToast, '#15803d', 3000);
        }

        function renderTudo() {
            if (curGrpIdx < 0 || curGrpIdx >= cfgWork.grupos.length) curGrpIdx = 0;
            const gAtual = cfgWork.grupos[curGrpIdx];
            if (gAtual && curItemIdx >= gAtual.itens.length) curItemIdx = Math.max(0, gAtual.itens.length - 1);

            catTabs.innerHTML = '';
            cfgWork.grupos.forEach((g, idx) => {
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = `${g.nome} (${(g.itens || []).length})`;
                const active = idx === curGrpIdx;
                b.style.cssText = `padding:6px 10px;border:none;border-radius:6px 6px 0 0;white-space:nowrap;` +
                    `background:${active ? '#fff' : 'transparent'};border-bottom:2px solid ${active ? '#2563eb' : 'transparent'};` +
                    `font-size:12px;font-weight:${active ? '700' : '500'};color:${active ? '#1d4ed8' : '#475569'};cursor:pointer;`;
                b.onclick = () => {
                    curGrpIdx = idx;
                    curItemIdx = 0;
                    buscaLista = '';
                    inpFiltro.value = '';
                    renderTudo();
                };
                catTabs.appendChild(b);
            });

            listBox.innerHTML = '';
            const arr = (gAtual && gAtual.itens) || [];
            const q = _norm(buscaLista);
            arr.forEach((it, idx) => {
                if (q && !_norm(`${it.nm_botao} ${it.acaoTipo || ''} ${it.modelo || ''} ${it.descricao || ''} ${it.observacao || ''} ${it.destino || ''}`).includes(q)) {
                    return;
                }
                const row = document.createElement('button');
                row.type = 'button';
                const ativo = idx === curItemIdx;
                row.style.cssText = `display:flex;align-items:center;gap:7px;width:100%;text-align:left;padding:6px 8px;` +
                    `border-radius:6px;border:1px solid ${ativo ? '#2563eb' : 'transparent'};` +
                    `background:${ativo ? '#eff6ff' : '#fff'};cursor:pointer;font:600 12px/1.25 system-ui;color:#0f172a;`;
                const dot = document.createElement('span');
                dot.style.cssText = `width:10px;height:10px;border-radius:50%;flex-shrink:0;background:${_normalizarHex(it.cor)};`;
                const lbl = document.createElement('span');
                lbl.textContent = it.nm_botao || '(sem nome)';
                lbl.style.cssText = 'flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
                const tag = document.createElement('span');
                const tipoCurto = LABEL_TIPO[it.acaoTipo] || it.acaoTipo || '';
                const vNorm = _norm(it.visibilidade || 'sim');
                tag.textContent = vNorm === 'nao' ? `${tipoCurto}·oc` : tipoCurto;
                tag.style.cssText = 'font:500 10px system-ui;color:#64748b;';
                row.append(dot, lbl, tag);
                row.onclick = () => { curItemIdx = idx; renderTudo(); };
                listBox.appendChild(row);
            });

            montarFormularioItem(colRight, cfgWork, curGrpIdx, curItemIdx, {
                onMutate(novoGrp, novoIdx, msg) {
                    curGrpIdx = novoGrp;
                    curItemIdx = novoIdx;
                    persistir(msg);
                    renderTudo();
                },
            });
        }

        inpFiltro.addEventListener('input', () => { buscaLista = inpFiltro.value; renderTudo(); });

        btnNova.addEventListener('click', () => {
            const g = cfgWork.grupos[curGrpIdx];
            if (!g) return;
            // Usa o tipo mais comum do grupo como sugestão inicial (editável no dropdown Tipo de Ação)
            const tipoSug = (g.itens && g.itens[0] && g.itens[0].acaoTipo) ||
                (window.PjeActionsConfig.GRUPOS_PADRAO_META.find(m => m.id === g.id || m.legacyKey === g.legacyKey)?.acaoTipo) ||
                'despacho';
            g.itens.unshift(_novoItemPadrao(tipoSug));
            curItemIdx = 0;
            buscaLista = '';
            inpFiltro.value = '';
            persistir('➕ Novo botão criado — escolha o Tipo de Ação e edite os campos!');
            renderTudo();
        });

        if (focoInicial && focoInicial.criarNovo) {
            setTimeout(() => btnNova.click(), 0);
        }

        btnImportFile.addEventListener('click', () => { fileInput.value = ''; fileInput.click(); });
        fileInput.addEventListener('change', () => {
            const file = fileInput.files && fileInput.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => {
                try {
                    const parsed = JSON.parse(String(reader.result || ''));
                    const prev = window.PjeActionsConfig.normalizar(parsed);
                    const resumo = prev.grupos.map(g => `${g.nome}: ${g.itens.length}`).join(' | ');
                    if (!window.confirm(`Importar "${file.name}" e SOBRESCREVER toda a configuração atual?\n\n${resumo}`)) {
                        return;
                    }
                    cfgWork = window.PjeActionsConfig.importar(parsed);
                    setCfg(cfgWork);
                    curGrpIdx = 0;
                    curItemIdx = 0;
                    onSaved(cfgWork.grupos[0]?.id);
                    renderTudo();
                    mostrarToast(`✅ Configuração importada (${resumo})!`, '#15803d', 5000);
                } catch (err) {
                    mostrarToast('❌ Erro ao importar JSON: ' + err.message, '#b91c1c', 5500);
                }
            };
            reader.readAsText(file, 'utf-8');
        });

        btnPasteJson.addEventListener('click', () => {
            const raw = window.prompt('Cole aqui o JSON (PJeActions modular ou backup do +PJe — sobrescreve tudo):');
            if (!raw) return;
            try {
                const parsed = JSON.parse(raw);
                cfgWork = window.PjeActionsConfig.importar(parsed);
                setCfg(cfgWork);
                curGrpIdx = 0;
                curItemIdx = 0;
                onSaved(cfgWork.grupos[0]?.id);
                renderTudo();
                mostrarToast('✅ JSON colado e aplicado com sucesso!', '#15803d', 4000);
            } catch (err) {
                mostrarToast('❌ JSON inválido: ' + err.message, '#b91c1c', 5000);
            }
        });

        btnExportJson.addEventListener('click', () => {
            const exp = window.PjeActionsConfig.exportar(cfgWork);
            const blob = new Blob([JSON.stringify(exp, null, 2)], { type: 'application/json;charset=utf-8' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = `pjeactions_config_${new Date().toISOString().slice(0, 10)}.json`;
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 1500);
            mostrarToast('💾 Configuração exportada (.json).', '#0f766e', 3000);
        });

        btnReset.addEventListener('click', () => {
            if (!window.confirm('Restaurar o catálogo padrão embutido? Alterações locais serão perdidas.')) return;
            cfgWork = window.PjeActionsConfig.reset();
            setCfg(cfgWork);
            curGrpIdx = 0;
            curItemIdx = 0;
            onSaved(cfgWork.grupos[0]?.id);
            renderTudo();
            mostrarToast('↺ Configuração padrão restaurada.', '#15803d', 3000);
        });

        btnClose.addEventListener('click', () => overlay.remove());
        overlay.addEventListener('click', e => { if (e.target === overlay) overlay.remove(); });

        renderTudo();
    }

    // ═══════════════════════════════════════════════════════════════════════
    // DOCK PRINCIPAL
    // ═══════════════════════════════════════════════════════════════════════
    async function montarDock() {
        if (!/\/processo\/\d+\/detalhe/.test(window.location.pathname)) return;
        if (document.getElementById(DOCK_ID)) return;

        let fullCfg = window.PjeActionsConfig.load();
        const idProc = window.PjeActionsApi.getIdProcesso();
        const faseAtual = await window.PjeActionsApi.getFaseProcesso(idProc);

        let grupoAtivoId = (fullCfg.grupos[0] && fullCfg.grupos[0].id) || 'despacho';
        let aberto = false;
        let mostrarTodos = false;
        let filtroTexto = '';
        let executando = false;

        const root = document.createElement('div');
        root.id = DOCK_ID;
        root.style.cssText = 'position:fixed;top:64px;right:18px;z-index:2147483640;font-family:system-ui,-apple-system,sans-serif;';

        try {
            const savedPos = JSON.parse(localStorage.getItem(POS_KEY) || 'null');
            if (savedPos && typeof savedPos.top === 'number' && typeof savedPos.left === 'number') {
                root.style.top = Math.max(8, Math.min(window.innerHeight - 48, savedPos.top)) + 'px';
                root.style.left = Math.max(8, Math.min(window.innerWidth - 120, savedPos.left)) + 'px';
                root.style.right = 'auto';
            }
        } catch (_) {}

        const fab = document.createElement('button');
        fab.type = 'button';
        fab.textContent = `⚡ API+ (${faseAtual === 'todas' ? 'PJe' : faseAtual.slice(0, 4).toUpperCase()})`;
        fab.title = 'PJeActions API — Clique para abrir/fechar (arraste para mover)';
        fab.style.cssText = 'background:linear-gradient(135deg,#0f172a,#1d4ed8);color:#fff;border:none;' +
            'border-radius:999px;padding:7px 13px;font:700 12px/1 system-ui,sans-serif;cursor:pointer;' +
            'box-shadow:0 6px 20px rgba(15,23,42,.35);display:flex;align-items:center;gap:6px;user-select:none;';

        const SIZE_KEY = 'pjeactions_dock_size_v1';

        const panel = document.createElement('div');
        panel.style.cssText = 'display:none;position:relative;margin-top:8px;width:470px;min-width:310px;max-width:94vw;' +
            'min-height:190px;max-height:86vh;' +
            'background:#ffffff;border:1px solid #cbd5e1;border-radius:12px;box-shadow:0 16px 44px rgba(15,23,42,.28);' +
            'overflow:hidden;flex-direction:column;';

        try {
            const savedSize = JSON.parse(localStorage.getItem(SIZE_KEY) || 'null');
            if (savedSize) {
                if (typeof savedSize.width === 'number' && savedSize.width >= 310) {
                    panel.style.width = Math.min(Math.round(window.innerWidth * 0.94), savedSize.width) + 'px';
                }
                if (typeof savedSize.height === 'number' && savedSize.height >= 190) {
                    panel.style.height = Math.min(Math.round(window.innerHeight * 0.86), savedSize.height) + 'px';
                }
            }
        } catch (_) {}

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:8px 10px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;flex-wrap:wrap;gap:5px;';
        const inpBusca = document.createElement('input');
        inpBusca.type = 'search';
        inpBusca.placeholder = 'Buscar ação...';
        inpBusca.title = 'Buscar ação (Enter executa a 1ª)';
        inpBusca.style.cssText = 'flex:1;min-width:95px;max-width:175px;padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;outline:none;';

        const btnModulos = document.createElement('button');
        btnModulos.id = 'pjeactions-btn-modulos';
        btnModulos.type = 'button';
        btnModulos.textContent = '🧩 Módulos';
        btnModulos.title = 'Carregar PJeTools, HCalc e Probe (empilhados sem sobreposição)';
        btnModulos.style.cssText = 'padding:5px 8px;border:1px solid #c7d2fe;border-radius:6px;background:#eef2ff;color:#3730a3;' +
            'font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;';

        const btnNovoTop = document.createElement('button');
        btnNovoTop.type = 'button';
        btnNovoTop.textContent = '➕ Novo';
        btnNovoTop.title = 'Criar novo botão na categoria atual';
        btnNovoTop.style.cssText = 'padding:5px 8px;border:none;border-radius:6px;background:#15803d;color:#fff;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap;';

        const btnTodos = document.createElement('button');
        btnTodos.type = 'button';
        btnTodos.textContent = 'Fase';
        btnTodos.title = 'Alternar entre ações da fase atual e todas as ações (inclusive ocultas)';
        btnTodos.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;font-size:11px;font-weight:600;cursor:pointer;white-space:nowrap;';

        const btnCfg = document.createElement('button');
        btnCfg.type = 'button';
        btnCfg.textContent = '⚙️';
        btnCfg.title = 'Gerenciar categorias, botões e importar/exportar JSON';
        btnCfg.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;font-size:12px;cursor:pointer;';

        const btnLimpar = document.createElement('button');
        btnLimpar.type = 'button';
        btnLimpar.textContent = '🧹 Limpar';
        btnLimpar.title = 'Apaga os rascunhos deste processo na timeline (órfãos ou vinculados) e os rascunhos locais do ato agrupado';
        btnLimpar.style.cssText = 'padding:5px 7px;border:1px solid #fecaca;border-radius:6px;background:#fff5f5;color:#b91c1c;' +
            'font-size:11px;font-weight:600;cursor:pointer;white-space:nowrap;';

        hdr.append(inpBusca, btnModulos, btnNovoTop, btnTodos, btnLimpar, btnCfg);

        const tabsBar = document.createElement('div');
        tabsBar.style.cssText = 'display:flex;border-bottom:1px solid #e2e8f0;background:#f1f5f9;padding:0 6px;gap:2px;overflow-x:auto;';

        const body = document.createElement('div');
        body.style.cssText = 'flex:1;min-height:0;padding:10px;overflow-y:auto;display:flex;flex-wrap:wrap;gap:6px;align-content:flex-start;';

        panel.append(hdr, tabsBar, body);

        // Alças de redimensionamento do dock (bordas direita, esquerda, inferior e cantos)
        const resizeHandles = [
            { dir: 'e', css: 'position:absolute;top:6px;right:0;bottom:10px;width:6px;cursor:ew-resize;z-index:5;' },
            { dir: 'w', css: 'position:absolute;top:6px;left:0;bottom:10px;width:6px;cursor:ew-resize;z-index:5;' },
            { dir: 's', css: 'position:absolute;left:10px;right:10px;bottom:0;height:6px;cursor:ns-resize;z-index:5;' },
            { dir: 'se', css: 'position:absolute;right:0;bottom:0;width:13px;height:13px;cursor:nwse-resize;z-index:6;background:linear-gradient(135deg,transparent 55%,#94a3b8 55%,#94a3b8 70%,transparent 70%,transparent 82%,#94a3b8 82%);border-bottom-right-radius:12px;opacity:.65;' },
            { dir: 'sw', css: 'position:absolute;left:0;bottom:0;width:12px;height:12px;cursor:nesw-resize;z-index:6;' },
        ];
        for (const rh of resizeHandles) {
            const h = document.createElement('div');
            h.style.cssText = rh.css;
            h.title = 'Arraste para redimensionar o painel';
            h.addEventListener('pointerdown', e => {
                if (e.button !== 0) return;
                e.preventDefault();
                e.stopPropagation();
                const startX = e.clientX;
                const startY = e.clientY;
                const pRect = panel.getBoundingClientRect();
                const rRect = root.getBoundingClientRect();
                const startW = pRect.width;
                const startH = pRect.height;
                const startLeft = rRect.left;
                const hasLeft = root.style.left && root.style.left !== 'auto';
                h.setPointerCapture(e.pointerId);

                const onMove = ev => {
                    const dx = ev.clientX - startX;
                    const dy = ev.clientY - startY;
                    const maxW = Math.round(window.innerWidth * 0.94);
                    const maxH = Math.round(window.innerHeight * 0.86);
                    if (rh.dir.includes('e')) {
                        const nw = Math.max(310, Math.min(maxW, Math.round(startW + dx)));
                        panel.style.width = nw + 'px';
                    }
                    if (rh.dir.includes('w')) {
                        const nw = Math.max(310, Math.min(maxW, Math.round(startW - dx)));
                        const deltaW = nw - startW;
                        panel.style.width = nw + 'px';
                        if (hasLeft) {
                            root.style.left = Math.max(8, Math.round(startLeft - deltaW)) + 'px';
                        }
                    }
                    if (rh.dir.includes('s')) {
                        const nh = Math.max(190, Math.min(maxH, Math.round(startH + dy)));
                        panel.style.height = nh + 'px';
                    }
                };
                const onUp = ev => {
                    h.removeEventListener('pointermove', onMove);
                    h.removeEventListener('pointerup', onUp);
                    h.removeEventListener('pointercancel', onUp);
                    try { h.releasePointerCapture(ev.pointerId); } catch (_) {}
                    const rFinal = panel.getBoundingClientRect();
                    try {
                        localStorage.setItem(SIZE_KEY, JSON.stringify({
                            width: Math.round(rFinal.width),
                            height: Math.round(rFinal.height),
                        }));
                        if (hasLeft && rh.dir.includes('w')) {
                            const rr = root.getBoundingClientRect();
                            localStorage.setItem(POS_KEY, JSON.stringify({ top: rr.top, left: rr.left }));
                        }
                    } catch (_) {}
                };
                h.addEventListener('pointermove', onMove);
                h.addEventListener('pointerup', onUp);
                h.addEventListener('pointercancel', onUp);
            });
            panel.appendChild(h);
        }

        root.append(fab, panel);
        document.body.appendChild(root);

        let dragging = false, moved = false, sx = 0, sy = 0, ox = 0, oy = 0;
        fab.addEventListener('pointerdown', e => {
            dragging = true; moved = false; sx = e.clientX; sy = e.clientY;
            const r = root.getBoundingClientRect(); ox = r.left; oy = r.top;
            fab.setPointerCapture(e.pointerId);
        });
        fab.addEventListener('pointermove', e => {
            if (!dragging) return;
            const dx = e.clientX - sx, dy = e.clientY - sy;
            if (Math.abs(dx) > 4 || Math.abs(dy) > 4) moved = true;
            if (!moved) return;
            root.style.right = 'auto';
            root.style.left = Math.max(8, Math.min(window.innerWidth - 120, ox + dx)) + 'px';
            root.style.top = Math.max(8, Math.min(window.innerHeight - 48, oy + dy)) + 'px';
        });
        fab.addEventListener('pointerup', e => {
            if (!dragging) return;
            dragging = false;
            try { fab.releasePointerCapture(e.pointerId); } catch (_) {}
            if (moved) {
                const r = root.getBoundingClientRect();
                localStorage.setItem(POS_KEY, JSON.stringify({ top: r.top, left: r.left }));
            }
        });

        fab.addEventListener('click', () => {
            if (moved) return;
            aberto = !aberto;
            panel.style.display = aberto ? 'flex' : 'none';
            if (aberto) {
                render();
                setTimeout(() => inpBusca.focus(), 50);
            }
        });

        // Recolhe o painel do Actions e posiciona o botão colado no topo à esquerda de um overlay lateral direito (ex.: HCalc)
        window.pjeActionsDockAcoplarOverlay = function (larguraOverlayPx = 440) {
            try {
                aberto = false;
                panel.style.display = 'none';
                const w = Number(larguraOverlayPx) > 0 ? Number(larguraOverlayPx) : 440;
                root.style.top = '8px';
                root.style.left = 'auto';
                root.style.right = (w + 8) + 'px';
            } catch (_) {}
        };

        const MODULOS_TAB_ID = '__modulos_integrados__';

        function _obterAcoesModulosIntegrados() {
            const toast = (msg, cor = '#0f172a', ms = 3200) => {
                if (typeof window.showToast === 'function') window.showToast(msg, cor, ms);
                else mostrarToast(msg, cor, ms);
            };
            const prepBase = () => {
                if (window.PjeActionsModulos && typeof window.PjeActionsModulos.garantirBasePjeTools === 'function') {
                    window.PjeActionsModulos.garantirBasePjeTools();
                }
            };
            return [
                {
                    secao: 'pjetools', id: 'mod_check', label: '🔎 Check', bg: '#007bff',
                    titulo: 'Relatório de Medidas (PJeTools)',
                    fn: () => { prepBase(); typeof window.executarCheck === 'function' ? window.executarCheck() : toast('Módulo Check não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_edital', label: '📣 Edital', bg: '#28a745',
                    titulo: 'Relatório de Editais (PJeTools)',
                    fn: () => { prepBase(); typeof window.executarEdital === 'function' ? window.executarEdital() : toast('Módulo Edital não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_simba', label: '⚖️ Simba', bg: '#ff9800',
                    titulo: 'Salvar dados e pesquisar Iniciada execução (PJeTools)',
                    fn: () => { prepBase(); typeof window.executarSimba === 'function' ? window.executarSimba() : toast('Módulo Simba não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_infojud', label: '🏛️ Infojud', bg: '#c62828',
                    titulo: 'Consultar Infojud das partes do processo (PJeTools)',
                    fn: () => { prepBase(); typeof window.executarInfojudDetalhe === 'function' ? window.executarInfojudDetalhe() : toast('Módulo Infojud não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_sisb_extrair', label: '💸 Sisb: Extrair', bg: '#1e88e5',
                    titulo: 'Extrair resultado Sisbajud do PDF ativo',
                    fn: () => { prepBase(); typeof window.executarSisbajudPJe === 'function' ? window.executarSisbajudPJe() : toast('Módulo Sisbajud não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_sisb_minuta', label: '💸 Sisb: Minuta', bg: '#1976d2',
                    titulo: 'Extrair e completar dados do processo para Teimosinha e Endereço',
                    fn: () => { prepBase(); (window.PjeSisbajudAuto && typeof window.PjeSisbajudAuto.iniciarMinuta === 'function') ? window.PjeSisbajudAuto.iniciarMinuta() : toast('Módulo Sisbajud não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_sisb_series', label: '💸 Sisb: Séries', bg: '#1565c0',
                    titulo: 'Consultar séries da Teimosinha via API e copiar relatório',
                    fn: () => { prepBase(); (window.SisbSeries && typeof window.SisbSeries.consultar === 'function') ? window.SisbSeries.consultar() : toast('Módulo Séries não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_sisb_dados', label: '📋 Sisb: DADOS', bg: '#0284c7',
                    titulo: 'Requisição de Informações SISBAJUD (Endereços, Saldo, Agências/Contas) via API até protocolo',
                    fn: () => { prepBase(); (window.SisbRequisicaoDados && typeof window.SisbRequisicaoDados.abrirModal === 'function') ? window.SisbRequisicaoDados.abrirModal() : toast('Módulo SISBAJUD DADOS não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_debito', label: '💰 Débito', bg: '#17a2b8',
                    titulo: 'Registrar débito (PJeTools)',
                    fn: () => { prepBase(); (window.PjeRegistrarDebito && typeof window.PjeRegistrarDebito.executar === 'function') ? window.PjeRegistrarDebito.executar() : toast('Módulo Débito não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_alvara_elaborar', label: '⚖️ Alvará: Elaborar', bg: '#15803d',
                    titulo: 'Analisar decisão aberta e preparar alvará (SISCONDJ / SIF)',
                    fn: () => {
                        prepBase();
                        if (window.PjeAlvara && typeof window.PjeAlvara.abrir === 'function') {
                            window.PjeAlvara.abrir();
                        } else {
                            toast('Módulo Alvará não carregado', '#dc3545');
                        }
                    },
                },
                {
                    secao: 'pjetools', id: 'mod_saldo', label: '🏦 Saldo Alvará', bg: '#1a7f37',
                    titulo: 'Consultar saldo da conta judicial no Alvará e copiar resumo',
                    fn: (ev) => {
                        prepBase();
                        const b = ev && ev.currentTarget;
                        const api = window.Alv && window.Alv.siscondj;
                        if (!api || typeof api.copiarSaldoProcesso !== 'function') { toast('Módulo Alvará não carregado', '#dc3545'); return; }
                        const numProc = typeof api.numeroProcessoDaPagina === 'function' ? api.numeroProcessoDaPagina() : null;
                        if (!numProc) { toast('Número do processo não encontrado na página', '#dc3545'); return; }
                        const orig = b ? b.textContent : '';
                        if (b) { b.textContent = '⏳ Consultando'; b.disabled = true; }

                        // Ação longa (1 POST + 1 GET por conta + varredura de
                        // páginas de parcela): usa o mesmo card inferior de
                        // progresso da Triagem/DOM em vez de só trocar o texto
                        // do botão em silêncio.
                        const uiApi = window.PjeActionsUI;
                        const card = (uiApi && typeof uiApi.criarCardProgresso === 'function')
                            ? uiApi.criarCardProgresso('🏦 Saldo Alvará — ' + numProc, [
                                { id: 'sessao', label: 'Sessão do Alvará (SISCONDJ)' },
                                { id: 'contas', label: 'Buscar contas do processo' },
                                { id: 'saldos', label: 'Consultar saldo das contas' },
                                { id: 'parcelas', label: 'Discriminar depósitos (parcelas)' },
                                { id: 'copia', label: 'Copiar resumo para o editor' },
                            ])
                            : null;

                        // Avisos: sessão ativa/expirada do Alvará é o ponto que
                        // antes passava em branco na tela.
                        const onProgresso = (p) => {
                            if (!p) return;
                            if (p.etapa === 'sessao' && p.status === 'concluido') {
                                if (card) card.setSubtitulo('🔐 Sessão ativa do Alvará detectada — consultando com a sessão do navegador.');
                                toast('🔐 Sessão do Alvará ativa — usando a sessão do navegador', '#0ea5e9', 3000);
                            } else if (p.etapa === 'sessao' && p.status === 'erro') {
                                if (card) card.setSubtitulo('⚠️ Sessão do Alvará indisponível — autentique em alvaraeletronico.trt2.jus.br');
                            }
                            if (card) card.setEtapa(p.etapa, p.status, p.detalhe);
                        };

                        api.copiarSaldoProcesso(numProc, onProgresso)
                            .then(res => {
                                if (res && res.copiado) {
                                    if (b) b.textContent = '✅ Saldo copiado';
                                    if (card) card.finalizar(true, '✅ Saldo copiado — cole no editor com Ctrl+V.');
                                    toast('✅ Saldo do Alvará copiado para o clipboard', '#1a7f37', 4000);
                                    // Juntada SISCON via API nativa do PJeActions (botão
                                    // "Siscon" já existe em aaAnexar, modelo xsiscon).
                                    // Sem dependência da +PJe (maisPje/DOM).
                                    const pjeApiSiscon = window.PjeActionsApi;
                                    if (pjeApiSiscon && typeof pjeApiSiscon.executarPorNome === 'function') {
                                        pjeApiSiscon.executarPorNome('anexar', 'siscon', { silencioso: true })
                                            .then(r => {
                                                if (!r || !r.ok) {
                                                    toast('Saldo copiado, mas SISCON (API) não executou: '
                                                        + (r && r.erro ? r.erro : 'ação não encontrada'),
                                                        '#ff9800', 5000);
                                                }
                                            })
                                            .catch(err => console.warn('[Saldo] SISCON API:', err));
                                    } else {
                                        toast('PjeActionsApi não carregada — SISCON não acionado',
                                            '#ff9800', 4000);
                                    }
                                } else if (res && res.semSaldo) {
                                    if (b) b.textContent = 'Sem saldo';
                                    if (card) card.finalizar(true, 'ℹ️ Nenhuma conta com saldo disponível.', 5000);
                                    toast('ℹ️ Processo sem saldo disponível no Alvará', '#64748b', 4000);
                                    // Despacho Parcela via API nativa do PJeActions (botão
                                    // "Parcela" já existe em aaDespacho, modelo xsparcela).
                                    // Não usar maisPje.hover/clicar (DOM).
                                    const pjeApi = window.PjeActionsApi;
                                    if (pjeApi && typeof pjeApi.executarPorNome === 'function') {
                                        pjeApi.executarPorNome('concluso', 'parcela', { silencioso: true })
                                            .then(r => {
                                                if (!r || !r.ok) {
                                                    toast('Sem saldo, mas despacho Parcela (API) não executou: '
                                                        + (r && r.erro ? r.erro : 'ação não encontrada'),
                                                        '#ff9800', 5000);
                                                }
                                            })
                                            .catch(err => console.warn('[Saldo] Parcela API:', err));
                                    } else {
                                        toast('PjeActionsApi não carregada — despacho Parcela não executado',
                                            '#ff9800', 4000);
                                    }
                                } else {
                                    if (b) b.textContent = 'Falha ao copiar';
                                    if (card) card.finalizar(false, '❌ Saldo lido, mas o resumo não foi copiado (clipboard bloqueado?).');
                                }
                            })
                            .catch(err => {
                                const msg = err && err.message ? err.message : String(err);
                                const expirada = !!err && err.codigo === 'SESSAO_EXPIRADA';
                                if (card) {
                                    card.finalizar(false, expirada
                                        ? '⚠️ Sessão do Alvará expirada — autentique em alvaraeletronico.trt2.jus.br e clique de novo.'
                                        : '❌ Saldo: ' + msg);
                                }
                                toast((expirada ? '⚠️ Sessão do Alvará expirada: ' : 'Saldo: ') + msg, '#dc3545', 6500);
                            })
                            .finally(() => { setTimeout(() => { if (b) { b.textContent = orig; b.disabled = false; } }, 2500); });
                    },
                },
                {
                    secao: 'pjetools', id: 'mod_argos_nova', label: '⚖️ Argos: Nova', bg: '#6f42c1',
                    titulo: 'Nova ordem de pesquisa no ARGOS (verifica Poupa antes)',
                    fn: () => { prepBase(); typeof window.executarArgos === 'function' ? window.executarArgos() : toast('Módulo Argos não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_argos_poupa', label: '⚖️ Argos: Poupa', bg: '#5a32a3',
                    titulo: 'Consultar pesquisas reaproveitáveis (Art. 131 CNC) e gerar PDFs',
                    fn: () => { prepBase(); typeof window.executarArgosPoupa === 'function' ? window.executarArgosPoupa() : toast('Módulo Argos Poupa não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_pdf', label: '📎 Ajustar PDF', bg: '#e67e22',
                    titulo: 'Comprimir/Dividir PDF para envio no PJe',
                    fn: () => { prepBase(); typeof window.executarAjustarPDF === 'function' ? window.executarAjustarPDF() : toast('Módulo PDF não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_aud_nova', label: '📅 Aud: Nova', bg: '#1565c0',
                    titulo: 'Agendar nova audiência',
                    fn: () => { prepBase(); (window.PjeMarcarAud && typeof window.PjeMarcarAud.executarNova === 'function') ? window.PjeMarcarAud.executarNova() : toast('Módulo Aud não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_aud_ata', label: '📅 Aud: Ata', bg: '#0d47a1',
                    titulo: 'Ata de audiência',
                    fn: () => { prepBase(); (window.PjeMarcarAud && typeof window.PjeMarcarAud.executarAta === 'function') ? window.PjeMarcarAud.executarAta() : toast('Módulo Aud não carregado', '#dc3545'); },
                },
                {
                    secao: 'pjetools', id: 'mod_cache', label: '🔄 Limpar Cache', bg: '#64748b',
                    titulo: 'Limpa o cache compartilhado da timeline (PJeActions + PJeTools)',
                    fn: () => {
                        try { if (typeof window.invalidarCacheTimeline === 'function') window.invalidarCacheTimeline(); } catch (_) {}
                        try { window.PjeActionsApi?.invalidarCacheTimeline?.(); } catch (_) {}
                        mostrarToast('🔄 Cache compartilhado da timeline limpo.', '#475569', 2200);
                    },
                },
                {
                    secao: 'hcalc', id: 'mod_hcalc', label: '🧮 Homologação de Cálculos', bg: '#00509e',
                    titulo: 'Lê a planilha ativa na tela via API e abre a homologação (ou dialog para carregar PDF)',
                    fn: () => {
                        if (typeof window.hcalcExecutarIntegrado === 'function') {
                            window.pjeActionsDockAcoplarOverlay?.(440);
                            window.hcalcExecutarIntegrado({ ocultarFlutuante: true });
                        } else if (typeof window.hcalcInitBotao === 'function') {
                            window.pjeActionsDockAcoplarOverlay?.(440);
                            window.hcalcInitBotao();
                            document.getElementById('btn-abrir-homologacao')?.click();
                        } else {
                            toast('Módulo HCalc não carregado', '#dc3545');
                        }
                    },
                },
                {
                    secao: 'probe', id: 'mod_probe', label: '● PJe Probe', bg: '#313244',
                    titulo: 'Disponibilizar o botão flutuante do PJe Probe (persistente entre páginas)',
                    fn: () => {
                        const jaDisponivel = !!(document.getElementById('pje-probe-btn') || document.querySelector('[data-pje-probe-ui="1"]'));
                        if (jaDisponivel) return;
                        if (typeof window.PjeProbeInit === 'function') {
                            window.PjeProbeInit();
                            if (grupoAtivoId === MODULOS_TAB_ID) render();
                        } else {
                            toast('Módulo Probe não carregado', '#dc3545');
                        }
                    },
                },
            ];
        }

        function atualizarEstadoBtnModulos() {
            const naAba = grupoAtivoId === MODULOS_TAB_ID && !filtroTexto;
            btnModulos.textContent = naAba ? '🧩 Módulos ●' : '🧩 Módulos';
            btnModulos.style.background = naAba ? '#dbeafe' : '#eef2ff';
            btnModulos.style.borderColor = naAba ? '#60a5fa' : '#c7d2fe';
            btnModulos.style.color = naAba ? '#1d4ed8' : '#3730a3';
        }
        atualizarEstadoBtnModulos();

        btnModulos.addEventListener('click', () => {
            if (grupoAtivoId === MODULOS_TAB_ID && !filtroTexto) {
                const primeiro = (fullCfg.grupos && fullCfg.grupos[0] && fullCfg.grupos[0].id) || 'despacho';
                grupoAtivoId = primeiro;
            } else {
                grupoAtivoId = MODULOS_TAB_ID;
                filtroTexto = '';
                inpBusca.value = '';
            }
            atualizarEstadoBtnModulos();
            render();
        });

        btnTodos.addEventListener('click', () => {
            mostrarTodos = !mostrarTodos;
            btnTodos.textContent = mostrarTodos ? 'Todos' : 'Fase';
            btnTodos.style.background = mostrarTodos ? '#dbeafe' : '#fff';
            render();
        });

        btnLimpar.addEventListener('click', async () => {
            if (executando) {
                mostrarToast('⏳ Aguarde a ação atual terminar...', '#b45309', 2000);
                return;
            }
            if (!confirm('Apagar TODOS os rascunhos deste processo?\n\nInclui documentos não assinados da timeline (órfãos ou vinculados) e o rascunho local do ato agrupado.')) return;
            executando = true;
            btnLimpar.disabled = true;
            try {
                mostrarToast('🧹 Limpando rascunhos...', '#b91c1c', 0);
                const res = await window.PjeActionsApi.limparRascunhosTimeline(idProc);
                const partes = [`${res.removidos} removido(s)`];
                if (res.rascunhosLocais) partes.push(`${res.rascunhosLocais} local(is)`);
                if (res.restantes.length) partes.push(`${res.restantes.length} restante(s)`);
                if (res.falhas.length) partes.push(`${res.falhas.length} falha(s): ${res.falhas[0].erro}`);
                mostrarToast(
                    (res.ok ? '✅ Rascunhos limpos: ' : '⚠️ Limpeza parcial: ') + partes.join(' · '),
                    res.ok ? '#15803d' : '#b45309',
                    7000
                );
                await window.PjeActionsApi.atualizarDomParcial(['timeline'], idProc);
            } catch (err) {
                console.error('[PjeActions] Erro ao limpar rascunhos:', err);
                mostrarToast('❌ Erro ao limpar rascunhos:\n' + err.message, '#b91c1c', 7000);
            } finally {
                executando = false;
                btnLimpar.disabled = false;
            }
        });

        btnNovoTop.addEventListener('click', () => {
            const grpIdx = Math.max(0, fullCfg.grupos.findIndex(g => g.id === grupoAtivoId));
            abrirModalGerenciador(
                () => fullCfg,
                novo => { fullCfg = novo; },
                novoGrpId => { if (novoGrpId) grupoAtivoId = novoGrpId; render(); },
                { grpIdx, itemIdx: 0, criarNovo: true }
            );
        });

        btnCfg.addEventListener('click', () => {
            const grpIdx = Math.max(0, fullCfg.grupos.findIndex(g => g.id === grupoAtivoId));
            abrirModalGerenciador(
                () => fullCfg,
                novo => { fullCfg = novo; },
                novoGrpId => { if (novoGrpId) grupoAtivoId = novoGrpId; render(); },
                { grpIdx, itemIdx: 0 }
            );
        });

        async function dispararAcao(item, opts = {}) {
            const ehCtrlCom = Boolean(opts && opts.ctrlComunicacao && (item.acaoTipo || '') === 'comunicacao');
            if (ehCtrlCom) {
                await abrirOuAdicionarCtrlComunicacao(item, fullCfg);
                return;
            }
            if (executando) {
                mostrarToast('⏳ Aguarde a ação atual terminar...', '#b45309', 2000);
                return;
            }
            executando = true;
            const logPassos = [];
            try {
                mostrarToast(`⚡ Executando ${item.nm_botao}...`, '#1d4ed8', 0);
                await window.PjeActionsApi.executarComVinculos(item.acaoTipo || 'despacho', item, fullCfg, ev => {
                    if (ev.fase === 'inicio') {
                        mostrarToast(`⚡ [${ev.idx}/${ev.total}] ${ev.passo.categoria}: ${ev.passo.cfg.nm_botao}...`, '#1d4ed8', 0);
                    } else if (ev.fase === 'ok') {
                        const extra = ev.res && ev.res.aviso ? ` (${ev.res.aviso})` : '';
                        logPassos.push(`[${ev.idx}/${ev.total}] ${ev.passo.cfg.nm_botao} ✓ ${(ev.ms / 1000).toFixed(2)}s${extra}`);
                    }
                });
                mostrarToast('✅ Concluído via API:\n' + logPassos.join('\n'), '#15803d', 5500);
            } catch (err) {
                if (err && err.cancelado) {
                    mostrarToast(`ℹ️ ${item.nm_botao}: cancelado.`, '#475569', 2500);
                } else {
                    console.error('[PjeActions] Erro:', err);
                    mostrarToast('❌ Erro em ' + item.nm_botao + ':\n' + err.message, '#b91c1c', 7000);
                }
            } finally {
                executando = false;
            }
        }

        function obterListaFiltrada() {
            const q = _norm(filtroTexto);
            const grupos = fullCfg.grupos || [];
            if (q) {
                const res = [];
                grupos.forEach((g, grpIdx) => {
                    (g.itens || []).forEach((item, itemIdx) => {
                        if (!_visivelNaFase(item, faseAtual, mostrarTodos)) return;
                        const alvo = _norm(`${item.nm_botao} ${item.acaoTipo || ''} ${item.descricao || ''} ${item.modelo || ''} ${item.observacao || ''} ${item.destino || ''} ${g.nome}`);
                        if (alvo.includes(q)) res.push({ grpIdx, itemIdx, item });
                    });
                });
                return res;
            }
            let grpIdx = grupos.findIndex(g => g.id === grupoAtivoId);
            if (grpIdx === -1) {
                grpIdx = 0;
                grupoAtivoId = grupos[0] ? grupos[0].id : '';
            }
            const g = grupos[grpIdx];
            const res = [];
            ((g && g.itens) || []).forEach((item, itemIdx) => {
                if (_visivelNaFase(item, faseAtual, mostrarTodos)) {
                    res.push({ grpIdx, itemIdx, item });
                }
            });
            return res;
        }

        function abrirModalMoverOuCopiar(nomeBotao, nomeGrupoDestino) {
            return new Promise(resolve => {
                const ID_MC = 'pjeactions-mover-copiar-modal';
                const prev = document.getElementById(ID_MC);
                if (prev) prev.remove();

                const ov = document.createElement('div');
                ov.id = ID_MC;
                ov.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.55);' +
                    'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';

                const box = document.createElement('div');
                box.style.cssText = 'width:380px;max-width:92vw;background:#fff;border-radius:12px;' +
                    'box-shadow:0 20px 50px rgba(0,0,0,.4);overflow:hidden;display:flex;flex-direction:column;';

                const h = document.createElement('div');
                h.style.cssText = 'padding:10px 14px;background:#0f172a;color:#fff;font:700 13px system-ui;';
                h.textContent = `📦 Soltar "${nomeBotao}" em "${nomeGrupoDestino}"`;

                const p = document.createElement('div');
                p.style.cssText = 'padding:14px 16px;font:12.5px/1.45 system-ui;color:#334155;';
                p.textContent = `Deseja mover o botão para o grupo "${nomeGrupoDestino}" ou criar uma cópia nele?`;

                const acoes = document.createElement('div');
                acoes.style.cssText = 'padding:10px 14px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:7px;flex-wrap:wrap;';

                const btnCanc = document.createElement('button');
                btnCanc.type = 'button';
                btnCanc.textContent = 'Cancelar';
                btnCanc.style.cssText = 'padding:7px 12px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';

                const btnCopiar = document.createElement('button');
                btnCopiar.type = 'button';
                btnCopiar.textContent = '📋 Criar cópia';
                btnCopiar.style.cssText = 'padding:7px 12px;border:none;border-radius:7px;background:#0284c7;color:#fff;font:700 12px system-ui;cursor:pointer;';

                const btnMover = document.createElement('button');
                btnMover.type = 'button';
                btnMover.textContent = '➡️ Mover';
                btnMover.style.cssText = 'padding:7px 14px;border:none;border-radius:7px;background:#15803d;color:#fff;font:700 12px system-ui;cursor:pointer;';

                function fechar(res) {
                    document.removeEventListener('keydown', onKey);
                    ov.remove();
                    resolve(res);
                }
                function onKey(e) { if (e.key === 'Escape') fechar(null); }
                document.addEventListener('keydown', onKey);
                btnCanc.onclick = () => fechar(null);
                btnMover.onclick = () => fechar('mover');
                btnCopiar.onclick = () => fechar('copiar');
                ov.addEventListener('click', e => { if (e.target === ov) fechar(null); });

                acoes.append(btnCanc, btnCopiar, btnMover);
                box.append(h, p, acoes);
                ov.appendChild(box);
                document.body.appendChild(ov);
                setTimeout(() => btnMover.focus(), 20);
            });
        }

        function renderAbaModulos() {
            if (window.PjeActionsModulos && typeof window.PjeActionsModulos.garantirBasePjeTools === 'function') {
                window.PjeActionsModulos.garantirBasePjeTools();
            }
            const acoes = _obterAcoesModulosIntegrados();
            const wrap = document.createElement('div');
            wrap.id = 'pjeactions-modulos-pane';
            wrap.style.cssText = 'width:100%;display:flex;flex-direction:column;gap:10px;';

            const mkSecao = (tituloTxt, extraRightEl) => {
                const card = document.createElement('div');
                card.style.cssText = 'border:1px solid #e2e8f0;border-radius:8px;padding:8px;background:#f8fafc;display:flex;flex-direction:column;gap:7px;';
                const top = document.createElement('div');
                top.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:6px;';
                const tit = document.createElement('div');
                tit.textContent = tituloTxt;
                tit.style.cssText = 'font:700 11.5px system-ui;color:#1e293b;';
                top.appendChild(tit);
                if (extraRightEl) top.appendChild(extraRightEl);
                const grid = document.createElement('div');
                grid.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;';
                card.append(top, grid);
                return { card, grid };
            };

            const mkBtnMod = (a) => {
                const b = document.createElement('button');
                b.type = 'button';
                b.dataset.pjeModId = a.id;
                b.textContent = a.label;
                b.title = a.titulo || a.label;
                b.style.cssText = `background:${a.bg};color:#fff;border:none;border-radius:6px;padding:6px 9px;` +
                    'font:600 11.5px/1.2 system-ui,sans-serif;cursor:pointer;box-shadow:0 1px 2px rgba(0,0,0,.18);';
                b.onclick = (ev) => a.fn(ev);
                return b;
            };

            // 1) PJeTools
            const btnFlut = document.createElement('button');
            btnFlut.type = 'button';
            btnFlut.textContent = '↗️ Flutuantes';
            btnFlut.title = 'Abrir também os botões/painel flutuantes clássicos no canto inferior direito';
            btnFlut.style.cssText = 'padding:2px 7px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;' +
                'color:#475569;font:600 10.5px system-ui;cursor:pointer;';
            btnFlut.onclick = () => {
                if (window.PjeActionsModulos && typeof window.PjeActionsModulos.carregarTodos === 'function') {
                    window.PjeActionsModulos.carregarTodos();
                    mostrarToast('🧩 Painéis flutuantes abertos no canto inferior direito.', '#166534', 2500);
                }
            };
            const secTools = mkSecao(`🛠️ PJeTools v${window.__pjeToolsVersion || '2.6.106'}`, btnFlut);
            acoes.filter(a => a.secao === 'pjetools').forEach(a => secTools.grid.appendChild(mkBtnMod(a)));

            // 2) HCalc
            const secHcalc = mkSecao('🧮 Homologação de Cálculos (HCalc)');
            acoes.filter(a => a.secao === 'hcalc').forEach(a => secHcalc.grid.appendChild(mkBtnMod(a)));

            // Linha rápida de UID + Limpar rascunho se existir
            const uidRow = document.createElement('div');
            uidRow.style.cssText = 'display:flex;gap:5px;align-items:center;width:100%;margin-top:2px;';
            const inpUid = document.createElement('input');
            inpUid.type = 'text';
            inpUid.placeholder = 'UID específico (opcional — vazio lê peça ativa)';
            inpUid.style.cssText = 'flex:1;min-width:120px;padding:4px 7px;border:1px solid #cbd5e1;border-radius:5px;font-size:11px;background:#fff;';
            const btnUidApi = document.createElement('button');
            btnUidApi.type = 'button';
            btnUidApi.textContent = 'API ⇒';
            btnUidApi.style.cssText = 'padding:4px 9px;border:none;border-radius:5px;background:#374151;color:#fff;font:600 11px system-ui;cursor:pointer;white-space:nowrap;';
            btnUidApi.onclick = async () => {
                const uid = inpUid.value.trim();
                if (!uid) {
                    acoes.find(a => a.id === 'mod_hcalc')?.fn();
                    return;
                }
                if (typeof window.carregarPlanilhaPorUidBotao !== 'function' && typeof window.hcalcInitBotao === 'function') {
                    window.hcalcInitBotao();
                    const w = document.getElementById('hcalc-floating-wrap');
                    if (w) w.style.display = 'none';
                }
                btnUidApi.disabled = true;
                btnUidApi.textContent = '⏳';
                window.pjeActionsDockAcoplarOverlay?.(440);
                window.hcalcMostrarProgresso?.(`Lendo planilha (Id ${uid}) via API...`, 30);
                try {
                    const dados = await window.carregarPlanilhaPorUidBotao(uid);
                    if (!dados || !dados.sucesso) throw new Error(dados && dados.erro ? dados.erro : 'Falha na extração');
                    window.hcalcState = window.hcalcState || {};
                    window.hcalcState.planilhaExtracaoData = dados;
                    window.hcalcState.planilhaCarregada = true;
                    inpUid.value = '';
                    window.hcalcExecutarIntegrado?.({ ocultarFlutuante: true });
                } catch (e) {
                    window.hcalcFecharProgresso?.();
                    mostrarToast('❌ HCalc API: ' + (e && e.message ? e.message : e), '#b91c1c', 4500);
                } finally {
                    btnUidApi.disabled = false;
                    btnUidApi.textContent = 'API ⇒';
                }
            };
            uidRow.append(inpUid, btnUidApi);
            if (idProc && localStorage.getItem(`hcalc-overlay-draft:${idProc}`)) {
                const btnClr = document.createElement('button');
                btnClr.type = 'button';
                btnClr.textContent = '🧹 Limpar';
                btnClr.title = 'Limpar rascunho salvo do HCalc para este processo';
                btnClr.style.cssText = 'padding:4px 8px;border:none;border-radius:5px;background:#ef4444;color:#fff;font:600 11px system-ui;cursor:pointer;';
                btnClr.onclick = () => {
                    if (!confirm('Limpar dados salvos do HCalc para este processo?')) return;
                    localStorage.removeItem(`hcalc-overlay-draft:${idProc}`);
                    if (window.hcalcState) window.hcalcState.planilhaCarregada = false;
                    mostrarToast('🧹 Rascunho do HCalc limpo.', '#475569', 2500);
                    render();
                };
                uidRow.appendChild(btnClr);
            }
            secHcalc.card.appendChild(uidRow);

            // 3) Robô PJe (acima do Probe)
            const btnCriarRegra = document.createElement('button');
            btnCriarRegra.id = 'pjeactions-robo-criar';
            btnCriarRegra.type = 'button';
            btnCriarRegra.textContent = '➕ Criar Regra';
            btnCriarRegra.title = 'Criar nova regra automática ao abrir processo';
            btnCriarRegra.style.cssText = 'padding:4px 9px;border:none;border-radius:6px;background:#1d4ed8;' +
                'color:#fff;font:700 11px system-ui;cursor:pointer;';
            btnCriarRegra.onclick = () => {
                if (window.PjeRobo && typeof window.PjeRobo.abrirModalRegra === 'function') {
                    window.PjeRobo.abrirModalRegra(null, () => render());
                } else {
                    mostrarToast('⚠️ Motor Robô PJe não carregado.', '#b45309', 3500);
                }
            };
            const wrapBtnsRobo = document.createElement('div');
            wrapBtnsRobo.style.cssText = 'display:flex;gap:5px;align-items:center;';
            wrapBtnsRobo.append(btnCriarRegra);
            const secRobo = mkSecao('🤖 Robô PJe', wrapBtnsRobo);
            secRobo.grid.style.cssText = 'display:flex;flex-direction:column;gap:5px;width:100%;';

            // Rotinas próprias do Robô PJe (logo abaixo do título, com toggle Ligado/Desligado)
            const mkToggleRotina = (idRot, icone, titulo, subtitulo, onRun, btnExtra) => {
                const ativo = Boolean(window.PjeRobo && typeof window.PjeRobo.isRotinaAtiva === 'function' && window.PjeRobo.isRotinaAtiva(idRot));
                const cardRot = document.createElement('div');
                cardRot.style.cssText = `display:flex;align-items:center;gap:7px;padding:6px 8px;border-radius:7px;` +
                    `background:${ativo ? '#f0fdf4' : '#f8fafc'};border:1px solid ${ativo ? '#86efac' : '#cbd5e1'};`;

                const btnToggle = document.createElement('button');
                btnToggle.type = 'button';
                btnToggle.title = ativo ? `Desligar rotina ${titulo} (ao abrir processo)` : `Ligar rotina ${titulo} (executa sozinha ao abrir processo)`;
                btnToggle.textContent = ativo ? 'ON' : 'OFF';
                btnToggle.style.cssText = `min-width:40px;padding:3px 7px;border:none;border-radius:999px;font:800 10px system-ui;cursor:pointer;` +
                    `background:${ativo ? '#16a34a' : '#94a3b8'};color:#fff;letter-spacing:.3px;`;
                btnToggle.onclick = async () => {
                    if (window.PjeRobo && typeof window.PjeRobo.setRotinaAtiva === 'function') {
                        const novoEstado = !ativo;
                        window.PjeRobo.setRotinaAtiva(idRot, novoEstado);
                        if (novoEstado && typeof window.PjeRobo.resetarExecucaoAuto === 'function') {
                            window.PjeRobo.resetarExecucaoAuto();
                        }
                        mostrarToast(`${icone} Rotina ${titulo} ${novoEstado ? 'LIGADA' : 'DESLIGADA'} ao abrir processos.`, novoEstado ? '#15803d' : '#475569', 2600);
                        render();
                    }
                };

                const infoRot = document.createElement('div');
                infoRot.style.cssText = 'flex:1;min-width:0;';
                const nmRot = document.createElement('div');
                nmRot.textContent = `${icone} ${titulo}`;
                nmRot.style.cssText = 'font:700 12px system-ui;color:#0f172a;';
                const subRot = document.createElement('div');
                subRot.textContent = subtitulo;
                subRot.style.cssText = 'font:10.5px system-ui;color:#64748b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                infoRot.append(nmRot, subRot);

                const btnRunRot = document.createElement('button');
                btnRunRot.type = 'button';
                btnRunRot.textContent = '▶';
                btnRunRot.title = `Executar rotina ${titulo} agora neste processo (funciona mesmo com toggle OFF)`;
                btnRunRot.style.cssText = 'padding:3px 7px;border:none;border-radius:5px;background:#15803d;color:#fff;font:700 11px system-ui;cursor:pointer;';
                btnRunRot.onclick = async () => {
                    btnRunRot.disabled = true;
                    try {
                        await onRun();
                    } catch (err) {
                        console.error(`[RoboPJe] Erro ao executar rotina ${titulo}:`, err);
                        mostrarToast(`⚠️ Erro na rotina ${titulo}: ${err && err.message ? err.message : String(err)}`, '#b91c1c', 5000);
                    } finally {
                        btnRunRot.disabled = false;
                    }
                };

                cardRot.append(btnToggle, infoRot, btnRunRot);
                if (btnExtra) cardRot.appendChild(btnExtra);
                return cardRot;
            };

            const regrasPetLista = (window.PjeRobo && typeof window.PjeRobo.carregarRegrasPeticao === 'function')
                ? window.PjeRobo.carregarRegrasPeticao()
                : [];
            const petAtivasQtd = regrasPetLista.filter(x => x && x.ativa !== false).length;

            const btnConfigPet = document.createElement('button');
            btnConfigPet.type = 'button';
            btnConfigPet.textContent = '⚙️';
            btnConfigPet.title = 'Gerenciar / editar / adicionar regras da Rotina Petição';
            btnConfigPet.style.cssText = 'padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;font:11px system-ui;cursor:pointer;';
            btnConfigPet.onclick = () => {
                if (window.PjeRobo && typeof window.PjeRobo.abrirModalGerenciarPeticao === 'function') {
                    window.PjeRobo.abrirModalGerenciarPeticao(() => render());
                }
            };

            const cardRotPet = mkToggleRotina(
                'peticao',
                '📄',
                'Petição',
                `${petAtivasQtd}/${regrasPetLista.length} regras ativas — lê última petição ao abrir`,
                async () => {
                    if (window.PjeRobo && typeof window.PjeRobo.executarRotinaPeticao === 'function') {
                        await window.PjeRobo.executarRotinaPeticao(null, { manual: true });
                    }
                },
                btnConfigPet
            );

            const regrasTodas = (window.PjeRobo && typeof window.PjeRobo.carregarRegras === 'function')
                ? window.PjeRobo.carregarRegras()
                : [];
            const _isRegTri = (reg) => (window.PjeRobo && typeof window.PjeRobo.ehRegraTriagem === 'function')
                ? window.PjeRobo.ehRegraTriagem(reg)
                : Boolean(reg && (/^triagem/i.test(String(reg.nome || '')) || /triagem/i.test(String(reg.id || ''))));
            const regrasTriagem = regrasTodas.filter(_isRegTri);
            const regrasRobo = regrasTodas.filter(r => !_isRegTri(r));
            const lblEt2 = Object.fromEntries(((window.PjeRobo && window.PjeRobo.OPCOES_ETAPA2) || []).map(o => [o.value, o.label]));

            const mkRowRegra = (reg) => {
                const row = document.createElement('div');
                row.style.cssText = 'display:flex;align-items:center;gap:6px;padding:5px 7px;background:#fff;border:1px solid #e2e8f0;border-radius:6px;';
                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.checked = reg.ativa !== false;
                cb.title = 'Ativar/desativar esta regra';
                cb.style.cssText = 'cursor:pointer;';
                cb.onchange = () => {
                    const todas = window.PjeRobo.carregarRegras();
                    const alvo = todas.find(x => x.id === reg.id);
                    if (alvo) {
                        alvo.ativa = cb.checked;
                        window.PjeRobo.salvarRegras(todas);
                    }
                };

                const info = document.createElement('div');
                info.style.cssText = 'flex:1;min-width:0;';
                const nm = document.createElement('div');
                nm.textContent = reg.nome || reg.id || 'Regra';
                nm.style.cssText = 'font:700 11.5px system-ui;color:#0f172a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                const sub = document.createElement('div');
                const et2Txt = lblEt2[reg.etapa2 && reg.etapa2.tipo] || 'Leitura';
                const acsTxt = (reg.acoes && reg.acoes.length) ? ` → ${reg.acoes.length} ação(ões)` : '';
                sub.textContent = (window.PjeRobo && typeof window.PjeRobo.descreverRegra === 'function')
                    ? window.PjeRobo.descreverRegra(reg)
                    : `Ao abrir → ${et2Txt}${acsTxt}`;
                sub.style.cssText = 'font:10.5px system-ui;color:#64748b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                info.append(nm, sub);

                const btnRun = document.createElement('button');
                btnRun.type = 'button';
                btnRun.textContent = '▶';
                btnRun.title = 'Executar esta regra agora neste processo';
                btnRun.style.cssText = 'padding:3px 7px;border:none;border-radius:5px;background:#15803d;color:#fff;font:700 11px system-ui;cursor:pointer;';
                btnRun.onclick = async () => {
                    btnRun.disabled = true;
                    try { await window.PjeRobo.executarRegra(reg, { manual: true }); }
                    finally { btnRun.disabled = false; }
                };

                const btnEd = document.createElement('button');
                btnEd.type = 'button';
                btnEd.textContent = '✏️';
                btnEd.title = 'Editar regra';
                btnEd.style.cssText = 'padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;font:11px system-ui;cursor:pointer;';
                btnEd.onclick = () => window.PjeRobo.abrirModalRegra(reg, () => render());

                const btnDel = document.createElement('button');
                btnDel.type = 'button';
                btnDel.textContent = '🗑️';
                btnDel.title = 'Excluir regra';
                btnDel.style.cssText = 'padding:3px 6px;border:1px solid #fecaca;border-radius:5px;background:#fff5f5;font:11px system-ui;cursor:pointer;';
                btnDel.onclick = () => {
                    if (!confirm(`Excluir a regra "${reg.nome}"?`)) return;
                    const todas = window.PjeRobo.carregarRegras().filter(x => x.id !== reg.id);
                    window.PjeRobo.salvarRegras(todas);
                    render();
                };

                row.append(cb, info, btnRun, btnEd, btnDel);
                return row;
            };

            const fluxosTriCfg = (window.PjeTriagem && typeof window.PjeTriagem.carregarConfigFluxos === 'function')
                ? window.PjeTriagem.carregarConfigFluxos()
                : [];
            const fluxosTriAtivos = fluxosTriCfg.filter(f => f && f.ativo !== false).length;

            const btnConfigTri = document.createElement('button');
            btnConfigTri.type = 'button';
            btnConfigTri.textContent = '⚙️';
            btnConfigTri.title = 'Configurar fluxos e estágios/ações da Rotina Triagem';
            btnConfigTri.style.cssText = 'padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;font:11px system-ui;cursor:pointer;';
            btnConfigTri.onclick = () => {
                if (window.PjeTriagem && typeof window.PjeTriagem.abrirModalConfig === 'function') {
                    window.PjeTriagem.abrirModalConfig(() => render());
                } else {
                    mostrarToast('⚠️ Módulo Triagem não carregado.', '#b45309', 3500);
                }
            };

            const cardRotTri = mkToggleRotina(
                'triagem',
                '🧭',
                'Triagem',
                `${fluxosTriAtivos}/${fluxosTriCfg.length || 11} fluxos ativos`,
                async () => {
                    if (window.PjeRobo && typeof window.PjeRobo.executarRotinaTriagem === 'function') {
                        await window.PjeRobo.executarRotinaTriagem(null, { manual: true });
                    }
                },
                btnConfigTri
            );

            const btnConfigDom = document.createElement('button');
            btnConfigDom.type = 'button';
            btnConfigDom.textContent = '⚙️';
            btnConfigDom.title = 'Configurar regras da Rotina Domicílio Eletrônico';
            btnConfigDom.style.cssText = 'padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;font:11px system-ui;cursor:pointer;';
            btnConfigDom.onclick = () => {
                if (window.PjeDom && typeof window.PjeDom.abrirModalConfig === 'function') {
                    window.PjeDom.abrirModalConfig(() => render());
                } else {
                    mostrarToast('⚠️ Módulo Domicílio Eletrônico não carregado.', '#b45309', 3500);
                }
            };

            const btnLoteDom = document.createElement('button');
            btnLoteDom.type = 'button';
            btnLoteDom.textContent = '📦';
            btnLoteDom.title = 'Executar em LOTE (Conhecimento + chips DOM) — Shift+clique = só simular';
            btnLoteDom.style.cssText = 'padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;font:11px system-ui;cursor:pointer;';
            btnLoteDom.onclick = async (ev) => {
                if (!window.PjeDom || typeof window.PjeDom.executarLote !== 'function') {
                    mostrarToast('⚠️ Módulo Domicílio Eletrônico não carregado.', '#b45309', 3500);
                    return;
                }
                const simular = Boolean(ev && ev.shiftKey);
                if (!simular && !confirm('Executar a rotina Domicílio Eletrônico em LOTE (todos os processos com chip DOM)?')) return;
                btnLoteDom.disabled = true;
                try {
                    await window.PjeDom.executarLote({
                        simular,
                        onProgresso: (p) => mostrarToast(`📮 DOM ${p.i}/${p.total}: ${p.proc.numero}`, '#1d4ed8', 1500),
                    });
                } catch (err) {
                    mostrarToast(`❌ DOM lote: ${err && err.message ? err.message : err}`, '#b91c1c', 6000);
                } finally {
                    btnLoteDom.disabled = false;
                }
            };

            const boxBtnsDom = document.createElement('div');
            boxBtnsDom.style.cssText = 'display:flex;gap:4px;';
            boxBtnsDom.append(btnLoteDom, btnConfigDom);

            const cardRotDom = mkToggleRotina(
                'dom',
                '📮',
                'Domicílio Eletrônico',
                'chips + comentário + lembrete + PEC AR (API)',
                async () => {
                    if (window.PjeRobo && typeof window.PjeRobo.executarRotinaDom === 'function') {
                        await window.PjeRobo.executarRotinaDom(null, { manual: true });
                    }
                },
                boxBtnsDom
            );

            secRobo.grid.append(cardRotPet, cardRotTri, cardRotDom);

            const sepExtras = document.createElement('div');
            sepExtras.textContent = 'Regras extras';
            sepExtras.style.cssText = 'font:700 10px system-ui;color:#64748b;text-transform:uppercase;letter-spacing:.4px;margin-top:4px;';
            secRobo.grid.appendChild(sepExtras);

            if (!regrasRobo.length) {
                const vazioRobo = document.createElement('div');
                vazioRobo.textContent = 'Nenhuma regra extra criada. Clique em "➕ Criar Regra" para automatizar ações ao abrir processos.';
                vazioRobo.style.cssText = 'font:11px system-ui;color:#64748b;';
                secRobo.grid.appendChild(vazioRobo);
            } else {
                regrasRobo.forEach(reg => secRobo.grid.appendChild(mkRowRegra(reg)));
            }

            // 4) PJe Probe
            const probeJaDisponivel = !!(document.getElementById('pje-probe-wrap') || document.getElementById('pje-probe-btn'));
            const secProbe = mkSecao('● PJe Probe v2.3');
            const probeAction = acoes.find(a => a.id === 'mod_probe');
            const bProbe = mkBtnMod({
                ...probeAction,
                label: probeJaDisponivel ? '✓ PJe Probe disponível' : '● Disponibilizar PJe Probe',
                bg: probeJaDisponivel ? '#475569' : '#313244',
            });
            secProbe.grid.appendChild(bProbe);
            if (!window.__pjeProbeUiListener) {
                window.__pjeProbeUiListener = true;
                window.addEventListener('pje-probe-state-change', () => {
                    if (grupoAtivoId === MODULOS_TAB_ID) render();
                });
            }

            wrap.append(secTools.card, secHcalc.card, secRobo.card, secProbe.card);
            body.appendChild(wrap);
        }

        function render() {
            const grupos = fullCfg.grupos || [];
            if (grupoAtivoId !== MODULOS_TAB_ID && !grupos.some(g => g.id === grupoAtivoId) && grupos.length) {
                grupoAtivoId = grupos[0].id;
            }
            atualizarEstadoBtnModulos();

            tabsBar.innerHTML = '';
            grupos.forEach((g, gIdx) => {
                const count = (g.itens || []).filter(i => _visivelNaFase(i, faseAtual, mostrarTodos)).length;
                const b = document.createElement('button');
                b.type = 'button';
                b.dataset.pjeTabGrpIdx = String(gIdx);
                b.textContent = `${g.nome} (${count})`;
                const active = !filtroTexto && g.id === grupoAtivoId;
                b.style.cssText = `padding:7px 8px;border:none;white-space:nowrap;background:${active ? '#fff' : 'transparent'};` +
                    `border-bottom:2px solid ${active ? '#1d4ed8' : 'transparent'};font-size:11px;` +
                    `font-weight:${active ? '700' : '500'};color:${active ? '#1d4ed8' : '#475569'};cursor:pointer;transition:background .1s,outline .1s;`;
                b.onclick = () => { grupoAtivoId = g.id; filtroTexto = ''; inpBusca.value = ''; render(); };
                tabsBar.appendChild(b);
            });

            // Aba fixa "🧩 Módulos"
            const bTabMod = document.createElement('button');
            bTabMod.id = 'pjeactions-tab-modulos';
            bTabMod.type = 'button';
            bTabMod.textContent = '🧩 Módulos';
            const modActive = !filtroTexto && grupoAtivoId === MODULOS_TAB_ID;
            bTabMod.style.cssText = `padding:7px 8px;border:none;white-space:nowrap;background:${modActive ? '#fff' : 'transparent'};` +
                `border-bottom:2px solid ${modActive ? '#4338ca' : 'transparent'};font-size:11px;` +
                `font-weight:${modActive ? '700' : '600'};color:${modActive ? '#4338ca' : '#4f46e5'};cursor:pointer;transition:background .1s;`;
            bTabMod.onclick = () => { grupoAtivoId = MODULOS_TAB_ID; filtroTexto = ''; inpBusca.value = ''; render(); };
            tabsBar.appendChild(bTabMod);

            body.innerHTML = '';

            if (!filtroTexto && grupoAtivoId === MODULOS_TAB_ID) {
                renderAbaModulos();
                return;
            }

            const lista = obterListaFiltrada();
            const qMod = _norm(filtroTexto);
            const modsFiltrados = qMod
                ? _obterAcoesModulosIntegrados().filter(a => _norm(`${a.label} ${a.titulo} ${a.secao}`).includes(qMod))
                : [];

            if (!lista.length && !modsFiltrados.length) {
                const vazio = document.createElement('div');
                vazio.textContent = 'Nenhuma ação encontrada para este filtro/fase.';
                vazio.style.cssText = 'color:#64748b;font-size:12px;padding:12px 4px;';
                body.appendChild(vazio);
                return;
            }

            if (modsFiltrados.length) {
                for (const a of modsFiltrados) {
                    const bm = document.createElement('button');
                    bm.type = 'button';
                    bm.dataset.pjeModId = a.id;
                    bm.textContent = a.label;
                    bm.title = `${a.titulo} [Módulo integrado]`;
                    bm.style.cssText = `background:${a.bg};color:#fff;border:none;border-radius:6px;padding:6px 10px;` +
                        'font:600 11.5px/1.2 system-ui,sans-serif;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,.18);';
                    bm.onclick = (ev) => a.fn(ev);
                    body.appendChild(bm);
                }
            }

            for (const { grpIdx, itemIdx, item } of lista) {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.dataset.pjeBtnGrpIdx = String(grpIdx);
                btn.dataset.pjeBtnItemIdx = String(itemIdx);
                const cor = item.cor || '#1e293b';
                const temVinculo = item.vinculo && _norm(item.vinculo) !== 'nenhum';
                const labelTxt = item.nm_botao + (temVinculo ? ' 🔗' : '');
                btn.title = _tooltip(item) + '\n(Segure e arraste para mover/reordenar · Botão direito para editar)';
                btn.style.cssText = `position:relative;overflow:hidden;user-select:none;background:${cor};color:${_corTexto(cor)};border:none;border-radius:6px;` +
                    `padding:6px 10px;font:600 11.5px/1.2 system-ui,sans-serif;cursor:pointer;` +
                    `box-shadow:0 1px 3px rgba(0,0,0,.18);transition:filter .12s,box-shadow .1s;`;

                const spLabel = document.createElement('span');
                spLabel.textContent = labelTxt;
                const ovMover = document.createElement('span');
                ovMover.textContent = 'Mover';
                ovMover.style.cssText = 'display:none;position:absolute;inset:0;background:rgba(15,23,42,.48);color:#fff;' +
                    'font:700 11px/1 system-ui;align-items:center;justify-content:center;letter-spacing:.3px;' +
                    'pointer-events:none;text-shadow:0 1px 2px rgba(0,0,0,.65);';
                btn.append(spLabel, ovMover);

                btn.onmouseenter = () => { btn.style.filter = 'brightness(1.1)'; };
                btn.onmouseleave = () => { btn.style.filter = ''; };

                // Clique rápido executa; segurar/arrastar com botão esquerdo move ou copia
                let dragAtivo = false;
                let arrastou = false;
                let holdTimer = null;
                let ghost = null;
                let lastTabEl = null;
                let lastBtnEl = null;
                let dropPosDepois = false;

                function limparHighlights() {
                    if (lastTabEl) {
                        lastTabEl.style.outline = '';
                        const idxT = Number(lastTabEl.dataset.pjeTabGrpIdx);
                        const gT = grupos[idxT];
                        const isAct = !filtroTexto && gT && gT.id === grupoAtivoId;
                        lastTabEl.style.background = isAct ? '#fff' : 'transparent';
                        lastTabEl = null;
                    }
                    if (lastBtnEl) {
                        lastBtnEl.style.boxShadow = '0 1px 3px rgba(0,0,0,.18)';
                        lastBtnEl = null;
                    }
                }

                btn.addEventListener('pointerdown', e => {
                    if (e.button !== 0) return;
                    const startX = e.clientX;
                    const startY = e.clientY;
                    dragAtivo = false;
                    arrastou = false;

                    const ativarModoMover = (evX, evY) => {
                        if (dragAtivo) return;
                        dragAtivo = true;
                        ovMover.style.display = 'flex';
                        btn.style.cursor = 'grabbing';
                        const rBtn = btn.getBoundingClientRect();
                        ghost = document.createElement('div');
                        ghost.style.cssText = `position:fixed;left:${evX + 10}px;top:${evY + 10}px;z-index:2147483647;pointer-events:none;` +
                            `background:${cor};color:${_corTexto(cor)};border-radius:6px;padding:6px 10px;` +
                            `font:600 11.5px/1.2 system-ui;box-shadow:0 10px 24px rgba(15,23,42,.35);opacity:.92;overflow:hidden;`;
                        const gLbl = document.createElement('span');
                        gLbl.textContent = labelTxt;
                        const gOv = document.createElement('span');
                        gOv.textContent = 'Mover';
                        gOv.style.cssText = 'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;' +
                            'background:rgba(15,23,42,.48);color:#fff;font:700 11px/1 system-ui;text-shadow:0 1px 2px rgba(0,0,0,.65);';
                        ghost.append(gLbl, gOv);
                        document.body.appendChild(ghost);

                        // Espaço visual real inserido ao lado do botão alvo durante o arraste
                        placeholder = document.createElement('div');
                        placeholder.dataset.pjePlaceholder = '1';
                        placeholder.style.cssText = `width:${Math.max(44, Math.round(rBtn.width))}px;height:${Math.max(26, Math.round(rBtn.height))}px;` +
                            'border:2px dashed #2563eb;border-radius:6px;background:rgba(37,99,235,.10);box-sizing:border-box;flex-shrink:0;';
                    };

                    let placeholder = null;
                    holdTimer = setTimeout(() => ativarModoMover(startX, startY), 220);

                    const onMove = ev => {
                        const dist = Math.hypot(ev.clientX - startX, ev.clientY - startY);
                        if (!dragAtivo && dist > 6) {
                            clearTimeout(holdTimer);
                            ativarModoMover(ev.clientX, ev.clientY);
                        }
                        if (!dragAtivo) return;
                        if (dist > 6) arrastou = true;
                        if (ghost) {
                            ghost.style.left = (ev.clientX + 12) + 'px';
                            ghost.style.top = (ev.clientY + 12) + 'px';
                        }

                        if (lastTabEl) {
                            lastTabEl.style.outline = '';
                            const idxT = Number(lastTabEl.dataset.pjeTabGrpIdx);
                            const gT = grupos[idxT];
                            const isAct = !filtroTexto && gT && gT.id === grupoAtivoId;
                            lastTabEl.style.background = isAct ? '#fff' : 'transparent';
                            lastTabEl = null;
                        }

                        const sob = document.elementsFromPoint(ev.clientX, ev.clientY);
                        const tabAlvo = sob.find(el => el && el.dataset && el.dataset.pjeTabGrpIdx !== undefined);
                        if (tabAlvo && Number(tabAlvo.dataset.pjeTabGrpIdx) !== grpIdx) {
                            lastTabEl = tabAlvo;
                            tabAlvo.style.outline = '2px solid #2563eb';
                            tabAlvo.style.background = '#dbeafe';
                            if (placeholder && placeholder.parentElement) placeholder.remove();
                            btn.style.display = '';
                            lastBtnEl = null;
                            return;
                        }

                        const btnAlvo = sob.find(el =>
                            el && el !== btn && el.dataset && el.dataset.pjeBtnItemIdx !== undefined &&
                            Number(el.dataset.pjeBtnGrpIdx) === grpIdx
                        );
                        if (btnAlvo && placeholder) {
                            const rAlvo = btnAlvo.getBoundingClientRect();
                            // Por padrão abre o espaço à direita; abre à esquerda se o cursor estiver mais à esquerda do botão alvo
                            const querEsquerda = ev.clientX < (rAlvo.left + rAlvo.width * 0.45);
                            dropPosDepois = !querEsquerda;
                            lastBtnEl = btnAlvo;
                            btn.style.display = 'none';
                            const refNode = dropPosDepois ? btnAlvo.nextSibling : btnAlvo;
                            if (placeholder.parentElement !== body || placeholder.nextSibling !== refNode) {
                                body.insertBefore(placeholder, refNode);
                            }
                        }
                    };

                    const onUp = async ev => {
                        clearTimeout(holdTimer);
                        window.removeEventListener('pointermove', onMove);
                        window.removeEventListener('pointerup', onUp);
                        window.removeEventListener('pointercancel', onUp);
                        ovMover.style.display = 'none';
                        btn.style.cursor = 'pointer';
                        btn.style.display = '';
                        if (ghost) { ghost.remove(); ghost = null; }
                        const placeholderAtivo = Boolean(placeholder && placeholder.parentElement === body);
                        if (placeholder) { placeholder.remove(); placeholder = null; }

                        const tabDrop = lastTabEl;
                        const btnDrop = lastBtnEl;
                        const depoisDrop = dropPosDepois;
                        limparHighlights();

                        if (!dragAtivo) {
                            return; // deixa o click normal executar a ação
                        }

                        if (tabDrop) {
                            const destGrpIdx = Number(tabDrop.dataset.pjeTabGrpIdx);
                            const destGrp = grupos[destGrpIdx];
                            if (destGrp && destGrpIdx !== grpIdx) {
                                const escolha = await abrirModalMoverOuCopiar(item.nm_botao, destGrp.nome);
                                if (escolha === 'mover') {
                                    const [removido] = grupos[grpIdx].itens.splice(itemIdx, 1);
                                    destGrp.itens.push(removido);
                                    fullCfg = window.PjeActionsConfig.save(fullCfg);
                                    mostrarToast(`➡️ "${item.nm_botao}" movido para "${destGrp.nome}".`, '#15803d', 3000);
                                    render();
                                } else if (escolha === 'copiar') {
                                    const copia = JSON.parse(JSON.stringify(item));
                                    destGrp.itens.push(copia);
                                    fullCfg = window.PjeActionsConfig.save(fullCfg);
                                    mostrarToast(`📋 Cópia de "${item.nm_botao}" criada em "${destGrp.nome}".`, '#0284c7', 3000);
                                    render();
                                }
                            }
                            return;
                        }

                        if (btnDrop && placeholderAtivo && arrastou) {
                            const alvoIdx = Number(btnDrop.dataset.pjeBtnItemIdx);
                            const arrItens = grupos[grpIdx].itens;
                            if (alvoIdx !== itemIdx && alvoIdx >= 0 && alvoIdx < arrItens.length) {
                                const [movido] = arrItens.splice(itemIdx, 1);
                                let posDestino = alvoIdx;
                                if (itemIdx < alvoIdx) posDestino--;
                                if (depoisDrop) posDestino++;
                                posDestino = Math.max(0, Math.min(arrItens.length, posDestino));
                                arrItens.splice(posDestino, 0, movido);
                                fullCfg = window.PjeActionsConfig.save(fullCfg);
                                render();
                            }
                        }
                    };

                    window.addEventListener('pointermove', onMove);
                    window.addEventListener('pointerup', onUp);
                    window.addEventListener('pointercancel', onUp);
                });

                btn.onclick = (e) => {
                    if (dragAtivo || arrastou) {
                        dragAtivo = false;
                        arrastou = false;
                        return;
                    }
                    const isCtrl = Boolean(e && (e.ctrlKey || e.metaKey));
                    const temDialogComAberta = Boolean(document.getElementById('pjeactions-ctrl-comunicacao-modal'));
                    if ((isCtrl || temDialogComAberta) && (item.acaoTipo || '') === 'comunicacao') {
                        dispararAcao(item, { ctrlComunicacao: true });
                        return;
                    }
                    dispararAcao(item);
                };
                btn.oncontextmenu = e => {
                    e.preventDefault();
                    abrirModalBotaoIndividual(
                        () => fullCfg,
                        novo => { fullCfg = novo; },
                        novoGrpId => { if (novoGrpId) grupoAtivoId = novoGrpId; render(); },
                        grpIdx,
                        itemIdx
                    );
                };
                body.appendChild(btn);
            }
        }

        inpBusca.addEventListener('input', () => {
            filtroTexto = inpBusca.value;
            render();
        });
        inpBusca.addEventListener('keydown', e => {
            if (e.key === 'Enter') {
                const lista = obterListaFiltrada();
                if (lista.length) dispararAcao(lista[0].item);
            } else if (e.key === 'Escape') {
                aberto = false;
                panel.style.display = 'none';
            }
        });
    }

    // ═══════════════════════════════════════════════════════════════════════
    // ═══════════════════════════════════════════════════════════════════════
    // DIALOG ÚNICA CTRL+CLIQUE — Escolher Destinatário - Comunicação
    // Não bloqueia o painel; clicar em outra comunicação adiciona-a como opção
    // em um dropdown na coluna "Ação" (entre Partes e Cópias) para cada parte.
    // ═══════════════════════════════════════════════════════════════════════
    let _ctrlComState = null;

    function _acaoEhNotifOuIntim(acao) {
        const tp = _norm((acao && (acao.tipo || acao.subtipo || acao.nm_botao)) || '');
        return tp.includes('notifica') || tp.includes('intima');
    }

    function _acaoForcaCorreios(acao) {
        const nm = _norm((acao && acao.nm_botao) || '');
        const mod = _norm((acao && acao.modelo) || '');
        const desc = _norm((acao && acao.descricao) || '');
        return nm.includes('-ar') || mod.startsWith('ar-') || mod.startsWith('arv') ||
            nm === 'exeq' || mod === 'xsexeq' || desc.includes('correio') || desc.includes('pessoal');
    }

    async function abrirOuAdicionarCtrlComunicacao(item, fullCfg) {
        const ID_CTRL = 'pjeactions-ctrl-comunicacao-modal';
        const chaveAcao = a => `${a.nm_botao || ''}|${a.modelo || ''}|${a.tipo || ''}|${a.subtipo || ''}`;

        // Se a dialog única já está aberta, apenas adiciona a nova ação e transforma em dropdown
        if (_ctrlComState && document.getElementById(ID_CTRL)) {
            const kNova = chaveAcao(item);
            let idxExist = _ctrlComState.acoes.findIndex(a => chaveAcao(a) === kNova);
            if (idxExist === -1) {
                _ctrlComState.acoes.push(item);
                idxExist = _ctrlComState.acoes.length - 1;
                mostrarToast(`➕ Ação "${item.nm_botao}" adicionada à dialog de Comunicação.`, '#0369a1', 2500);
            } else {
                mostrarToast(`ℹ️ Ação "${item.nm_botao}" já está disponível no dropdown.`, '#475569', 2000);
            }
            _ctrlComState.atualizarAcoes();
            return;
        }

        mostrarToast(`👥 Carregando partes para ${item.nm_botao}...`, '#0369a1', 0);
        let destLista = [];
        try {
            destLista = await window.PjeActionsApi.listarDestinatariosProcesso();
        } catch (err) {
            mostrarToast('❌ Erro ao carregar partes: ' + (err && err.message || err), '#b91c1c', 5000);
            return;
        }
        if (!destLista.length) {
            mostrarToast('⚠️ Nenhuma parte encontrada no processo.', '#b45309', 4000);
            return;
        }
        mostrarToast('', '#0369a1', 1);

        const acoes = [item];

        const overlay = document.createElement('div');
        overlay.id = ID_CTRL;
        overlay.setAttribute('data-pjeactions-escolher-dest', '1');
        overlay.style.cssText =
            'position:fixed;top:56px;left:36px;z-index:2147483645;' +
            'font-family:system-ui,-apple-system,sans-serif;pointer-events:auto;';

        const dlg = document.createElement('div');
        dlg.style.cssText =
            'width:880px;max-width:94vw;max-height:82vh;background:#fff;border-radius:12px;' +
            'border:1px solid #cbd5e1;box-shadow:0 20px 55px rgba(15,23,42,.38);display:flex;flex-direction:column;overflow:hidden;';

        const hdr = document.createElement('div');
        hdr.style.cssText =
            'padding:11px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;' +
            'justify-content:space-between;gap:8px;cursor:move;user-select:none;';
        const tit = document.createElement('div');
        tit.textContent = '👥 Escolher Destinatário - Comunicação';
        tit.style.cssText = 'font:700 13.5px system-ui;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
        hdr.append(tit, btnX);

        hdr.addEventListener('pointerdown', ev => {
            if (ev.target === btnX) return;
            const rect = overlay.getBoundingClientRect();
            const dx = ev.clientX - rect.left;
            const dy = ev.clientY - rect.top;
            const onMove = mv => {
                overlay.style.left = Math.max(4, mv.clientX - dx) + 'px';
                overlay.style.top = Math.max(4, mv.clientY - dy) + 'px';
            };
            const onUp = () => {
                window.removeEventListener('pointermove', onMove);
                window.removeEventListener('pointerup', onUp);
            };
            window.addEventListener('pointermove', onMove);
            window.addEventListener('pointerup', onUp);
        });

        const banner = document.createElement('div');
        banner.style.cssText =
            'padding:7px 14px;background:#eff6ff;border-bottom:1px solid #bfdbfe;' +
            'color:#1e40af;font:500 11.5px/1.35 system-ui;';

        const tools = document.createElement('div');
        tools.style.cssText = 'padding:8px 14px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;gap:8px;';
        const inpBuscaParte = document.createElement('input');
        inpBuscaParte.type = 'search';
        inpBuscaParte.placeholder = 'Filtrar parte por nome, CPF/CNPJ ou polo...';
        inpBuscaParte.style.cssText = 'flex:1;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;outline:none;';
        const lblTodos = document.createElement('label');
        lblTodos.style.cssText = 'display:inline-flex;align-items:center;gap:5px;font:600 11.5px system-ui;color:#334155;cursor:pointer;white-space:nowrap;';
        const cbTodos = document.createElement('input');
        cbTodos.type = 'checkbox';
        lblTodos.append(cbTodos, 'Todos');
        tools.append(inpBuscaParte, lblTodos);

        const wrap = document.createElement('div');
        wrap.style.cssText = 'flex:1;overflow-y:auto;';
        const tbl = document.createElement('table');
        tbl.style.cssText = 'width:100%;border-collapse:collapse;font:12px system-ui;color:#0f172a;';
        const thead = document.createElement('thead');
        thead.innerHTML =
            '<tr style="background:#f1f5f9;border-bottom:1px solid #e2e8f0;position:sticky;top:0;z-index:1;">' +
            '<th style="padding:8px 10px;width:36px;text-align:center;">Sel.</th>' +
            '<th style="padding:8px 8px;text-align:left;">Parte do processo</th>' +
            '<th style="padding:8px 8px;width:210px;text-align:center;">Ação</th>' +
            '<th style="padding:8px 6px;width:170px;text-align:center;">Meio</th>' +
            '<th style="padding:8px 10px;width:90px;text-align:center;">Cópias</th>' +
            '</tr>';
        const tbody = document.createElement('tbody');
        tbl.append(thead, tbody);
        wrap.appendChild(tbl);

        const BADGE_POLO = {
            A: { txt: 'Ativo', bg: '#dbeafe', fg: '#1d4ed8' },
            P: { txt: 'Passivo', bg: '#fee2e2', fg: '#b91c1c' },
            T: { txt: 'Terceiro', bg: '#fef3c7', fg: '#92400e' },
        };

        const estado = destLista.map(dest => {
            const temDom = Boolean(dest && (dest.domicilioEletronico === true || dest.ehDomicilioEletronico === true));
            const meioInit = (temDom && _acaoEhNotifOuIntim(acoes[0]))
                ? (_acaoForcaCorreios(acoes[0]) ? 'C' : 'G')
                : null;
            return { dest, checked: false, acaoIdx: 0, qtd: 1, temDom, meio: meioInit };
        });

        const ftr = document.createElement('div');
        ftr.style.cssText = 'padding:10px 14px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;align-items:center;justify-content:space-between;gap:8px;';
        const resumo = document.createElement('div');
        resumo.style.cssText = 'font:600 12px system-ui;color:#475569;';
        const btnsFtr = document.createElement('div');
        btnsFtr.style.cssText = 'display:flex;gap:8px;';
        const btnCanc = document.createElement('button');
        btnCanc.type = 'button';
        btnCanc.textContent = 'Cancelar';
        btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
        const btnConf = document.createElement('button');
        btnConf.type = 'button';
        btnConf.textContent = 'Confirmar';
        btnConf.style.cssText = 'padding:7px 16px;border:none;border-radius:7px;background:#1d4ed8;color:#fff;font:700 12px system-ui;cursor:pointer;';
        btnsFtr.append(btnCanc, btnConf);
        ftr.append(resumo, btnsFtr);

        const linhasDom = [];

        function atualizarResumo() {
            const sels = estado.filter(e => e.checked);
            const totalInt = sels.reduce((acc, e) => acc + Math.max(1, Number(e.qtd) || 1), 0);
            const acoesUsadas = new Set(sels.map(e => e.acaoIdx)).size;
            resumo.textContent = sels.length
                ? `${sels.length} parte(s) · ${totalInt} intimação(ões) · ${acoesUsadas} comunicação(ões)`
                : 'Nenhuma parte selecionada';
            btnConf.disabled = !sels.length;
            btnConf.style.opacity = sels.length ? '1' : '.5';
            const visiveis = linhasDom.filter(l => l.tr.style.display !== 'none');
            cbTodos.checked = visiveis.length > 0 && visiveis.every(l => l.st.checked);
        }

        function renderMeioCelula(tdMeio, st, idxRow, syncRow) {
            tdMeio.innerHTML = '';
            const acaoAtual = acoes[st.acaoIdx] || acoes[0];
            const permiteMeio = st.temDom && _acaoEhNotifOuIntim(acaoAtual);
            if (!permiteMeio) {
                st.meio = null;
                const sp = document.createElement('span');
                sp.textContent = st.temDom ? 'Padrão' : 'Correio / Padrão';
                sp.style.cssText = 'font:11px system-ui;color:#94a3b8;';
                tdMeio.appendChild(sp);
                return;
            }
            if (st.meio !== 'G' && st.meio !== 'C') {
                st.meio = _acaoForcaCorreios(acaoAtual) ? 'C' : 'G';
            }
            const grpName = `${ID_CTRL}-meio-${idxRow}`;
            const mkOpt = (val, lbl) => {
                const lb = document.createElement('label');
                lb.style.cssText = 'display:inline-flex;align-items:center;gap:3px;font:600 11px system-ui;color:#334155;cursor:pointer;margin:0 4px;';
                const rd = document.createElement('input');
                rd.type = 'radio';
                rd.name = grpName;
                rd.value = val;
                rd.checked = st.meio === val;
                rd.addEventListener('change', () => {
                    if (rd.checked) {
                        st.meio = val;
                        if (!st.checked) syncRow(true);
                    }
                });
                lb.append(rd, lbl);
                return lb;
            };
            tdMeio.append(mkOpt('G', 'Domicílio'), mkOpt('C', 'Correio'));
        }

        function renderAcaoCelula(tdAcao, tdMeio, st, idxRow, syncRow) {
            tdAcao.innerHTML = '';
            if (acoes.length <= 1) {
                const sp = document.createElement('span');
                sp.textContent = (acoes[0] && acoes[0].nm_botao) || 'Comunicação';
                sp.style.cssText =
                    'display:inline-block;padding:3px 9px;border-radius:6px;background:#f1f5f9;' +
                    'border:1px solid #cbd5e1;color:#0f172a;font:600 11.5px system-ui;';
                tdAcao.appendChild(sp);
            } else {
                const sel = document.createElement('select');
                sel.style.cssText =
                    'width:100%;max-width:200px;padding:4px 6px;border:1px solid #93c5fd;border-radius:6px;' +
                    'background:#fff;color:#0f172a;font:600 11.5px system-ui;cursor:pointer;';
                acoes.forEach((a, i) => {
                    const opt = document.createElement('option');
                    opt.value = String(i);
                    opt.textContent = a.nm_botao || `Comunicação ${i + 1}`;
                    if (i === st.acaoIdx) opt.selected = true;
                    sel.appendChild(opt);
                });
                sel.addEventListener('change', () => {
                    st.acaoIdx = parseInt(sel.value, 10) || 0;
                    const acaoNova = acoes[st.acaoIdx] || acoes[0];
                    st.meio = (st.temDom && _acaoEhNotifOuIntim(acaoNova))
                        ? (_acaoForcaCorreios(acaoNova) ? 'C' : 'G')
                        : null;
                    renderMeioCelula(tdMeio, st, idxRow, syncRow);
                    if (!st.checked) syncRow(true);
                    else atualizarResumo();
                });
                tdAcao.appendChild(sel);
            }
            renderMeioCelula(tdMeio, st, idxRow, syncRow);
        }

        function atualizarBanner() {
            if (acoes.length <= 1) {
                banner.textContent =
                    'ℹ️ Painel livre: clique em outra ação de comunicação no painel para adicioná-la aqui — ' +
                    'a coluna "Ação" virará um dropdown para escolher qual comunicação enviar para cada parte.';
            } else {
                banner.textContent =
                    `ℹ️ ${acoes.length} comunicações carregadas (${acoes.map(a => a.nm_botao).join(' · ')}) — ` +
                    'escolha no dropdown qual ação enviar para cada parte; todas serão executadas ao confirmar.';
            }
        }

        estado.forEach((st, idxRow) => {
            const d = st.dest;
            const tr = document.createElement('tr');
            tr.style.cssText = 'border-bottom:1px solid #f1f5f9;';

            const tdCb = document.createElement('td');
            tdCb.style.cssText = 'padding:8px 10px;text-align:center;';
            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.checked = false;
            cb.style.cssText = 'width:15px;height:15px;cursor:pointer;';
            tdCb.appendChild(cb);

            const tdNome = document.createElement('td');
            tdNome.style.cssText = 'padding:8px 8px;cursor:pointer;';
            const poloKey = d._poloOrigem || 'P';
            const bp = BADGE_POLO[poloKey] || BADGE_POLO.P;
            const badge = document.createElement('span');
            badge.textContent = bp.txt;
            badge.style.cssText = `display:inline-block;padding:1px 6px;border-radius:999px;font:700 10px system-ui;margin-right:6px;background:${bp.bg};color:${bp.fg};`;
            const nomeEl = document.createElement('span');
            nomeEl.textContent = d.nome || '(sem nome)';
            nomeEl.style.cssText = 'font-weight:600;';
            tdNome.append(badge, nomeEl);
            if (d.documento) {
                const docEl = document.createElement('div');
                docEl.textContent = d.documento;
                docEl.style.cssText = 'font:11px system-ui;color:#64748b;margin-top:2px;';
                tdNome.appendChild(docEl);
            }

            const tdAcao = document.createElement('td');
            tdAcao.style.cssText = 'padding:8px 8px;text-align:center;';

            const tdMeio = document.createElement('td');
            tdMeio.style.cssText = 'padding:8px 6px;text-align:center;white-space:nowrap;';

            const tdQtd = document.createElement('td');
            tdQtd.style.cssText = 'padding:8px 10px;text-align:center;';
            const inpQtd = document.createElement('input');
            inpQtd.type = 'number';
            inpQtd.min = '1';
            inpQtd.max = '10';
            inpQtd.value = '1';
            inpQtd.style.cssText = 'width:54px;padding:4px 6px;border:1px solid #cbd5e1;border-radius:6px;font:600 12px system-ui;text-align:center;';
            tdQtd.appendChild(inpQtd);

            const syncRow = (forcarChecked) => {
                if (typeof forcarChecked === 'boolean') cb.checked = forcarChecked;
                st.checked = cb.checked;
                tr.style.background = st.checked ? '#eff6ff' : '';
                atualizarResumo();
            };

            cb.addEventListener('change', () => syncRow());
            tdNome.addEventListener('click', () => syncRow(!cb.checked));
            inpQtd.addEventListener('input', () => {
                st.qtd = Math.max(1, Math.min(10, parseInt(inpQtd.value, 10) || 1));
                if (!cb.checked) syncRow(true);
                else atualizarResumo();
            });

            renderAcaoCelula(tdAcao, tdMeio, st, idxRow, syncRow);

            tr.append(tdCb, tdNome, tdAcao, tdMeio, tdQtd);
            tbody.appendChild(tr);
            linhasDom.push({ tr, cb, st, tdAcao, tdMeio, idxRow, syncRow, textoBusca: _norm(`${d.nome || ''} ${d.documento || ''} ${bp.txt}`) });
        });

        function atualizarAcoes() {
            atualizarBanner();
            for (const l of linhasDom) {
                renderAcaoCelula(l.tdAcao, l.tdMeio, l.st, l.idxRow, l.syncRow);
            }
            atualizarResumo();
        }

        inpBuscaParte.addEventListener('input', () => {
            const q = _norm(inpBuscaParte.value);
            for (const l of linhasDom) {
                l.tr.style.display = (!q || l.textoBusca.includes(q)) ? '' : 'none';
            }
            atualizarResumo();
        });

        cbTodos.addEventListener('change', () => {
            const marcar = cbTodos.checked;
            for (const l of linhasDom) {
                if (l.tr.style.display === 'none') continue;
                l.syncRow(marcar);
            }
        });

        function fechar() {
            overlay.remove();
            _ctrlComState = null;
        }

        btnX.onclick = fechar;
        btnCanc.onclick = fechar;

        btnConf.onclick = async () => {
            const gruposPorAcao = new Map();
            for (const st of estado) {
                if (!st.checked) continue;
                if (!gruposPorAcao.has(st.acaoIdx)) gruposPorAcao.set(st.acaoIdx, []);
                gruposPorAcao.get(st.acaoIdx).push({
                    dest: st.dest,
                    qtd: Math.max(1, Math.min(10, Number(st.qtd) || 1)),
                    meio: st.meio || null,
                });
            }
            if (!gruposPorAcao.size) return;

            fechar();
            const entradas = Array.from(gruposPorAcao.entries());
            mostrarToast(`⚡ Executando ${entradas.length} comunicação(ões) via API...`, '#1d4ed8', 0);

            const logsOk = [];
            const erros = [];
            await Promise.all(entradas.map(async ([aIdx, sels]) => {
                const acaoBase = acoes[aIdx] || acoes[0];
                const cfgExec = Object.assign({}, acaoBase, { _destinatariosPreSelecionados: sels });
                try {
                    await window.PjeActionsApi.executarComVinculos('comunicacao', cfgExec, fullCfg, ev => {
                        if (ev.fase === 'ok') {
                            const extra = ev.res && ev.res.aviso ? ` (${ev.res.aviso})` : '';
                            logsOk.push(`${ev.passo.cfg.nm_botao} ✓ ${(ev.ms / 1000).toFixed(2)}s${extra}`);
                        }
                    });
                } catch (err) {
                    console.error('[PjeActions][CtrlCom] Erro em', acaoBase.nm_botao, err);
                    erros.push(`${acaoBase.nm_botao}: ${err && err.message || err}`);
                }
            }));

            if (erros.length && logsOk.length) {
                mostrarToast(`⚠️ Parcial:\n${logsOk.join('\n')}\n❌ ${erros.join('\n')}`, '#b45309', 7000);
            } else if (erros.length) {
                mostrarToast('❌ Erro:\n' + erros.join('\n'), '#b91c1c', 7000);
            } else {
                mostrarToast('✅ Concluído via API:\n' + logsOk.join('\n'), '#15803d', 5500);
            }
        };

        atualizarBanner();
        atualizarResumo();
        dlg.append(hdr, banner, tools, wrap, ftr);
        overlay.append(dlg);
        document.body.appendChild(overlay);
        _ctrlComState = { acoes, atualizarAcoes, fechar };
        setTimeout(() => inpBuscaParte.focus(), 30);
    }

    // ═══════════════════════════════════════════════════════════════════════
    // MODAL ESCOLHER DESTINATÁRIOS (Checkbox + Cópias + Correio/Domicílio)
    // Suporta modo não-bloqueante (Ctrl+Clique) com múltiplas diálogos simultâneas.
    // ═══════════════════════════════════════════════════════════════════════
    let _escolherDestSeq = 0;

    function abrirModalEscolherDestinatarios(destLista, tituloAcao, opcoes = {}) {
        return new Promise(resolve => {
            const naoBloqueante = Boolean(opcoes && opcoes.naoBloqueante);
            const permitirEscolhaMeio = Boolean(opcoes && opcoes.permitirEscolhaMeio);
            const forcarCorreiosPadrao = Boolean(opcoes && opcoes.forcarCorreiosPadrao);
            const ID_ESC = naoBloqueante
                ? `pjeactions-escolher-dest-modal-${++_escolherDestSeq}`
                : 'pjeactions-escolher-dest-modal';

            if (!naoBloqueante) {
                const prev = document.getElementById(ID_ESC);
                if (prev) prev.remove();
            }

            const abertasAntes = document.querySelectorAll('[data-pjeactions-escolher-dest="1"]').length;
            const offsetPx = (abertasAntes % 5) * 26;

            const overlay = document.createElement('div');
            overlay.id = ID_ESC;
            overlay.setAttribute('data-pjeactions-escolher-dest', '1');
            if (naoBloqueante) {
                overlay.style.cssText =
                    `position:fixed;top:${56 + offsetPx}px;left:${Math.max(16, 40 + offsetPx)}px;` +
                    'z-index:2147483645;font-family:system-ui,-apple-system,sans-serif;pointer-events:auto;';
            } else {
                overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:rgba(15,23,42,.58);' +
                    'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';
            }

            const dlg = document.createElement('div');
            const larguraDlg = permitirEscolhaMeio ? '760px' : '640px';
            dlg.style.cssText = `width:${larguraDlg};max-width:92vw;max-height:80vh;background:#fff;border-radius:12px;` +
                'border:1px solid #cbd5e1;box-shadow:0 20px 55px rgba(15,23,42,.38);display:flex;flex-direction:column;overflow:hidden;';

            const hdr = document.createElement('div');
            hdr.style.cssText = 'padding:11px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:8px;' +
                (naoBloqueante ? 'cursor:move;user-select:none;' : '');
            const tit = document.createElement('div');
            tit.textContent = `👥 Escolher destinatários — ${tituloAcao || 'Comunicação'}`;
            tit.style.cssText = 'font:700 13.5px system-ui;';
            const btnX = document.createElement('button');
            btnX.type = 'button';
            btnX.textContent = '✕';
            btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
            hdr.append(tit, btnX);

            if (naoBloqueante) {
                hdr.addEventListener('pointerdown', ev => {
                    if (ev.target === btnX) return;
                    const rect = overlay.getBoundingClientRect();
                    const dx = ev.clientX - rect.left;
                    const dy = ev.clientY - rect.top;
                    overlay.style.zIndex = String(2147483645 + (++_escolherDestSeq % 10));
                    const onMove = mv => {
                        overlay.style.left = Math.max(4, mv.clientX - dx) + 'px';
                        overlay.style.top = Math.max(4, mv.clientY - dy) + 'px';
                    };
                    const onUp = () => {
                        window.removeEventListener('pointermove', onMove);
                        window.removeEventListener('pointerup', onUp);
                    };
                    window.addEventListener('pointermove', onMove);
                    window.addEventListener('pointerup', onUp);
                });
            }

            let bannerMulti = null;
            if (naoBloqueante && abertasAntes === 0) {
                bannerMulti = document.createElement('div');
                bannerMulti.style.cssText =
                    'padding:7px 14px;background:#eff6ff;border-bottom:1px solid #bfdbfe;' +
                    'color:#1e40af;font:500 11.5px/1.35 system-ui;';
                bannerMulti.textContent =
                    'ℹ️ Painel livre: se outra ação de comunicação for clicada agora (Ctrl+Clique ou clique), ' +
                    'as duas comunicações serão executadas ao mesmo tempo, cada uma com suas seleções respectivas.';
            }

            const tools = document.createElement('div');
            tools.style.cssText = 'padding:8px 14px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;gap:8px;';
            const inpBuscaParte = document.createElement('input');
            inpBuscaParte.type = 'search';
            inpBuscaParte.placeholder = 'Filtrar parte por nome, CPF/CNPJ ou polo...';
            inpBuscaParte.style.cssText = 'flex:1;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;outline:none;';
            const lblTodos = document.createElement('label');
            lblTodos.style.cssText = 'display:inline-flex;align-items:center;gap:5px;font:600 11.5px system-ui;color:#334155;cursor:pointer;white-space:nowrap;';
            const cbTodos = document.createElement('input');
            cbTodos.type = 'checkbox';
            lblTodos.append(cbTodos, 'Todos');
            tools.append(inpBuscaParte, lblTodos);

            const wrap = document.createElement('div');
            wrap.style.cssText = 'flex:1;overflow-y:auto;';
            const tbl = document.createElement('table');
            tbl.style.cssText = 'width:100%;border-collapse:collapse;font:12px system-ui;color:#0f172a;';
            const thead = document.createElement('thead');
            thead.innerHTML =
                '<tr style="background:#f1f5f9;border-bottom:1px solid #e2e8f0;position:sticky;top:0;z-index:1;">' +
                '<th style="padding:8px 10px;width:36px;text-align:center;">Sel.</th>' +
                '<th style="padding:8px 8px;text-align:left;">Parte do processo</th>' +
                (permitirEscolhaMeio ? '<th style="padding:8px 8px;width:185px;text-align:center;">Meio de expedição</th>' : '') +
                '<th style="padding:8px 10px;width:130px;text-align:center;">Cópias</th>' +
                '</tr>';
            const tbody = document.createElement('tbody');
            tbl.append(thead, tbody);
            wrap.appendChild(tbl);

            const BADGE_POLO = {
                A: { txt: 'Ativo', bg: '#dbeafe', fg: '#1d4ed8' },
                P: { txt: 'Passivo', bg: '#fee2e2', fg: '#b91c1c' },
                T: { txt: 'Terceiro', bg: '#fef3c7', fg: '#92400e' },
            };

            const estado = (destLista || []).map(dest => {
                const temDom = Boolean(dest && (dest.domicilioEletronico === true || dest.ehDomicilioEletronico === true));
                const meioInicial = (permitirEscolhaMeio && temDom)
                    ? (forcarCorreiosPadrao ? 'C' : 'G')
                    : null;
                return { dest, checked: false, qtd: 1, temDom, meio: meioInicial };
            });
            const linhasDom = [];

            const ftr = document.createElement('div');
            ftr.style.cssText = 'padding:10px 14px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;align-items:center;justify-content:space-between;gap:8px;';
            const resumo = document.createElement('div');
            resumo.style.cssText = 'font:600 12px system-ui;color:#475569;';
            const btnsFtr = document.createElement('div');
            btnsFtr.style.cssText = 'display:flex;gap:8px;';
            const btnCanc = document.createElement('button');
            btnCanc.type = 'button';
            btnCanc.textContent = 'Cancelar';
            btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
            const btnConf = document.createElement('button');
            btnConf.type = 'button';
            btnConf.textContent = 'Confirmar';
            btnConf.style.cssText = 'padding:7px 16px;border:none;border-radius:7px;background:#1d4ed8;color:#fff;font:700 12px system-ui;cursor:pointer;';
            btnsFtr.append(btnCanc, btnConf);
            ftr.append(resumo, btnsFtr);

            function atualizarResumo() {
                const sels = estado.filter(e => e.checked);
                const totalInt = sels.reduce((acc, e) => acc + Math.max(1, Number(e.qtd) || 1), 0);
                resumo.textContent = sels.length
                    ? `${sels.length} parte(s) · ${totalInt} intimação(ões)`
                    : 'Nenhuma parte selecionada';
                btnConf.disabled = !sels.length;
                btnConf.style.opacity = sels.length ? '1' : '.5';
                const visiveis = linhasDom.filter(l => l.tr.style.display !== 'none');
                cbTodos.checked = visiveis.length > 0 && visiveis.every(l => l.st.checked);
            }

            estado.forEach((st, idxRow) => {
                const d = st.dest;
                const tr = document.createElement('tr');
                tr.style.cssText = 'border-bottom:1px solid #f1f5f9;';

                const tdCb = document.createElement('td');
                tdCb.style.cssText = 'padding:8px 10px;text-align:center;';
                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.checked = false;
                cb.style.cssText = 'width:15px;height:15px;cursor:pointer;';
                tdCb.appendChild(cb);

                const tdNome = document.createElement('td');
                tdNome.style.cssText = 'padding:8px 8px;cursor:pointer;';
                const poloKey = d._poloOrigem || 'P';
                const bp = BADGE_POLO[poloKey] || BADGE_POLO.P;
                const badge = document.createElement('span');
                badge.textContent = bp.txt;
                badge.style.cssText = `display:inline-block;padding:1px 6px;border-radius:999px;font:700 10px system-ui;margin-right:6px;background:${bp.bg};color:${bp.fg};`;
                const nomeEl = document.createElement('span');
                nomeEl.textContent = d.nome || '(sem nome)';
                nomeEl.style.cssText = 'font-weight:600;';
                tdNome.append(badge, nomeEl);
                if (d.documento) {
                    const docEl = document.createElement('div');
                    docEl.textContent = d.documento;
                    docEl.style.cssText = 'font:11px system-ui;color:#64748b;margin-top:2px;';
                    tdNome.appendChild(docEl);
                }

                let tdMeio = null;
                if (permitirEscolhaMeio) {
                    tdMeio = document.createElement('td');
                    tdMeio.style.cssText = 'padding:8px 6px;text-align:center;white-space:nowrap;';
                    if (st.temDom) {
                        const grpName = `${ID_ESC}-meio-${idxRow}`;
                        const mkOpt = (val, lbl) => {
                            const lb = document.createElement('label');
                            lb.style.cssText = 'display:inline-flex;align-items:center;gap:3px;font:600 11px system-ui;color:#334155;cursor:pointer;margin:0 4px;';
                            const rd = document.createElement('input');
                            rd.type = 'radio';
                            rd.name = grpName;
                            rd.value = val;
                            rd.checked = st.meio === val;
                            rd.addEventListener('change', () => {
                                if (rd.checked) {
                                    st.meio = val;
                                    if (!cb.checked) { cb.checked = true; syncRow(); }
                                }
                            });
                            lb.append(rd, lbl);
                            return lb;
                        };
                        tdMeio.append(mkOpt('G', 'Domicílio'), mkOpt('C', 'Correio'));
                    } else {
                        const sp = document.createElement('span');
                        sp.textContent = 'Correio / Padrão';
                        sp.style.cssText = 'font:11px system-ui;color:#94a3b8;';
                        tdMeio.appendChild(sp);
                    }
                }

                const tdQtd = document.createElement('td');
                tdQtd.style.cssText = 'padding:8px 10px;text-align:center;';
                const inpQtd = document.createElement('input');
                inpQtd.type = 'number';
                inpQtd.min = '1';
                inpQtd.max = '10';
                inpQtd.value = '1';
                inpQtd.style.cssText = 'width:58px;padding:4px 6px;border:1px solid #cbd5e1;border-radius:6px;font:600 12px system-ui;text-align:center;';
                tdQtd.appendChild(inpQtd);

                const syncRow = () => {
                    st.checked = cb.checked;
                    tr.style.background = st.checked ? '#eff6ff' : '';
                    atualizarResumo();
                };
                cb.addEventListener('change', syncRow);
                tdNome.addEventListener('click', () => { cb.checked = !cb.checked; syncRow(); });
                inpQtd.addEventListener('input', () => {
                    const v = Math.max(1, Math.min(10, parseInt(inpQtd.value, 10) || 1));
                    st.qtd = v;
                    if (!cb.checked) { cb.checked = true; syncRow(); }
                    else atualizarResumo();
                });

                tr.append(tdCb, tdNome);
                if (tdMeio) tr.appendChild(tdMeio);
                tr.appendChild(tdQtd);
                tbody.appendChild(tr);
                linhasDom.push({ tr, cb, st, textoBusca: _norm(`${d.nome || ''} ${d.documento || ''} ${bp.txt}`) });
            });

            inpBuscaParte.addEventListener('input', () => {
                const q = _norm(inpBuscaParte.value);
                for (const l of linhasDom) {
                    l.tr.style.display = (!q || l.textoBusca.includes(q)) ? '' : 'none';
                }
                atualizarResumo();
            });

            cbTodos.addEventListener('change', () => {
                const marcar = cbTodos.checked;
                for (const l of linhasDom) {
                    if (l.tr.style.display === 'none') continue;
                    l.cb.checked = marcar;
                    l.st.checked = marcar;
                    l.tr.style.background = marcar ? '#eff6ff' : '';
                }
                atualizarResumo();
            });

            function fechar(resultado) {
                document.removeEventListener('keydown', onKey);
                overlay.remove();
                resolve(resultado);
            }
            function onKey(e) {
                if (e.key === 'Escape' && !naoBloqueante) fechar(null);
            }
            document.addEventListener('keydown', onKey);
            btnX.onclick = () => fechar(null);
            btnCanc.onclick = () => fechar(null);
            if (!naoBloqueante) {
                overlay.addEventListener('click', e => { if (e.target === overlay) fechar(null); });
            }
            btnConf.onclick = () => {
                const sels = estado.filter(e => e.checked).map(e => ({
                    dest: e.dest,
                    qtd: Math.max(1, Math.min(10, Number(e.qtd) || 1)),
                    meio: e.meio || null,
                }));
                if (!sels.length) return;
                fechar(sels);
            };

            atualizarResumo();
            if (bannerMulti) dlg.append(hdr, bannerMulti, tools, wrap, ftr);
            else dlg.append(hdr, tools, wrap, ftr);
            overlay.append(dlg);
            document.body.appendChild(overlay);
            setTimeout(() => inpBuscaParte.focus(), 30);
        });
    }

    // ═══════════════════════════════════════════════════════════════════════
    // MODAL ESCOLHER MODO DO MODELO (Sem conclusão [padrão] vs Modelo completo)
    // ═══════════════════════════════════════════════════════════════════════
    function abrirModalEscolherModoModelo(tituloAcao) {
        return new Promise(resolve => {
            const ID_MOD = 'pjeactions-modo-modelo-modal';
            const prev = document.getElementById(ID_MOD);
            if (prev) prev.remove();

            const overlay = document.createElement('div');
            overlay.id = ID_MOD;
            overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:rgba(15,23,42,.58);' +
                'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';

            const dlg = document.createElement('div');
            dlg.style.cssText = 'width:430px;max-width:94vw;background:#fff;border-radius:12px;' +
                'box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;';

            const hdr = document.createElement('div');
            hdr.style.cssText = 'padding:11px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:8px;';
            const tit = document.createElement('div');
            tit.textContent = `📄 Inserção do modelo — ${tituloAcao || 'Ato Judicial'}`;
            tit.style.cssText = 'font:700 13px system-ui;';
            const btnX = document.createElement('button');
            btnX.type = 'button';
            btnX.textContent = '✕';
            btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
            hdr.append(tit, btnX);

            const body = document.createElement('div');
            body.style.cssText = 'padding:14px 16px;display:flex;flex-direction:column;gap:10px;font:12.5px system-ui;color:#0f172a;';

            let escolhido = 'sem_conclusao';
            const opcoes = [
                {
                    valor: 'sem_conclusao',
                    titulo: 'Sem conclusão (padrão)',
                    desc: 'Insere parcialmente apenas o trecho que vem após a linha "Vistos".',
                },
                {
                    valor: 'completo',
                    titulo: 'Modelo completo',
                    desc: 'Insere o modelo inteiro normalmente.',
                },
            ];

            const cards = [];
            for (const op of opcoes) {
                const lbl = document.createElement('label');
                lbl.style.cssText = 'display:flex;align-items:flex-start;gap:10px;padding:10px 12px;border-radius:8px;cursor:pointer;border:1.5px solid #cbd5e1;transition:border-color .12s,background .12s;';
                const rb = document.createElement('input');
                rb.type = 'radio';
                rb.name = 'pjeactions_modo_modelo';
                rb.value = op.valor;
                rb.checked = op.valor === escolhido;
                rb.style.cssText = 'margin-top:2px;cursor:pointer;';
                const txtBox = document.createElement('div');
                const tEl = document.createElement('div');
                tEl.textContent = op.titulo;
                tEl.style.cssText = 'font-weight:700;color:#0f172a;';
                const dEl = document.createElement('div');
                dEl.textContent = op.desc;
                dEl.style.cssText = 'font-size:11.5px;color:#475569;margin-top:2px;';
                txtBox.append(tEl, dEl);
                lbl.append(rb, txtBox);
                body.appendChild(lbl);
                cards.push({ lbl, rb, valor: op.valor });
            }

            function syncCards() {
                for (const c of cards) {
                    const ativo = c.rb.checked;
                    if (ativo) escolhido = c.valor;
                    c.lbl.style.borderColor = ativo ? '#1d4ed8' : '#cbd5e1';
                    c.lbl.style.background = ativo ? '#eff6ff' : '#fff';
                }
            }
            cards.forEach(c => c.rb.addEventListener('change', syncCards));
            syncCards();

            const ftr = document.createElement('div');
            ftr.style.cssText = 'padding:10px 14px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;';
            const btnCanc = document.createElement('button');
            btnCanc.type = 'button';
            btnCanc.textContent = 'Cancelar';
            btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
            const btnConf = document.createElement('button');
            btnConf.type = 'button';
            btnConf.textContent = 'Confirmar';
            btnConf.style.cssText = 'padding:7px 16px;border:none;border-radius:7px;background:#1d4ed8;color:#fff;font:700 12px system-ui;cursor:pointer;';
            ftr.append(btnCanc, btnConf);

            function fechar(res) {
                document.removeEventListener('keydown', onKey);
                overlay.remove();
                resolve(res);
            }
            function onKey(e) {
                if (e.key === 'Escape') fechar(null);
                else if (e.key === 'Enter') fechar(escolhido);
            }
            document.addEventListener('keydown', onKey);
            btnX.onclick = () => fechar(null);
            btnCanc.onclick = () => fechar(null);
            overlay.addEventListener('click', e => { if (e.target === overlay) fechar(null); });
            btnConf.onclick = () => fechar(escolhido);

            dlg.append(hdr, body, ftr);
            overlay.append(dlg);
            document.body.appendChild(overlay);
            setTimeout(() => btnConf.focus(), 30);
        });
    }

    window.PjeActionsUiEscolherDestinatarios = abrirModalEscolherDestinatarios;
    window.PjeActionsUiEscolherModoModelo = abrirModalEscolherModoModelo;
    function criarCardProgresso(titulo, etapasIniciais = []) {
        const CARD_ID = 'pjeactions-progresso-card';
        const antigo = document.getElementById(CARD_ID);
        if (antigo) antigo.remove();

        const card = document.createElement('div');
        card.id = CARD_ID;
        card.style.cssText =
            'position:fixed;bottom:16px;left:16px;z-index:2147483646;min-width:290px;max-width:430px;' +
            'background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:10px;' +
            'box-shadow:0 10px 28px rgba(0,0,0,.45);font:12px/1.4 system-ui,-apple-system,sans-serif;' +
            'overflow:hidden;';

        const hdr = document.createElement('div');
        hdr.style.cssText =
            'display:flex;align-items:center;justify-content:space-between;gap:8px;' +
            'padding:8px 11px;background:#1e293b;border-bottom:1px solid #334155;';
        const titEl = document.createElement('div');
        titEl.textContent = String(titulo || 'Executando rotina…');
        titEl.style.cssText = 'font-weight:700;font-size:12px;color:#f8fafc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.title = 'Fechar';
        btnX.style.cssText = 'background:transparent;border:none;color:#94a3b8;font:700 12px system-ui;cursor:pointer;padding:0 4px;';
        btnX.onclick = () => card.remove();
        hdr.append(titEl, btnX);

        const subEl = document.createElement('div');
        subEl.style.cssText = 'display:none;padding:5px 11px 0;font-size:11px;color:#93c5fd;';

        const listEl = document.createElement('div');
        listEl.style.cssText = 'padding:8px 11px;display:flex;flex-direction:column;gap:5px;';

        const ftrEl = document.createElement('div');
        ftrEl.style.cssText = 'display:none;padding:6px 11px;font-size:11px;font-weight:600;border-top:1px solid #334155;';

        card.append(hdr, subEl, listEl, ftrEl);
        (document.body || document.documentElement).appendChild(card);

        let etapas = [];
        let autoTimer = null;

        const ICONES = { pendente: '○', andamento: '⏳', concluido: '✅', pulado: '⏭️', erro: '❌' };
        const CORES = { pendente: '#94a3b8', andamento: '#60a5fa', concluido: '#4ade80', pulado: '#64748b', erro: '#f87171' };

        function renderEtapas() {
            listEl.innerHTML = '';
            for (const et of etapas) {
                const row = document.createElement('div');
                row.style.cssText = 'display:flex;align-items:flex-start;gap:7px;font-size:11.5px;';
                const ic = document.createElement('span');
                ic.textContent = ICONES[et.status] || '○';
                ic.style.cssText = 'flex-shrink:0;width:16px;text-align:center;';
                const txWrap = document.createElement('div');
                txWrap.style.cssText = 'flex:1;min-width:0;';
                const lb = document.createElement('span');
                lb.textContent = et.label;
                lb.style.cssText = `color:${CORES[et.status] || '#e2e8f0'};font-weight:${et.status === 'andamento' ? '700' : '500'};`;
                txWrap.appendChild(lb);
                if (et.detalhe) {
                    const det = document.createElement('div');
                    det.textContent = et.detalhe;
                    det.style.cssText = 'font-size:10.5px;color:#94a3b8;margin-top:1px;word-break:break-word;';
                    txWrap.appendChild(det);
                }
                row.append(ic, txWrap);
                listEl.appendChild(row);
            }
        }

        function setEtapas(novas) {
            etapas = (Array.isArray(novas) ? novas : []).map((e, i) => ({
                id: (typeof e === 'string' ? `et_${i}` : (e.id || `et_${i}`)),
                label: (typeof e === 'string' ? e : (e.label || String(e.id || i))),
                status: (typeof e === 'object' && e.status) ? e.status : 'pendente',
                detalhe: (typeof e === 'object' && e.detalhe) ? e.detalhe : '',
            }));
            renderEtapas();
        }

        function setEtapa(idOuIdx, status, detalhe) {
            const et = typeof idOuIdx === 'number'
                ? etapas[idOuIdx]
                : etapas.find(x => x.id === idOuIdx);
            if (!et) return;
            et.status = status || et.status;
            if (detalhe !== undefined) et.detalhe = String(detalhe || '');
            renderEtapas();
        }

        function addEtapa(id, label, status = 'pendente', detalhe = '') {
            const exist = etapas.find(x => x.id === id);
            if (exist) {
                exist.label = label || exist.label;
                exist.status = status;
                exist.detalhe = detalhe;
            } else {
                etapas.push({ id, label, status, detalhe });
            }
            renderEtapas();
        }

        function setSubtitulo(txt) {
            if (!txt) { subEl.style.display = 'none'; return; }
            subEl.textContent = String(txt);
            subEl.style.display = 'block';
        }

        function finalizar(ok, msg, autoFecharMs = 7000) {
            if (autoTimer) clearTimeout(autoTimer);
            ftrEl.style.display = 'block';
            ftrEl.style.background = ok ? '#052e16' : '#450a0a';
            ftrEl.style.color = ok ? '#86efac' : '#fca5a5';
            ftrEl.textContent = msg || (ok ? '✅ Fluxo concluído.' : '❌ Fluxo interrompido com erro.');
            if (ok && autoFecharMs > 0) {
                autoTimer = setTimeout(() => { if (card.parentNode) card.remove(); }, autoFecharMs);
            }
        }

        setEtapas(etapasIniciais);
        return { el: card, setEtapas, setEtapa, addEtapa, setSubtitulo, finalizar, fechar: () => card.remove() };
    }

    // =========================================================================
    // MODAL ANEXAR PDF DIRETO (Upload local -> Base64 -> API minuta/A)
    // =========================================================================
    function abrirModalAnexarPdf({ tituloAcao = 'Anexar PDF', tipo = 'Certidão', descricao = '', sigilo = 'não' } = {}) {
        return new Promise((resolve) => {
            const ID_MOD = 'pjeactions-anexar-pdf-modal';
            const prev = document.getElementById(ID_MOD);
            if (prev) prev.remove();

            let arquivoSelecionado = null;
            let encerrado = false;
            const concluir = (val) => {
                if (encerrado) return;
                encerrado = true;
                overlay.remove();
                document.removeEventListener('keydown', onKey);
                resolve(val);
            };
            const onKey = (ev) => { if (ev.key === 'Escape') concluir({ cancelado: true }); };
            document.addEventListener('keydown', onKey);

            const overlay = document.createElement('div');
            overlay.id = ID_MOD;
            overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483645;background:rgba(15,23,42,.62);backdrop-filter:blur(2px);display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';
            overlay.addEventListener('click', (e) => { if (e.target === overlay) concluir({ cancelado: true }); });

            const box = document.createElement('div');
            box.style.cssText = 'width:460px;max-width:96vw;background:#fff;border-radius:12px;box-shadow:0 20px 50px rgba(0,0,0,.35);overflow:hidden;border:1px solid #cbd5e1;';

            const hdr = document.createElement('div');
            hdr.style.cssText = 'background:#0f172a;color:#fff;padding:12px 16px;display:flex;align-items:center;justify-content:space-between;';
            const tit = document.createElement('div');
            tit.style.cssText = 'font-weight:700;font-size:13.5px;';
            tit.textContent = `📎 ${tituloAcao} — ${tipo}`;
            const btnX = document.createElement('button');
            btnX.type = 'button';
            btnX.textContent = '✕';
            btnX.style.cssText = 'background:transparent;border:none;color:#94a3b8;font-size:16px;cursor:pointer;padding:0 4px;';
            btnX.onclick = () => concluir({ cancelado: true });
            hdr.append(tit, btnX);

            const body = document.createElement('div');
            body.style.cssText = 'padding:14px 16px;display:flex;flex-direction:column;gap:12px;';

            const dropZone = document.createElement('label');
            dropZone.style.cssText = 'border:2px dashed #94a3b8;border-radius:10px;padding:18px 12px;text-align:center;cursor:pointer;background:#f8fafc;transition:all .15s;display:flex;flex-direction:column;align-items:center;gap:6px;';
            const inpFile = document.createElement('input');
            inpFile.type = 'file';
            inpFile.accept = 'application/pdf,.pdf';
            inpFile.style.display = 'none';
            const dzIcon = document.createElement('div');
            dzIcon.style.cssText = 'font-size:24px;';
            dzIcon.textContent = '📄';
            const dzTxt = document.createElement('div');
            dzTxt.style.cssText = 'font-size:12.5px;font-weight:600;color:#1e293b;';
            dzTxt.textContent = 'Clique para selecionar um arquivo PDF ou arraste aqui';
            const dzSub = document.createElement('div');
            dzSub.style.cssText = 'font-size:11px;color:#64748b;';
            dzSub.textContent = 'Formato aceito: .pdf';
            dropZone.append(inpFile, dzIcon, dzTxt, dzSub);

            const lblDesc = document.createElement('label');
            lblDesc.style.cssText = 'display:flex;flex-direction:column;gap:4px;font-size:11.5px;font-weight:600;color:#334155;';
            lblDesc.textContent = 'Descrição / Título no PJe';
            const inpDesc = document.createElement('input');
            inpDesc.type = 'text';
            const descLimpa = String(descricao || '').trim();
            inpDesc.value = descLimpa === '-' ? '' : descLimpa;
            inpDesc.placeholder = 'Ex.: Comprovante, Simba, Certidão (se vazio, usa o nome do PDF)';
            inpDesc.style.cssText = 'padding:7px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12.5px;color:#0f172a;';
            lblDesc.append(inpDesc);

            const lblSig = document.createElement('label');
            lblSig.style.cssText = 'display:flex;flex-direction:column;gap:4px;font-size:11.5px;font-weight:600;color:#334155;';
            lblSig.textContent = 'Sigilo / Visibilidade';
            const selSig = document.createElement('select');
            selSig.style.cssText = 'padding:7px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12.5px;color:#0f172a;background:#fff;';
            [
                { value: 'não', label: 'Não sigiloso' },
                { value: 'sim', label: 'Sigiloso (sem visibilidade extra)' },
                { value: 'sim[Polo Ativo]', label: 'Sigiloso + Visibilidade Polo Ativo' },
                { value: 'sim[Polo Passivo]', label: 'Sigiloso + Visibilidade Polo Passivo' },
            ].forEach(op => {
                const o = document.createElement('option');
                o.value = op.value;
                o.textContent = op.label;
                selSig.append(o);
            });
            const sigNorm = _norm(sigilo);
            if (sigNorm.includes('polo ativo')) selSig.value = 'sim[Polo Ativo]';
            else if (sigNorm.includes('polo passivo')) selSig.value = 'sim[Polo Passivo]';
            else if (sigNorm === 'sim' || sigNorm === 'true') selSig.value = 'sim';
            else selSig.value = 'não';
            lblSig.append(selSig);

            const errBox = document.createElement('div');
            errBox.style.cssText = 'display:none;color:#b91c1c;background:#fef2f2;border:1px solid #fecaca;border-radius:6px;padding:7px 10px;font-size:11.5px;';

            const aplicarArquivo = (file) => {
                if (!file) return;
                const ehPdfFile = /\.pdf$/i.test(file.name || '') || file.type === 'application/pdf';
                if (!ehPdfFile) {
                    errBox.textContent = 'Selecione um arquivo no formato PDF (.pdf).';
                    errBox.style.display = 'block';
                    return;
                }
                errBox.style.display = 'none';
                arquivoSelecionado = file;
                const kb = (file.size / 1024).toFixed(1);
                dzTxt.textContent = `✅ ${file.name}`;
                dzSub.textContent = `${kb} KB — clique para trocar`;
                dropZone.style.borderColor = '#16a34a';
                dropZone.style.background = '#f0fdf4';
                if (!inpDesc.value.trim()) {
                    inpDesc.value = file.name.replace(/\.pdf$/i, '').trim();
                }
                btnOk.disabled = false;
                btnOk.style.opacity = '1';
            };

            inpFile.addEventListener('change', () => {
                if (inpFile.files && inpFile.files[0]) aplicarArquivo(inpFile.files[0]);
            });
            dropZone.addEventListener('dragover', (e) => {
                e.preventDefault();
                dropZone.style.borderColor = '#2563eb';
                dropZone.style.background = '#eff6ff';
            });
            dropZone.addEventListener('dragleave', () => {
                dropZone.style.borderColor = arquivoSelecionado ? '#16a34a' : '#94a3b8';
                dropZone.style.background = arquivoSelecionado ? '#f0fdf4' : '#f8fafc';
            });
            dropZone.addEventListener('drop', (e) => {
                e.preventDefault();
                const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
                if (f) aplicarArquivo(f);
            });

            const ftr = document.createElement('div');
            ftr.style.cssText = 'padding:10px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;';
            const btnCancel = document.createElement('button');
            btnCancel.type = 'button';
            btnCancel.textContent = 'Cancelar';
            btnCancel.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#334155;font-size:12px;font-weight:600;cursor:pointer;';
            btnCancel.onclick = () => concluir({ cancelado: true });

            const btnOk = document.createElement('button');
            btnOk.type = 'button';
            btnOk.textContent = '📎 Anexar PDF via API';
            btnOk.disabled = true;
            btnOk.style.cssText = 'padding:7px 14px;border:none;border-radius:6px;background:#ea580c;color:#fff;font-size:12px;font-weight:700;cursor:pointer;opacity:.5;';
            btnOk.onclick = () => {
                if (!arquivoSelecionado) return;
                btnOk.disabled = true;
                btnOk.textContent = '⏳ Lendo PDF...';
                const reader = new FileReader();
                reader.onload = () => {
                    const res = String(reader.result || '');
                    const idx = res.indexOf(',');
                    concluir({
                        cancelado: false,
                        conteudoBase64: idx >= 0 ? res.slice(idx + 1) : res,
                        nomeArquivo: arquivoSelecionado.name || 'documento.pdf',
                        tamanho: Number(arquivoSelecionado.size || 0),
                        descricao: inpDesc.value.trim(),
                        sigilo: selSig.value,
                    });
                };
                reader.onerror = () => {
                    errBox.textContent = 'Erro ao ler o arquivo PDF selecionado.';
                    errBox.style.display = 'block';
                    btnOk.disabled = false;
                    btnOk.textContent = '📎 Anexar PDF via API';
                };
                reader.readAsDataURL(arquivoSelecionado);
            };
            ftr.append(btnCancel, btnOk);

            body.append(dropZone, lblDesc, lblSig, errBox);
            box.append(hdr, body, ftr);
            overlay.append(box);
            document.body.appendChild(overlay);
        });
    }

    window.PjeActionsUI = { montarDock, mostrarToast, criarCardProgresso, abrirModalEscolherDestinatarios, abrirModalEscolherModoModelo, abrirModalAnexarPdf };
})();
