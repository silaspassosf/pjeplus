'use strict';
// Script/pjeactions/robo_pje.js — Robô PJe: regras automáticas "Ao abrir processo"
// Etapas: 1) Ao abrir processo -> 2) Leitura/Condição (GIGS, Tarefa, Última Petição [Regras Prontas + Padrão Análise + Partes/Timeline], Rotina) -> 3+) Ações PJeActions / Módulos

(function () {
    const STORAGE_KEY = 'pjeactions_robo_regras_v1';
    const STORAGE_ROTINAS_KEY = 'pjeactions_robo_rotinas_estado_v1';
    const STORAGE_PET_REGRAS_KEY = 'pjeactions_robo_peticao_regras_v1';
    const MODAL_ID = 'pjeactions-robo-modal';
    const MODAL_PET_ID = 'pjeactions-robo-peticao-modal';

    const OPCOES_ETAPA2 = [
        { value: 'ler_gigs', label: '📋 Ler os GIGS ativos', placeholder: 'Filtro opcional (ex.: xs; prazo; homolog) — vazio sempre passa' },
        { value: 'ler_tarefa', label: '📌 Ler tarefa do Processo', placeholder: 'Filtro opcional (ex.: Análise; Sobrestamento) — vazio sempre passa' },
        { value: 'ler_ultima_peticao', label: '📄 Ler última petição', placeholder: 'Filtro simples opcional — ou use Regras Prontas / Padrão Análise abaixo' },
        { value: 'ler_rascunho_timeline', label: '📝 Reconhecer rascunho na timeline', placeholder: 'Filtro opcional (ex.: comunicacao; intimacao; mandado; despacho; certidao) — vazio detecta qualquer rascunho' },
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

    // ── Rotinas Próprias (Petição / Triagem): estado ON/OFF + regras próprias ─
    function carregarEstadoRotinas() {
        try {
            const raw = localStorage.getItem(STORAGE_ROTINAS_KEY);
            const obj = raw ? JSON.parse(raw) : {};
            return {
                peticao: Boolean(obj && obj.peticao),
                triagem: Boolean(obj && obj.triagem),
                dom: Boolean(obj && obj.dom),
            };
        } catch (_) {
            return { peticao: false, triagem: false, dom: false };
        }
    }

    function isRotinaAtiva(id) {
        const st = carregarEstadoRotinas();
        return Boolean(st[id]);
    }

    function setRotinaAtiva(id, ativa) {
        const st = carregarEstadoRotinas();
        st[id] = Boolean(ativa);
        try {
            localStorage.setItem(STORAGE_ROTINAS_KEY, JSON.stringify(st));
        } catch (e) {
            console.warn('[RoboPJe] Erro ao salvar estado das rotinas:', e);
        }
        return st;
    }

    function _gerarRegrasPeticaoPadrao() {
        const petApi = window.PjeRoboPeticao;
        if (!petApi || !Array.isArray(petApi.REGRAS_PRONTAS)) return [];
        return petApi.REGRAS_PRONTAS.map(rg => {
            const conv = petApi.converterRegraProntaParaRobo(rg);
            if (conv) conv.grupo = rg.grupo || 'analise';
            return conv;
        }).filter(Boolean);
    }

    function carregarRegrasPeticao() {
        try {
            const raw = localStorage.getItem(STORAGE_PET_REGRAS_KEY);
            if (raw) {
                const arr = JSON.parse(raw);
                if (Array.isArray(arr)) return arr;
            }
        } catch (_) {}
        const padrao = _gerarRegrasPeticaoPadrao();
        if (padrao.length) salvarRegrasPeticao(padrao);
        return padrao;
    }

    function salvarRegrasPeticao(lista) {
        try {
            localStorage.setItem(STORAGE_PET_REGRAS_KEY, JSON.stringify(Array.isArray(lista) ? lista : []));
        } catch (e) {
            console.warn('[RoboPJe] Erro ao salvar regras da rotina Petição:', e);
        }
    }

    function resetarRegrasPeticao() {
        const padrao = _gerarRegrasPeticaoPadrao();
        salvarRegrasPeticao(padrao);
        return padrao;
    }

    function importarGrupoPeticaoComoRegras(grupoId) {
        const petApi = window.PjeRoboPeticao;
        if (!petApi) return 0;
        const prontas = petApi.obterRegrasDoGrupo(grupoId);
        const atuais = carregarRegras();
        let adicionadas = 0;
        for (const rg of prontas) {
            const conv = petApi.converterRegraProntaParaRobo(rg);
            if (!conv) continue;
            const idx = atuais.findIndex(x => x.id === conv.id);
            if (idx >= 0) atuais[idx] = conv;
            else {
                atuais.push(conv);
                adicionadas++;
            }
        }
        salvarRegras(atuais);
        return adicionadas || prontas.length;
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

    registrarRotina('reconhecer_rascunho_timeline', {
        nome: 'Reconhecer rascunho na timeline e abrir tarefa',
        descricao: 'Detecta minutas/rascunhos não assinados na timeline e abre automaticamente a tarefa respectiva (comunicações, despacho/decisão/sentença ou anexar).',
        fn: async (ctx) => {
            const r = await lerRascunhosTimeline(ctx.idProc, ctx.parametro || '');
            if (!r.encontrado) {
                return { casou: false, resumo: r.resumo, dados: r };
            }
            if (r.url) _abrirUrlTarefa(r.url);
            return {
                casou: true,
                resumo: `${r.resumo} → abrindo ${r.url}`,
                url: r.url,
                dados: r,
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

    function _abrirUrlTarefa(url) {
        if (!url) return false;
        try {
            if (typeof GM_openInTab === 'function') {
                GM_openInTab(url, { active: false, insert: true });
                return true;
            }
        } catch (_) {}
        window.open(url, '_blank');
        return true;
    }

    function _classificarRascunhoTimeline(doc, idProc, tarefaAtual) {
        const tipoNorm = _norm(doc && doc.tipo || '');
        const tituloNorm = _norm(doc && doc.titulo || '');
        const origin = location.origin;

        const ehComunicacao = [
            'intimacao', 'notificacao', 'edital', 'mandado', 'oficio',
            'carta', 'citacao', 'comunicacao', 'expediente', 'requisicao',
        ].some(k => tipoNorm.includes(k) || tituloNorm.includes(k));

        if (ehComunicacao) {
            return {
                categoria: 'comunicacao',
                labelCategoria: 'Minuta de Comunicação',
                url: `${origin}/pjekz/processo/${idProc}/comunicacoesprocessuais/minutas`,
            };
        }

        const ehAtoJudicial = ['despacho', 'decisao', 'sentenca'].some(k => tipoNorm.includes(k));
        if (ehAtoJudicial && tarefaAtual && tarefaAtual.idTarefa) {
            const nomeT = _norm(tarefaAtual.nomeTarefa || '');
            const rawT = tarefaAtual.raw || {};
            const rota = rawT.caminhoRecursoTarefa
                || (nomeT.includes('assinar') ? 'assinar' : 'minutar');
            return {
                categoria: 'ato_judicial',
                labelCategoria: `Minuta de ${doc.tipo || 'Ato Judicial'}`,
                url: `${origin}/pjekz/processo/${idProc}/tarefa/${tarefaAtual.idTarefa}/${rota}`,
            };
        }

        return {
            categoria: 'documento',
            labelCategoria: `Rascunho de ${(doc && doc.tipo) || 'Documento'}`,
            url: `${origin}/pjekz/processo/${idProc}/documento/anexar`,
        };
    }

    async function lerRascunhosTimeline(idProc, filtro = '') {
        const tl = await window.PjeActionsApi.getTimelineCacheada(idProc, { forcar: true });
        const lista = Array.isArray(tl) ? tl : [];
        const brutos = lista.filter(x => x && x.id && !x.idSignatario && !x.data);
        if (!brutos.length) {
            return {
                encontrado: false,
                total: 0,
                itens: [],
                principal: null,
                url: '',
                texto: '',
                resumo: 'Nenhum rascunho não assinado na timeline',
            };
        }

        const precisaTarefa = brutos.some(d => ['despacho', 'decisao', 'sentenca'].some(k => _norm(d.tipo || '').includes(k)));
        const tarefaAtual = precisaTarefa ? await lerTarefaProcesso(idProc).catch(() => null) : null;

        const classificados = brutos.map(doc => {
            const cls = _classificarRascunhoTimeline(doc, idProc, tarefaAtual);
            return {
                id: doc.id,
                tipo: doc.tipo || '',
                titulo: doc.titulo || '',
                categoria: cls.categoria,
                labelCategoria: cls.labelCategoria,
                url: cls.url,
                texto: `${doc.tipo || ''} ${doc.titulo || ''} ${cls.categoria} ${cls.labelCategoria}`.trim(),
                raw: doc,
            };
        });

        const filtrados = filtro ? classificados.filter(it => _casarFiltro(it.texto, filtro)) : classificados;
        if (!filtrados.length) {
            return {
                encontrado: false,
                total: 0,
                itens: [],
                principal: null,
                url: '',
                texto: classificados.map(i => i.texto).join('\n'),
                resumo: `Nenhum rascunho casou com "${filtro}" (encontrados: ${classificados.map(i => i.tipo || i.titulo).join(', ')})`,
            };
        }

        const principal = filtrados[0];
        return {
            encontrado: true,
            total: filtrados.length,
            itens: filtrados,
            principal,
            url: principal.url,
            texto: filtrados.map(i => i.texto).join('\n'),
            resumo: `${filtrados.length} rascunho(s): ${principal.tipo || principal.titulo || principal.labelCategoria} (${principal.labelCategoria})`,
        };
    }

    async function lerPartesProcesso(idProc) {
        const res = await window.PjeActionsApi.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`);
        const data = (res && res.data && typeof res.data === 'object') ? res.data : {};
        const autores = Array.isArray(data.ATIVO) ? data.ATIVO : [];
        const reus = Array.isArray(data.PASSIVO) ? data.PASSIVO : [];
        const terceiros = Array.isArray(data.TERCEIROS) ? data.TERCEIROS
            : (Array.isArray(data.OUTROS) ? data.OUTROS : []);

        const advogados = [];
        for (const p of [...autores, ...reus]) {
            for (const rep of (p && Array.isArray(p.representantes) ? p.representantes : [])) {
                if (rep && rep.nome) advogados.push(String(rep.nome).trim());
            }
        }
        const reuTemAdvogado = reus.some(r =>
            r && Array.isArray(r.representantes) && r.representantes.some(rep => rep && String(rep.nome || '').trim())
        );
        const textoTerceiros = terceiros
            .map(t => `${(t && t.nome) || ''} ${(t && t.tipo) || ''} ${(t && t.papel) || ''}`.trim())
            .join(' | ');
        const textoTodasPartes = [...autores, ...reus, ...terceiros]
            .map(p => `${(p && p.nome) || ''} ${(p && p.tipo) || ''}`.trim())
            .join(' | ');

        return {
            autores,
            reus,
            terceiros,
            advogados,
            reuTemAdvogado,
            textoTerceiros,
            textoTodasPartes,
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
            doc.papelUsuario, doc.tipoUsuario, doc.perfilUsuario,
            doc.nomeUsuario, doc.criador, doc.signatario,
            doc.tipo, doc.tipoDocumento, doc.titulo, doc.descricao,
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
                if (pdfLib.GlobalWorkerOptions && !pdfLib.GlobalWorkerOptions.workerSrc) {
                    pdfLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.worker.min.js';
                }
                const task = pdfLib.getDocument({ data: new Uint8Array(buf), disableWorker: true, verbosity: 0 });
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

        const pet = docs.find(d => !_ehDocumentoInternoJuizo(d)) || docs[0] || null;
        if (!pet) {
            return {
                encontrada: false, texto: '', textoConteudo: '', tipo: '', titulo: '', descricao: '',
                ehPerito: false, timelineDocs: docs, resumo: 'Nenhuma petição encontrada na timeline',
            };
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
            assinante: (window.PjeRoboTexto && window.PjeRoboTexto.extrairNomeAssinante(textoConteudo)) || '',
            timelineDocs: docs,
            preview: textoConteudo.slice(0, 160),
            resumo: `${tipo}${titulo ? ' — ' + titulo : ''} (Id ${idUnico})`,
        };
    }

    async function _enriquecerContextoPeticao(idProc, leitura, meta) {
        const ctx = { ...leitura };
        if (!meta) return ctx;

        const promessas = [];
        if (meta.tarefa) {
            promessas.push(
                lerTarefaProcesso(idProc)
                    .then(t => { ctx.tarefa = t.nomeTarefa || ''; if (!ctx.fase) ctx.fase = t.fase || ''; })
                    .catch(() => {})
            );
        }
        if (meta.fase && !meta.tarefa) {
            promessas.push(
                window.PjeActionsApi.getFaseProcesso(idProc)
                    .then(f => { ctx.fase = f || ''; })
                    .catch(() => {})
            );
        }
        if (meta.partes) {
            promessas.push(
                lerPartesProcesso(idProc)
                    .then(p => { ctx.partes = p; })
                    .catch(() => {})
            );
        }
        await Promise.all(promessas);

        if (meta.timeline) {
            const docs = Array.isArray(ctx.timelineDocs) ? ctx.timelineDocs : [];
            const _tipoAto = (d) => {
                const t = _norm(d && (d.tipo || d.tipoDocumento || d.titulo || ''));
                if (t.startsWith('sentenca')) return 'sentenca';
                if (t.startsWith('decisao')) return 'decisao';
                if (t.startsWith('despacho')) return 'despacho';
                return '';
            };
            const ultAtoDoc = docs.find(d => Boolean(_tipoAto(d)));
            if (ultAtoDoc) {
                ctx.ultimoAtoJudicial = {
                    id: ultAtoDoc.id || ultAtoDoc.idDocumento,
                    tipo: _tipoAto(ultAtoDoc),
                    titulo: ultAtoDoc.titulo || ultAtoDoc.descricao || '',
                };
            }

            const pedidos = meta.atosJudiciais || {};
            ctx.textosAtosJudiciais = {};
            const cacheTextoDoc = new Map();
            const lerDoc = async (doc) => {
                const idD = doc && (doc.id || doc.idDocumento);
                if (!idD) return '';
                if (cacheTextoDoc.has(idD)) return cacheTextoDoc.get(idD);
                const txt = await _extrairTextoConteudoDoc(idProc, idD).catch(() => '');
                cacheTextoDoc.set(idD, txt);
                return txt;
            };

            for (const [tipoPedido, qtd] of Object.entries(pedidos)) {
                const filtrados = docs.filter(d => {
                    const ta = _tipoAto(d);
                    if (!ta) return false;
                    return tipoPedido === 'qualquer' ? true : ta === tipoPedido;
                }).slice(0, qtd);
                const textos = [];
                for (const d of filtrados) {
                    textos.push(await lerDoc(d));
                }
                ctx.textosAtosJudiciais[tipoPedido] = textos;
            }
        }
        return ctx;
    }

    function _combinarMetasGrupo(grupoId) {
        const res = { fase: false, tarefa: false, partes: false, timeline: false, atosJudiciais: {} };
        if (!window.PjeRoboPeticao || !window.PjeRoboTexto) return res;
        for (const rg of window.PjeRoboPeticao.obterRegrasDoGrupo(grupoId)) {
            const m = window.PjeRoboTexto.analisePrecisaMeta(rg.analise);
            res.fase = res.fase || m.fase;
            res.tarefa = res.tarefa || m.tarefa;
            res.partes = res.partes || m.partes;
            res.timeline = res.timeline || m.timeline;
            for (const [k, q] of Object.entries(m.atosJudiciais || {})) {
                res.atosJudiciais[k] = Math.max(res.atosJudiciais[k] || 0, q);
            }
        }
        return res;
    }

    // ── Catálogo de ações disponíveis (Etapa 3+) — 100% PJeActions + Módulos ─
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
                { origem: 'modulo', id: 'mod_alvara_elaborar', nome: 'Alvará: Elaborar', label: '⚖️ Alvará: Elaborar' },
                { origem: 'modulo', id: 'mod_saldo', nome: 'Saldo Alvará', label: '🏦 Saldo Alvará' },
                { origem: 'modulo', id: 'mod_debito', nome: 'Registrar Débito', label: '💰 Registrar Débito' },
                { origem: 'modulo', id: 'mod_abrir_tarefa_rascunho', nome: 'Abrir tarefa do rascunho', label: '📂 Abrir tarefa do rascunho' },
            ],
        });

        return gruposOut;
    }

    async function executarAcaoPasso(acao, ctx = null) {
        if (!acao) return { ok: false, erro: 'Ação inválida' };
        if (acao.origem === 'modulo') {
            if (acao.id === 'mod_abrir_tarefa_rascunho') {
                let url = ctx && ctx.leitura && ctx.leitura.url ? ctx.leitura.url : '';
                if (!url) {
                    const idProc = (ctx && ctx.idProc)
                        || (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function' ? window.PjeActionsApi.getIdProcesso() : null);
                    if (idProc) {
                        const rRasc = await lerRascunhosTimeline(idProc);
                        url = rRasc && rRasc.url ? rRasc.url : '';
                    }
                }
                if (!url) throw new Error('Nenhum rascunho não assinado encontrado para abrir');
                _abrirUrlTarefa(url);
                return { ok: true, url };
            }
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
                case 'mod_alvara_elaborar':
                    if (window.PjeAlvara && typeof window.PjeAlvara.abrir === 'function') {
                        await window.PjeAlvara.abrir();
                        return { ok: true };
                    }
                    throw new Error('Módulo Alvará não disponível');
                case 'mod_saldo': {
                    const btnSaldo = document.querySelector('#pjeactions-dock-root button[data-mod-id="mod_saldo"]');
                    if (btnSaldo) { btnSaldo.click(); return { ok: true }; }
                    if (window.Alv?.siscondj?.copiarSaldoProcesso) {
                        const num = window.Alv.siscondj.numeroProcessoDaPagina?.();
                        if (!num) throw new Error('Número do processo não encontrado');
                        await window.Alv.siscondj.copiarSaldoProcesso(num);
                        return { ok: true };
                    }
                    throw new Error('Módulo Saldo Alvará não disponível');
                }
                case 'mod_debito': window.PjeRegistrarDebito?.executar?.(); return { ok: true };
                default: throw new Error(`Módulo desconhecido: ${acao.id}`);
            }
        }
        if (window.PjeActionsApi && typeof window.PjeActionsApi.executarPorNome === 'function') {
            const cat = (acao.id && String(acao.id).includes('::')) ? String(acao.id).split('::')[0] : '';
            return window.PjeActionsApi.executarPorNome(cat, acao.nome, { toastFn: _toast });
        }
        throw new Error('PjeActionsApi.executarPorNome indisponível');
    }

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
        const acsTxt = (reg.acoes && reg.acoes.length) ? ` → ${reg.acoes.map(a => a.nome).join(' + ')}` : '';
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
                const meta = _combinarMetasGrupo(grpId);
                const ctxPet = await _enriquecerContextoPeticao(idProc, leitura, meta);
                const resGrp = window.PjeRoboPeticao.avaliarGrupoPeticao(grpId, ctxPet);
                casou = resGrp.casou;
                if (resGrp.casou && resGrp.regra) {
                    leitura.resumo = `${leitura.resumo} → casou [${resGrp.regra.grupo.toUpperCase()}] ${resGrp.regra.nome}`;
                    acoesDinamicas = resGrp.acoes || [];
                }
            } else if (etapa2.modoPeticao === 'analise' && window.PjeRoboTexto) {
                const analise = etapa2.analise || { combinador: 'E', condicoes: [] };
                const meta = window.PjeRoboTexto.analisePrecisaMeta(analise);
                const ctxPet = await _enriquecerContextoPeticao(idProc, leitura, meta);
                casou = window.PjeRoboTexto.avaliarAnalise(ctxPet, analise);
                if (etapa2.filtro && casou) {
                    casou = _casarFiltro(leitura.texto, etapa2.filtro);
                }
            } else {
                casou = _casarFiltro(leitura.texto, etapa2.filtro);
            }
        } else if (etapa2.tipo === 'ler_rascunho_timeline') {
            leitura = await lerRascunhosTimeline(idProc, etapa2.filtro || '');
            casou = Boolean(leitura && leitura.encontrado);
            const acoesCfg = Array.isArray(regra.acoes) ? regra.acoes : [];
            if (casou && !acoesCfg.length && leitura.url) {
                acoesDinamicas = [{ origem: 'modulo', id: 'mod_abrir_tarefa_rascunho', nome: 'Abrir tarefa do rascunho' }];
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
                const r = await executarAcaoPasso(acao, { idProc, leitura });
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

    async function executarRotinaPeticao(idProcArg, { manual = false } = {}) {
        const idProc = idProcArg || (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function'
            ? window.PjeActionsApi.getIdProcesso()
            : null);
        if (!idProc) {
            if (manual) _toast('⚠️ Abra um processo (/detalhe) para executar a rotina Petição.', '#b45309', 3500);
            return { ok: false, erro: 'Processo não detectado em /detalhe' };
        }

        const regrasAtivas = carregarRegrasPeticao().filter(r => r && r.ativa !== false);
        if (!regrasAtivas.length) {
            if (manual) _toast('📄 Rotina Petição sem regras ativas.', '#b45309', 3500);
            return { ok: true, executada: false, motivo: 'sem_regras_ativas' };
        }

        if (manual) _toast('⏳ [Rotina Petição] Lendo última petição...', '#1d4ed8', 2500);

        const leitura = await lerUltimaPeticao(idProc);
        if (!leitura.encontrada) {
            if (manual) _toast('📄 [Rotina Petição] Nenhuma petição encontrada na timeline.', '#b45309', 4000);
            return { ok: true, executada: false, motivo: 'sem_peticao', leitura };
        }

        // Combina metadados necessários de todas as regras ativas (faz cada fetch 1 única vez)
        const meta = { fase: false, tarefa: false, partes: false, timeline: false, atosJudiciais: {} };
        if (window.PjeRoboTexto) {
            for (const reg of regrasAtivas) {
                const analise = reg.etapa2 && reg.etapa2.analise;
                if (!analise) continue;
                const m = window.PjeRoboTexto.analisePrecisaMeta(analise);
                meta.fase = meta.fase || m.fase;
                meta.tarefa = meta.tarefa || m.tarefa;
                meta.partes = meta.partes || m.partes;
                meta.timeline = meta.timeline || m.timeline;
                for (const [k, q] of Object.entries(m.atosJudiciais || {})) {
                    meta.atosJudiciais[k] = Math.max(meta.atosJudiciais[k] || 0, q);
                }
            }
        }
        const ctxPet = await _enriquecerContextoPeticao(idProc, leitura, meta);

        let regraCasada = null;
        for (const reg of regrasAtivas) {
            const et2 = reg.etapa2 || {};
            let ok = false;
            if (et2.modoPeticao === 'analise' && et2.analise && window.PjeRoboTexto) {
                ok = window.PjeRoboTexto.avaliarAnalise(ctxPet, et2.analise);
            } else if (et2.filtro) {
                ok = _casarFiltro(ctxPet.texto, et2.filtro);
            }
            if (ok) {
                regraCasada = reg;
                break;
            }
        }

        if (!regraCasada) {
            const msg = `📄 [Rotina Petição] Nenhuma regra casou (${leitura.resumo})`;
            console.log('[RoboPJe]', msg);
            if (manual) _toast(msg, '#b45309', 4500);
            return { ok: true, executada: false, motivo: 'nenhuma_regra_casou', leitura };
        }

        const acoes = Array.isArray(regraCasada.acoes) ? regraCasada.acoes : [];
        const resultadosAcoes = [];
        for (const acao of acoes) {
            try {
                const r = await executarAcaoPasso(acao, { idProc, leitura });
                resultadosAcoes.push({ acao: acao.nome, ok: true, resultado: r });
            } catch (err) {
                console.error('[RoboPJe][Petição] Erro na ação', acao.nome, err);
                resultadosAcoes.push({ acao: acao.nome, ok: false, erro: err && err.message ? err.message : String(err) });
            }
        }

        const resumoFinal = `📄 [Petição → ${regraCasada.nome}] ${leitura.resumo}` +
            (acoes.length ? `\nAções (${resultadosAcoes.filter(r => r.ok).length}/${acoes.length}): ${acoes.map(a => a.nome).join(' → ')}` : '');
        console.log('[RoboPJe]', resumoFinal);
        _toast(resumoFinal, '#15803d', 5200);
        return { ok: true, executada: true, regra: regraCasada, leitura, acoes: resultadosAcoes };
    }

    function _ehRegraTriagem(reg) {
        if (!reg) return false;
        if (/^triagem/i.test(String(reg.nome || '').trim())) return true;
        if (/triagem/i.test(String(reg.id || ''))) return true;
        if (reg.etapa2 && /triagem/i.test(String(reg.etapa2.rotinaId || ''))) return true;
        return false;
    }

    async function executarRotinaTriagem(idProcArg, { manual = false } = {}) {
        const idProc = idProcArg || (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function'
            ? window.PjeActionsApi.getIdProcesso()
            : null);
        if (!idProc) {
            if (manual) _toast('⚠️ Abra um processo (/detalhe) para executar Triagem.', '#b45309', 3500);
            return { ok: false, erro: 'Processo não detectado em /detalhe' };
        }
        if (manual) _toast('⏳ [Triagem] Analisando Petição Inicial e executando fluxo...', '#1d4ed8', 2800);

        if (window.PjeTriagem && typeof window.PjeTriagem.executarFluxoAutomatico === 'function') {
            const rFluxo = await window.PjeTriagem.executarFluxoAutomatico(idProc);
            return { ok: Boolean(rFluxo && rFluxo.ok !== false), executada: true, ...rFluxo };
        }
        if (window.PjeTriagem && typeof window.PjeTriagem.executar === 'function') {
            const rAnalise = await window.PjeTriagem.executar(idProc, { forcar: true });
            if (manual && rAnalise && rAnalise.resumo) {
                _toast(`🧭 [Triagem] ${rAnalise.resumo}`, '#15803d', 4800);
            }
            return { ok: true, executada: true, triagem: rAnalise };
        }
        const regrasTri = carregarRegras().filter(r => r && r.ativa !== false && _ehRegraTriagem(r));
        if (!regrasTri.length) {
            if (manual) _toast('🧭 [Rotina Triagem] Nenhuma regra de Triagem ativa.', '#b45309', 3800);
            return { ok: true, executada: false, motivo: 'sem_regras_triagem' };
        }
        const saida = [];
        for (const reg of regrasTri) {
            saida.push(await executarRegra(reg, { manual }));
        }
        return { ok: true, executada: saida.some(x => x && x.executada), resultados: saida };
    }

    async function executarRotinaDom(idProcArg, { manual = false, simular = false } = {}) {
        const idProc = idProcArg || (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function'
            ? window.PjeActionsApi.getIdProcesso()
            : null);
        if (!idProc) {
            if (manual) _toast('⚠️ Abra um processo (/detalhe) para executar Domicílio Eletrônico.', '#b45309', 3500);
            return { ok: false, erro: 'Processo não detectado em /detalhe' };
        }
        if (!window.PjeDom || typeof window.PjeDom.executar !== 'function') {
            if (manual) _toast('⚠️ Módulo Domicílio Eletrônico não carregado.', '#b45309', 3500);
            return { ok: false, erro: 'PjeDom indisponível' };
        }
        if (manual) _toast('⏳ [DOM] Analisando expedientes e executando fluxo...', '#1d4ed8', 2800);
        // Automático (ao abrir): só age em processo com chip DOM na fase de conhecimento.
        const r = await window.PjeDom.executar(idProc, { simular, exigirChip: !manual });
        if (manual && r && r.resumo) _toast('📮 ' + r.resumo, r.ok === false ? '#b91c1c' : '#15803d', 6000);
        return r;
    }

    async function executarRegrasAoAbrir(idProc) {
        if (!idProc || _executando) return [];
        const chave = `${idProc}:${window.location.pathname}`;
        if (_ultimoProcAuto === chave) return [];

        const rotPetOn = isRotinaAtiva('peticao');
        const rotTriOn = isRotinaAtiva('triagem');
        const rotDomOn = isRotinaAtiva('dom');
        const ativasExtras = carregarRegras().filter(r => r && r.ativa && !_ehRegraTriagem(r));
        if (!rotPetOn && !rotTriOn && !rotDomOn && !ativasExtras.length) return [];

        _ultimoProcAuto = chave;
        _executando = true;
        const saida = [];
        try {
            if (rotPetOn) {
                try {
                    const rPet = await executarRotinaPeticao(idProc, { manual: false });
                    saida.push({ id: 'rotina_peticao', nome: 'Rotina Petição', ...rPet });
                } catch (err) {
                    console.error('[RoboPJe] Falha na rotina Petição:', err);
                    saida.push({ id: 'rotina_peticao', nome: 'Rotina Petição', ok: false, erro: String(err) });
                }
            }
            if (rotTriOn) {
                try {
                    const rTri = await executarRotinaTriagem(idProc, { manual: false });
                    saida.push({ id: 'rotina_triagem', nome: 'Rotina Triagem', ...rTri });
                } catch (err) {
                    console.error('[RoboPJe] Falha na rotina Triagem:', err);
                    saida.push({ id: 'rotina_triagem', nome: 'Rotina Triagem', ok: false, erro: String(err) });
                }
            }
            if (rotDomOn) {
                try {
                    const rDom = await executarRotinaDom(idProc, { manual: false });
                    saida.push({ id: 'rotina_dom', nome: 'Rotina Domicílio Eletrônico', ...rDom });
                } catch (err) {
                    console.error('[RoboPJe] Falha na rotina DOM:', err);
                    saida.push({ id: 'rotina_dom', nome: 'Rotina Domicílio Eletrônico', ok: false, erro: String(err) });
                }
            }
            for (const regra of ativasExtras) {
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
    function abrirModalRegra(regraExistente, onSaved, opts = {}) {
        const prev = document.getElementById(MODAL_ID);
        if (prev) prev.remove();

        const destinoPeticao = opts && opts.destino === 'peticao';
        const editando = !!regraExistente;
        const r = regraExistente
            ? JSON.parse(JSON.stringify(regraExistente))
            : {
                id: (destinoPeticao ? 'pet_' : 'regra_') + Date.now().toString(36),
                nome: '',
                ativa: true,
                grupo: destinoPeticao ? 'personalizada' : undefined,
                gatilho: 'ao_abrir_processo',
                etapa2: {
                    tipo: destinoPeticao ? 'ler_ultima_peticao' : 'ler_gigs',
                    filtro: '',
                    rotinaId: 'resumo_processo',
                    modoPeticao: 'analise',
                    grupoPeticao: 'apagar',
                    analise: { combinador: 'E', condicoes: [{ campo: 'texto', op: 'contem', valor: '' }] },
                },
                acoes: [],
            };

        if (!r.etapa2) r.etapa2 = { tipo: 'ler_gigs', filtro: '', rotinaId: 'resumo_processo' };
        if (!r.etapa2.modoPeticao) r.etapa2.modoPeticao = r.etapa2.filtro ? 'simples' : 'analise';
        if (!r.etapa2.grupoPeticao) r.etapa2.grupoPeticao = 'apagar';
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
        dlg.style.cssText = 'width:660px;max-width:96vw;max-height:92vh;background:#fff;border-radius:12px;' +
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
        inpNome.placeholder = 'Nome da regra (ex.: Análise: CENSEC sem CCS → CENSEC + Def CENSEC)';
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

        // ── Painel dedicado de "Ler última petição" ──
        const petBox = document.createElement('div');
        petBox.id = 'robo-peticao-box';
        petBox.style.cssText = 'display:none;flex-direction:column;gap:8px;padding:9px 10px;border-radius:8px;background:#fff;border:1px solid #cbd5e1;';

        const rowModoPet = document.createElement('div');
        rowModoPet.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap;';
        const modosPet = [
            { id: 'analise', label: '🔍 Regras Prontas & Padrão Análise' },
            { id: 'grupo', label: '📦 Grupo em cascata (1 regra)' },
            { id: 'simples', label: '✏️ Filtro simples' },
        ];
        let modoPetState = r.etapa2.modoPeticao || 'analise';
        const modoBtns = new Map();

        // Painel: Grupo em cascata + botão importar como regras individuais
        const grpPanel = document.createElement('div');
        grpPanel.style.cssText = 'display:flex;flex-direction:column;gap:6px;';
        const rowGrpSel = document.createElement('div');
        rowGrpSel.style.cssText = 'display:flex;gap:6px;align-items:center;';
        const selGrupoPet = document.createElement('select');
        selGrupoPet.id = 'robo-sel-grupo-pet';
        selGrupoPet.style.cssText = 'flex:1;padding:7px 9px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;';
        const optTodos = document.createElement('option');
        optTodos.value = 'todos';
        optTodos.textContent = `📦 Todos os grupos (${petApi ? petApi.REGRAS_PRONTAS.length : 0} regras específicas)`;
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
        const btnImportarGrupo = document.createElement('button');
        btnImportarGrupo.type = 'button';
        btnImportarGrupo.textContent = '📥 Importar individuais';
        btnImportarGrupo.title = 'Cria todas as regras específicas deste grupo individualmente no Robô PJe (já quebradas em botões do PJeActions e editáveis)';
        btnImportarGrupo.style.cssText = 'padding:6px 10px;border:none;border-radius:6px;background:#0f766e;color:#fff;font:700 11px system-ui;cursor:pointer;white-space:nowrap;';
        rowGrpSel.append(selGrupoPet, btnImportarGrupo);

        const grpInfo = document.createElement('div');
        grpInfo.style.cssText = 'font:11px system-ui;color:#475569;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:7px 9px;max-height:125px;overflow-y:auto;';
        function syncGrupoInfo() {
            if (!petApi) return;
            const lista = petApi.obterRegrasDoGrupo(selGrupoPet.value);
            grpInfo.innerHTML = `<div style="font-weight:700;color:#0f172a;margin-bottom:4px;">Regras avaliadas em ordem (cada uma dispara botões reais do PJeActions):</div>` +
                lista.map((rg, i) => `<div style="margin:2px 0;">${i + 1}. <b>${rg.nome}</b> <span style="color:#0f766e;">[${(rg.acoes || []).map(a => a.nome).join(' + ')}]</span></div>`).join('');
        }
        selGrupoPet.addEventListener('change', syncGrupoInfo);
        syncGrupoInfo();
        grpPanel.append(rowGrpSel, grpInfo);

        // Painel: Padrão Análise + Regras Prontas individuais + Filtros Partes/Timeline
        const analisePanel = document.createElement('div');
        analisePanel.style.cssText = 'display:flex;flex-direction:column;gap:8px;';

        const analiseState = {
            combinador: (r.etapa2.analise && r.etapa2.analise.combinador) || 'E',
            condicoes: Array.isArray(r.etapa2.analise && r.etapa2.analise.condicoes) && r.etapa2.analise.condicoes.length
                ? JSON.parse(JSON.stringify(r.etapa2.analise.condicoes))
                : [{ campo: 'texto', op: 'contem', valor: '' }],
        };

        // Seletor de regra específica pronta (organizada por grupo)
        const rowPreset = document.createElement('div');
        rowPreset.style.cssText = 'display:flex;gap:6px;align-items:center;';
        const selPreset = document.createElement('select');
        selPreset.id = 'robo-sel-preset-pet';
        selPreset.style.cssText = 'flex:1;padding:6px 8px;border:1px solid #93c5fd;border-radius:6px;font-size:11.5px;background:#eff6ff;color:#1e3a8a;';
        const optVazio = document.createElement('option');
        optVazio.value = '';
        optVazio.textContent = '✨ Escolher regra pronta do Módulo Petição (carrega condições + botões PJeActions)...';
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
        btnAplicarPreset.title = 'Preenche nome, filtros editáveis e os botões reais do PJeActions desta regra';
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
        btnAddCond.textContent = '➕ Adicionar filtro / condição';
        btnAddCond.title = 'Adiciona uma condição de Texto ("O texto contém"), Partes ou Timeline';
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
            const campos = (txtApi && txtApi.CAMPOS_ALVO) || [{ value: 'texto', grupo: 'Petição', label: '📄 Texto da petição', tipoUi: 'texto', tooltip: '' }];
            const opsTexto = (txtApi && txtApi.OPERADORES_TEXTO) || [{ value: 'contem', label: 'O texto contém', precisaSegundo: false, placeholder: 'Termo' }];
            const opsNum = (txtApi && txtApi.OPERADORES_NUM) || [{ value: 'eq', label: 'igual a (=)' }];

            const gruposCampos = [];
            for (const c of campos) {
                const gn = c.grupo || 'Outros';
                let g = gruposCampos.find(x => x.nome === gn);
                if (!g) { g = { nome: gn, itens: [] }; gruposCampos.push(g); }
                g.itens.push(c);
            }

            analiseState.condicoes.forEach((cond, idx) => {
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
                selCampo.style.cssText = 'padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;max-width:240px;';
                for (const g of gruposCampos) {
                    const og = document.createElement('optgroup');
                    og.label = g.nome;
                    for (const c of g.itens) {
                        const o = document.createElement('option');
                        o.value = c.value;
                        o.textContent = c.label;
                        o.title = c.tooltip || '';
                        if ((cond.campo || 'texto') === c.value) o.selected = true;
                        og.appendChild(o);
                    }
                    selCampo.appendChild(og);
                }

                const tipBadge = document.createElement('span');
                tipBadge.textContent = 'ℹ️';
                tipBadge.style.cssText = 'font-size:12px;cursor:help;user-select:none;';

                const selOp = document.createElement('select');
                selOp.style.cssText = 'flex:1;min-width:140px;padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;';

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

                r1.append(selCampo, tipBadge, selOp, btnDelC);

                // Linha 2: parâmetros editáveis (adaptados ao tipo de filtro!)
                const r2 = document.createElement('div');
                r2.style.cssText = 'display:flex;gap:5px;align-items:center;flex-wrap:wrap;';

                const selAtoTipo = document.createElement('select');
                selAtoTipo.title = 'Tipo de ato judicial na timeline a ser lido';
                selAtoTipo.style.cssText = 'padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;display:none;';
                [
                    { v: 'despacho', l: 'Despacho' },
                    { v: 'sentenca', l: 'Sentença' },
                    { v: 'decisao', l: 'Decisão' },
                    { v: 'qualquer', l: 'Qualquer ato' },
                ].forEach(it => {
                    const o = document.createElement('option');
                    o.value = it.v;
                    o.textContent = it.l;
                    if ((cond.atoTipo || 'despacho') === it.v) o.selected = true;
                    selAtoTipo.appendChild(o);
                });

                const inpAtoQtd = document.createElement('input');
                inpAtoQtd.type = 'number';
                inpAtoQtd.min = '1';
                inpAtoQtd.max = '5';
                inpAtoQtd.title = 'Quantos últimos atos judiciais verificar (1 a 5)';
                inpAtoQtd.value = cond.atoQtd || 1;
                inpAtoQtd.style.cssText = 'width:54px;padding:5px 6px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;display:none;';

                const selBool = document.createElement('select');
                selBool.style.cssText = 'flex:1;padding:5px 7px;border:1px solid #cbd5e1;border-radius:5px;font-size:12px;background:#fff;display:none;';
                [
                    { v: 'sim', l: 'Sim (verdadeiro)' },
                    { v: 'nao', l: 'Não (falso)' },
                ].forEach(it => {
                    const o = document.createElement('option');
                    o.value = it.v;
                    o.textContent = it.l;
                    if (_norm(cond.valor || 'sim') === it.v) o.selected = true;
                    selBool.appendChild(o);
                });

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

                const tipText = document.createElement('div');
                tipText.style.cssText = 'font:10.5px system-ui;color:#64748b;line-height:1.3;';

                function popularOps(tipoUi) {
                    selOp.innerHTML = '';
                    if (tipoUi === 'numero') {
                        for (const op of opsNum) {
                            const o = document.createElement('option');
                            o.value = op.value;
                            o.textContent = op.label;
                            if (cond.op === op.value) o.selected = true;
                            selOp.appendChild(o);
                        }
                        if (!opsNum.some(x => x.value === cond.op)) cond.op = 'eq';
                        selOp.value = cond.op;
                    } else {
                        for (const op of opsTexto) {
                            const o = document.createElement('option');
                            o.value = op.value;
                            o.textContent = op.label;
                            o.title = op.tooltip || '';
                            if ((cond.op || 'contem') === op.value) o.selected = true;
                            selOp.appendChild(o);
                        }
                        if (!opsTexto.some(x => x.value === cond.op)) cond.op = 'contem';
                        selOp.value = cond.op;
                    }
                }

                function syncRow(trocouCampo) {
                    const meta = campos.find(x => x.value === selCampo.value) || campos[0];
                    if (trocouCampo) {
                        cond.campo = meta.value;
                        cond.op = meta.defaultOp || 'contem';
                        if (meta.defaultValor !== undefined) cond.valor = meta.defaultValor;
                        if (meta.defaultAtoTipo) cond.atoTipo = meta.defaultAtoTipo;
                        if (meta.defaultAtoQtd) cond.atoQtd = meta.defaultAtoQtd;
                        inpVal1.value = cond.valor || '';
                        selBool.value = _norm(cond.valor || 'sim') === 'nao' ? 'nao' : 'sim';
                        selAtoTipo.value = cond.atoTipo || 'despacho';
                        inpAtoQtd.value = cond.atoQtd || 1;
                    }

                    popularOps(meta.tipoUi);
                    tipBadge.title = meta.tooltip || '';
                    selCampo.title = meta.tooltip || '';
                    tipText.textContent = meta.tooltip || '';

                    const ehBool = meta.tipoUi === 'booleano';
                    const ehNum = meta.tipoUi === 'numero';
                    const ehAto = meta.tipoUi === 'ato_timeline';

                    selOp.style.display = ehBool ? 'none' : '';
                    selBool.style.display = ehBool ? '' : 'none';
                    inpVal1.style.display = ehBool ? 'none' : '';
                    inpVal1.type = ehNum ? 'number' : 'text';
                    selAtoTipo.style.display = ehAto ? '' : 'none';
                    inpAtoQtd.style.display = ehAto ? '' : 'none';

                    const opMeta = opsTexto.find(x => x.value === selOp.value) || opsTexto[0];
                    selOp.title = (opMeta && opMeta.tooltip) || '';
                    if (!ehBool && !ehNum) {
                        inpVal1.placeholder = opMeta.placeholder || 'Termo';
                    } else if (ehNum) {
                        inpVal1.placeholder = 'Quantidade (ex.: 1)';
                    }
                    const show2 = !ehBool && !ehNum && Boolean(opMeta && opMeta.precisaSegundo);
                    inpVal2.style.display = show2 ? '' : 'none';
                    inpDist.style.display = show2 ? '' : 'none';
                    atualizarPreviewAnalise();
                }

                selCampo.onchange = () => syncRow(true);
                selOp.onchange = () => { cond.op = selOp.value; syncRow(false); };
                selBool.onchange = () => { cond.valor = selBool.value; atualizarPreviewAnalise(); };
                selAtoTipo.onchange = () => { cond.atoTipo = selAtoTipo.value; atualizarPreviewAnalise(); };
                inpAtoQtd.oninput = () => { cond.atoQtd = Math.max(1, Math.min(5, Number(inpAtoQtd.value) || 1)); atualizarPreviewAnalise(); };
                inpVal1.oninput = () => { cond.valor = inpVal1.value; atualizarPreviewAnalise(); };
                inpVal2.oninput = () => { cond.valor2 = inpVal2.value; atualizarPreviewAnalise(); };
                inpDist.oninput = () => { cond.distancia = Number(inpDist.value) || 120; atualizarPreviewAnalise(); };

                syncRow(false);
                r2.append(selAtoTipo, inpAtoQtd, selBool, inpVal1, inpVal2, inpDist);
                card.append(r1, r2, tipText);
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
                renderAcoesModal();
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

        petBox.append(rowModoPet, analisePanel, grpPanel);

        function syncEtapa2UI() {
            const op = OPCOES_ETAPA2.find(x => x.value === selEtapa2.value) || OPCOES_ETAPA2[0];
            inpFiltro.placeholder = op.placeholder;
            selRotina.style.display = selEtapa2.value === 'executar_rotina' ? '' : 'none';
            const ehPet = selEtapa2.value === 'ler_ultima_peticao';
            petBox.style.display = ehPet ? 'flex' : 'none';
            if (ehPet) syncPeticaoSubUI();
            else inpFiltro.style.display = '';
            if (typeof renderAcoesModal === 'function') renderAcoesModal();
        }
        selEtapa2.addEventListener('change', syncEtapa2UI);
        renderCondicoes();
        box2.append(tit2, selEtapa2, selRotina, petBox, inpFiltro);

        // Etapa 3+ (Ações PJeActions / Módulos — sem limite)
        const box3 = document.createElement('div');
        box3.style.cssText = 'padding:10px 12px;border-radius:8px;background:#f8fafc;border:1px solid #cbd5e1;display:flex;flex-direction:column;gap:8px;';
        const hdr3 = document.createElement('div');
        hdr3.style.cssText = 'display:flex;align-items:center;justify-content:space-between;';
        const tit3 = document.createElement('div');
        tit3.textContent = '3. Ações PJeActions / Módulos a executar (sem limite)';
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

        function _acharMetaAcao(ac) {
            if (!ac) return null;
            for (const g of catalogo) {
                for (const it of g.itens) {
                    if (ac.id === it.id || (ac.origem === it.origem && ac.nome === it.nome)) {
                        return { grupo: g.grupo, item: it };
                    }
                }
            }
            return null;
        }

        function abrirModalSelecionarAcao({ acaoAtual = null, onSelect } = {}) {
            const PICKER_ID = 'pjeactions-robo-acao-picker';
            const prevPicker = document.getElementById(PICKER_ID);
            if (prevPicker) prevPicker.remove();

            const ov = document.createElement('div');
            ov.id = PICKER_ID;
            ov.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,.62);z-index:2147483647;display:flex;align-items:center;justify-content:center;padding:16px;';

            const card = document.createElement('div');
            card.style.cssText = 'width:min(740px,96vw);max-height:86vh;background:#fff;border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.38);display:flex;flex-direction:column;overflow:hidden;font-family:system-ui,-apple-system,sans-serif;';
            card.setAttribute('role', 'dialog');
            card.setAttribute('aria-modal', 'true');
            card.setAttribute('aria-label', 'Selecionar ação ou módulo');

            const hdrP = document.createElement('div');
            hdrP.style.cssText = 'padding:12px 16px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:10px;';
            const titP = document.createElement('div');
            titP.textContent = '🎯 Selecionar Ação / Módulo';
            titP.style.cssText = 'font:700 14px system-ui;';
            const btnXP = document.createElement('button');
            btnXP.type = 'button';
            btnXP.textContent = '✕';
            btnXP.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;border-radius:6px;';
            hdrP.append(titP, btnXP);

            const barBusca = document.createElement('div');
            barBusca.style.cssText = 'padding:12px 16px 10px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;flex-direction:column;gap:8px;';

            const inpBusca = document.createElement('input');
            inpBusca.type = 'search';
            inpBusca.setAttribute('aria-label', 'Buscar ação por termos');
            inpBusca.placeholder = '🔍 Buscar por nome, tipo ou grupo (ex.: rascunho, despacho, gigs, pec, sisbajud)...';
            inpBusca.style.cssText = 'width:100%;box-sizing:border-box;padding:9px 12px;border:1.5px solid #93c5fd;border-radius:8px;font:500 13px system-ui;background:#fff;color:#0f172a;outline:none;';

            const chipsRow = document.createElement('div');
            chipsRow.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;';

            const bodyP = document.createElement('div');
            bodyP.style.cssText = 'padding:12px 16px;overflow-y:auto;flex:1;display:flex;flex-direction:column;gap:14px;';

            let grupoAtivo = '__todos__';

            function fecharPicker() {
                document.removeEventListener('keydown', onKeyPicker, true);
                ov.remove();
            }
            function onKeyPicker(ev) {
                if (ev.key === 'Escape') {
                    ev.stopPropagation();
                    fecharPicker();
                }
            }
            document.addEventListener('keydown', onKeyPicker, true);
            btnXP.onclick = fecharPicker;
            ov.addEventListener('click', ev => { if (ev.target === ov) fecharPicker(); });

            function renderChips(termoNorm) {
                chipsRow.innerHTML = '';
                const termos = termoNorm ? termoNorm.split(/\s+/).filter(Boolean) : [];
                const contar = (g) => g.itens.filter(it => {
                    if (!termos.length) return true;
                    const alvo = _norm(`${g.grupo} ${it.nome} ${it.label} ${it.origem}`);
                    return termos.every(t => alvo.includes(t));
                }).length;

                const totalGeral = catalogo.reduce((acc, g) => acc + contar(g), 0);
                const listaChips = [{ id: '__todos__', label: `Todos (${totalGeral})` }];
                for (const g of catalogo) {
                    const n = contar(g);
                    if (n > 0 || !termos.length) {
                        listaChips.push({ id: g.grupo, label: `${g.grupo} (${n})` });
                    }
                }
                for (const ch of listaChips) {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.textContent = ch.label;
                    const ativo = grupoAtivo === ch.id;
                    b.style.cssText = `padding:4px 10px;border-radius:999px;font:600 11px system-ui;cursor:pointer;border:1px solid ${ativo ? '#1d4ed8' : '#cbd5e1'};background:${ativo ? '#1d4ed8' : '#fff'};color:${ativo ? '#fff' : '#334155'};`;
                    b.onclick = () => {
                        grupoAtivo = ch.id;
                        renderListaPicker();
                    };
                    chipsRow.appendChild(b);
                }
            }

            function renderListaPicker() {
                const termoNorm = _norm(inpBusca.value || '');
                const termos = termoNorm ? termoNorm.split(/\s+/).filter(Boolean) : [];
                renderChips(termoNorm);
                bodyP.innerHTML = '';

                let totalExibidos = 0;
                for (const g of catalogo) {
                    if (grupoAtivo !== '__todos__' && grupoAtivo !== g.grupo) continue;
                    const itens = g.itens.filter(it => {
                        if (!termos.length) return true;
                        const alvo = _norm(`${g.grupo} ${it.nome} ${it.label} ${it.origem}`);
                        return termos.every(t => alvo.includes(t));
                    });
                    if (!itens.length) continue;
                    totalExibidos += itens.length;

                    const sec = document.createElement('div');
                    sec.style.cssText = 'display:flex;flex-direction:column;gap:6px;';
                    const secTit = document.createElement('div');
                    secTit.textContent = `${g.grupo} (${itens.length})`;
                    secTit.style.cssText = 'font:700 11.5px system-ui;color:#475569;text-transform:uppercase;letter-spacing:.3px;padding-bottom:3px;border-bottom:1px solid #e2e8f0;';

                    const grid = document.createElement('div');
                    grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:6px;';

                    for (const it of itens) {
                        const ehAtual = acaoAtual && (acaoAtual.id === it.id || (acaoAtual.origem === it.origem && acaoAtual.nome === it.nome));
                        const btn = document.createElement('button');
                        btn.type = 'button';
                        btn.style.cssText = `text-align:left;padding:8px 10px;border-radius:8px;border:1px solid ${ehAtual ? '#2563eb' : '#e2e8f0'};background:${ehAtual ? '#eff6ff' : '#fff'};cursor:pointer;display:flex;flex-direction:column;gap:2px;transition:border-color .12s,background .12s;`;
                        btn.onmouseenter = () => { if (!ehAtual) { btn.style.background = '#f8fafc'; btn.style.borderColor = '#93c5fd'; } };
                        btn.onmouseleave = () => { if (!ehAtual) { btn.style.background = '#fff'; btn.style.borderColor = '#e2e8f0'; } };

                        const mTipo = String(it.label || '').match(/\[([^\]]+)\]\s*$/);
                        const nomeLimpo = mTipo ? String(it.label).replace(/\s*\[[^\]]+\]\s*$/, '') : (it.label || it.nome);

                        const ln1 = document.createElement('div');
                        ln1.textContent = nomeLimpo;
                        ln1.style.cssText = 'font:600 12.5px system-ui;color:#0f172a;line-height:1.25;';
                        btn.appendChild(ln1);

                        if (mTipo) {
                            const tag = document.createElement('span');
                            tag.textContent = mTipo[1];
                            tag.style.cssText = 'align-self:flex-start;margin-top:2px;padding:1px 6px;border-radius:4px;background:#e2e8f0;color:#334155;font:700 10px system-ui;text-transform:uppercase;';
                            btn.appendChild(tag);
                        }

                        btn.onclick = () => {
                            const escolhida = { origem: it.origem, id: it.id, nome: it.nome };
                            fecharPicker();
                            if (typeof onSelect === 'function') onSelect(escolhida);
                        };
                        grid.appendChild(btn);
                    }

                    sec.append(secTit, grid);
                    bodyP.appendChild(sec);
                }

                if (!totalExibidos) {
                    const vazio = document.createElement('div');
                    vazio.textContent = `Nenhuma ação encontrada para "${inpBusca.value}".`;
                    vazio.style.cssText = 'padding:24px;text-align:center;color:#64748b;font:13px system-ui;';
                    bodyP.appendChild(vazio);
                }
            }

            inpBusca.addEventListener('input', () => {
                grupoAtivo = '__todos__';
                renderListaPicker();
            });
            barBusca.append(inpBusca, chipsRow);
            card.append(hdrP, barBusca, bodyP);
            ov.appendChild(card);
            document.body.appendChild(ov);
            renderListaPicker();
            setTimeout(() => inpBusca.focus(), 20);
        }

        function renderAcoesModal() {
            listaAcoesEl.innerHTML = '';
            if (!acoesState.length) {
                const vz = document.createElement('div');
                if (selEtapa2.value === 'ler_rascunho_timeline') {
                    vz.textContent = 'Sem ações configuradas, a tarefa do rascunho abre automaticamente quando houver URL. Para encadear outras ações e também abrir a tarefa, adicione primeiro "📂 Abrir tarefa do rascunho".';
                } else if (selEtapa2.value === 'ler_ultima_peticao' && modoPetState === 'grupo') {
                    vz.textContent = 'O Grupo em cascata já dispara os botões PJeActions de cada regra casada. Você pode adicionar ações extras aqui se desejar.';
                } else {
                    vz.textContent = 'Nenhuma ação adicionada. Clique em "➕ Adicionar ação" para buscar e encadear botões ou módulos do PJeActions.';
                }
                vz.style.cssText = 'font:11.5px system-ui;color:#64748b;padding:4px 2px;';
                listaAcoesEl.appendChild(vz);
                return;
            }
            acoesState.forEach((ac, idx) => {
                const row = document.createElement('div');
                row.style.cssText = 'display:flex;gap:6px;align-items:center;padding:6px 8px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;';
                const badge = document.createElement('span');
                badge.textContent = `#${idx + 1}`;
                badge.style.cssText = 'font:700 11px system-ui;color:#64748b;min-width:22px;';

                const meta = _acharMetaAcao(ac);
                const info = document.createElement('div');
                info.style.cssText = 'flex:1;min-width:0;display:flex;flex-direction:column;gap:1px;';
                const nm = document.createElement('div');
                nm.textContent = meta ? meta.item.label : (`⭐ ${ac.nome || 'Ação'}`);
                nm.style.cssText = 'font:600 12px system-ui;color:#0f172a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                const grp = document.createElement('div');
                grp.textContent = meta ? meta.grupo : (ac.origem || 'ação');
                grp.style.cssText = 'font:500 10.5px system-ui;color:#64748b;';
                info.append(nm, grp);

                const btnTrocar = document.createElement('button');
                btnTrocar.type = 'button';
                btnTrocar.textContent = '🔍 Trocar';
                btnTrocar.title = 'Escolher outra ação';
                btnTrocar.style.cssText = 'padding:4px 8px;border:1px solid #cbd5e1;border-radius:6px;background:#f8fafc;color:#334155;font:600 11px system-ui;cursor:pointer;';
                btnTrocar.onclick = () => {
                    abrirModalSelecionarAcao({
                        acaoAtual: ac,
                        onSelect: (nova) => {
                            acoesState[idx] = nova;
                            renderAcoesModal();
                        },
                    });
                };

                const btnRem = document.createElement('button');
                btnRem.type = 'button';
                btnRem.textContent = '✕';
                btnRem.title = 'Remover ação';
                btnRem.style.cssText = 'padding:4px 8px;border:1px solid #fecaca;border-radius:6px;background:#fff5f5;color:#b91c1c;font:700 11px system-ui;cursor:pointer;';
                btnRem.onclick = () => { acoesState.splice(idx, 1); renderAcoesModal(); };

                row.append(badge, info);
                if (acoesState.length > 1) {
                    const btnUp = document.createElement('button');
                    btnUp.type = 'button';
                    btnUp.textContent = '↑';
                    btnUp.title = 'Mover para cima';
                    btnUp.disabled = idx === 0;
                    btnUp.style.cssText = 'padding:4px 6px;border:1px solid #cbd5e1;border-radius:6px;background:#f8fafc;color:#334155;font:700 11px system-ui;cursor:pointer;opacity:' + (idx === 0 ? '.4' : '1') + ';';
                    btnUp.onclick = () => {
                        if (idx === 0) return;
                        [acoesState[idx - 1], acoesState[idx]] = [acoesState[idx], acoesState[idx - 1]];
                        renderAcoesModal();
                    };
                    const btnDn = document.createElement('button');
                    btnDn.type = 'button';
                    btnDn.textContent = '↓';
                    btnDn.title = 'Mover para baixo';
                    btnDn.disabled = idx === acoesState.length - 1;
                    btnDn.style.cssText = 'padding:4px 6px;border:1px solid #cbd5e1;border-radius:6px;background:#f8fafc;color:#334155;font:700 11px system-ui;cursor:pointer;opacity:' + (idx === acoesState.length - 1 ? '.4' : '1') + ';';
                    btnDn.onclick = () => {
                        if (idx >= acoesState.length - 1) return;
                        [acoesState[idx + 1], acoesState[idx]] = [acoesState[idx], acoesState[idx + 1]];
                        renderAcoesModal();
                    };
                    row.append(btnUp, btnDn);
                }
                row.append(btnTrocar, btnRem);
                listaAcoesEl.appendChild(row);
            });
        }

        // Aplicar regra específica pronta (carrega condições editáveis + botões reais PJeActions!)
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

        btnImportarGrupo.onclick = () => {
            const grpId = selGrupoPet.value || 'todos';
            const qtd = importarGrupoPeticaoComoRegras(grpId);
            fechar();
            _toast(`📥 ${qtd} regra(s) específica(s) importada(s) no Robô PJe com ações PJeActions!`, '#15803d', 4200);
            if (typeof onSaved === 'function') onSaved();
        };

        btnAddAcao.onclick = () => {
            abrirModalSelecionarAcao({
                onSelect: (escolhida) => {
                    acoesState.push(escolhida);
                    renderAcoesModal();
                },
            });
        };
        syncEtapa2UI();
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
                        condicoes: analiseState.condicoes.filter(c => c && (
                            Array.isArray(c.condicoes) ||
                            String(c.valor || '').trim() ||
                            ['eh_perito', 'partes_reu_tem_adv', 'pet_assinante_eh_adv'].includes(c.campo)
                        )),
                    };
                    if (txtApi) nomeDefault = `Análise: ${txtApi.descreverAnalise(etapa2Out.analise).slice(0, 55)}`;
                }
            }
            const novaRegra = {
                id: r.id,
                nome: inpNome.value.trim() || nomeDefault,
                ativa: cbAtiva.checked,
                grupo: r.grupo || (destinoPeticao ? 'personalizada' : undefined),
                gatilho: 'ao_abrir_processo',
                etapa2: etapa2Out,
                acoes: acoesState.slice(),
            };
            if (destinoPeticao) {
                const todasPet = carregarRegrasPeticao();
                const idxPet = todasPet.findIndex(x => x.id === novaRegra.id);
                if (idxPet >= 0) todasPet[idxPet] = novaRegra;
                else todasPet.push(novaRegra);
                salvarRegrasPeticao(todasPet);
            } else {
                const todas = carregarRegras();
                const idxExist = todas.findIndex(x => x.id === novaRegra.id);
                if (idxExist >= 0) todas[idxExist] = novaRegra;
                else todas.push(novaRegra);
                salvarRegras(todas);
            }
            fechar();
            _toast(`🤖 Regra "${novaRegra.nome}" salva${destinoPeticao ? ' na Rotina Petição' : ''}!`, '#15803d', 2800);
            if (typeof onSaved === 'function') onSaved(novaRegra);
        };

        dlg.append(hdr, body, ftr);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
        setTimeout(() => inpNome.focus(), 30);
    }

    // ── Modal Gerenciar Rotina Petição (regras pré-estabelecidas + novas) ────
    function abrirModalGerenciarPeticao(onChanged) {
        const prev = document.getElementById(MODAL_PET_ID);
        if (prev) prev.remove();

        const petApi = window.PjeRoboPeticao;
        let filtroGrupo = 'todos';

        const overlay = document.createElement('div');
        overlay.id = MODAL_PET_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:700px;max-width:96vw;max-height:92vh;background:#fff;border-radius:12px;' +
            'box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:12px 16px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:8px;';
        const tit = document.createElement('div');
        tit.textContent = '📄 Rotina Petição — Regras Automáticas';
        tit.style.cssText = 'font:700 14px system-ui;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
        hdr.append(tit, btnX);

        const barra = document.createElement('div');
        barra.style.cssText = 'padding:10px 14px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;';

        const tabsGrp = document.createElement('div');
        tabsGrp.style.cssText = 'display:flex;gap:4px;flex-wrap:wrap;';

        const acoesBarra = document.createElement('div');
        acoesBarra.style.cssText = 'display:flex;gap:6px;align-items:center;';
        const btnNova = document.createElement('button');
        btnNova.type = 'button';
        btnNova.textContent = '➕ Nova regra';
        btnNova.style.cssText = 'padding:5px 10px;border:none;border-radius:6px;background:#1d4ed8;color:#fff;font:700 11px system-ui;cursor:pointer;';
        const btnReset = document.createElement('button');
        btnReset.type = 'button';
        btnReset.textContent = '↺ Restaurar padrão';
        btnReset.title = 'Restaura as regras padrão do módulo Petição';
        btnReset.style.cssText = 'padding:5px 9px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#334155;font:600 11px system-ui;cursor:pointer;';
        acoesBarra.append(btnNova, btnReset);
        barra.append(tabsGrp, acoesBarra);

        const listaEl = document.createElement('div');
        listaEl.style.cssText = 'padding:10px 14px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;flex:1;';

        function renderLista() {
            const todas = carregarRegrasPeticao();
            const gruposDef = [
                { id: 'todos', label: `Todos (${todas.length})` },
                ...((petApi && petApi.GRUPOS) || []).map(g => ({
                    id: g.id,
                    label: `${g.icone} ${g.nome} (${todas.filter(x => x.grupo === g.id).length})`,
                })),
                { id: 'personalizada', label: `✨ Novas (${todas.filter(x => !x.grupo || x.grupo === 'personalizada').length})` },
            ];

            tabsGrp.innerHTML = '';
            for (const g of gruposDef) {
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = g.label;
                const ativo = filtroGrupo === g.id;
                b.style.cssText = `padding:4px 8px;border:1px solid ${ativo ? '#1d4ed8' : '#cbd5e1'};border-radius:6px;` +
                    `background:${ativo ? '#1d4ed8' : '#fff'};color:${ativo ? '#fff' : '#334155'};font:700 11px system-ui;cursor:pointer;`;
                b.onclick = () => { filtroGrupo = g.id; renderLista(); };
                tabsGrp.appendChild(b);
            }

            const filtradas = filtroGrupo === 'todos'
                ? todas
                : (filtroGrupo === 'personalizada'
                    ? todas.filter(x => !x.grupo || x.grupo === 'personalizada')
                    : todas.filter(x => x.grupo === filtroGrupo));

            listaEl.innerHTML = '';
            if (!filtradas.length) {
                const vz = document.createElement('div');
                vz.textContent = 'Nenhuma regra neste grupo. Clique em "➕ Nova regra" para adicionar.';
                vz.style.cssText = 'font:12px system-ui;color:#64748b;padding:12px 4px;';
                listaEl.appendChild(vz);
                return;
            }

            for (const reg of filtradas) {
                const row = document.createElement('div');
                row.style.cssText = 'display:flex;align-items:center;gap:7px;padding:6px 8px;background:#fff;border:1px solid #e2e8f0;border-radius:7px;';

                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.checked = reg.ativa !== false;
                cb.title = 'Ativar/desativar esta regra dentro da Rotina Petição';
                cb.style.cssText = 'cursor:pointer;';
                cb.onchange = () => {
                    const arr = carregarRegrasPeticao();
                    const alvo = arr.find(x => x.id === reg.id);
                    if (alvo) {
                        alvo.ativa = cb.checked;
                        salvarRegrasPeticao(arr);
                        if (typeof onChanged === 'function') onChanged();
                    }
                };

                const info = document.createElement('div');
                info.style.cssText = 'flex:1;min-width:0;';
                const nm = document.createElement('div');
                nm.textContent = reg.nome || reg.id;
                nm.style.cssText = 'font:700 11.5px system-ui;color:#0f172a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                const sub = document.createElement('div');
                const descAnalise = (reg.etapa2 && reg.etapa2.analise && window.PjeRoboTexto)
                    ? window.PjeRoboTexto.descreverAnalise(reg.etapa2.analise)
                    : (reg.etapa2 && reg.etapa2.filtro) || '';
                const acs = (reg.acoes || []).map(a => a.nome).join(' + ');
                sub.textContent = `${descAnalise}${acs ? `  →  [${acs}]` : ''}`;
                sub.title = sub.textContent;
                sub.style.cssText = 'font:10.5px system-ui;color:#64748b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
                info.append(nm, sub);

                const btnRun = document.createElement('button');
                btnRun.type = 'button';
                btnRun.textContent = '▶';
                btnRun.title = 'Testar esta regra agora neste processo';
                btnRun.style.cssText = 'padding:3px 7px;border:none;border-radius:5px;background:#15803d;color:#fff;font:700 11px system-ui;cursor:pointer;';
                btnRun.onclick = async () => {
                    btnRun.disabled = true;
                    try { await executarRegra(reg, { manual: true }); }
                    finally { btnRun.disabled = false; }
                };

                const btnEd = document.createElement('button');
                btnEd.type = 'button';
                btnEd.textContent = '✏️';
                btnEd.title = 'Editar filtros e botões PJeActions desta regra';
                btnEd.style.cssText = 'padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;font:11px system-ui;cursor:pointer;';
                btnEd.onclick = () => abrirModalRegra(reg, () => {
                    renderLista();
                    if (typeof onChanged === 'function') onChanged();
                }, { destino: 'peticao' });

                const btnDel = document.createElement('button');
                btnDel.type = 'button';
                btnDel.textContent = '🗑️';
                btnDel.title = 'Excluir esta regra da Rotina Petição';
                btnDel.style.cssText = 'padding:3px 6px;border:1px solid #fecaca;border-radius:5px;background:#fff5f5;font:11px system-ui;cursor:pointer;';
                btnDel.onclick = () => {
                    if (!confirm(`Excluir "${reg.nome}" da Rotina Petição?`)) return;
                    const arr = carregarRegrasPeticao().filter(x => x.id !== reg.id);
                    salvarRegrasPeticao(arr);
                    renderLista();
                    if (typeof onChanged === 'function') onChanged();
                };

                row.append(cb, info, btnRun, btnEd, btnDel);
                listaEl.appendChild(row);
            }
        }

        btnNova.onclick = () => abrirModalRegra(null, () => {
            renderLista();
            if (typeof onChanged === 'function') onChanged();
        }, { destino: 'peticao' });

        btnReset.onclick = () => {
            if (!confirm('Restaurar todas as regras padrão do módulo Petição?')) return;
            resetarRegrasPeticao();
            renderLista();
            if (typeof onChanged === 'function') onChanged();
            _toast('↺ Regras padrão da Rotina Petição restauradas.', '#1d4ed8', 3000);
        };

        function fechar() {
            document.removeEventListener('keydown', onKey);
            overlay.remove();
        }
        function onKey(e) { if (e.key === 'Escape' && !document.getElementById(MODAL_ID)) fechar(); }
        document.addEventListener('keydown', onKey);
        btnX.onclick = fechar;
        overlay.addEventListener('click', e => { if (e.target === overlay) fechar(); });

        renderLista();
        dlg.append(hdr, barra, listaEl);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
    }

    window.PjeRoboRotinas = _rotinas;
    window.PjeRobo = {
        OPCOES_ETAPA2,
        carregarRegras,
        salvarRegras,
        carregarEstadoRotinas,
        isRotinaAtiva,
        setRotinaAtiva,
        carregarRegrasPeticao,
        salvarRegrasPeticao,
        resetarRegrasPeticao,
        importarGrupoPeticaoComoRegras,
        registrarRotina,
        lerGigsAtivos,
        lerTarefaProcesso,
        lerPartesProcesso,
        lerUltimaPeticao,
        lerRascunhosTimeline,
        descreverRegra,
        ehRegraTriagem: _ehRegraTriagem,
        executarRegra,
        executarRotinaPeticao,
        executarRotinaTriagem,
        executarRotinaDom,
        executarRegrasAoAbrir,
        resetarExecucaoAuto,
        abrirModalRegra,
        abrirModalGerenciarPeticao,
        Texto: window.PjeRoboTexto,
        Peticao: window.PjeRoboPeticao,
    };
})();
