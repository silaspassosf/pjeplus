'use strict';
// Script/pjeactions/ui_dock.js — Dock visual leve e rápido para PJeActions API

(function () {
    const DOCK_ID = 'pjeactions-dock-root';
    const TOAST_ID = 'pjeactions-toast';
    const POS_KEY = 'pjeactions_dock_pos_v1';

    const ABAS = [
        { id: 'despacho', label: 'Despacho', key: 'aaDespacho' },
        { id: 'autogigs', label: 'GIGS', key: 'aaAutogigs' },
        { id: 'anexar', label: 'Anexar', key: 'aaAnexar' },
        { id: 'comunicacao', label: 'PEC', key: 'aaComunicacao' },
        { id: 'movimento', label: 'Mov.', key: 'aaMovimento' },
        { id: 'variados', label: 'Outros', key: 'aaVariados' },
    ];

    function _norm(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase();
    }

    function _corTexto(hex) {
        const h = String(hex || '#1e293b').replace('#', '');
        if (h.length !== 6) return '#ffffff';
        const r = parseInt(h.slice(0, 2), 16);
        const g = parseInt(h.slice(2, 4), 16);
        const b = parseInt(h.slice(4, 6), 16);
        return (r * 0.299 + g * 0.587 + b * 0.114) > 165 ? '#111827' : '#ffffff';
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
        const linhas = [item.nm_botao];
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

        // Botão compacto (fab)
        const fab = document.createElement('button');
        fab.type = 'button';
        fab.textContent = `⚡ API+ (${faseAtual === 'todas' ? 'PJe' : faseAtual.slice(0, 4).toUpperCase()})`;
        fab.title = 'PJeActions API — Clique para abrir/fechar (arraste para mover)';
        fab.style.cssText = 'background:linear-gradient(135deg,#0f172a,#1d4ed8);color:#fff;border:none;' +
            'border-radius:999px;padding:7px 13px;font:700 12px/1 system-ui,sans-serif;cursor:pointer;' +
            'box-shadow:0 6px 20px rgba(15,23,42,.35);display:flex;align-items:center;gap:6px;user-select:none;';

        // Painel principal
        const panel = document.createElement('div');
        panel.style.cssText = 'display:none;margin-top:8px;width:440px;max-width:92vw;max-height:74vh;' +
            'background:#ffffff;border:1px solid #cbd5e1;border-radius:12px;box-shadow:0 16px 44px rgba(15,23,42,.28);' +
            'overflow:hidden;flex-direction:column;';

        // Header + Busca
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
        btnCfg.title = 'Importar JSON de backup do +PJe ou restaurar padrão';
        btnCfg.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;font-size:12px;cursor:pointer;';

        hdr.append(inpBusca, btnTodos, btnCfg);

        // Abas
        const tabsBar = document.createElement('div');
        tabsBar.style.cssText = 'display:flex;border-bottom:1px solid #e2e8f0;background:#f1f5f9;padding:0 6px;gap:2px;';

        // Grid de botões
        const body = document.createElement('div');
        body.style.cssText = 'padding:10px;overflow-y:auto;display:flex;flex-wrap:wrap;gap:6px;align-content:flex-start;max-height:54vh;';

        panel.append(hdr, tabsBar, body);
        root.append(fab, panel);
        document.body.appendChild(root);

        // Arrastar pelo botão FAB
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
            const raw = window.prompt('Cole aqui o JSON de backup do +PJe (ou digite RESET para restaurar o padrão):');
            if (!raw) return;
            if (raw.trim().toUpperCase() === 'RESET') {
                fullCfg = window.PjeActionsConfig.reset();
                mostrarToast('✅ Configuração restaurada para o padrão.', '#15803d', 3000);
                render();
                return;
            }
            try {
                const parsed = JSON.parse(raw);
                window.PjeActionsConfig.save(parsed);
                fullCfg = window.PjeActionsConfig.load();
                mostrarToast('✅ Backup +PJe importado com sucesso!', '#15803d', 3000);
                render();
            } catch (err) {
                mostrarToast('❌ JSON inválido: ' + err.message, '#b91c1c', 4500);
            }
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
                // Busca global em todas as abas quando há texto digitado
                const res = [];
                for (const aba of ABAS) {
                    const arr = fullCfg[aba.key] || [];
                    for (const item of arr) {
                        if (!_visivelNaFase(item, faseAtual, mostrarTodos)) continue;
                        const alvo = _norm(`${item.nm_botao} ${item.descricao || ''} ${item.modelo || ''} ${item.observacao || ''} ${item.destino || ''}`);
                        if (alvo.includes(q)) res.push({ categoria: aba.id, item });
                    }
                }
                return res;
            }
            const abaObj = ABAS.find(a => a.id === abaAtiva) || ABAS[0];
            return (fullCfg[abaObj.key] || [])
                .filter(item => _visivelNaFase(item, faseAtual, mostrarTodos))
                .map(item => ({ categoria: abaObj.id, item }));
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

            for (const { categoria, item } of lista) {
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
