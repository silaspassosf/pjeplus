'use strict';
// Script/pjeactions/robo_pje.js — Robô PJe: regras automáticas "Ao abrir processo"
// Etapas: 1) Ao abrir processo -> 2) Leitura/Condição (GIGS, Tarefa, Última Petição [Grupos Prontos + Padrão Análise], Rotina) -> 3+) N ações

(function () {
    const STORAGE_KEY = 'pjeactions_robo_regras_v1';
    const MODAL_ID = 'pjeactions-robo-modal';

    const OPCOES_ETAPA2 = [
        { value: 'ler_gigs', label: '📋 Ler os GIGS ativos', placeholder: 'Filtro opcional (ex.: xs; prazo; homolog) — vazio sempre passa' },
        { value: 'ler_tarefa', label: '📌 Ler tarefa do Processo', placeholder: 'Filtro opcional (ex.: Análise; Sobrestamento) — vazio sempre passa' },
        { value: 'ler_ultima_peticao', label: '📄 Ler última petição', placeholder: 'Filtro simples opcional — ou use Grupos Prontos / Padrão Análise abaixo' },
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
        if (window.PjeRoboTexto && typeof window.PjeRoboTexto.norm === 'function') {
            return window.PjeRoboTexto.norm(s);
        }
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
        if (window.PjeRoboTexto && typeof window.PjeRoboTexto.oTextoContemQualquer === 'function') {
            return window.PjeRoboTexto.oTextoContemQualquer(textoAlvo, f);
        }
        const alvo = _norm(textoAlvo);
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

    function _detectarEhPerito(doc) {
        if (!doc || typeof doc !== 'object') return false;
        if (doc.ehPerito === true || doc.perito === true) return true;
        const campos = [
            doc.papelUsuario,
            doc.tipoUsuario,
            doc.perfilUsuario,
            doc.nomeUsuario,
            doc.criador,
            doc.signatario,
            doc.tipo,
            doc.tipoDocumento,
            doc.titulo,
            doc.descricao,
        ];
        return campos.some(v => _norm(v).includes('perito'));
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
            return { encontrada: false, texto: '', textoConteudo: '', tipo: '', titulo: '', descricao: '', ehPerito: false, resumo: 'Nenhuma petição encontrada na timeline' };
        }

        const idDoc = pet.id || pet.idDocumento;
        const idUnico = pet.idUnicoDocumento || pet.numeroDocumento || String(idDoc);
        const tipo = pet.tipo || pet.tipoDocumento || 'Documento';
        const titulo = pet.titulo || pet.descricao || '';
        const data = pet.data || pet.dataJuntada || '';
        const ehPerito = _detectarEhPerito(pet);
        const textoConteudo = idDoc ? await _extrairTextoConteudoDoc(idProc, idDoc) : '';
        const textoCompleto = `${tipo} ${titulo} ${textoConteudo}`.trim();

        return {
            encontrada: true,
            idDoc,
            idUnicoDocumento: idUnico,
            tipo,
            titulo,
            descricao: titulo,
            data,
            ehPerito,
            textoConteudo,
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

        if (window.PjeRoboPeticao && typeof window.PjeRoboPeticao.listarAcoesProntasPeticao === 'function') {
            const itensPet = window.PjeRoboPeticao.listarAcoesProntasPeticao();
            if (itensPet.length) {
                gruposOut.push({ grupo: '📄 Ações Prontas — Módulo Petição', itens: itensPet });
            }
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
                { origem: 'modulo', id: 'mod_triagem_executar_fluxo', nome: 'Triagem: Executar fluxo automático', label: '⚡ Triagem: Executar fluxo automático' },
                { origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS', label: '📝 Triagem: Salvar comentário GIGS' },
                { origem: 'modulo', id: 'mod_triagem_copiar', nome: 'Triagem: Copiar relatório', label: '📋 Triagem: Copiar relatório' },
            ],
        });

        return gruposOut;
    }

    async function executarAcaoPasso(acao, idProc) {
        if (!acao) return { ok: false, erro: 'Ação inválida' };
        const procId = idProc || (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function'
            ? window.PjeActionsApi.getIdProcesso()
            : null);

        if (acao.origem === 'gigs') {
            if (!window.PjeActionsApi || typeof window.PjeActionsApi.executarAcao !== 'function') {
                throw new Error('PjeActionsApi.executarAcao indisponível');
            }
            return window.PjeActionsApi.executarAcao('gigs', {
                tipo: 'prazo',
                tipo_atividade: 'Prazo',
                prazo: acao.prazo !== undefined ? String(acao.prazo) : '',
                responsavel: acao.responsavel || '',
                observacao: acao.observacao || '',
                salvar: 'sim',
            }, procId);
        }

        if (acao.origem === 'despacho') {
            if (!window.PjeActionsApi || typeof window.PjeActionsApi.executarAcao !== 'function') {
                throw new Error('PjeActionsApi.executarAcao indisponível');
            }
            const cmds = [];
            if (acao.prazo) cmds.push(`prazo:${acao.prazo}`);
            if (acao.movimento) cmds.push(`movimento:${acao.movimento}`);
            if (acao.intimar === false) cmds.push('intimar:não');
            if (acao.primeiroDest) cmds.push('destinatario:ativo');
            return window.PjeActionsApi.executarAcao('despacho', {
                nm_botao: acao.nome || acao.descricao || 'Despacho',
                tipo: acao.conclusao || 'Despacho',
                modelo: acao.modelo || '',
                descricao: acao.descricao || 'Despacho',
                sigilo: acao.sigilo ? 'sim' : 'não',
                comandosEspeciais: cmds.join('; '),
            }, procId);
        }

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
                case 'mod_triagem_executar_fluxo':
                    if (window.PjeTriagem && typeof window.PjeTriagem.executarFluxoAutomatico === 'function') {
                        await window.PjeTriagem.executarFluxoAutomatico();
                        return { ok: true };
                    }
                    throw new Error('PjeTriagem não disponível');
                case 'mod_triagem_comentar':
                    if (window.PjeTriagem && typeof window.PjeTriagem.salvarComentarioGigs === 'function') {
                        await window.PjeTriagem.salvarComentarioGigs();
                        return { ok: true };
                    }
                    throw new Error('PjeTriagem não disponível');
                case 'mod_triagem_copiar':
                    if (window.PjeTriagem && typeof window.PjeTriagem.copiarRelatorio === 'function') {
                        return { ok: window.PjeTriagem.copiarRelatorio() };
                    }
                    throw new Error('PjeTriagem não disponível');
                default: throw new Error(`Módulo desconhecido: ${acao.id}`);
            }
        }
        if (window.PjeActionsApi && typeof window.PjeActionsApi.executarPorNome === 'function') {
            return window.PjeActionsApi.executarPorNome(acao.nome, { toastFn: _toast });
        }
        throw new Error('PjeActionsApi.executarPorNome indisponível');
    }

    // ── Descrição resumida para a lista de regras no dock ────────────────────
    function descreverRegra(reg) {
        if (!reg) return '';
        const et2 = reg.etapa2 || {};
        const op = OPCOES_ETAPA2.find(o => o.value === et2.tipo);
        const base = op ? op.label : 'Leitura';
        let detalhe = '';
        if (et2.tipo === 'ler_ultima_peticao') {
            if (et2.modoPeticao === 'grupo') {
                const grpId = et2.grupoPeticao || 'todos';
                const grp = window.PjeRoboPeticao && window.PjeRoboPeticao.GRUPOS.find(g => g.id === grpId);
                detalhe = grp ? ` [${grp.icone} Grupo ${grp.nome}]` : ' [📦 Todos os grupos Petição]';
            } else if (et2.modoPeticao === 'analise' && et2.analise && window.PjeRoboTexto) {
                detalhe = ` [🔍 ${window.PjeRoboTexto.descreverAnalise(et2.analise)}]`;
            }
        }
        const acsTxt = (reg.acoes && reg.acoes.length) ? ` → ${reg.acoes.length} ação(ões)` : '';
        return `Ao abrir → ${base}${detalhe}${acsTxt}`;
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
        let acoesDinamicas = [];

        if (etapa2.tipo === 'ler_gigs') {
            leitura = await lerGigsAtivos(idProc);
            casou = etapa2.filtro ? _casarFiltro(leitura.texto, etapa2.filtro) : (leitura.total > 0 || !etapa2.filtro);
        } else if (etapa2.tipo === 'ler_tarefa') {
            leitura = await lerTarefaProcesso(idProc);
            casou = _casarFiltro(leitura.texto, etapa2.filtro);
        } else if (etapa2.tipo === 'ler_ultima_peticao') {
            leitura = await lerUltimaPeticao(idProc);
            if (!leitura.encontrada) {
                casou = false;
            } else if (etapa2.modoPeticao === 'grupo' && window.PjeRoboPeticao) {
                const grpId = etapa2.grupoPeticao || 'todos';
                const [tarefaInfo, faseApi] = await Promise.all([
                    lerTarefaProcesso(idProc).catch(() => ({ nomeTarefa: '', fase: '' })),
                    window.PjeActionsApi.getFaseProcesso(idProc).catch(() => ''),
                ]);
                const ctxPet = {
                    ...leitura,
                    fase: faseApi || tarefaInfo.fase || '',
                    tarefa: tarefaInfo.nomeTarefa || '',
                };
                const resGrp = window.PjeRoboPeticao.avaliarGrupoPeticao(grpId, ctxPet);
                casou = resGrp.casou;
                if (resGrp.casou && resGrp.regra) {
                    leitura.resumo = `${leitura.resumo} → casou [${resGrp.regra.grupo.toUpperCase()}] ${resGrp.regra.nome}`;
                    acoesDinamicas = resGrp.acoes || [];
                }
            } else if (etapa2.modoPeticao === 'analise' && window.PjeRoboTexto) {
                const analise = etapa2.analise || { combinador: 'E', condicoes: [] };
                const precisa = window.PjeRoboTexto.analisePrecisaMeta(analise);
                let fase = '';
                let tarefa = '';
                if (precisa.tarefa) {
                    const tInfo = await lerTarefaProcesso(idProc).catch(() => ({ nomeTarefa: '', fase: '' }));
                    tarefa = tInfo.nomeTarefa || '';
                    fase = tInfo.fase || '';
                }
                if (precisa.fase && !fase) {
                    fase = await window.PjeActionsApi.getFaseProcesso(idProc).catch(() => '');
                }
                const ctxPet = { ...leitura, fase, tarefa };
                casou = window.PjeRoboTexto.avaliarAnalise(ctxPet, analise);
                if (etapa2.filtro && casou) {
                    casou = _casarFiltro(leitura.texto, etapa2.filtro);
                }
            } else {
                casou = _casarFiltro(leitura.texto, etapa2.filtro);
            }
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

        const acoesUsuario = Array.isArray(regra.acoes) ? regra.acoes : [];
        const acoes = [...acoesDinamicas, ...acoesUsuario];
        const resultadosAcoes = [];
        for (const acao of acoes) {
            try {
                const r = await executarAcaoPasso(acao, idProc);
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
                etapa2: {
                    tipo: 'ler_gigs',
                    filtro: '',
                    rotinaId: 'resumo_processo',
                    modoPeticao: 'grupo',
                    grupoPeticao: 'todos',
                    analise: { combinador: 'E', condicoes: [{ campo: 'texto', op: 'contem', valor: '' }] },
                },
                acoes: [],
            };

        if (!r.etapa2) r.etapa2 = { tipo: 'ler_gigs', filtro: '', rotinaId: 'resumo_processo' };
        if (!r.etapa2.modoPeticao) r.etapa2.modoPeticao = r.etapa2.filtro ? 'simples' : 'grupo';
        if (!r.etapa2.grupoPeticao) r.etapa2.grupoPeticao = 'todos';
        if (!r.etapa2.analise || !Array.isArray(r.etapa2.analise.condicoes)) {
            r.etapa2.analise = { combinador: 'E', condicoes: [{ campo: 'texto', op: 'contem', valor: '' }] };
        }

        const catalogo = listarAcoesDisponiveis();
        const petApi = window.PjeRoboPeticao;
        const txtApi = window.PjeRoboTexto;

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:620px;max-width:96vw;max-height:92vh;background:#fff;border-radius:12px;' +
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
        inpNome.placeholder = 'Nome da regra (ex.: Petições — Grupo Apagar)';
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
        box2.style.cssText = 'padding:10px 12px;border-radius:8px;background:#f8fafc;border:1px solid #cbd5e1;display:flex;flex-direction:column;gap:8px;';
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

        // ── Painel dedicado de "Ler última petição" (Grupos Prontos + Padrão Análise) ──
        const petBox = document.createElement('div');
        petBox.id = 'robo-peticao-box';
        petBox.style.cssText = 'display:none;flex-direction:column;gap:8px;padding:9px 10px;border-radius:8px;background:#fff;border:1px solid #cbd5e1;';

        const rowModoPet = document.createElement('div');
        rowModoPet.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap;';
        const modosPet = [
            { id: 'grupo', label: '📦 Grupos prontos (Petição)' },
            { id: 'analise', label: '🔍 Padrão Análise ("O texto contém")' },
            { id: 'simples', label: '✏️ Filtro simples' },
        ];
        let modoPetState = r.etapa2.modoPeticao || 'grupo';
        const modoBtns = new Map();

        // Painel: Grupo pronto
        const grpPanel = document.createElement('div');
        grpPanel.style.cssText = 'display:flex;flex-direction:column;gap:6px;';
        const selGrupoPet = document.createElement('select');
        selGrupoPet.id = 'robo-sel-grupo-pet';
        selGrupoPet.style.cssText = 'padding:7px 9px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;';
        const optTodos = document.createElement('option');
        optTodos.value = 'todos';
        optTodos.textContent = `📦 Todos os grupos do Módulo Petição (${petApi ? petApi.REGRAS_PRONTAS.length : 0} regras em cascata)`;
        if (r.etapa2.grupoPeticao === 'todos') optTodos.selected = true;
        selGrupoPet.appendChild(optTodos);
        if (petApi && Array.isArray(petApi.GRUPOS)) {
            for (const g of petApi.GRUPOS) {
                const qtd = petApi.obterRegrasDoGrupo(g.id).length;
                const o = document.createElement('option');
                o.value = g.id;
                o.textContent = `${g.icone} Grupo ${g.nome} (${qtd} regras) — ${g.descricao}`;
                if (r.etapa2.grupoPeticao === g.id) o.selected = true;
                selGrupoPet.appendChild(o);
            }
        }
        const grpInfo = document.createElement('div');
        grpInfo.style.cssText = 'font:11px system-ui;color:#475569;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:7px 9px;max-height:110px;overflow-y:auto;';
        function syncGrupoInfo() {
            if (!petApi) return;
            const lista = petApi.obterRegrasDoGrupo(selGrupoPet.value);
            grpInfo.innerHTML = `<div style="font-weight:700;color:#0f172a;margin-bottom:4px;">Regras avaliadas em ordem (executa ações da 1ª que casar):</div>` +
                lista.map((rg, i) => `<div style="margin:2px 0;">${i + 1}. <b>${rg.nome}</b></div>`).join('');
        }
        selGrupoPet.addEventListener('change', syncGrupoInfo);
        syncGrupoInfo();
        grpPanel.append(selGrupoPet, grpInfo);

        // Painel: Padrão Análise ("O texto contém" + E / OU / Não contém / Próximo de)
        const analisePanel = document.createElement('div');
        analisePanel.style.cssText = 'display:flex;flex-direction:column;gap:8px;';

        const analiseState = {
            combinador: (r.etapa2.analise && r.etapa2.analise.combinador) || 'E',
            condicoes: Array.isArray(r.etapa2.analise && r.etapa2.analise.condicoes) && r.etapa2.analise.condicoes.length
                ? JSON.parse(JSON.stringify(r.etapa2.analise.condicoes))
                : [{ campo: 'texto', op: 'contem', valor: '' }],
        };

        // Carregar template de regra pronta (Módulo Petição)
        const rowPreset = document.createElement('div');
        rowPreset.style.cssText = 'display:flex;gap:6px;align-items:center;';
        const selPreset = document.createElement('select');
        selPreset.id = 'robo-sel-preset-pet';
        selPreset.style.cssText = 'flex:1;padding:6px 8px;border:1px solid #93c5fd;border-radius:6px;font-size:11.5px;background:#eff6ff;color:#1e3a8a;';
        const optVazio = document.createElement('option');
        optVazio.value = '';
        optVazio.textContent = '✨ Carregar regra pronta do Módulo Petição (opcional)...';
        selPreset.appendChild(optVazio);
        if (petApi) {
            for (const g of petApi.GRUPOS) {
                const og = document.createElement('optgroup');
                og.label = `${g.icone} ${g.nome}`;
                for (const rg of petApi.obterRegrasDoGrupo(g.id)) {
                    const o = document.createElement('option');
                    o.value = rg.id;
                    o.textContent = rg.nome;
                    og.appendChild(o);
                }
                selPreset.appendChild(og);
            }
        }
        const btnAplicarPreset = document.createElement('button');
        btnAplicarPreset.type = 'button';
        btnAplicarPreset.textContent = 'Aplicar';
        btnAplicarPreset.style.cssText = 'padding:6px 10px;border:none;border-radius:6px;background:#1d4ed8;color:#fff;font:700 11px system-ui;cursor:pointer;';
        rowPreset.append(selPreset, btnAplicarPreset);

        // Combinador E / OU + botão Adicionar condição
        const rowComb = document.createElement('div');
        rowComb.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;';
        const selComb = document.createElement('select');
        selComb.id = 'robo-sel-combinador';
        selComb.style.cssText = 'padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font:700 11.5px system-ui;background:#fff;color:#0f172a;';
        [
            { v: 'E', l: 'Combinar com: E (todas as condições)' },
            { v: 'OU', l: 'Combinar com: OU (qualquer condição)' },
        ].forEach(it => {
            const o = document.createElement('option');
            o.value = it.v;
            o.textContent = it.l;
            if (analiseState.combinador === it.v) o.selected = true;
            selComb.appendChild(o);
        });
        selComb.onchange = () => {
            analiseState.combinador = selComb.value;
            atualizarPreviewAnalise();
        };

        const btnAddCond = document.createElement('button');
        btnAddCond.id = 'robo-btn-add-cond';
        btnAddCond.type = 'button';
        btnAddCond.textContent = '➕ Adicionar condição';
        btnAddCond.style.cssText = 'padding:5px 9px;border:none;border-radius:6px;background:#0f766e;color:#fff;font:700 11px system-ui;cursor:pointer;';
        rowComb.append(selComb, btnAddCond);

        const listaCondsEl = document.createElement('div');
        listaCondsEl.style.cssText = 'display:flex;flex-direction:column;gap:6px;';

        const previewAnaliseEl = document.createElement('div');
        previewAnaliseEl.style.cssText = 'font:11px ui-monospace,Consolas,monospace;color:#334155;background:#f1f5f9;border:1px solid #e2e8f0;border-radius:6px;padding:6px 8px;';

        function atualizarPreviewAnalise() {
            if (!txtApi) return;
            previewAnaliseEl.textContent = 'Regra: ' + txtApi.descreverAnalise(analiseState);
        }

        function renderCondicoes() {
            listaCondsEl.innerHTML = '';
            const campos = (txtApi && txtApi.CAMPOS_ALVO) || [{ value: 'texto', label: '📄 Texto da petição' }];
            const ops = (txtApi && txtApi.OPERADORES_TEXTO) || [{ value: 'contem', label: 'O texto contém', precisaSegundo: false, placeholder: 'Termo' }];

            analiseState.condicoes.forEach((cond, idx) => {
                // Se for subgrupo aninhado vindo de preset (ex: Contestação em Conhecimento), exibe resumo editável/removível
                if (Array.isArray(cond.condicoes)) {
                    const rowSub = document.createElement('div');
                    rowSub.style.cssText = 'display:flex;align-items:center;gap:6px;padding:6px 8px;background:#f8fafc;border:1px dashed #94a3b8;border-radius:6px;';
                    const txtSub = document.createElement('div');
                    txtSub.style.cssText = 'flex:1;font:11.5px system-ui;color:#1e293b;';
                    txtSub.textContent = `Subgrupo (${cond.combinador || 'OU'}): ${txtApi ? txtApi.descreverAnalise(cond) : ''}`;
                    const bRem = document.createElement('button');
                    bRem.type = 'button';
                    bRem.textContent = '✕';
                    bRem.style.cssText = 'padding:3px 7px;border:1px solid #fecaca;border-radius:5px;background:#fff5f5;color:#b91c1c;font:700 11px system-ui;cursor:pointer;';
                    bRem.onclick = () => { analiseState.condicoes.splice(idx, 1); renderCondicoes(); };
                    rowSub.append(txtSub, bRem);
                    listaCondsEl.appendChild(rowSub);
                    return;
                }

                const card = document.createElement('div');
                card.style.cssText = 'display:flex;flex-direction:column;gap:5px;padding:7px 8px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:7px;';

                const r1 = document.createElement('div');
                r1.style.cssText = 'display:flex;gap:5px;align-items:center;flex-wrap:wrap;';

                const selCampo = document.createElement('select');
                selCampo.style.cssText = 'padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;';
                for (const c of campos) {
                    const o = document.createElement('option');
                    o.value = c.value;
                    o.textContent = c.label;
                    if ((cond.campo || 'texto') === c.value) o.selected = true;
                    selCampo.appendChild(o);
                }

                const selOp = document.createElement('select');
                selOp.style.cssText = 'flex:1;min-width:155px;padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;';
                for (const op of ops) {
                    const o = document.createElement('option');
                    o.value = op.value;
                    o.textContent = op.label;
                    if ((cond.op || 'contem') === op.value) o.selected = true;
                    selOp.appendChild(o);
                }

                const btnDelC = document.createElement('button');
                btnDelC.type = 'button';
                btnDelC.textContent = '✕';
                btnDelC.title = 'Remover condição';
                btnDelC.style.cssText = 'padding:4px 7px;border:1px solid #fecaca;border-radius:5px;background:#fff5f5;color:#b91c1c;font:700 11px system-ui;cursor:pointer;';
                btnDelC.onclick = () => {
                    analiseState.condicoes.splice(idx, 1);
                    if (!analiseState.condicoes.length) analiseState.condicoes.push({ campo: 'texto', op: 'contem', valor: '' });
                    renderCondicoes();
                };

                r1.append(selCampo, selOp, btnDelC);

                const r2 = document.createElement('div');
                r2.style.cssText = 'display:flex;gap:5px;align-items:center;flex-wrap:wrap;';

                const inpVal1 = document.createElement('input');
                inpVal1.type = 'text';
                inpVal1.value = cond.valor || '';
                inpVal1.style.cssText = 'flex:1;min-width:140px;padding:5px 7px;border:1px solid #cbd5e1;border-radius:5px;font-size:12px;background:#fff;';

                const inpVal2 = document.createElement('input');
                inpVal2.type = 'text';
                inpVal2.placeholder = 'próximo de (2º termo)';
                inpVal2.value = cond.valor2 || '';
                inpVal2.style.cssText = 'flex:1;min-width:130px;padding:5px 7px;border:1px solid #cbd5e1;border-radius:5px;font-size:12px;background:#fff;display:none;';

                const inpDist = document.createElement('input');
                inpDist.type = 'number';
                inpDist.min = '5';
                inpDist.max = '5000';
                inpDist.title = 'Distância máxima em caracteres entre os termos';
                inpDist.value = cond.distancia || 120;
                inpDist.style.cssText = 'width:70px;padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:12px;background:#fff;display:none;';

                function syncRowOp() {
                    const opMeta = ops.find(x => x.value === selOp.value) || ops[0];
                    inpVal1.placeholder = selCampo.value === 'eh_perito' ? 'sim ou nao' : (opMeta.placeholder || 'Termo');
                    const show2 = Boolean(opMeta.precisaSegundo) && selCampo.value !== 'eh_perito';
                    inpVal2.style.display = show2 ? '' : 'none';
                    inpDist.style.display = show2 ? '' : 'none';
                    selOp.disabled = selCampo.value === 'eh_perito';
                    atualizarPreviewAnalise();
                }

                selCampo.onchange = () => { cond.campo = selCampo.value; syncRowOp(); };
                selOp.onchange = () => { cond.op = selOp.value; syncRowOp(); };
                inpVal1.oninput = () => { cond.valor = inpVal1.value; atualizarPreviewAnalise(); };
                inpVal2.oninput = () => { cond.valor2 = inpVal2.value; atualizarPreviewAnalise(); };
                inpDist.oninput = () => { cond.distancia = Number(inpDist.value) || 120; atualizarPreviewAnalise(); };

                syncRowOp();
                r2.append(inpVal1, inpVal2, inpDist);
                card.append(r1, r2);
                listaCondsEl.appendChild(card);
            });
            atualizarPreviewAnalise();
        }

        btnAddCond.onclick = () => {
            analiseState.condicoes.push({ campo: 'texto', op: 'contem', valor: '' });
            renderCondicoes();
        };

        analisePanel.append(rowPreset, rowComb, listaCondsEl, previewAnaliseEl);

        for (const mp of modosPet) {
            const b = document.createElement('button');
            b.type = 'button';
            b.textContent = mp.label;
            b.style.cssText = 'padding:5px 9px;border:1px solid #cbd5e1;border-radius:6px;font:700 11px system-ui;cursor:pointer;';
            b.onclick = () => {
                modoPetState = mp.id;
                syncPeticaoSubUI();
            };
            modoBtns.set(mp.id, b);
            rowModoPet.appendChild(b);
        }

        function syncPeticaoSubUI() {
            for (const [id, b] of modoBtns.entries()) {
                const ativo = id === modoPetState;
                b.style.background = ativo ? '#1d4ed8' : '#f8fafc';
                b.style.color = ativo ? '#fff' : '#334155';
                b.style.borderColor = ativo ? '#1d4ed8' : '#cbd5e1';
            }
            grpPanel.style.display = modoPetState === 'grupo' ? 'flex' : 'none';
            analisePanel.style.display = modoPetState === 'analise' ? 'flex' : 'none';
            inpFiltro.style.display = (selEtapa2.value !== 'ler_ultima_peticao' || modoPetState === 'simples') ? '' : 'none';
        }

        petBox.append(rowModoPet, grpPanel, analisePanel);

        function syncEtapa2UI() {
            const op = OPCOES_ETAPA2.find(x => x.value === selEtapa2.value) || OPCOES_ETAPA2[0];
            inpFiltro.placeholder = op.placeholder;
            selRotina.style.display = selEtapa2.value === 'executar_rotina' ? '' : 'none';
            const ehPet = selEtapa2.value === 'ler_ultima_peticao';
            petBox.style.display = ehPet ? 'flex' : 'none';
            if (ehPet) {
                syncPeticaoSubUI();
            } else {
                inpFiltro.style.display = '';
            }
        }
        selEtapa2.addEventListener('change', syncEtapa2UI);
        renderCondicoes();
        syncEtapa2UI();
        box2.append(tit2, selEtapa2, selRotina, petBox, inpFiltro);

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
                vz.textContent = (selEtapa2.value === 'ler_ultima_peticao' && modoPetState === 'grupo')
                    ? 'O Grupo Pronto já executa automaticamente as ações de cada regra casada. Você pode adicionar ações extras aqui se desejar.'
                    : 'Nenhuma ação adicionada (a regra fará apenas a leitura da etapa 2). Clique em "➕ Adicionar ação" para encadear ações.';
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
                let achouNoCatalogo = false;
                for (const g of catalogo) {
                    const og = document.createElement('optgroup');
                    og.label = g.grupo;
                    for (const it of g.itens) {
                        const o = document.createElement('option');
                        const payload = { ...it };
                        delete payload.label;
                        o.value = JSON.stringify(payload);
                        o.textContent = it.label;
                        if (ac.id === it.id || (ac.origem === it.origem && ac.nome === it.nome)) {
                            o.selected = true;
                            achouNoCatalogo = true;
                        }
                        og.appendChild(o);
                    }
                    sel.appendChild(og);
                }
                if (!achouNoCatalogo && ac && ac.nome) {
                    const oCust = document.createElement('option');
                    oCust.value = JSON.stringify(ac);
                    oCust.textContent = `⭐ ${ac.nome}`;
                    oCust.selected = true;
                    sel.insertBefore(oCust, sel.firstChild);
                }
                sel.addEventListener('change', () => {
                    try { acoesState[idx] = JSON.parse(sel.value); } catch (_) {}
                });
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

        // Aplicar preset selecionado do Módulo Petição (preenche nome, condições e ações!)
        btnAplicarPreset.onclick = () => {
            if (!petApi || !selPreset.value) return;
            const rg = petApi.obterRegraPorId(selPreset.value);
            if (!rg) return;
            inpNome.value = rg.nome;
            analiseState.combinador = (rg.analise && rg.analise.combinador) || 'E';
            analiseState.condicoes = JSON.parse(JSON.stringify((rg.analise && rg.analise.condicoes) || []));
            selComb.value = analiseState.combinador;
            renderCondicoes();
            acoesState.length = 0;
            for (const a of (rg.acoes || [])) acoesState.push(JSON.parse(JSON.stringify(a)));
            renderAcoesModal();
        };

        btnAddAcao.onclick = () => {
            const primeiro = catalogo[0] && catalogo[0].itens[0]
                ? (() => { const p = { ...catalogo[0].itens[0] }; delete p.label; return p; })()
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
            const etapa2Out = {
                tipo: selEtapa2.value,
                filtro: inpFiltro.value.trim(),
                rotinaId: selRotina.value || 'resumo_processo',
            };
            let nomeDefault = `${opLbl}${acoesState.length ? ' → ' + acoesState[0].nome : ''}`;
            if (selEtapa2.value === 'ler_ultima_peticao') {
                etapa2Out.modoPeticao = modoPetState;
                if (modoPetState === 'grupo') {
                    etapa2Out.grupoPeticao = selGrupoPet.value || 'todos';
                    const grp = petApi && petApi.GRUPOS.find(g => g.id === etapa2Out.grupoPeticao);
                    nomeDefault = grp ? `Petição — Grupo ${grp.nome}` : 'Petição — Todos os grupos';
                } else if (modoPetState === 'analise') {
                    etapa2Out.analise = {
                        combinador: analiseState.combinador || 'E',
                        condicoes: analiseState.condicoes.filter(c => c && (Array.isArray(c.condicoes) || String(c.valor || '').trim() || c.campo === 'eh_perito')),
                    };
                    if (txtApi) nomeDefault = `Análise: ${txtApi.descreverAnalise(etapa2Out.analise).slice(0, 55)}`;
                }
            }
            const novaRegra = {
                id: r.id,
                nome: inpNome.value.trim() || nomeDefault,
                ativa: cbAtiva.checked,
                gatilho: 'ao_abrir_processo',
                etapa2: etapa2Out,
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
        descreverRegra,
        executarRegra,
        executarRegrasAoAbrir,
        resetarExecucaoAuto,
        abrirModalRegra,
        Texto: window.PjeRoboTexto,
        Peticao: window.PjeRoboPeticao,
    };
})();
