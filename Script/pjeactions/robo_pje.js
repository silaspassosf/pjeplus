'use strict';
// Script/pjeactions/robo_pje.js — Robô PJe: regras automáticas "Ao abrir processo"
// Etapas: 1) Ao abrir processo -> 2) Leitura/Condição (GIGS, Tarefa, Última Petição, Rotina) -> 3+) N ações do PJeActions/Módulos

(function () {
    const STORAGE_KEY = 'pjeactions_robo_regras_v1';
    const MODAL_ID = 'pjeactions-robo-modal';

    const OPCOES_ETAPA2 = [
        { value: 'ler_gigs', label: '📋 Ler os GIGS ativos', placeholder: 'Filtro opcional (ex.: xs; prazo; homolog) — vazio sempre passa' },
        { value: 'ler_tarefa', label: '📌 Ler tarefa do Processo', placeholder: 'Filtro opcional (ex.: Análise; Sobrestamento) — vazio sempre passa' },
        { value: 'ler_ultima_peticao', label: '📄 Ler última petição', placeholder: 'Filtro opcional no título/texto (ex.: impugnação; acordo) — vazio sempre passa' },
        { value: 'executar_rotina', label: '⚙️ Executar Rotina', placeholder: 'Parâmetro opcional para a rotina' },
    ];

    const DOCS_INTERNOS_JUIZO = [
        'despacho', 'decisao', 'sentenca', 'certidao', 'intimacao', 'notificacao',
        'alvara', 'mandado', 'ata de audiencia', 'ata da audiencia', 'conclusao',
        'oficio', 'edital', 'carta', 'expediente', 'ato ordinatorio', 'termo',
    ];

    const _rotinas = Object.create(null);
    let _executando = false;
    let _ultimoProcAuto = '';

    function _norm(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase();
    }

    function _toast(msg, cor = '#0f172a', ms = 4200) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor, ms);
        } else if (typeof window.showToast === 'function') {
            window.showToast(msg, cor, ms);
        } else {
            console.log('[RoboPJe]', msg);
        }
    }

    function _casarFiltro(textoAlvo, filtro) {
        const f = String(filtro || '').trim();
        if (!f) return true;
        const alvo = _norm(textoAlvo);
        // Termos separados por ";" ou "|" funcionam como OU
        const termos = f.split(/[;|]/).map(_norm).filter(Boolean);
        if (!termos.length) return true;
        return termos.some(t => alvo.includes(t));
    }

    function _getCookie(name) {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith(name.toLowerCase() + '='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }

    // ── Persistência de regras ───────────────────────────────────────────────
    function carregarRegras() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            const arr = raw ? JSON.parse(raw) : [];
            return Array.isArray(arr) ? arr : [];
        } catch (_) {
            return [];
        }
    }

    function salvarRegras(lista) {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(Array.isArray(lista) ? lista : []));
        } catch (e) {
            console.warn('[RoboPJe] Erro ao salvar regras:', e);
        }
    }

    // ── Registro extensível de rotinas futuras ───────────────────────────────
    function registrarRotina(id, def) {
        if (!id || !def || typeof def.fn !== 'function') return;
        _rotinas[id] = {
            id,
            nome: def.nome || id,
            descricao: def.descricao || '',
            fn: def.fn,
        };
    }

    registrarRotina('resumo_processo', {
        nome: 'Resumo Completo (GIGS + Tarefa + Última Petição)',
        descricao: 'Lê os 3 contextos em paralelo e exibe o resumo (modelo base para rotinas futuras).',
        fn: async (ctx) => {
            const [gigs, tarefa, pet] = await Promise.all([
                lerGigsAtivos(ctx.idProc),
                lerTarefaProcesso(ctx.idProc),
                lerUltimaPeticao(ctx.idProc),
            ]);
            return {
                casou: true,
                resumo: `Tarefa: ${tarefa.nomeTarefa || '-'} | GIGS ativos: ${gigs.total} | Últ. petição: ${pet.encontrada ? (pet.tipo + ' (' + pet.idUnicoDocumento + ')') : 'nenhuma'}`,
                dados: { gigs, tarefa, pet },
            };
        },
    });

    // ── Leitores REAIS da Etapa 2 ────────────────────────────────────────────
    async function lerGigsAtivos(idProc) {
        const res = await window.PjeActionsApi.pjeFetch(`/pje-gigs-api/api/atividade/processo/${idProc}`);
        const todas = Array.isArray(res.data) ? res.data : [];
        const ativos = todas.filter(a => {
            if (!a) return false;
            const st = _norm(a.statusAtividade || a.situacao || '');
            if (st.includes('concluid') || st.includes('cancelad') || st.includes('excluid')) return false;
            return true;
        });
        const linhas = ativos.map(a => {
            const tipo = (a.tipoAtividade && (a.tipoAtividade.descricao || a.tipoAtividade.nome)) || a.tipo || '';
            const desc = a.descricao || a.observacao || '';
            const prazo = a.dataPrazo ? String(a.dataPrazo).slice(0, 10) : 'sem prazo';
            const resp = (a.usuarioResponsavel && (a.usuarioResponsavel.nome || a.usuarioResponsavel.login)) || a.nomeResponsavel || '';
            return `[${tipo || 'GIGS'} | ${prazo}${resp ? ' | ' + resp : ''}] ${desc}`.trim();
        });
        return {
            total: ativos.length,
            itens: ativos,
            texto: linhas.join('\n'),
            resumo: ativos.length ? `${ativos.length} GIGS ativo(s): ${linhas[0].slice(0, 90)}` : 'Nenhum GIGS ativo',
        };
    }

    async function lerTarefaProcesso(idProc) {
        const r = await window.PjeActionsApi.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas`, {
            params: { maisRecente: 'true' },
        });
        const arr = Array.isArray(r.data) ? r.data : [];
        const t = arr[0] || {};
        const nomeTarefa = t.nomeTarefa || t.nome || '';
        const idTarefa = t.idTarefa || t.id || '';
        const fase = await window.PjeActionsApi.getFaseProcesso(idProc).catch(() => '');
        return {
            idTarefa,
            nomeTarefa,
            fase,
            raw: t,
            texto: `${nomeTarefa} ${idTarefa} ${fase}`.trim(),
            resumo: nomeTarefa ? `Tarefa: ${nomeTarefa}${idTarefa ? ` (#${idTarefa})` : ''}` : 'Tarefa não identificada',
        };
    }

    function _ehDocumentoInternoJuizo(doc) {
        const tipo = _norm(doc.tipo || doc.tipoDocumento || '');
        const titulo = _norm(doc.titulo || doc.descricao || '');
        if (!tipo && !titulo) return false;
        return DOCS_INTERNOS_JUIZO.some(p => tipo.startsWith(p) || tipo === p);
    }

    async function _extrairTextoConteudoDoc(idProc, idDoc) {
        const xsrf = _getCookie('XSRF-TOKEN');
        const headers = { 'Accept': '*/*', 'X-Grau-Instancia': '1' };
        if (xsrf) headers['X-XSRF-TOKEN'] = xsrf;
        const url = `${location.origin}/pje-comum-api/api/processos/id/${idProc}/documentos/id/${idDoc}/conteudo`;
        const resp = await fetch(url, { method: 'GET', credentials: 'include', headers });
        if (!resp.ok) return '';
        const buf = await resp.arrayBuffer();
        if (!buf || buf.byteLength < 10) return '';

        const head = String.fromCharCode(...new Uint8Array(buf.slice(0, 5)));
        if (head === '%PDF-') {
            const pdfLib = window.pdfjsLib || (typeof unsafeWindow !== 'undefined' && unsafeWindow.pdfjsLib);
            if (!pdfLib || typeof pdfLib.getDocument !== 'function') return '';
            try {
                const task = pdfLib.getDocument({ data: new Uint8Array(buf) });
                const pdf = await task.promise;
                const maxPages = Math.min(pdf.numPages || 1, 5);
                const partes = [];
                for (let p = 1; p <= maxPages; p++) {
                    const page = await pdf.getPage(p);
                    const tc = await page.getTextContent();
                    partes.push((tc.items || []).map(i => i.str || '').join(' '));
                    try { page.cleanup(); } catch (_) {}
                }
                try { await pdf.destroy(); } catch (_) {}
                return partes.join('\n').replace(/\s+/g, ' ').trim();
            } catch (e) {
                console.warn('[RoboPJe] Falha ao ler PDF da petição:', e);
                return '';
            }
        }

        // HTML ou texto plano
        const rawText = new TextDecoder('utf-8').decode(buf);
        const div = document.createElement('div');
        div.innerHTML = rawText;
        return (div.textContent || div.innerText || '').replace(/\s+/g, ' ').trim();
    }

    async function lerUltimaPeticao(idProc) {
        const tl = await window.PjeActionsApi.getTimelineCacheada(idProc);
        const docs = [];
        for (const item of (Array.isArray(tl) ? tl : [])) {
            if (!item) continue;
            if (item.id || item.idDocumento) docs.push(item);
        }

        // Timeline do PJe vem do mais recente para o mais antigo; seleciona a primeira peça que não é ato interno do juízo
        const pet = docs.find(d => !_ehDocumentoInternoJuizo(d)) || docs[0] || null;
        if (!pet) {
            return { encontrada: false, texto: '', resumo: 'Nenhuma petição encontrada na timeline' };
        }

        const idDoc = pet.id || pet.idDocumento;
        const idUnico = pet.idUnicoDocumento || pet.numeroDocumento || String(idDoc);
        const tipo = pet.tipo || pet.tipoDocumento || 'Documento';
        const titulo = pet.titulo || pet.descricao || '';
        const data = pet.data || pet.dataJuntada || '';
        const textoConteudo = idDoc ? await _extrairTextoConteudoDoc(idProc, idDoc) : '';
        const textoCompleto = `${tipo} ${titulo} ${textoConteudo}`.trim();

        return {
            encontrada: true,
            idDoc,
            idUnicoDocumento: idUnico,
            tipo,
            titulo,
            data,
            texto: textoCompleto,
            preview: textoConteudo.slice(0, 160),
            resumo: `${tipo}${titulo ? ' — ' + titulo : ''} (Id ${idUnico})`,
        };
    }

    // ── Catálogo de ações disponíveis (Etapa 3+) ─────────────────────────────
    function listarAcoesDisponiveis() {
        const gruposOut = [];
        try {
            const cfg = window.PjeActionsConfig && typeof window.PjeActionsConfig.load === 'function'
                ? window.PjeActionsConfig.load()
                : { grupos: [] };
            for (const g of (cfg.grupos || [])) {
                const itens = (g.itens || []).filter(i => i && i.nm_botao).map(i => ({
                    origem: 'actions',
                    id: `${g.id}::${i.nm_botao}`,
                    nome: i.nm_botao,
                    label: `${i.nm_botao}${i.acaoTipo ? ` [${i.acaoTipo}]` : ''}`,
                }));
                if (itens.length) gruposOut.push({ grupo: `⚡ ${g.nome}`, itens });
            }
        } catch (e) {
            console.warn('[RoboPJe] Erro ao ler PjeActionsConfig:', e);
        }

        gruposOut.push({
            grupo: '🧩 Módulos Integrados',
            itens: [
                { origem: 'modulo', id: 'mod_hcalc', nome: 'Homologação de Cálculos', label: '🧮 Homologação de Cálculos' },
                { origem: 'modulo', id: 'mod_check', nome: 'Check (PJeTools)', label: '🔎 Check (PJeTools)' },
                { origem: 'modulo', id: 'mod_edital', nome: 'Edital (PJeTools)', label: '📣 Edital (PJeTools)' },
                { origem: 'modulo', id: 'mod_simba', nome: 'Simba (PJeTools)', label: '⚖️ Simba (PJeTools)' },
                { origem: 'modulo', id: 'mod_infojud', nome: 'Infojud (PJeTools)', label: '🏛️ Infojud (PJeTools)' },
                { origem: 'modulo', id: 'mod_sisb_extrair', nome: 'Sisbajud: Extrair', label: '💸 Sisbajud: Extrair' },
                { origem: 'modulo', id: 'mod_sisb_minuta', nome: 'Sisbajud: Minuta', label: '💸 Sisbajud: Minuta' },
                { origem: 'modulo', id: 'mod_argos_nova', nome: 'Argos: Nova', label: '⚖️ Argos: Nova' },
                { origem: 'modulo', id: 'mod_argos_poupa', nome: 'Argos: Poupa', label: '⚖️ Argos: Poupa' },
                { origem: 'modulo', id: 'mod_debito', nome: 'Registrar Débito', label: '💰 Registrar Débito' },
            ],
        });

        return gruposOut;
    }

    async function executarAcaoPasso(acao) {
        if (!acao) return { ok: false, erro: 'Ação inválida' };
        if (acao.origem === 'modulo') {
            if (window.PjeActionsModulos && typeof window.PjeActionsModulos.garantirBasePjeTools === 'function') {
                window.PjeActionsModulos.garantirBasePjeTools();
            }
            switch (acao.id) {
                case 'mod_hcalc':
                    if (typeof window.hcalcExecutarIntegrado === 'function') {
                        await window.hcalcExecutarIntegrado({ ocultarFlutuante: true });
                        return { ok: true };
                    }
                    throw new Error('HCalc não disponível');
                case 'mod_check': window.executarCheck?.(); return { ok: true };
                case 'mod_edital': window.executarEdital?.(); return { ok: true };
                case 'mod_simba': window.executarSimba?.(); return { ok: true };
                case 'mod_infojud': window.executarInfojudDetalhe?.(); return { ok: true };
                case 'mod_sisb_extrair': window.executarSisbajudPJe?.(); return { ok: true };
                case 'mod_sisb_minuta': window.PjeSisbajudAuto?.iniciarMinuta?.(); return { ok: true };
                case 'mod_argos_nova': window.executarArgos?.(); return { ok: true };
                case 'mod_argos_poupa': window.executarArgosPoupa?.(); return { ok: true };
                case 'mod_debito': window.PjeRegistrarDebito?.executar?.(); return { ok: true };
                default: throw new Error(`Módulo desconhecido: ${acao.id}`);
            }
        }
        if (window.PjeActionsApi && typeof window.PjeActionsApi.executarPorNome === 'function') {
            return window.PjeActionsApi.executarPorNome(acao.nome, { toastFn: _toast });
        }
        throw new Error('PjeActionsApi.executarPorNome indisponível');
    }

    // ── Executor de Regra ────────────────────────────────────────────────────
    async function executarRegra(regra, { manual = false } = {}) {
        const idProc = window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function'
            ? window.PjeActionsApi.getIdProcesso()
            : null;
        if (!idProc) {
            return { ok: false, erro: 'Processo não detectado em /detalhe' };
        }

        const etapa2 = regra.etapa2 || { tipo: 'ler_tarefa', filtro: '' };
        let leitura = null;
        let casou = true;

        if (etapa2.tipo === 'ler_gigs') {
            leitura = await lerGigsAtivos(idProc);
            casou = etapa2.filtro ? _casarFiltro(leitura.texto, etapa2.filtro) : (leitura.total > 0 || !etapa2.filtro);
        } else if (etapa2.tipo === 'ler_tarefa') {
            leitura = await lerTarefaProcesso(idProc);
            casou = _casarFiltro(leitura.texto, etapa2.filtro);
        } else if (etapa2.tipo === 'ler_ultima_peticao') {
            leitura = await lerUltimaPeticao(idProc);
            casou = leitura.encontrada && _casarFiltro(leitura.texto, etapa2.filtro);
        } else if (etapa2.tipo === 'executar_rotina') {
            const rot = _rotinas[etapa2.rotinaId] || _rotinas.resumo_processo;
            if (!rot) {
                leitura = { resumo: `Rotina "${etapa2.rotinaId || '-'}" ainda não registrada` };
                casou = false;
            } else {
                const rRot = await rot.fn({ idProc, regra, parametro: etapa2.filtro || '' });
                leitura = rRot || { resumo: `Rotina ${rot.nome} executada` };
                casou = rRot ? (rRot.casou !== false) : true;
            }
        }

        if (!casou) {
            const msg = `🤖 [${regra.nome}] Condição não satisfeita (${leitura ? leitura.resumo : '-'})`;
            console.log('[RoboPJe]', msg);
            if (manual) _toast(msg, '#b45309', 4500);
            return { ok: true, executada: false, motivo: 'condicao_nao_satisfeita', leitura };
        }

        const acoes = Array.isArray(regra.acoes) ? regra.acoes : [];
        const resultadosAcoes = [];
        for (const acao of acoes) {
            try {
                const r = await executarAcaoPasso(acao);
                resultadosAcoes.push({ acao: acao.nome, ok: true, resultado: r });
            } catch (err) {
                console.error('[RoboPJe] Erro na ação', acao.nome, err);
                resultadosAcoes.push({ acao: acao.nome, ok: false, erro: err && err.message ? err.message : String(err) });
            }
        }

        const resumoFinal = `🤖 [${regra.nome}] ${leitura ? leitura.resumo : ''}` +
            (acoes.length ? `\nAções (${resultadosAcoes.filter(r => r.ok).length}/${acoes.length}): ${acoes.map(a => a.nome).join(' → ')}` : '');
        console.log('[RoboPJe]', resumoFinal);
        _toast(resumoFinal, '#15803d', 5200);
        return { ok: true, executada: true, leitura, acoes: resultadosAcoes };
    }

    async function executarRegrasAoAbrir(idProc) {
        if (!idProc || _executando) return [];
        const chave = `${idProc}:${window.location.pathname}`;
        if (_ultimoProcAuto === chave) return [];
        const ativas = carregarRegras().filter(r => r && r.ativa);
        if (!ativas.length) return [];

        _ultimoProcAuto = chave;
        _executando = true;
        const saida = [];
        try {
            for (const regra of ativas) {
                try {
                    const r = await executarRegra(regra, { manual: false });
                    saida.push({ id: regra.id, nome: regra.nome, ...r });
                } catch (err) {
                    console.error('[RoboPJe] Falha ao executar regra automática:', regra.nome, err);
                    saida.push({ id: regra.id, nome: regra.nome, ok: false, erro: String(err) });
                }
            }
        } finally {
            _executando = false;
        }
        return saida;
    }

    function resetarExecucaoAuto() {
        _ultimoProcAuto = '';
    }

    // ── Modal Criar / Editar Regra ───────────────────────────────────────────
    function abrirModalRegra(regraExistente, onSaved) {
        const prev = document.getElementById(MODAL_ID);
        if (prev) prev.remove();

        const editando = !!regraExistente;
        const r = regraExistente
            ? JSON.parse(JSON.stringify(regraExistente))
            : {
                id: 'regra_' + Date.now().toString(36),
                nome: '',
                ativa: true,
                gatilho: 'ao_abrir_processo',
                etapa2: { tipo: 'ler_gigs', filtro: '', rotinaId: 'resumo_processo' },
                acoes: [],
            };

        const catalogo = listarAcoesDisponiveis();

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:540px;max-width:95vw;max-height:90vh;background:#fff;border-radius:12px;' +
            'box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:12px 16px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;';
        const tit = document.createElement('div');
        tit.textContent = editando ? '🤖 Robô PJe — Editar Regra' : '🤖 Robô PJe — Criar Regra';
        tit.style.cssText = 'font:700 14px system-ui;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
        hdr.append(tit, btnX);

        const body = document.createElement('div');
        body.style.cssText = 'padding:14px 16px;overflow-y:auto;display:flex;flex-direction:column;gap:12px;';

        // Nome + Ativa
        const rowTopo = document.createElement('div');
        rowTopo.style.cssText = 'display:flex;gap:10px;align-items:center;';
        const inpNome = document.createElement('input');
        inpNome.id = 'robo-inp-nome';
        inpNome.type = 'text';
        inpNome.placeholder = 'Nome da regra (ex.: Verificar GIGS ao abrir)';
        inpNome.value = r.nome || '';
        inpNome.style.cssText = 'flex:1;padding:7px 9px;border:1px solid #cbd5e1;border-radius:7px;font-size:12.5px;';
        const lblAtiva = document.createElement('label');
        lblAtiva.style.cssText = 'display:flex;align-items:center;gap:5px;font:600 12px system-ui;color:#334155;cursor:pointer;white-space:nowrap;';
        const cbAtiva = document.createElement('input');
        cbAtiva.type = 'checkbox';
        cbAtiva.checked = r.ativa !== false;
        lblAtiva.append(cbAtiva, document.createTextNode('Regra ativa'));
        rowTopo.append(inpNome, lblAtiva);

        // Etapa 1 (Fixa)
        const box1 = document.createElement('div');
        box1.style.cssText = 'padding:10px 12px;border-radius:8px;background:#eff6ff;border:1px solid #bfdbfe;';
        box1.innerHTML = '<div style="font:700 11px system-ui;color:#1d4ed8;text-transform:uppercase;letter-spacing:.3px;">1. Gatilho (sempre automático)</div>' +
            '<div style="font:700 13px system-ui;color:#0f172a;margin-top:3px;">⚡ Ao abrir processo <span style="font-weight:500;color:#475569;font-size:11.5px;">(/processo/*/detalhe)</span></div>';

        // Etapa 2 (Leitura / Condição / Rotina)
        const box2 = document.createElement('div');
        box2.style.cssText = 'padding:10px 12px;border-radius:8px;background:#f8fafc;border:1px solid #cbd5e1;display:flex;flex-direction:column;gap:7px;';
        const tit2 = document.createElement('div');
        tit2.textContent = '2. Leitura / Condição';
        tit2.style.cssText = 'font:700 11px system-ui;color:#334155;text-transform:uppercase;letter-spacing:.3px;';

        const selEtapa2 = document.createElement('select');
        selEtapa2.id = 'robo-sel-etapa2';
        selEtapa2.style.cssText = 'padding:7px 9px;border:1px solid #cbd5e1;border-radius:7px;font-size:12.5px;background:#fff;';
        for (const op of OPCOES_ETAPA2) {
            const o = document.createElement('option');
            o.value = op.value;
            o.textContent = op.label;
            if ((r.etapa2 && r.etapa2.tipo) === op.value) o.selected = true;
            selEtapa2.appendChild(o);
        }

        const selRotina = document.createElement('select');
        selRotina.id = 'robo-sel-rotina';
        selRotina.style.cssText = 'padding:7px 9px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;display:none;';
        for (const rot of Object.values(_rotinas)) {
            const o = document.createElement('option');
            o.value = rot.id;
            o.textContent = `⚙️ ${rot.nome}`;
            if ((r.etapa2 && r.etapa2.rotinaId) === rot.id) o.selected = true;
            selRotina.appendChild(o);
        }

        const inpFiltro = document.createElement('input');
        inpFiltro.id = 'robo-inp-filtro';
        inpFiltro.type = 'text';
        inpFiltro.value = (r.etapa2 && r.etapa2.filtro) || '';
        inpFiltro.style.cssText = 'padding:7px 9px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;';

        function syncEtapa2UI() {
            const op = OPCOES_ETAPA2.find(x => x.value === selEtapa2.value) || OPCOES_ETAPA2[0];
            inpFiltro.placeholder = op.placeholder;
            selRotina.style.display = selEtapa2.value === 'executar_rotina' ? '' : 'none';
        }
        selEtapa2.addEventListener('change', syncEtapa2UI);
        syncEtapa2UI();
        box2.append(tit2, selEtapa2, selRotina, inpFiltro);

        // Etapa 3+ (Ações sem limite)
        const box3 = document.createElement('div');
        box3.style.cssText = 'padding:10px 12px;border-radius:8px;background:#f8fafc;border:1px solid #cbd5e1;display:flex;flex-direction:column;gap:8px;';
        const hdr3 = document.createElement('div');
        hdr3.style.cssText = 'display:flex;align-items:center;justify-content:space-between;';
        const tit3 = document.createElement('div');
        tit3.textContent = '3. Ações a executar (sem limite)';
        tit3.style.cssText = 'font:700 11px system-ui;color:#334155;text-transform:uppercase;letter-spacing:.3px;';
        const btnAddAcao = document.createElement('button');
        btnAddAcao.id = 'robo-btn-add-acao';
        btnAddAcao.type = 'button';
        btnAddAcao.textContent = '➕ Adicionar ação';
        btnAddAcao.style.cssText = 'padding:4px 9px;border:none;border-radius:6px;background:#15803d;color:#fff;font:700 11px system-ui;cursor:pointer;';
        hdr3.append(tit3, btnAddAcao);

        const listaAcoesEl = document.createElement('div');
        listaAcoesEl.style.cssText = 'display:flex;flex-direction:column;gap:6px;';

        const acoesState = Array.isArray(r.acoes) ? r.acoes.slice() : [];

        function renderAcoesModal() {
            listaAcoesEl.innerHTML = '';
            if (!acoesState.length) {
                const vz = document.createElement('div');
                vz.textContent = 'Nenhuma ação adicionada (a regra fará apenas a leitura da etapa 2). Clique em "➕ Adicionar ação" para encadear ações do PJeActions ou Módulos.';
                vz.style.cssText = 'font:11.5px system-ui;color:#64748b;padding:4px 2px;';
                listaAcoesEl.appendChild(vz);
                return;
            }
            acoesState.forEach((ac, idx) => {
                const row = document.createElement('div');
                row.style.cssText = 'display:flex;gap:6px;align-items:center;';
                const badge = document.createElement('span');
                badge.textContent = `#${idx + 1}`;
                badge.style.cssText = 'font:700 11px system-ui;color:#64748b;min-width:22px;';

                const sel = document.createElement('select');
                sel.style.cssText = 'flex:1;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;background:#fff;';
                for (const g of catalogo) {
                    const og = document.createElement('optgroup');
                    og.label = g.grupo;
                    for (const it of g.itens) {
                        const o = document.createElement('option');
                        o.value = JSON.stringify({ origem: it.origem, id: it.id, nome: it.nome });
                        o.textContent = it.label;
                        if (ac.id === it.id || (ac.origem === it.origem && ac.nome === it.nome)) o.selected = true;
                        og.appendChild(o);
                    }
                    sel.appendChild(og);
                }
                sel.addEventListener('change', () => {
                    try { acoesState[idx] = JSON.parse(sel.value); } catch (_) {}
                });
                // Sincroniza valor inicial selecionado
                if (sel.value) {
                    try { acoesState[idx] = JSON.parse(sel.value); } catch (_) {}
                }

                const btnRem = document.createElement('button');
                btnRem.type = 'button';
                btnRem.textContent = '✕';
                btnRem.title = 'Remover ação';
                btnRem.style.cssText = 'padding:5px 8px;border:1px solid #fecaca;border-radius:6px;background:#fff5f5;color:#b91c1c;font:700 11px system-ui;cursor:pointer;';
                btnRem.onclick = () => { acoesState.splice(idx, 1); renderAcoesModal(); };

                row.append(badge, sel, btnRem);
                listaAcoesEl.appendChild(row);
            });
        }

        btnAddAcao.onclick = () => {
            const primeiro = catalogo[0] && catalogo[0].itens[0]
                ? { origem: catalogo[0].itens[0].origem, id: catalogo[0].itens[0].id, nome: catalogo[0].itens[0].nome }
                : { origem: 'modulo', id: 'mod_hcalc', nome: 'Homologação de Cálculos' };
            acoesState.push(primeiro);
            renderAcoesModal();
        };
        renderAcoesModal();
        box3.append(hdr3, listaAcoesEl);

        body.append(rowTopo, box1, box2, box3);

        // Footer
        const ftr = document.createElement('div');
        ftr.style.cssText = 'padding:10px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;';
        const btnCanc = document.createElement('button');
        btnCanc.type = 'button';
        btnCanc.textContent = 'Cancelar';
        btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
        const btnSalvar = document.createElement('button');
        btnSalvar.id = 'robo-btn-salvar';
        btnSalvar.type = 'button';
        btnSalvar.textContent = '💾 Salvar Regra';
        btnSalvar.style.cssText = 'padding:7px 16px;border:none;border-radius:7px;background:#1d4ed8;color:#fff;font:700 12px system-ui;cursor:pointer;';
        ftr.append(btnCanc, btnSalvar);

        function fechar() {
            document.removeEventListener('keydown', onKey);
            overlay.remove();
        }
        function onKey(e) { if (e.key === 'Escape') fechar(); }
        document.addEventListener('keydown', onKey);
        btnX.onclick = fechar;
        btnCanc.onclick = fechar;
        overlay.addEventListener('click', e => { if (e.target === overlay) fechar(); });

        btnSalvar.onclick = () => {
            const opLbl = (OPCOES_ETAPA2.find(x => x.value === selEtapa2.value) || OPCOES_ETAPA2[0]).label.replace(/^[^\w]+/, '').trim();
            const novaRegra = {
                id: r.id,
                nome: inpNome.value.trim() || `${opLbl}${acoesState.length ? ' → ' + acoesState[0].nome : ''}`,
                ativa: cbAtiva.checked,
                gatilho: 'ao_abrir_processo',
                etapa2: {
                    tipo: selEtapa2.value,
                    filtro: inpFiltro.value.trim(),
                    rotinaId: selRotina.value || 'resumo_processo',
                },
                acoes: acoesState.slice(),
            };
            const todas = carregarRegras();
            const idxExist = todas.findIndex(x => x.id === novaRegra.id);
            if (idxExist >= 0) todas[idxExist] = novaRegra;
            else todas.push(novaRegra);
            salvarRegras(todas);
            fechar();
            _toast(`🤖 Regra "${novaRegra.nome}" salva!`, '#15803d', 2800);
            if (typeof onSaved === 'function') onSaved(novaRegra);
        };

        dlg.append(hdr, body, ftr);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
        setTimeout(() => inpNome.focus(), 30);
    }

    window.PjeRoboRotinas = _rotinas;
    window.PjeRobo = {
        OPCOES_ETAPA2,
        carregarRegras,
        salvarRegras,
        registrarRotina,
        lerGigsAtivos,
        lerTarefaProcesso,
        lerUltimaPeticao,
        executarRegra,
        executarRegrasAoAbrir,
        resetarExecucaoAuto,
        abrirModalRegra,
    };
})();
