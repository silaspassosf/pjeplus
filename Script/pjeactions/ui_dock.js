'use strict';
// Script/pjeactions/ui_dock.js — Dock visual + Importador de Backup +PJe + Editor Completo de Ações

(function () {
    const DOCK_ID = 'pjeactions-dock-root';
    const MODAL_ID = 'pjeactions-editor-modal';
    const TOAST_ID = 'pjeactions-toast';
    const POS_KEY = 'pjeactions_dock_pos_v1';

    const ABAS = [
        { id: 'despacho', label: 'Despacho', key: 'aaDespacho', vinculoPrefix: 'Despacho' },
        { id: 'autogigs', label: 'GIGS', key: 'aaAutogigs', vinculoPrefix: 'AutoGigs' },
        { id: 'anexar', label: 'Anexar', key: 'aaAnexar', vinculoPrefix: 'Anexar' },
        { id: 'comunicacao', label: 'PEC', key: 'aaComunicacao', vinculoPrefix: 'Comunicação' },
        { id: 'movimento', label: 'Mov.', key: 'aaMovimento', vinculoPrefix: 'Movimento' },
        { id: 'ferramentas', label: 'Ferram.', key: 'aaFerramentas', vinculoPrefix: 'Ferramentas' },
        { id: 'variados', label: 'Outros', key: 'aaVariados', vinculoPrefix: 'Variados' },
    ];

    const CAT_KEYS_BACKUP = ['aaDespacho', 'aaAutogigs', 'aaAnexar', 'aaComunicacao', 'aaMovimento'];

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
        const linhas = [item.nm_botao + ' (clique direito para editar)'];
        if (item.tipo) linhas.push(`Tipo: ${item.tipo}`);
        if (item.modelo) linhas.push(`Modelo: ${item.modelo}`);
        if (item.descricao) linhas.push(`Desc: ${item.descricao}`);
        if (item.observacao) linhas.push(`Obs: ${item.observacao}`);
        if (item.destino) linhas.push(`Destino: ${item.destino}`);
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

    function _novoItemPadrao(catKey) {
        switch (catKey) {
            case 'aaDespacho':
                return {
                    nm_botao: 'Nova Ação',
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
            case 'aaAutogigs':
                return {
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
            case 'aaAnexar':
                return {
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
            case 'aaComunicacao':
                return {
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
            case 'aaMovimento':
                return {
                    nm_botao: 'Novo Mov.',
                    destino: 'Aguardando Prazo',
                    chip: '',
                    responsavel: '',
                    cor: '#b22222',
                    vinculo: 'Nenhum',
                    visibilidade: 'sim',
                };
            default:
                return {
                    id: 'Atualizar Timeline',
                    nm_botao: 'Nova Utilidade',
                    cor: '#0284c7',
                };
        }
    }

    function _aplicarBackupSobrescrevendo(parsed) {
        if (!parsed || typeof parsed !== 'object') {
            throw new Error('JSON inválido: objeto esperado.');
        }
        const temAlguma = CAT_KEYS_BACKUP.some(k => Array.isArray(parsed[k]));
        if (!temAlguma) {
            throw new Error('Arquivo não parece ser um backup válido do +PJe (faltam chaves aaDespacho/aaAutogigs/aaAnexar/aaComunicacao/aaMovimento).');
        }
        const def = window.PjeActionsConfig.getDefault();
        const novo = {
            BackupDe: parsed.BackupDe || new Date().toLocaleDateString('pt-BR'),
            aaAnexar: Array.isArray(parsed.aaAnexar) ? parsed.aaAnexar : [],
            aaAutogigs: Array.isArray(parsed.aaAutogigs) ? parsed.aaAutogigs : [],
            aaComunicacao: Array.isArray(parsed.aaComunicacao) ? parsed.aaComunicacao : [],
            aaDespacho: Array.isArray(parsed.aaDespacho) ? parsed.aaDespacho : [],
            aaMovimento: Array.isArray(parsed.aaMovimento) ? parsed.aaMovimento : [],
            aaFerramentas: Array.isArray(parsed.aaFerramentas) && parsed.aaFerramentas.length ? parsed.aaFerramentas : def.aaFerramentas,
            aaVariados: Array.isArray(parsed.aaVariados) && parsed.aaVariados.length ? parsed.aaVariados : def.aaVariados,
        };
        window.PjeActionsConfig.save(novo);
        return window.PjeActionsConfig.load();
    }

    // ═══════════════════════════════════════════════════════════════════════
    // MODAL GERENCIADOR + EDITOR COMPLETO DE AÇÕES
    // ═══════════════════════════════════════════════════════════════════════
    function abrirModalEditor(getCfg, setCfg, onSaved, focoInicial) {
        const antigo = document.getElementById(MODAL_ID);
        if (antigo) antigo.remove();

        let cfgWork = JSON.parse(JSON.stringify(getCfg()));
        let catKey = (focoInicial && focoInicial.catKey) || 'aaDespacho';
        let selIdx = (focoInicial && typeof focoInicial.idx === 'number') ? focoInicial.idx : 0;
        let buscaLista = '';

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483645;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,sans-serif;padding:16px;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:980px;max-width:96vw;height:84vh;max-height:760px;background:#fff;' +
            'border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;';

        // ── Topbar (título + Backup +PJe + Fechar)
        const topbar = document.createElement('div');
        topbar.style.cssText = 'padding:10px 14px;background:#0f172a;color:#fff;display:flex;align-items:center;gap:8px;flex-wrap:wrap;';

        const titulo = document.createElement('div');
        titulo.textContent = '⚙️ PJeActions — Gerenciador & Editor Completo';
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
            b.style.cssText = `background:${bg};color:#fff;border:none;border-radius:6px;padding:6px 10px;` +
                'font:600 11.5px/1 system-ui,sans-serif;cursor:pointer;';
            return b;
        }

        const btnImportFile = mkTopBtn('📂 Importar Backup +PJe (.json)', '#2563eb', 'Carrega arquivo .json de backup do +PJe e sobrescreve todas as ações');
        const btnPasteJson = mkTopBtn('📋 Colar JSON', '#334155', 'Colar conteúdo JSON de backup do +PJe');
        const btnExportJson = mkTopBtn('💾 Exportar (.json)', '#0f766e', 'Baixa o catálogo atual no formato de backup do +PJe');
        const btnReset = mkTopBtn('↺ Padrão', '#b91c1c', 'Restaura a configuração padrão embutida');
        const btnClose = mkTopBtn('✕ Fechar', '#475569', 'Fechar editor');

        topbar.append(titulo, fileInput, btnImportFile, btnPasteJson, btnExportJson, btnReset, btnClose);

        // ── Barra de categorias
        const catBar = document.createElement('div');
        catBar.style.cssText = 'display:flex;background:#f1f5f9;border-bottom:1px solid #cbd5e1;padding:0 10px;gap:4px;';

        // ── Corpo 2 colunas
        const main = document.createElement('div');
        main.style.cssText = 'flex:1;display:flex;min-height:0;overflow:hidden;';

        // Coluna esquerda: lista de ações
        const colLeft = document.createElement('div');
        colLeft.style.cssText = 'width:290px;min-width:240px;border-right:1px solid #e2e8f0;display:flex;flex-direction:column;background:#f8fafc;';

        const leftTools = document.createElement('div');
        leftTools.style.cssText = 'padding:8px;border-bottom:1px solid #e2e8f0;display:flex;gap:5px;';
        const inpFiltro = document.createElement('input');
        inpFiltro.type = 'search';
        inpFiltro.placeholder = 'Filtrar nesta aba...';
        inpFiltro.style.cssText = 'flex:1;padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;';
        const btnNova = document.createElement('button');
        btnNova.type = 'button';
        btnNova.textContent = '➕ Nova';
        btnNova.style.cssText = 'background:#15803d;color:#fff;border:none;border-radius:6px;padding:5px 9px;font:600 11.5px system-ui;cursor:pointer;';
        leftTools.append(inpFiltro, btnNova);

        const listBox = document.createElement('div');
        listBox.style.cssText = 'flex:1;overflow-y:auto;padding:6px;display:flex;flex-direction:column;gap:4px;';
        colLeft.append(leftTools, listBox);

        // Coluna direita: formulário completo
        const colRight = document.createElement('div');
        colRight.style.cssText = 'flex:1;overflow-y:auto;padding:14px 16px;background:#fff;';

        main.append(colLeft, colRight);
        dlg.append(topbar, catBar, main);
        overlay.append(dlg);
        document.body.appendChild(overlay);

        function persistir(msgToast) {
            window.PjeActionsConfig.save(cfgWork);
            cfgWork = window.PjeActionsConfig.load();
            setCfg(cfgWork);
            onSaved();
            if (msgToast) mostrarToast(msgToast, '#15803d', 3000);
        }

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

        function _mkVinculoBuilder(valorInicial) {
            const wrap = document.createElement('div');
            wrap.style.cssText = 'grid-column:1 / -1;border:1px solid #e2e8f0;border-radius:8px;padding:10px;background:#f8fafc;display:flex;flex-direction:column;gap:8px;';

            const head = document.createElement('div');
            head.textContent = '🔗 Vínculos encadeados (executados em sequência após esta ação)';
            head.style.cssText = 'font:700 11.5px system-ui;color:#1e293b;';

            const chips = document.createElement('div');
            chips.style.cssText = 'display:flex;flex-wrap:wrap;gap:5px;';

            const inpRaw = _mkInput(valorInicial || 'Nenhum', { placeholder: 'Ex.: AutoGigs|pec,Movimento|ag pz-,Nenhum' });

            const rowAdd = document.createElement('div');
            rowAdd.style.cssText = 'display:flex;gap:6px;align-items:center;flex-wrap:wrap;';

            const selCat = _mkSelect('Despacho', [
                { value: 'Despacho', label: 'Despacho' },
                { value: 'AutoGigs', label: 'AutoGigs (GIGS)' },
                { value: 'Anexar', label: 'Anexar' },
                { value: 'Comunicação', label: 'Comunicação (PEC)' },
                { value: 'Movimento', label: 'Movimento' },
                { value: 'Variados', label: 'Variados (Outros)' },
                { value: 'Atualizar Pagina', label: 'Atualizar Página' },
            ]);
            selCat.style.width = '160px';

            const selAcao = document.createElement('select');
            selAcao.style.cssText = 'flex:1;min-width:160px;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font:12px system-ui;background:#fff;';

            const btnAdd = document.createElement('button');
            btnAdd.type = 'button';
            btnAdd.textContent = '+ Vincular';
            btnAdd.style.cssText = 'background:#1d4ed8;color:#fff;border:none;border-radius:6px;padding:6px 10px;font:600 11.5px system-ui;cursor:pointer;';

            function popularAcoes() {
                selAcao.innerHTML = '';
                const v = selCat.value;
                if (v === 'Atualizar Pagina') {
                    const o = document.createElement('option');
                    o.value = 'Atualizar Pagina';
                    o.textContent = 'Atualizar Pagina';
                    selAcao.appendChild(o);
                    return;
                }
                const aba = ABAS.find(a => a.vinculoPrefix === v);
                const lista = aba ? (cfgWork[aba.key] || []) : [];
                for (const it of lista) {
                    const o = document.createElement('option');
                    o.value = it.nm_botao;
                    o.textContent = it.nm_botao;
                    selAcao.appendChild(o);
                }
            }

            function renderChips() {
                chips.innerHTML = '';
                const partes = String(inpRaw.value || '').split(',').map(s => s.trim()).filter(s => s && _norm(s) !== 'nenhum');
                if (!partes.length) {
                    const sp = document.createElement('span');
                    sp.textContent = 'Nenhum vínculo configurado.';
                    sp.style.cssText = 'font-size:11px;color:#64748b;';
                    chips.appendChild(sp);
                    return;
                }
                partes.forEach((p, idx) => {
                    const tag = document.createElement('span');
                    tag.style.cssText = 'display:inline-flex;align-items:center;gap:5px;background:#e0e7ff;color:#1e3a8a;' +
                        'padding:3px 8px;border-radius:999px;font:600 11px system-ui;';
                    tag.textContent = p;
                    const rm = document.createElement('button');
                    rm.type = 'button';
                    rm.textContent = '×';
                    rm.style.cssText = 'border:none;background:transparent;color:#1e3a8a;cursor:pointer;font-weight:700;padding:0;';
                    rm.onclick = () => {
                        const rest = partes.filter((_, j) => j !== idx);
                        inpRaw.value = rest.length ? rest.join(',') + ',Nenhum' : 'Nenhum';
                        renderChips();
                    };
                    tag.appendChild(rm);
                    chips.appendChild(tag);
                });
            }

            selCat.addEventListener('change', popularAcoes);
            btnAdd.addEventListener('click', () => {
                if (!selAcao.value) return;
                const novo = `${selCat.value}|${selAcao.value}`;
                const atuais = String(inpRaw.value || '').split(',').map(s => s.trim()).filter(s => s && _norm(s) !== 'nenhum');
                atuais.push(novo);
                inpRaw.value = atuais.join(',') + ',Nenhum';
                renderChips();
            });
            inpRaw.addEventListener('input', renderChips);

            popularAcoes();
            renderChips();
            rowAdd.append(selCat, selAcao, btnAdd);
            wrap.append(head, chips, rowAdd, inpRaw);
            wrap.getValue = () => (inpRaw.value || '').trim() || 'Nenhum';
            return wrap;
        }

        function renderFormulario() {
            colRight.innerHTML = '';
            const arr = cfgWork[catKey] || [];
            if (!arr.length || selIdx < 0 || selIdx >= arr.length) {
                const msg = document.createElement('div');
                msg.textContent = 'Selecione uma ação à esquerda ou clique em "➕ Nova" para criar.';
                msg.style.cssText = 'color:#64748b;font-size:13px;padding:24px 8px;';
                colRight.appendChild(msg);
                return;
            }

            const item = arr[selIdx];
            const formHead = document.createElement('div');
            formHead.style.cssText = 'display:flex;align-items:center;gap:8px;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid #e2e8f0;flex-wrap:wrap;';

            const previewBtn = document.createElement('span');
            const corAtual = _normalizarHex(item.cor);
            previewBtn.textContent = item.nm_botao || '(sem nome)';
            previewBtn.style.cssText = `background:${corAtual};color:${_corTexto(corAtual)};padding:6px 12px;border-radius:6px;font:700 12px system-ui;margin-right:auto;`;

            function mkActBtn(txt, bg, fn) {
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = txt;
                b.style.cssText = `background:${bg};color:#fff;border:none;border-radius:6px;padding:6px 10px;font:600 11.5px system-ui;cursor:pointer;`;
                b.onclick = fn;
                return b;
            }

            const btnUp = mkActBtn('⬆️', '#475569', () => {
                if (selIdx <= 0) return;
                [arr[selIdx - 1], arr[selIdx]] = [arr[selIdx], arr[selIdx - 1]];
                selIdx -= 1;
                persistir();
                renderTudo();
            });
            const btnDown = mkActBtn('⬇️', '#475569', () => {
                if (selIdx >= arr.length - 1) return;
                [arr[selIdx + 1], arr[selIdx]] = [arr[selIdx], arr[selIdx + 1]];
                selIdx += 1;
                persistir();
                renderTudo();
            });
            const btnDup = mkActBtn('⧉ Duplicar', '#0284c7', () => {
                const copia = JSON.parse(JSON.stringify(item));
                copia.nm_botao = (copia.nm_botao || 'Ação') + ' (cópia)';
                arr.splice(selIdx + 1, 0, copia);
                selIdx += 1;
                persistir('✅ Ação duplicada!');
                renderTudo();
            });
            const btnDel = mkActBtn('🗑️ Excluir', '#dc2626', () => {
                if (!window.confirm(`Excluir a ação "${item.nm_botao}"?`)) return;
                arr.splice(selIdx, 1);
                selIdx = Math.max(0, Math.min(selIdx, arr.length - 1));
                persistir('🗑️ Ação excluída.');
                renderTudo();
            });

            formHead.append(previewBtn, btnUp, btnDown, btnDup, btnDel);

            const grid = document.createElement('div');
            grid.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:10px 12px;';

            const campos = {};
            const datalists = [];

            function addField(key, label, el, full = false) {
                campos[key] = el;
                if (el._datalistEl) datalists.push(el._datalistEl);
                grid.appendChild(_mkField(label, el, full));
            }

            // Campos comuns
            addField('nm_botao', 'Nome do botão *', _mkInput(item.nm_botao));
            addField('cor', 'Cor do botão', _mkColorField(item.cor));

            if (catKey !== 'aaVariados') {
                addField('visibilidade', 'Visibilidade / Fase', _mkSelect(item.visibilidade || 'sim', [
                    { value: 'sim', label: 'Sempre visível (sim)' },
                    { value: 'nao', label: 'Oculto (apenas vínculo / modo Todos)' },
                    { value: 'conhecimento', label: 'Somente Conhecimento' },
                    { value: 'liquidacao', label: 'Somente Liquidação' },
                    { value: 'execucao', label: 'Somente Execução' },
                ]));
            }

            let cmdBuilder = null;
            let vinculoBuilder = null;

            // Campos específicos por categoria
            if (catKey === 'aaDespacho') {
                addField('tipo', 'Tipo de Conclusão / Ato', _mkInput(item.tipo, {
                    datalist: ['Despacho', 'Homologação de C', 'Homologação de Acordo', 'Sobrestamento', 'Sobrestamento /', 'IDPJ', 'BACEN /', 'Extinção da', 'Admiss', 'Decisão geral'],
                }));
                addField('modelo', 'Nome do Modelo PJe *', _mkInput(item.modelo, { placeholder: 'Ex.: xsmeios, hccl., xreiteracalcrcte' }));
                addField('descricao', 'Descrição do Documento', _mkInput(item.descricao));
                addField('sigilo', 'Sigilo', _mkSelect(item.sigilo || 'nao', [
                    { value: 'nao', label: 'Não' },
                    { value: 'sim', label: 'Sim' },
                ]));
                addField('assinar', 'Assinar (flag)', _mkSelect(item.assinar || 'nao', [
                    { value: 'nao', label: 'Não (apenas minutar)' },
                    { value: 'sim', label: 'Sim' },
                ]));
                addField('juiz', 'Juiz (opcional)', _mkInput(item.juiz));
                addField('responsavel', 'Responsável (opcional)', _mkInput(item.responsavel));

                // Construtor visual de comandosEspeciais para Despacho
                const cmdMap = _parseCmd(item.comandosEspeciais);
                const boxCmd = document.createElement('div');
                boxCmd.style.cssText = 'grid-column:1 / -1;border:1px solid #e2e8f0;border-radius:8px;padding:10px;background:#f8fafc;display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;';
                const hCmd = document.createElement('div');
                hCmd.textContent = '⚡ Comandos Especiais (Intimações / Prazo / PEC / Movimento)';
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
                const cRaw = _mkInput(item.comandosEspeciais || '');

                function syncDespCmd() {
                    cRaw.value = `[intimar:${cIntimar.value};prazo:${cPrazo.value.trim()};destinatario:${cDest.value};perito:${cPerito.value};domicilio:${cDomicilio.value};enviarpec:${cPec.value};movimento:${cMov.value.trim() || 'nenhum'};]`;
                }
                [cIntimar, cPrazo, cDest, cPerito, cDomicilio, cPec, cMov].forEach(el => el.addEventListener('input', syncDespCmd));
                [cIntimar, cDest, cPerito, cDomicilio, cPec].forEach(el => el.addEventListener('change', syncDespCmd));

                boxCmd.append(
                    hCmd,
                    _mkField('Intimar?', cIntimar),
                    _mkField('Prazo (dias)', cPrazo),
                    _mkField('Destinatário', cDest),
                    _mkField('Selecionar Perito?', cPerito),
                    _mkField('Selecionar Domicílio Eletrônico?', cDomicilio),
                    _mkField('Enviar para PEC?', cPec),
                    _mkField('Movimento(s)', cMov, true),
                    _mkField('String comandosEspeciais (editável)', cRaw, true)
                );
                grid.appendChild(boxCmd);
                cmdBuilder = () => cRaw.value.trim();
            } else if (catKey === 'aaAutogigs') {
                addField('tipo', 'Tipo GIGS', _mkSelect(item.tipo || 'prazo', [
                    { value: 'prazo', label: 'Prazo (atividade)' },
                    { value: 'comentario', label: 'Comentário' },
                    { value: 'lembrete', label: 'Lembrete (post-it)' },
                    { value: 'preparo', label: 'Preparo' },
                ]));
                addField('tipo_atividade', 'Tipo Atividade / Título Lembrete', _mkInput(item.tipo_atividade || 'Prazo'));
                addField('prazo', 'Prazo (dias, -1, dd/mm/aaaa ou LOCAL)', _mkInput(item.prazo));
                addField('salvar', 'Salvar automaticamente?', _mkSelect(item.salvar || 'sim', [
                    { value: 'sim', label: 'Sim' },
                    { value: 'nao', label: 'Não' },
                ]));
                addField('responsavel', 'Responsável (nome/parcial)', _mkInput(item.responsavel));
                addField('responsavel_processo', 'Responsável do Processo', _mkInput(item.responsavel_processo));
                addField('observacao', 'Observação / Texto', _mkInput(item.observacao, { textarea: true, rows: 3 }), true);
            } else if (catKey === 'aaAnexar') {
                addField('tipo', 'Tipo de Documento', _mkInput(item.tipo || 'Certidão', {
                    datalist: ['Certidão', 'Planilha de a', 'Extrato Bancário', 'Ofício', 'Mandado'],
                }));
                addField('modelo', 'Modelo PJe (ou "PDF")', _mkInput(item.modelo, { placeholder: 'Ex.: xs carta, xteim, PDF' }));
                addField('descricao', 'Descrição / Título', _mkInput(item.descricao));
                addField('sigilo', 'Sigilo / Visibilidade', _mkSelect(item.sigilo || 'não', [
                    { value: 'não', label: 'Não sigiloso' },
                    { value: 'sim', label: 'Sigiloso (sem visibilidade extra)' },
                    { value: 'sim[Polo Ativo]', label: 'Sigiloso + Visibilidade Polo Ativo' },
                    { value: 'sim[Polo Passivo]', label: 'Sigiloso + Visibilidade Polo Passivo' },
                ]));
                addField('assinar', 'Assinar (flag)', _mkSelect(item.assinar || 'não', [
                    { value: 'não', label: 'Não' },
                    { value: 'sim', label: 'Sim' },
                ]));
            } else if (catKey === 'aaComunicacao') {
                addField('tipo', 'Tipo de Expediente', _mkSelect(item.tipo || 'Intimação', [
                    { value: 'Intimação', label: 'Intimação' },
                    { value: 'Notificação Inicial', label: 'Notificação Inicial' },
                    { value: 'Mandado', label: 'Mandado' },
                    { value: 'Edital', label: 'Edital' },
                    { value: 'Ofício', label: 'Ofício' },
                ]));
                addField('subtipo', 'Subtipo Documento', _mkSelect(item.subtipo || 'Intimação', [
                    { value: 'Intimação', label: 'Intimação' },
                    { value: 'Notificação', label: 'Notificação' },
                    { value: 'Mandado', label: 'Mandado' },
                    { value: 'Edital', label: 'Edital' },
                    { value: 'Ofício', label: 'Ofício' },
                ]));
                addField('tipo_prazo', 'Tipo de Prazo', _mkSelect(item.tipo_prazo || 'Dias Úteis', [
                    { value: 'Dias Úteis', label: 'Dias Úteis' },
                    { value: 'Dias Corridos', label: 'Dias Corridos' },
                    { value: 'Sem Prazo', label: 'Sem Prazo' },
                ]));
                addField('prazo', 'Prazo (dias)', _mkInput(item.prazo || '5'));
                addField('modelo', 'Nome do Modelo PJe *', _mkInput(item.modelo));
                addField('descricao', 'Descrição', _mkInput(item.descricao));
                addField('sigilo', 'Sigilo', _mkSelect(item.sigilo || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));
                addField('salvar', 'Salvar automaticamente?', _mkSelect(item.salvar || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));
                addField('fluxo', 'Fluxo', _mkSelect(item.fluxo || 'nao', [{ value: 'nao', label: 'Não' }, { value: 'sim', label: 'Sim' }]));

                // Construtor visual de comandosEspeciais para PEC
                const cmdMap = _parseCmd(item.comandosEspeciais);
                const boxCmd = document.createElement('div');
                boxCmd.style.cssText = 'grid-column:1 / -1;border:1px solid #e2e8f0;border-radius:8px;padding:10px;background:#f8fafc;display:flex;flex-direction:column;gap:8px;';
                const hCmd = document.createElement('div');
                hCmd.textContent = '⚡ Comandos Especiais PEC (Polos e Flags)';
                hCmd.style.cssText = 'font:700 11.5px system-ui;color:#1e293b;';

                const rowFlags = document.createElement('div');
                rowFlags.style.cssText = 'display:flex;flex-wrap:wrap;gap:12px;';
                const flags = ['ativo', 'passivo', 'terceiros', 'assinar', 'trt', 'autoridade'];
                const checks = {};
                const cRaw = _mkInput(item.comandosEspeciais || '');

                function syncPecCmd() {
                    const parts = flags.map(f => `${f}:${checks[f].checked ? 'sim' : 'não'}`);
                    cRaw.value = `[${parts.join(';')};]`;
                }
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
                boxCmd.append(hCmd, rowFlags, cRaw);
                grid.appendChild(boxCmd);
                cmdBuilder = () => cRaw.value.trim();
            } else if (catKey === 'aaMovimento') {
                addField('destino', 'Tarefa / Destino *', _mkInput(item.destino, {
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
                addField('chip', 'Chip (opcional)', _mkInput(item.chip));
                addField('responsavel', 'Responsável (opcional)', _mkInput(item.responsavel));
            } else if (catKey === 'aaVariados' || catKey === 'aaFerramentas') {
                addField('id', 'Ação Interna API', _mkSelect(item.id || 'Atualizar Timeline', [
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

            if (catKey !== 'aaVariados') {
                vinculoBuilder = _mkVinculoBuilder(item.vinculo);
                grid.appendChild(vinculoBuilder);
            }

            // Botão Salvar alterações
            const footer = document.createElement('div');
            footer.style.cssText = 'margin-top:14px;padding-top:12px;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;';
            const btnSalvar = document.createElement('button');
            btnSalvar.type = 'button';
            btnSalvar.textContent = '💾 Salvar Ação';
            btnSalvar.style.cssText = 'background:#15803d;color:#fff;border:none;border-radius:8px;padding:8px 18px;font:700 12.5px system-ui;cursor:pointer;';

            btnSalvar.onclick = () => {
                const nome = (campos.nm_botao.value || '').trim();
                if (!nome) {
                    mostrarToast('❌ Informe o nome do botão.', '#b91c1c', 3000);
                    return;
                }
                const atualizado = Object.assign({}, item);
                for (const [k, el] of Object.entries(campos)) {
                    atualizado[k] = typeof el.getValue === 'function' ? el.getValue() : el.value;
                }
                if (cmdBuilder) atualizado.comandosEspeciais = cmdBuilder();
                if (vinculoBuilder) atualizado.vinculo = vinculoBuilder.getValue();
                arr[selIdx] = atualizado;
                persistir(`✅ Ação "${atualizado.nm_botao}" salva!`);
                renderTudo();
            };

            // Preview vivo de nome e cor
            campos.nm_botao.addEventListener('input', () => { previewBtn.textContent = campos.nm_botao.value || '(sem nome)'; });
            campos.cor.addEventListener('input', () => {
                const c = _normalizarHex(campos.cor.getValue());
                previewBtn.style.background = c;
                previewBtn.style.color = _corTexto(c);
            });

            footer.appendChild(btnSalvar);
            colRight.append(formHead, grid, ...datalists, footer);
        }

        function renderTudo() {
            // Abas de categoria
            catBar.innerHTML = '';
            for (const aba of ABAS) {
                const count = (cfgWork[aba.key] || []).length;
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = `${aba.label} (${count})`;
                const active = aba.key === catKey;
                b.style.cssText = `padding:8px 11px;border:none;background:${active ? '#fff' : 'transparent'};` +
                    `border-bottom:2px solid ${active ? '#2563eb' : 'transparent'};font-size:12px;` +
                    `font-weight:${active ? '700' : '500'};color:${active ? '#1d4ed8' : '#475569'};cursor:pointer;`;
                b.onclick = () => {
                    catKey = aba.key;
                    selIdx = 0;
                    buscaLista = '';
                    inpFiltro.value = '';
                    renderTudo();
                };
                catBar.appendChild(b);
            }

            // Lista da esquerda
            listBox.innerHTML = '';
            const arr = cfgWork[catKey] || [];
            const q = _norm(buscaLista);
            arr.forEach((it, idx) => {
                if (q && !_norm(`${it.nm_botao} ${it.modelo || ''} ${it.descricao || ''} ${it.observacao || ''} ${it.destino || ''}`).includes(q)) {
                    return;
                }
                const row = document.createElement('button');
                row.type = 'button';
                const ativo = idx === selIdx;
                row.style.cssText = `display:flex;align-items:center;gap:7px;width:100%;text-align:left;padding:6px 8px;` +
                    `border-radius:6px;border:1px solid ${ativo ? '#2563eb' : 'transparent'};` +
                    `background:${ativo ? '#eff6ff' : '#fff'};cursor:pointer;font:600 12px/1.25 system-ui;color:#0f172a;`;
                const dot = document.createElement('span');
                dot.style.cssText = `width:10px;height:10px;border-radius:50%;flex-shrink:0;background:${_normalizarHex(it.cor)};`;
                const lbl = document.createElement('span');
                lbl.textContent = it.nm_botao || '(sem nome)';
                lbl.style.cssText = 'flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
                const tag = document.createElement('span');
                const vNorm = _norm(it.visibilidade || 'sim');
                tag.textContent = vNorm === 'nao' ? 'oculto' : (vNorm === 'sim' ? '' : vNorm.slice(0, 4));
                tag.style.cssText = 'font:500 10px system-ui;color:#64748b;';
                row.append(dot, lbl, tag);
                row.onclick = () => { selIdx = idx; renderTudo(); };
                listBox.appendChild(row);
            });

            renderFormulario();
        }

        // Eventos da topbar e ferramentas
        inpFiltro.addEventListener('input', () => { buscaLista = inpFiltro.value; renderTudo(); });

        btnNova.addEventListener('click', () => {
            if (!Array.isArray(cfgWork[catKey])) cfgWork[catKey] = [];
            cfgWork[catKey].unshift(_novoItemPadrao(catKey));
            selIdx = 0;
            buscaLista = '';
            inpFiltro.value = '';
            persistir('➕ Nova ação criada — edite os campos e clique em Salvar.');
            renderTudo();
        });

        btnImportFile.addEventListener('click', () => { fileInput.value = ''; fileInput.click(); });
        fileInput.addEventListener('change', () => {
            const file = fileInput.files && fileInput.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => {
                try {
                    const parsed = JSON.parse(String(reader.result || ''));
                    const resumo = CAT_KEYS_BACKUP.map(k => `${k.replace('aa', '')}: ${(parsed[k] || []).length}`).join(' | ');
                    if (!window.confirm(`Importar backup "${file.name}" e SOBRESCREVER todas as ações atuais?\n\n${resumo}`)) {
                        return;
                    }
                    cfgWork = _aplicarBackupSobrescrevendo(parsed);
                    setCfg(cfgWork);
                    selIdx = 0;
                    onSaved();
                    renderTudo();
                    mostrarToast(`✅ Backup +PJe carregado (${resumo})!`, '#15803d', 5000);
                } catch (err) {
                    mostrarToast('❌ Erro ao importar backup: ' + err.message, '#b91c1c', 5500);
                }
            };
            reader.readAsText(file, 'utf-8');
        });

        btnPasteJson.addEventListener('click', () => {
            const raw = window.prompt('Cole aqui o JSON completo de backup do +PJe (vai sobrescrever a estrutura atual):');
            if (!raw) return;
            try {
                const parsed = JSON.parse(raw);
                cfgWork = _aplicarBackupSobrescrevendo(parsed);
                setCfg(cfgWork);
                selIdx = 0;
                onSaved();
                renderTudo();
                mostrarToast('✅ Backup +PJe colado e aplicado com sucesso!', '#15803d', 4000);
            } catch (err) {
                mostrarToast('❌ JSON inválido: ' + err.message, '#b91c1c', 5000);
            }
        });

        btnExportJson.addEventListener('click', () => {
            const copia = Object.assign({}, cfgWork, { BackupDe: new Date().toLocaleDateString('pt-BR') });
            const blob = new Blob([JSON.stringify(copia, null, 2)], { type: 'application/json;charset=utf-8' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = `pjeactions_backup_${new Date().toISOString().slice(0, 10)}.json`;
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 1500);
            mostrarToast('💾 Backup exportado (.json).', '#0f766e', 3000);
        });

        btnReset.addEventListener('click', () => {
            if (!window.confirm('Restaurar o catálogo padrão embutido? Alterações locais serão perdidas.')) return;
            cfgWork = window.PjeActionsConfig.reset();
            setCfg(cfgWork);
            selIdx = 0;
            onSaved();
            renderTudo();
            mostrarToast('↺ Configuração padrão restaurada.', '#15803d', 3000);
        });

        btnClose.addEventListener('click', () => overlay.remove());
        overlay.addEventListener('click', e => { if (e.target === overlay) overlay.remove(); });

        renderTudo();
    }

    async function montarDock() {
        if (!/\/processo\/\d+\/detalhe/.test(window.location.pathname)) return;
        if (document.getElementById(DOCK_ID)) return;

        let fullCfg = window.PjeActionsConfig.load();
        const idProc = window.PjeActionsApi.getIdProcesso();
        const faseAtual = await window.PjeActionsApi.getFaseProcesso(idProc);

        let abaAtiva = 'despacho';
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

        const panel = document.createElement('div');
        panel.style.cssText = 'display:none;margin-top:8px;width:440px;max-width:92vw;max-height:74vh;' +
            'background:#ffffff;border:1px solid #cbd5e1;border-radius:12px;box-shadow:0 16px 44px rgba(15,23,42,.28);' +
            'overflow:hidden;flex-direction:column;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:8px 10px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;gap:6px;';
        const inpBusca = document.createElement('input');
        inpBusca.type = 'search';
        inpBusca.placeholder = 'Buscar ação (Enter executa a 1ª)...';
        inpBusca.style.cssText = 'flex:1;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;outline:none;';

        const btnTodos = document.createElement('button');
        btnTodos.type = 'button';
        btnTodos.textContent = 'Fase';
        btnTodos.title = 'Alternar entre ações da fase atual e todas as ações (inclusive ocultas)';
        btnTodos.style.cssText = 'padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;font-size:11px;font-weight:600;cursor:pointer;';

        const btnCfg = document.createElement('button');
        btnCfg.type = 'button';
        btnCfg.textContent = '⚙️';
        btnCfg.title = 'Gerenciar ações (Importar Backup +PJe, Criar/Editar/Excluir ações)';
        btnCfg.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;font-size:12px;cursor:pointer;';

        hdr.append(inpBusca, btnTodos, btnCfg);

        const tabsBar = document.createElement('div');
        tabsBar.style.cssText = 'display:flex;border-bottom:1px solid #e2e8f0;background:#f1f5f9;padding:0 6px;gap:2px;';

        const body = document.createElement('div');
        body.style.cssText = 'padding:10px;overflow-y:auto;display:flex;flex-wrap:wrap;gap:6px;align-content:flex-start;max-height:54vh;';

        panel.append(hdr, tabsBar, body);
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

        btnTodos.addEventListener('click', () => {
            mostrarTodos = !mostrarTodos;
            btnTodos.textContent = mostrarTodos ? 'Todos' : 'Fase';
            btnTodos.style.background = mostrarTodos ? '#dbeafe' : '#fff';
            render();
        });

        btnCfg.addEventListener('click', () => {
            const abaObj = ABAS.find(a => a.id === abaAtiva) || ABAS[0];
            abrirModalEditor(
                () => fullCfg,
                novo => { fullCfg = novo; },
                () => render(),
                { catKey: abaObj.key, idx: 0 }
            );
        });

        async function dispararAcao(categoria, item) {
            if (executando) {
                mostrarToast('⏳ Aguarde a ação atual terminar...', '#b45309', 2000);
                return;
            }
            executando = true;
            const logPassos = [];
            try {
                mostrarToast(`⚡ Executando ${item.nm_botao}...`, '#1d4ed8', 0);
                await window.PjeActionsApi.executarComVinculos(categoria, item, fullCfg, ev => {
                    if (ev.fase === 'inicio') {
                        mostrarToast(`⚡ [${ev.idx}/${ev.total}] ${ev.passo.categoria}: ${ev.passo.cfg.nm_botao}...`, '#1d4ed8', 0);
                    } else if (ev.fase === 'ok') {
                        const extra = ev.res && ev.res.aviso ? ` (${ev.res.aviso})` : '';
                        logPassos.push(`[${ev.idx}/${ev.total}] ${ev.passo.cfg.nm_botao} ✓ ${(ev.ms / 1000).toFixed(2)}s${extra}`);
                    }
                });
                mostrarToast('✅ Concluído via API:\n' + logPassos.join('\n'), '#15803d', 5500);
            } catch (err) {
                console.error('[PjeActions] Erro:', err);
                mostrarToast('❌ Erro em ' + item.nm_botao + ':\n' + err.message, '#b91c1c', 7000);
            } finally {
                executando = false;
            }
        }

        function obterListaFiltrada() {
            const q = _norm(filtroTexto);
            if (q) {
                const res = [];
                for (const aba of ABAS) {
                    const arr = fullCfg[aba.key] || [];
                    arr.forEach((item, idxOrig) => {
                        if (!_visivelNaFase(item, faseAtual, mostrarTodos)) return;
                        const alvo = _norm(`${item.nm_botao} ${item.descricao || ''} ${item.modelo || ''} ${item.observacao || ''} ${item.destino || ''}`);
                        if (alvo.includes(q)) res.push({ categoria: aba.id, catKey: aba.key, idxOrig, item });
                    });
                }
                return res;
            }
            const abaObj = ABAS.find(a => a.id === abaAtiva) || ABAS[0];
            const res = [];
            (fullCfg[abaObj.key] || []).forEach((item, idxOrig) => {
                if (_visivelNaFase(item, faseAtual, mostrarTodos)) {
                    res.push({ categoria: abaObj.id, catKey: abaObj.key, idxOrig, item });
                }
            });
            return res;
        }

        function render() {
            tabsBar.innerHTML = '';
            for (const aba of ABAS) {
                const count = (fullCfg[aba.key] || []).filter(i => _visivelNaFase(i, faseAtual, mostrarTodos)).length;
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = `${aba.label} (${count})`;
                const active = !filtroTexto && aba.id === abaAtiva;
                b.style.cssText = `padding:7px 8px;border:none;background:${active ? '#fff' : 'transparent'};` +
                    `border-bottom:2px solid ${active ? '#1d4ed8' : 'transparent'};font-size:11px;` +
                    `font-weight:${active ? '700' : '500'};color:${active ? '#1d4ed8' : '#475569'};cursor:pointer;`;
                b.onclick = () => { abaAtiva = aba.id; filtroTexto = ''; inpBusca.value = ''; render(); };
                tabsBar.appendChild(b);
            }

            body.innerHTML = '';
            const lista = obterListaFiltrada();
            if (!lista.length) {
                const vazio = document.createElement('div');
                vazio.textContent = 'Nenhuma ação encontrada para este filtro/fase.';
                vazio.style.cssText = 'color:#64748b;font-size:12px;padding:12px 4px;';
                body.appendChild(vazio);
                return;
            }

            for (const { categoria, catKey, idxOrig, item } of lista) {
                const btn = document.createElement('button');
                btn.type = 'button';
                const cor = item.cor || '#1e293b';
                const temVinculo = item.vinculo && _norm(item.vinculo) !== 'nenhum';
                btn.textContent = item.nm_botao + (temVinculo ? ' 🔗' : '');
                btn.title = _tooltip(item);
                btn.style.cssText = `background:${cor};color:${_corTexto(cor)};border:none;border-radius:6px;` +
                    `padding:6px 10px;font:600 11.5px/1.2 system-ui,sans-serif;cursor:pointer;` +
                    `box-shadow:0 1px 3px rgba(0,0,0,.18);transition:filter .12s;`;
                btn.onmouseenter = () => { btn.style.filter = 'brightness(1.1)'; };
                btn.onmouseleave = () => { btn.style.filter = ''; };
                btn.onclick = () => dispararAcao(categoria, item);
                btn.oncontextmenu = e => {
                    e.preventDefault();
                    abrirModalEditor(
                        () => fullCfg,
                        novo => { fullCfg = novo; },
                        () => render(),
                        { catKey, idx: idxOrig }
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
                if (lista.length) dispararAcao(lista[0].categoria, lista[0].item);
            } else if (e.key === 'Escape') {
                aberto = false;
                panel.style.display = 'none';
            }
        });
    }

    window.PjeActionsUI = { montarDock, mostrarToast };
})();
