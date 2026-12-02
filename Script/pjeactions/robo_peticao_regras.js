'use strict';
// Script/pjeactions/robo_peticao_regras.js
// Motor de Análise de Texto ("O texto contém" + E/OU/Não contém/Próximo de/Regex)
// + Regras prontas transpostas de Peticao/regras_execucao.py para o Robô PJe.

(function () {
    function norm(s) {
        return String(s || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/\s+/g, ' ')
            .trim()
            .toLowerCase();
    }

    function _splitTermos(val) {
        if (Array.isArray(val)) return val.map(norm).filter(Boolean);
        return String(val || '')
            .split(/[;|&,]/)
            .map(norm)
            .filter(Boolean);
    }

    function _indicesDe(alvo, termo) {
        const res = [];
        if (!alvo || !termo) return res;
        let pos = 0;
        while (pos <= alvo.length) {
            const idx = alvo.indexOf(termo, pos);
            if (idx === -1) break;
            res.push(idx);
            pos = idx + Math.max(1, termo.length);
        }
        return res;
    }

    // ── Funções puras "O texto contém" e combinações ─────────────────────────
    function oTextoContem(texto, termo) {
        const t = norm(termo);
        if (!t) return true;
        return norm(texto).includes(t);
    }

    function oTextoNaoContem(texto, termo) {
        const t = norm(termo);
        if (!t) return true;
        return !norm(texto).includes(t);
    }

    function oTextoContemTodos(texto, termos) {
        const lista = _splitTermos(termos);
        if (!lista.length) return true;
        const alvo = norm(texto);
        return lista.every(t => alvo.includes(t));
    }

    function oTextoContemQualquer(texto, termos) {
        const lista = _splitTermos(termos);
        if (!lista.length) return true;
        const alvo = norm(texto);
        return lista.some(t => alvo.includes(t));
    }

    function oTextoContemProximoDe(texto, termoA, termoB, maxDistancia = 120) {
        const a = norm(termoA);
        const b = norm(termoB);
        if (!a || !b) return false;
        const alvo = norm(texto);
        const idxsA = _indicesDe(alvo, a);
        if (!idxsA.length) return false;
        const idxsB = _indicesDe(alvo, b);
        if (!idxsB.length) return false;
        const lim = Number.isFinite(Number(maxDistancia)) && Number(maxDistancia) > 0 ? Number(maxDistancia) : 120;

        for (const ia of idxsA) {
            const fimA = ia + a.length;
            for (const ib of idxsB) {
                const fimB = ib + b.length;
                const dist = ia <= ib ? Math.max(0, ib - fimA) : Math.max(0, ia - fimB);
                if (dist <= lim) return true;
            }
        }
        return false;
    }

    function oTextoNaoContemProximoDe(texto, termoA, termoB, maxDistancia = 120) {
        return !oTextoContemProximoDe(texto, termoA, termoB, maxDistancia);
    }

    function oTextoCasaRegex(texto, padrao) {
        const p = String(padrao || '').trim();
        if (!p) return true;
        try {
            const re = new RegExp(p, 'i');
            return re.test(norm(texto));
        } catch (_) {
            return false;
        }
    }

    const OPERADORES_TEXTO = [
        { value: 'contem', label: 'O texto contém', precisaSegundo: false, placeholder: 'Termo (ex.: censec)' },
        { value: 'nao_contem', label: 'Não contém', precisaSegundo: false, placeholder: 'Termo ausente (ex.: ccs)' },
        { value: 'contem_qualquer', label: 'Contém qualquer um (OU)', precisaSegundo: false, placeholder: 'Termos separados por ; (ex.: uber; ifood; plataformas digitais)' },
        { value: 'contem_todos', label: 'Contém todos (E)', precisaSegundo: false, placeholder: 'Termos separados por ; (ex.: ccs; censec; infojud)' },
        { value: 'contem_proximo', label: 'Contém próximo de', precisaSegundo: true, placeholder: '1º termo (ex.: comprovante)' },
        { value: 'nao_contem_proximo', label: 'Não contém próximo de', precisaSegundo: true, placeholder: '1º termo (ex.: acordo)' },
        { value: 'regex', label: 'Expressão regular (Regex)', precisaSegundo: false, placeholder: 'Regex (ex.: comprovante|deposito|pagamento|guia)' },
    ];

    const CAMPOS_ALVO = [
        { value: 'texto', label: '📄 Texto da petição' },
        { value: 'tipo', label: '🏷️ Tipo da petição' },
        { value: 'descricao', label: '📝 Descrição / Título' },
        { value: 'fase', label: '⚖️ Fase do processo' },
        { value: 'tarefa', label: '📌 Tarefa atual' },
        { value: 'eh_perito', label: '🔬 É perito (sim/não)' },
    ];

    function _obterValorCampo(ctx, campo) {
        if (!ctx) return '';
        switch (campo || 'texto') {
            case 'tipo': return ctx.tipo || '';
            case 'descricao': return ctx.descricao || ctx.titulo || '';
            case 'fase': return ctx.fase || '';
            case 'tarefa': return ctx.tarefa || '';
            case 'eh_perito': return ctx.ehPerito ? 'sim' : 'nao';
            case 'texto':
            default:
                return ctx.texto || ctx.textoConteudo || '';
        }
    }

    function avaliarCondicao(ctx, cond) {
        if (!cond) return true;
        // Subgrupo recursivo: { combinador: 'E'|'OU', condicoes: [...] }
        if (Array.isArray(cond.condicoes)) {
            return avaliarAnalise(ctx, cond);
        }
        const campo = cond.campo || 'texto';
        const op = cond.op || 'contem';
        const alvo = _obterValorCampo(ctx, campo);

        if (campo === 'eh_perito') {
            const esperado = norm(cond.valor || 'sim');
            const eh = Boolean(ctx && ctx.ehPerito);
            const querSim = esperado !== 'nao' && esperado !== 'false' && esperado !== '0';
            return op === 'nao_contem' ? (eh !== querSim) : (eh === querSim);
        }

        switch (op) {
            case 'contem':
                return oTextoContem(alvo, cond.valor);
            case 'nao_contem':
                return oTextoNaoContem(alvo, cond.valor);
            case 'contem_todos':
                return oTextoContemTodos(alvo, cond.valor);
            case 'contem_qualquer':
                return oTextoContemQualquer(alvo, cond.valor);
            case 'contem_proximo':
                return oTextoContemProximoDe(alvo, cond.valor, cond.valor2, cond.distancia);
            case 'nao_contem_proximo':
                return oTextoNaoContemProximoDe(alvo, cond.valor, cond.valor2, cond.distancia);
            case 'regex':
                return oTextoCasaRegex(alvo, cond.valor);
            default:
                return oTextoContem(alvo, cond.valor);
        }
    }

    function avaliarAnalise(ctx, analise) {
        if (!analise || !Array.isArray(analise.condicoes) || !analise.condicoes.length) return true;
        const comb = String(analise.combinador || 'E').toUpperCase();
        if (comb === 'OU' || comb === 'OR' || comb === 'ANY') {
            return analise.condicoes.some(c => avaliarCondicao(ctx, c));
        }
        return analise.condicoes.every(c => avaliarCondicao(ctx, c));
    }

    function analisePrecisaMeta(analise) {
        const res = { fase: false, tarefa: false };
        if (!analise || !Array.isArray(analise.condicoes)) return res;
        for (const c of analise.condicoes) {
            if (!c) continue;
            if (Array.isArray(c.condicoes)) {
                const sub = analisePrecisaMeta(c);
                res.fase = res.fase || sub.fase;
                res.tarefa = res.tarefa || sub.tarefa;
            } else {
                if (c.campo === 'fase') res.fase = true;
                if (c.campo === 'tarefa') res.tarefa = true;
            }
        }
        return res;
    }

    function descreverCondicao(cond) {
        if (!cond) return '';
        if (Array.isArray(cond.condicoes)) {
            return `(${descreverAnalise(cond)})`;
        }
        const campoLbl = {
            texto: 'Texto',
            tipo: 'Tipo',
            descricao: 'Descrição',
            fase: 'Fase',
            tarefa: 'Tarefa',
            eh_perito: 'Perito',
        }[cond.campo || 'texto'] || 'Texto';

        if (cond.campo === 'eh_perito') {
            return norm(cond.valor || 'sim') === 'nao' ? 'Não é perito' : 'É perito';
        }
        switch (cond.op || 'contem') {
            case 'contem': return `${campoLbl} contém "${cond.valor || ''}"`;
            case 'nao_contem': return `${campoLbl} não contém "${cond.valor || ''}"`;
            case 'contem_todos': return `${campoLbl} contém todos [${cond.valor || ''}]`;
            case 'contem_qualquer': return `${campoLbl} contém algum [${cond.valor || ''}]`;
            case 'contem_proximo': return `${campoLbl} contém "${cond.valor || ''}" próximo (${cond.distancia || 120}c) de "${cond.valor2 || ''}"`;
            case 'nao_contem_proximo': return `${campoLbl} não contém "${cond.valor || ''}" próximo (${cond.distancia || 120}c) de "${cond.valor2 || ''}"`;
            case 'regex': return `${campoLbl} regex /${cond.valor || ''}/`;
            default: return `${campoLbl}: ${cond.valor || ''}`;
        }
    }

    function descreverAnalise(analise) {
        if (!analise || !Array.isArray(analise.condicoes) || !analise.condicoes.length) return 'Qualquer petição';
        const sep = String(analise.combinador || 'E').toUpperCase() === 'OU' ? ' OU ' : ' E ';
        return analise.condicoes.map(descreverCondicao).filter(Boolean).join(sep);
    }

    // ── Factories de ações do módulo Petição (executáveis via PjeActionsApi) ─
    function _acaoGigs(prazo, responsavel, observacao) {
        const label = `GIGS (${prazo || '-'} | ${responsavel || 'sem resp.'} | ${observacao})`;
        return {
            origem: 'gigs',
            id: `gigs::${prazo}::${responsavel}::${observacao}`,
            nome: label,
            prazo: String(prazo ?? ''),
            responsavel: String(responsavel || ''),
            observacao: String(observacao || ''),
        };
    }

    function _acaoDespacho({ conclusao = 'Despacho', modelo, prazo = null, descricao = 'Despacho', movimento = null, intimar = true, sigilo = false, primeiroDest = false }) {
        const label = `${conclusao}: ${descricao}${modelo ? ` [${modelo}]` : ''}`;
        return {
            origem: 'despacho',
            id: `desp::${conclusao}::${modelo || descricao}`,
            nome: label,
            conclusao,
            modelo: modelo || '',
            prazo: prazo !== null && prazo !== undefined ? String(prazo) : '',
            descricao,
            movimento: movimento !== null && movimento !== undefined ? String(movimento) : '',
            intimar: intimar !== false,
            sigilo: Boolean(sigilo),
            primeiroDest: Boolean(primeiroDest),
        };
    }

    const ACAO_PET_APAGAR = _acaoGigs('-1', '', 'pet - apagar');

    // Atos espelhados de Peticao/regras_execucao.py
    const ATOS_PET = {
        instc: _acaoDespacho({ conclusao: 'Admissibilidade', modelo: 'instrumento em r', prazo: 8, descricao: 'Recebimento de agravo de Instrumento' }),
        inste: _acaoDespacho({ conclusao: 'Admissibilidade', modelo: 'instrumento em a', prazo: 8, descricao: 'Recebimento de agravo de Instrumento' }),
        laudo: _acaoDespacho({ conclusao: 'Despacho', modelo: 'Geral - Ciencia do laudo pericial', prazo: 5, descricao: 'Ciência Laudo' }),
        esc: _acaoDespacho({ conclusao: 'Despacho', modelo: 'Conhecimento - Ciencia dos esclarecimentos do Perito', prazo: 5, descricao: 'Ciência esclarecimentos' }),
        escliq: _acaoDespacho({ conclusao: 'Despacho', modelo: 'aos esclare', prazo: 5, descricao: 'Ciência esclarecimentos (Liq.)' }),
        datalocal: _acaoDespacho({ conclusao: 'Despacho', modelo: 'data da pericia', prazo: 5, descricao: 'Ciência dados perícia' }),
        ceju: _acaoDespacho({ conclusao: 'Despacho', modelo: 'sse na rem', prazo: 5, descricao: 'Interesse CEJUSC' }),
        respcalc: _acaoDespacho({ conclusao: 'Despacho', modelo: 'xrespcalc', prazo: 8, descricao: 'Contestar Cálculos' }),
        concor: _acaoDespacho({ conclusao: 'Despacho', modelo: 'cia com os c', descricao: 'Informar Concordância' }),
        prevjud: _acaoDespacho({ conclusao: 'Despacho', modelo: 'ere prevjud', descricao: 'Defere Previdenciário' }),
        naocoaf: _acaoDespacho({ conclusao: 'Despacho', modelo: 'ere coaf', prazo: 8, primeiroDest: true, descricao: 'Indefere COAF' }),
        naosimba: _acaoDespacho({ conclusao: 'Despacho', modelo: 'a - indeferime', prazo: 8, primeiroDest: true, descricao: 'Indefere Simba' }),
        teim: _acaoDespacho({ conclusao: 'Despacho', modelo: 'e teimosinha', intimar: false, sigilo: true, descricao: 'Teimosinha' }),
        adesivo: _acaoDespacho({ conclusao: 'Admissibilidade', modelo: 'recebade', prazo: 8, movimento: 1059, descricao: 'Recebimento de Recurso Adesivo' }),
        agpet: _acaoDespacho({ conclusao: 'Admissibilidade', modelo: 'recebagp', prazo: 8, descricao: 'Recebimento de Agravo de Petição' }),
        agpetidpj: _acaoDespacho({ conclusao: 'Admissibilidade', modelo: 'o em idpj', prazo: 8, descricao: 'Recebimento de Agravo de Petição em IDPJ' }),
        agpinter: _acaoDespacho({ conclusao: 'Admissibilidade', modelo: 'o interloc', prazo: 8, descricao: 'Não-Recebimento de Agravo de Petição' }),
        assistente: _acaoDespacho({ conclusao: 'Despacho', modelo: 'de assis', prazo: 1, descricao: 'Admissão de Assistentes' }),
        homacordo: _acaoDespacho({ conclusao: 'Despacho', modelo: 'homaco', prazo: 5, primeiroDest: true, descricao: 'Homologação de Acordo' }),
        uber: _acaoDespacho({ conclusao: 'Despacho', modelo: 'uberoficio', prazo: 5, primeiroDest: true, descricao: 'Ofício Uber / Plataformas' }),
        ccs: _acaoDespacho({ conclusao: 'Despacho', modelo: 'e ccs', prazo: 5, primeiroDest: true, descricao: 'Defere CCS' }),
        censec: _acaoDespacho({ conclusao: 'Despacho', modelo: 'e censec', prazo: 5, primeiroDest: true, descricao: 'Defere CENSEC' }),
        serp: _acaoDespacho({ conclusao: 'Despacho', modelo: 'xserp', prazo: 5, primeiroDest: true, descricao: 'Defere SERP / CRC-JUD' }),
        conv: _acaoDespacho({ conclusao: 'Despacho', modelo: 'xconvx', prazo: 8, primeiroDest: true, descricao: 'Despacho Convênios (CCS+CENSEC+INFOJUD)' }),
    };

    // ── Grupos prontos do módulo Petição ─────────────────────────────────────
    const GRUPOS = [
        { id: 'apagar', nome: 'Apagar', icone: '🗑️', descricao: 'Marca petições dispensáveis com GIGS "pet - apagar"' },
        { id: 'pericias', nome: 'Perícias', icone: '🔬', descricao: 'Petições de perito (laudo, esclarecimentos, data da perícia)' },
        { id: 'recurso', nome: 'Recurso', icone: '⚖️', descricao: 'Agravo de Instrumento e Agravo de Petição' },
        { id: 'diretos', nome: 'Diretos', icone: '⚡', descricao: 'Despachos e GIGS diretos por tipo/descrição (COAF, SIMBA, Teimosinha, Cálculos, etc.)' },
        { id: 'analise', nome: 'Padrão Análise', icone: '🔍', descricao: 'Análise do texto da petição usando "O texto contém" + E / OU / Não contém / Próximo de' },
    ];

    // ── Regras prontas (transpostas de Peticao/regras_execucao.py) ───────────
    const REGRAS_PRONTAS = [
        // ── GRUPO: APAGAR ──
        {
            id: 'pet_apagar_parecer_assistente',
            grupo: 'apagar',
            nome: 'Parecer do assistente → pet - apagar',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'parecer do assistente' }] },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_razoes_carta',
            grupo: 'apagar',
            nome: 'Razões finais / Carta convite → pet - apagar',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem_qualquer', valor: 'razoes finais; carta convite' }] },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_manif_conhec',
            grupo: 'apagar',
            nome: 'Manifestação (réplica/razões/preposição/substab.) em Conhecimento → pet - apagar',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'fase', op: 'contem', valor: 'conhecimento' },
                    { campo: 'tipo', op: 'contem', valor: 'manifestacao' },
                    { campo: 'descricao', op: 'contem_qualquer', valor: 'replica; razoes finais; preposicao; substabelecimento' },
                ],
            },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_replica_conhec',
            grupo: 'apagar',
            nome: 'Réplica em Conhecimento → pet - apagar',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'replica' },
                    { campo: 'fase', op: 'contem', valor: 'conhecimento' },
                ],
            },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_aguard_acordo',
            grupo: 'apagar',
            nome: 'Aguardando cumprimento de acordo → pet - apagar',
            analise: { combinador: 'E', condicoes: [{ campo: 'tarefa', op: 'contem', valor: 'aguardando cumprimento de acordo' }] },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_manif_prep_subst',
            grupo: 'apagar',
            nome: 'Manifestação (carta de preposição / substabelecimento) → pet - apagar',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'manifestacao' },
                    { campo: 'descricao', op: 'contem_qualquer', valor: 'carta de preposicao; substabelecimento' },
                ],
            },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_subst_reserva',
            grupo: 'apagar',
            nome: 'Substabelecimento com reserva → pet - apagar',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'substabelecimento com reserva' }] },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_triagem_inicial',
            grupo: 'apagar',
            nome: 'Triagem inicial → pet - apagar',
            analise: { combinador: 'E', condicoes: [{ campo: 'fase', op: 'contem', valor: 'triagem inicial' }] },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_apagar_contestacao_conhec',
            grupo: 'apagar',
            nome: 'Contestação em Conhecimento → pet - apagar',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'fase', op: 'contem', valor: 'conhecimento' },
                    {
                        combinador: 'OU',
                        condicoes: [
                            { campo: 'tipo', op: 'contem', valor: 'contestacao' },
                            { campo: 'descricao', op: 'contem', valor: 'contestacao' },
                        ],
                    },
                ],
            },
            acoes: [ACAO_PET_APAGAR],
        },

        // ── GRUPO: PERÍCIAS ──
        {
            id: 'pet_pericia_escl_liq',
            grupo: 'pericias',
            nome: 'Perito: Esclarecimentos em Liquidação → Ciência esclarecimentos (Liq.)',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'esclarecimentos' },
                    { campo: 'fase', op: 'contem', valor: 'liquidacao' },
                ],
            },
            acoes: [ATOS_PET.escliq],
        },
        {
            id: 'pet_pericia_escl',
            grupo: 'pericias',
            nome: 'Perito: Esclarecimentos → Ciência esclarecimentos',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'esclarecimentos' },
                ],
            },
            acoes: [ATOS_PET.esc],
        },
        {
            id: 'pet_pericia_laudo',
            grupo: 'pericias',
            nome: 'Perito: Apresentação de laudo pericial → Ciência Laudo',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'apresentacao de laudo pericial' },
                ],
            },
            acoes: [ATOS_PET.laudo],
        },
        {
            id: 'pet_pericia_data',
            grupo: 'pericias',
            nome: 'Perito: Indicação de data → GIGS xs aud + Ciência dados perícia',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'indicacao de data' },
                ],
            },
            acoes: [_acaoGigs('-1', '', 'xs aud'), ATOS_PET.datalocal],
        },
        {
            id: 'pet_pericia_geral',
            grupo: 'pericias',
            nome: 'Perito: Outra petição de perito → Ciência Laudo',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'eh_perito', op: 'contem', valor: 'sim' }],
            },
            acoes: [ATOS_PET.laudo],
        },

        // ── GRUPO: RECURSO ──
        {
            id: 'pet_rec_ai_liq_exec',
            grupo: 'recurso',
            nome: 'Agravo de Instrumento (Liquidação/Execução) → Admissibilidade (instrumento em a)',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'agravo de instrumento' },
                    { campo: 'fase', op: 'contem_qualquer', valor: 'liquidacao; execucao' },
                ],
            },
            acoes: [ATOS_PET.inste],
        },
        {
            id: 'pet_rec_ai_conhec',
            grupo: 'recurso',
            nome: 'Agravo de Instrumento (Conhecimento) → Admissibilidade (instrumento em r)',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'tipo', op: 'contem', valor: 'agravo de instrumento' }],
            },
            acoes: [ATOS_PET.instc],
        },
        {
            id: 'pet_rec_agravo_peticao',
            grupo: 'recurso',
            nome: 'Agravo de Petição → Admissibilidade (recebagp)',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'tipo', op: 'contem', valor: 'agravo de peticao' }],
            },
            acoes: [ATOS_PET.agpet],
        },

        // ── GRUPO: DIRETOS ──
        {
            id: 'pet_dir_habilitacao',
            grupo: 'diretos',
            nome: 'Habilitação → Interesse CEJUSC (sse na rem)',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'habilitacao' }] },
            acoes: [ATOS_PET.ceju],
        },
        {
            id: 'pet_dir_ratificacao_acordo',
            grupo: 'diretos',
            nome: 'Ratificação do acordo → Homologação de Acordo',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'ratificacao do acordo' }] },
            acoes: [ATOS_PET.homacordo],
        },
        {
            id: 'pet_dir_coaf',
            grupo: 'diretos',
            nome: 'COAF → Indefere COAF',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'coaf' }] },
            acoes: [ATOS_PET.naocoaf],
        },
        {
            id: 'pet_dir_simba',
            grupo: 'diretos',
            nome: 'SIMBA → Indefere Simba',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'simba' }] },
            acoes: [ATOS_PET.naosimba],
        },
        {
            id: 'pet_dir_teimosinha',
            grupo: 'diretos',
            nome: 'Teimosinha / SISBAJUD → GIGS xs teimosinha + Despacho Teimosinha',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem_qualquer', valor: 'teimosinha; sisbajud' }] },
            acoes: [_acaoGigs('1', '', 'xs teimosinha'), ATOS_PET.teim],
        },
        {
            id: 'pet_dir_recurso_adesivo',
            grupo: 'diretos',
            nome: 'Recurso Adesivo → Admissibilidade (recebade)',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'recurso adesivo' }] },
            acoes: [ATOS_PET.adesivo],
        },
        {
            id: 'pet_dir_calculos',
            grupo: 'diretos',
            nome: 'Cálculos → Contestar Cálculos (xrespcalc)',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'calculos' }] },
            acoes: [ATOS_PET.respcalc],
        },
        {
            id: 'pet_dir_assistente',
            grupo: 'diretos',
            nome: 'Assistente (tipo) → GIGS xs aud + Admissão de Assistentes',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'assistente' }] },
            acoes: [_acaoGigs('1', '', 'xs aud'), ATOS_PET.assistente],
        },
        {
            id: 'pet_dir_impugnacao_liq',
            grupo: 'diretos',
            nome: 'Impugnação em Liquidação → Informar Concordância (cia com os c)',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'impugnacao' },
                    { campo: 'fase', op: 'contem', valor: 'liquidacao' },
                ],
            },
            acoes: [ATOS_PET.concor],
        },
        {
            id: 'pet_dir_caged',
            grupo: 'diretos',
            nome: 'CAGED → GIGS xs pec + Defere Previdenciário',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'caged' }] },
            acoes: [_acaoGigs('-1', '', 'xs pec'), ATOS_PET.prevjud],
        },
        {
            id: 'pet_dir_concordancia_liq',
            grupo: 'diretos',
            nome: 'Concordância em Liquidação → GIGS Silas / Homologação',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'descricao', op: 'contem', valor: 'concordancia' },
                    { campo: 'fase', op: 'contem', valor: 'liquidacao' },
                ],
            },
            acoes: [_acaoGigs('1', 'Silas', 'Homologacao')],
        },
        {
            id: 'pet_dir_comprovante',
            grupo: 'diretos',
            nome: 'Comprovante / Depósito / Pagamento / Guia → GIGS Bruna Liberação',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'regex', valor: 'comprovante|deposito|pagamento|guia' }] },
            acoes: [_acaoGigs('-1', '', 'Bruna Liberacao')],
        },

        // ── GRUPO: PADRÃO ANÁLISE (texto da petição — _detectar_acao_analise) ──
        {
            id: 'pet_analise_conv_triplo',
            grupo: 'analise',
            nome: 'Análise: CCS + CENSEC + INFOJUD → GIGS xs cumprir + Despacho xconvx',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem_todos', valor: 'ccs; censec; infojud' }],
            },
            acoes: [_acaoGigs('1', '', 'xs cumprir'), ATOS_PET.conv],
        },
        {
            id: 'pet_analise_censec_sem_ccs',
            grupo: 'analise',
            nome: 'Análise: CENSEC (sem CCS) → GIGS xs censec + Defere CENSEC',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'texto', op: 'contem', valor: 'censec' },
                    { campo: 'texto', op: 'nao_contem', valor: 'ccs' },
                ],
            },
            acoes: [_acaoGigs('1', '', 'xs censec'), ATOS_PET.censec],
        },
        {
            id: 'pet_analise_ccs',
            grupo: 'analise',
            nome: 'Análise: CCS → GIGS xs ccs + Defere CCS',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem', valor: 'ccs' }],
            },
            acoes: [_acaoGigs('1', '', 'xs ccs'), ATOS_PET.ccs],
        },
        {
            id: 'pet_analise_plataformas',
            grupo: 'analise',
            nome: 'Análise: Plataformas digitais / Uber / iFood → Ofício Uber',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem_qualquer', valor: 'plataformas digitais; uber; ifood' }],
            },
            acoes: [ATOS_PET.uber],
        },
        {
            id: 'pet_analise_crcjud',
            grupo: 'analise',
            nome: 'Análise: CRC-JUD → GIGS xs serp + Defere SERP',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem_qualquer', valor: 'crcjud; crc-jud; crc jud' }],
            },
            acoes: [_acaoGigs('1', '', 'xs serp'), ATOS_PET.serp],
        },
        {
            id: 'pet_analise_discordancia_escl',
            grupo: 'analise',
            nome: 'Análise: Discordância aos esclarecimentos → pet - apagar',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem', valor: 'discordancia aos esclarecimentos' }],
            },
            acoes: [ACAO_PET_APAGAR],
        },
        {
            id: 'pet_analise_assistente_texto',
            grupo: 'analise',
            nome: 'Análise: Assistente técnico (no texto) → Admissão de Assistentes',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem', valor: 'assistente tecnico' }],
            },
            acoes: [ATOS_PET.assistente],
        },
        {
            id: 'pet_analise_comprovante_exec',
            grupo: 'analise',
            nome: 'Análise: Comprovante de pagamento em Execução → GIGS Bruna Liberação',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'texto', op: 'contem', valor: 'comprovante de pagamento' },
                    { campo: 'fase', op: 'contem', valor: 'execucao' },
                ],
            },
            acoes: [_acaoGigs('-1', '', 'Bruna Liberacao')],
        },
    ];

    function obterRegrasDoGrupo(grupoId) {
        if (!grupoId || grupoId === 'todos') return REGRAS_PRONTAS;
        return REGRAS_PRONTAS.filter(r => r.grupo === grupoId);
    }

    function avaliarGrupoPeticao(grupoId, ctx) {
        const lista = obterRegrasDoGrupo(grupoId);
        for (const regra of lista) {
            if (avaliarAnalise(ctx, regra.analise)) {
                return {
                    casou: true,
                    regra,
                    acoes: (regra.acoes || []).map(a => ({ ...a })),
                };
            }
        }
        return { casou: false, regra: null, acoes: [] };
    }

    function obterRegraPorId(id) {
        return REGRAS_PRONTAS.find(r => r.id === id) || null;
    }

    function listarAcoesProntasPeticao() {
        const vistos = new Set();
        const out = [];
        for (const r of REGRAS_PRONTAS) {
            for (const a of (r.acoes || [])) {
                if (vistos.has(a.id)) continue;
                vistos.add(a.id);
                out.push({ ...a, label: (a.origem === 'gigs' ? '📋 ' : '⚖️ ') + a.nome });
            }
        }
        return out;
    }

    window.PjeRoboTexto = {
        norm,
        oTextoContem,
        oTextoNaoContem,
        oTextoContemTodos,
        oTextoContemQualquer,
        oTextoContemProximoDe,
        oTextoNaoContemProximoDe,
        oTextoCasaRegex,
        OPERADORES_TEXTO,
        CAMPOS_ALVO,
        avaliarCondicao,
        avaliarAnalise,
        analisePrecisaMeta,
        descreverCondicao,
        descreverAnalise,
    };

    window.PjeRoboPeticao = {
        GRUPOS,
        REGRAS_PRONTAS,
        ATOS_PET,
        obterRegrasDoGrupo,
        obterRegraPorId,
        avaliarGrupoPeticao,
        listarAcoesProntasPeticao,
    };
})();
