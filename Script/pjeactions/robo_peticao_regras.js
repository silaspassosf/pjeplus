'use strict';
// Script/pjeactions/robo_peticao_regras.js
// Motor de Análise de Texto ("O texto contém" + E/OU/Não contém/Próximo de/Regex)
// + Filtros de Partes e Timeline editáveis com tooltips (transpostos de Peticao/regras_execucao.py e Peticao/helpers/helpers.py)
// + Regras prontas quebradas 100% em botões reais do PJeActions (autogigs / despacho).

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

    function extrairNomeAssinante(texto) {
        const linhas = String(texto || '').split(/\r?\n/);
        for (let i = linhas.length - 1; i >= 0; i--) {
            const l = linhas[i].trim();
            const m = l.match(/Documento assinado eletronicamente por\s+(.+)/i);
            if (m && m[1]) {
                return m[1].trim().replace(/[.,;:!?]+$/, '');
            }
        }
        // Fallback quando o PDF foi concatenado em linha única
        const mInline = String(texto || '').match(/Documento assinado eletronicamente por\s+([^,.;\n]{3,80})/i);
        return mInline ? mInline[1].trim() : '';
    }

    const OPERADORES_TEXTO = [
        { value: 'contem', label: 'O texto contém', precisaSegundo: false, placeholder: 'Termo (ex.: censec)', tooltip: 'Verdadeiro se o texto contiver o termo informado (ignora acentos e maiúsculas).' },
        { value: 'nao_contem', label: 'Não contém', precisaSegundo: false, placeholder: 'Termo ausente (ex.: ccs)', tooltip: 'Verdadeiro se o termo NÃO aparecer no texto.' },
        { value: 'contem_qualquer', label: 'Contém qualquer um (OU)', precisaSegundo: false, placeholder: 'Termos separados por ; (ex.: uber; ifood; plataformas digitais)', tooltip: 'Verdadeiro se PELO MENOS UM dos termos separados por ; aparecer.' },
        { value: 'contem_todos', label: 'Contém todos (E)', precisaSegundo: false, placeholder: 'Termos separados por ; (ex.: ccs; censec; infojud)', tooltip: 'Verdadeiro se TODOS os termos separados por ; aparecerem.' },
        { value: 'contem_proximo', label: 'Contém próximo de', precisaSegundo: true, placeholder: '1º termo (ex.: comprovante)', tooltip: 'Verdadeiro se o 1º termo aparecer a até N caracteres do 2º termo.' },
        { value: 'nao_contem_proximo', label: 'Não contém próximo de', precisaSegundo: true, placeholder: '1º termo (ex.: acordo)', tooltip: 'Verdadeiro se o 1º termo NÃO aparecer próximo do 2º termo.' },
        { value: 'regex', label: 'Expressão regular (Regex)', precisaSegundo: false, placeholder: 'Regex (ex.: comprovante|deposito|pagamento|guia)', tooltip: 'Avalia uma expressão regular (case-insensitive, texto sem acentos).' },
    ];

    const OPERADORES_NUM = [
        { value: 'eq', label: 'igual a (=)' },
        { value: 'gte', label: 'maior ou igual (>=)' },
        { value: 'lte', label: 'menor ou igual (<=)' },
        { value: 'neq', label: 'diferente de (!=)' },
    ];

    const CAMPOS_ALVO = [
        // Petição & Processo
        {
            value: 'texto',
            grupo: 'Petição & Processo',
            label: '📄 Texto da petição',
            tipoUi: 'texto',
            defaultOp: 'contem',
            defaultValor: '',
            tooltip: 'Analisa o conteúdo completo (PDF/HTML) da última petição usando "O texto contém" e combinações (E / OU / Não contém / Próximo de / Regex).',
        },
        {
            value: 'tipo',
            grupo: 'Petição & Processo',
            label: '🏷️ Tipo da petição',
            tipoUi: 'texto',
            defaultOp: 'contem',
            defaultValor: '',
            tooltip: 'Verifica o tipo da última petição juntada na timeline (ex.: Agravo de Instrumento, Contestação, Esclarecimentos, Habilitação).',
        },
        {
            value: 'descricao',
            grupo: 'Petição & Processo',
            label: '📝 Descrição / Título da petição',
            tipoUi: 'texto',
            defaultOp: 'contem',
            defaultValor: '',
            tooltip: 'Verifica o título/descrição da última petição na timeline (ex.: parecer do assistente, ratificação do acordo, COAF, SIMBA, CAGED).',
        },
        {
            value: 'eh_perito',
            grupo: 'Petição & Processo',
            label: '🔬 Signatário é perito',
            tipoUi: 'booleano',
            defaultOp: 'contem',
            defaultValor: 'sim',
            tooltip: 'Verifica se a última petição foi protocolada/assinada por perito do juízo (sim ou não).',
        },
        {
            value: 'fase',
            grupo: 'Petição & Processo',
            label: '⚖️ Fase do processo',
            tipoUi: 'texto',
            defaultOp: 'contem',
            defaultValor: '',
            tooltip: 'Consulta a fase processual via API do PJe (ex.: Conhecimento, Liquidação, Execução, Triagem Inicial).',
        },
        {
            value: 'tarefa',
            grupo: 'Petição & Processo',
            label: '📌 Tarefa atual do processo',
            tipoUi: 'texto',
            defaultOp: 'contem',
            defaultValor: '',
            tooltip: 'Consulta a tarefa atual do processo no PJe (ex.: Aguardando cumprimento de acordo, Análise).',
        },
        // Filtros de Partes (Peticao/regras_execucao.py + helpers.py)
        {
            value: 'partes_qtd_reus',
            grupo: 'Partes (Módulo Petição)',
            label: '👥 Qtd. de réus (polo passivo)',
            tipoUi: 'numero',
            defaultOp: 'eq',
            defaultValor: '1',
            tooltip: 'Conta quantos réus existem no polo passivo via API de partes do processo. Ex.: "= 1" (usado em um_reu_com_advogado / impugnação em liquidação).',
        },
        {
            value: 'partes_reu_tem_adv',
            grupo: 'Partes (Módulo Petição)',
            label: '👔 Réu/Reclamada tem advogado',
            tipoUi: 'booleano',
            defaultOp: 'contem',
            defaultValor: 'sim',
            tooltip: 'Verifica se há advogado constituído no polo passivo (reclamada). Use "sim" para impugnação/contestar cálculos ou "não" para detectar revelia (contesta_calc).',
        },
        {
            value: 'partes_terceiro_termo',
            grupo: 'Partes (Módulo Petição)',
            label: '🧑‍⚖️ Terceiros (nome/papel)',
            tipoUi: 'texto',
            defaultOp: 'nao_contem',
            defaultValor: 'perito',
            tooltip: 'Verifica os nomes e papéis de todos os terceiros cadastrados nas partes do processo. Ex.: "Não contém" + "perito" (equivalente a sem_perito_terceiro).',
        },
        {
            value: 'partes_nome_termo',
            grupo: 'Partes (Módulo Petição)',
            label: '🪪 Qualquer parte (autor/réu/terceiro)',
            tipoUi: 'texto',
            defaultOp: 'nao_contem',
            defaultValor: 'rogerio',
            tooltip: 'Verifica os nomes de todas as partes do processo (autores, réus e terceiros). Ex.: "Não contém" + "rogerio" (equivalente a sem_perito_rogerio).',
        },
        {
            value: 'pet_assinante_eh_adv',
            grupo: 'Partes (Módulo Petição)',
            label: '✍️ Assinante é advogado do processo',
            tipoUi: 'booleano',
            defaultOp: 'contem',
            defaultValor: 'nao',
            tooltip: 'Extrai "Documento assinado eletronicamente por ..." do PDF/texto da última petição e compara com os advogados cadastrados nas partes. Use "não" para advogado diverso (checar_habilitacao).',
        },
        // Filtros de Timeline (Peticao/helpers/helpers.py)
        {
            value: 'tl_existe_doc',
            grupo: 'Timeline (Módulo Petição)',
            label: '🗂️ Timeline contém documento (tipo/título)',
            tipoUi: 'texto',
            defaultOp: 'contem_todos',
            defaultValor: 'ata; audiencia',
            tooltip: 'Varre todos os documentos da timeline verificando se algum tipo/título casa com os termos informados. Ex.: "Contém todos (E)" + "ata; audiencia" (equivalente a tem_ata_audiencia em checar_habilitacao).',
        },
        {
            value: 'tl_ultimo_ato_tipo',
            grupo: 'Timeline (Módulo Petição)',
            label: '⚖️ Último ato judicial (tipo)',
            tipoUi: 'texto',
            defaultOp: 'contem',
            defaultValor: 'sentenca',
            tooltip: 'Localiza na timeline o ato judicial mais recente (Sentença, Decisão ou Despacho) e verifica seu tipo. Ex.: "O texto contém" + "sentenca" (usado em agravo_peticao).',
        },
        {
            value: 'tl_ultimo_ato_texto',
            grupo: 'Timeline (Módulo Petição)',
            label: '📜 Texto dos últimos atos judiciais',
            tipoUi: 'ato_timeline',
            defaultOp: 'contem',
            defaultValor: 'para apresentar calculos de liquidacao',
            defaultAtoTipo: 'despacho',
            defaultAtoQtd: 1,
            tooltip: 'Lê o conteúdo (HTML/PDF) dos últimos N atos judiciais da timeline (ex.: último despacho, 2 últimos despachos ou última sentença) e aplica "O texto contém" / combinações. Usado em contesta_calc, agravo_peticao e _desp_assist.',
        },
    ];

    function _aplicarOpTexto(alvo, op, valor, valor2, distancia) {
        switch (op || 'contem') {
            case 'contem': return oTextoContem(alvo, valor);
            case 'nao_contem': return oTextoNaoContem(alvo, valor);
            case 'contem_todos': return oTextoContemTodos(alvo, valor);
            case 'contem_qualquer': return oTextoContemQualquer(alvo, valor);
            case 'contem_proximo': return oTextoContemProximoDe(alvo, valor, valor2, distancia);
            case 'nao_contem_proximo': return oTextoNaoContemProximoDe(alvo, valor, valor2, distancia);
            case 'regex': return oTextoCasaRegex(alvo, valor);
            default: return oTextoContem(alvo, valor);
        }
    }

    function _querSim(val) {
        const n = norm(val || 'sim');
        return n !== 'nao' && n !== 'false' && n !== '0';
    }

    function avaliarCondicao(ctx, cond) {
        if (!cond) return true;
        if (Array.isArray(cond.condicoes)) {
            return avaliarAnalise(ctx, cond);
        }
        const campo = cond.campo || 'texto';
        const op = cond.op || 'contem';

        // Booleano: é perito
        if (campo === 'eh_perito') {
            const eh = Boolean(ctx && ctx.ehPerito);
            const quer = _querSim(cond.valor);
            return op === 'nao_contem' ? (eh !== quer) : (eh === quer);
        }

        // Partes: quantidade de réus
        if (campo === 'partes_qtd_reus') {
            const qtd = (ctx && ctx.partes && Array.isArray(ctx.partes.reus)) ? ctx.partes.reus.length : 0;
            const alvo = Number(cond.valor);
            if (!Number.isFinite(alvo)) return true;
            if (op === 'gte') return qtd >= alvo;
            if (op === 'lte') return qtd <= alvo;
            if (op === 'neq') return qtd !== alvo;
            return qtd === alvo;
        }

        // Partes: réu tem advogado
        if (campo === 'partes_reu_tem_adv') {
            const tem = Boolean(ctx && ctx.partes && ctx.partes.reuTemAdvogado);
            const quer = _querSim(cond.valor);
            return op === 'nao_contem' ? (tem !== quer) : (tem === quer);
        }

        // Partes: terceiros
        if (campo === 'partes_terceiro_termo') {
            const txtTerc = (ctx && ctx.partes && ctx.partes.textoTerceiros) || '';
            return _aplicarOpTexto(txtTerc, op, cond.valor, cond.valor2, cond.distancia);
        }

        // Partes: todos os nomes
        if (campo === 'partes_nome_termo') {
            const txtPartes = (ctx && ctx.partes && ctx.partes.textoTodasPartes) || '';
            return _aplicarOpTexto(txtPartes, op, cond.valor, cond.valor2, cond.distancia);
        }

        // Partes + Petição: assinante é advogado cadastrado no processo
        if (campo === 'pet_assinante_eh_adv') {
            const assinante = norm((ctx && ctx.assinante) || extrairNomeAssinante(ctx && (ctx.textoConteudo || ctx.texto)));
            const advs = (ctx && ctx.partes && Array.isArray(ctx.partes.advogados)) ? ctx.partes.advogados : [];
            const quer = _querSim(cond.valor);
            if (!assinante || !advs.length) return false;
            const ehAdv = advs.some(a => {
                const na = norm(a);
                return na && (assinante.includes(na) || na.includes(assinante));
            });
            return op === 'nao_contem' ? (ehAdv !== quer) : (ehAdv === quer);
        }

        // Timeline: existe documento (tipo/título)
        if (campo === 'tl_existe_doc') {
            const docs = (ctx && Array.isArray(ctx.timelineDocs)) ? ctx.timelineDocs : [];
            const algumCasa = docs.some(d => {
                const rotulo = `${d.tipo || d.tipoDocumento || ''} ${d.titulo || d.descricao || ''}`;
                if (op === 'nao_contem') return oTextoContem(rotulo, cond.valor);
                return _aplicarOpTexto(rotulo, op, cond.valor, cond.valor2, cond.distancia);
            });
            return op === 'nao_contem' ? !algumCasa : algumCasa;
        }

        // Timeline: tipo do último ato judicial relevante (Sentença/Decisão/Despacho)
        if (campo === 'tl_ultimo_ato_tipo') {
            const tipoAto = (ctx && ctx.ultimoAtoJudicial && ctx.ultimoAtoJudicial.tipo) || '';
            return _aplicarOpTexto(tipoAto, op, cond.valor, cond.valor2, cond.distancia);
        }

        // Timeline: texto dos últimos N atos judiciais (despacho/decisão/sentença/qualquer)
        if (campo === 'tl_ultimo_ato_texto') {
            const atoTipo = norm(cond.atoTipo || 'qualquer');
            const atoQtd = Math.max(1, Math.min(5, Number(cond.atoQtd) || 1));
            const mapa = (ctx && ctx.textosAtosJudiciais) || {};
            const listaTextos = Array.isArray(mapa[atoTipo]) ? mapa[atoTipo].slice(0, atoQtd) : [];
            if (!listaTextos.length) return op === 'nao_contem' || op === 'nao_contem_proximo';
            if (op === 'nao_contem' || op === 'nao_contem_proximo') {
                return listaTextos.every(t => _aplicarOpTexto(t, op, cond.valor, cond.valor2, cond.distancia));
            }
            return listaTextos.some(t => _aplicarOpTexto(t, op, cond.valor, cond.valor2, cond.distancia));
        }

        // Campos diretos da petição/processo
        let alvo = '';
        switch (campo) {
            case 'tipo': alvo = (ctx && ctx.tipo) || ''; break;
            case 'descricao': alvo = (ctx && (ctx.descricao || ctx.titulo)) || ''; break;
            case 'fase': alvo = (ctx && ctx.fase) || ''; break;
            case 'tarefa': alvo = (ctx && ctx.tarefa) || ''; break;
            case 'texto':
            default:
                alvo = (ctx && (ctx.texto || ctx.textoConteudo)) || '';
                break;
        }
        return _aplicarOpTexto(alvo, op, cond.valor, cond.valor2, cond.distancia);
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
        const res = { fase: false, tarefa: false, partes: false, timeline: false, atosJudiciais: {} };
        if (!analise || !Array.isArray(analise.condicoes)) return res;
        for (const c of analise.condicoes) {
            if (!c) continue;
            if (Array.isArray(c.condicoes)) {
                const sub = analisePrecisaMeta(c);
                res.fase = res.fase || sub.fase;
                res.tarefa = res.tarefa || sub.tarefa;
                res.partes = res.partes || sub.partes;
                res.timeline = res.timeline || sub.timeline;
                for (const [k, q] of Object.entries(sub.atosJudiciais)) {
                    res.atosJudiciais[k] = Math.max(res.atosJudiciais[k] || 0, q);
                }
            } else {
                if (c.campo === 'fase') res.fase = true;
                if (c.campo === 'tarefa') res.tarefa = true;
                if (['partes_qtd_reus', 'partes_reu_tem_adv', 'partes_terceiro_termo', 'partes_nome_termo', 'pet_assinante_eh_adv'].includes(c.campo)) {
                    res.partes = true;
                }
                if (['tl_existe_doc', 'tl_ultimo_ato_tipo', 'tl_ultimo_ato_texto'].includes(c.campo)) {
                    res.timeline = true;
                }
                if (c.campo === 'tl_ultimo_ato_texto') {
                    const k = norm(c.atoTipo || 'qualquer');
                    const q = Math.max(1, Math.min(5, Number(c.atoQtd) || 1));
                    res.atosJudiciais[k] = Math.max(res.atosJudiciais[k] || 0, q);
                }
            }
        }
        return res;
    }

    function descreverCondicao(cond) {
        if (!cond) return '';
        if (Array.isArray(cond.condicoes)) return `(${descreverAnalise(cond)})`;
        const campo = cond.campo || 'texto';
        const op = cond.op || 'contem';

        if (campo === 'eh_perito') return _querSim(cond.valor) ? 'É perito' : 'Não é perito';
        if (campo === 'partes_qtd_reus') {
            const sym = { eq: '=', gte: '>=', lte: '<=', neq: '!=' }[op] || '=';
            return `Qtd réus ${sym} ${cond.valor || 1}`;
        }
        if (campo === 'partes_reu_tem_adv') return _querSim(cond.valor) ? 'Réu tem advogado' : 'Réu SEM advogado (revel)';
        if (campo === 'pet_assinante_eh_adv') return _querSim(cond.valor) ? 'Assinante é adv. do processo' : 'Assinante é adv. DIVERSO';

        const campoLbl = {
            texto: 'Texto',
            tipo: 'Tipo',
            descricao: 'Descrição',
            fase: 'Fase',
            tarefa: 'Tarefa',
            partes_terceiro_termo: 'Terceiros',
            partes_nome_termo: 'Partes',
            tl_existe_doc: 'Timeline doc',
            tl_ultimo_ato_tipo: 'Últ. ato judicial',
            tl_ultimo_ato_texto: `Últ. ${cond.atoQtd || 1} ${cond.atoTipo || 'ato'}(s)`,
        }[campo] || campo;

        switch (op) {
            case 'contem': return `${campoLbl} contém "${cond.valor || ''}"`;
            case 'nao_contem': return `${campoLbl} não contém "${cond.valor || ''}"`;
            case 'contem_todos': return `${campoLbl} contém todos [${cond.valor || ''}]`;
            case 'contem_qualquer': return `${campoLbl} contém algum [${cond.valor || ''}]`;
            case 'contem_proximo': return `${campoLbl} "${cond.valor || ''}" próximo(${cond.distancia || 120}c) de "${cond.valor2 || ''}"`;
            case 'nao_contem_proximo': return `${campoLbl} "${cond.valor || ''}" não próximo(${cond.distancia || 120}c) de "${cond.valor2 || ''}"`;
            case 'regex': return `${campoLbl} /${cond.valor || ''}/`;
            default: return `${campoLbl}: ${cond.valor || ''}`;
        }
    }

    function descreverAnalise(analise) {
        if (!analise || !Array.isArray(analise.condicoes) || !analise.condicoes.length) return 'Qualquer petição';
        const sep = String(analise.combinador || 'E').toUpperCase() === 'OU' ? ' OU ' : ' E ';
        return analise.condicoes.map(descreverCondicao).filter(Boolean).join(sep);
    }

    // ── Referências a botões REAIS do PJeActions (config_default.js) ─────────
    function _btnGigs(nome) {
        return { origem: 'actions', id: `autogigs::${nome}`, nome };
    }

    function _btnDesp(nome) {
        return { origem: 'actions', id: `despacho::${nome}`, nome };
    }

    // ── Grupos (apenas organização visual das regras específicas) ────────────
    const GRUPOS = [
        { id: 'apagar', nome: 'Apagar', icone: '🗑️', descricao: 'Petições dispensáveis → botão AutoGigs "Pet Apagar"' },
        { id: 'pericias', nome: 'Perícias', icone: '🔬', descricao: 'Petições de perito → botões Despacho/AutoGigs do PJeActions' },
        { id: 'recurso', nome: 'Recurso', icone: '⚖️', descricao: 'Agravo de Instrumento e Agravo de Petição (inclui checagem de timeline)' },
        { id: 'diretos', nome: 'Diretos', icone: '⚡', descricao: 'Regras diretas por tipo/descrição + partes/timeline (COAF, SIMBA, Habilitação, Quesitos, Cálculos, etc.)' },
        { id: 'analise', nome: 'Padrão Análise', icone: '🔍', descricao: 'Análise do texto da petição usando "O texto contém" + E / OU / Não contém / Próximo de' },
    ];

    // ── Regras específicas (100% quebradas em botões PJeActions) ─────────────
    const REGRAS_PRONTAS = [
        // ── GRUPO: APAGAR ──
        {
            id: 'pet_apagar_parecer_assistente',
            grupo: 'apagar',
            nome: 'Apagar: Parecer do assistente',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'parecer do assistente' }] },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_razoes_carta',
            grupo: 'apagar',
            nome: 'Apagar: Razões finais / Carta convite',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem_qualquer', valor: 'razoes finais; carta convite' }] },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_manif_conhec',
            grupo: 'apagar',
            nome: 'Apagar: Manifestação (réplica/razões/preposição/substab.) em Conhecimento',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'fase', op: 'contem', valor: 'conhecimento' },
                    { campo: 'tipo', op: 'contem', valor: 'manifestacao' },
                    { campo: 'descricao', op: 'contem_qualquer', valor: 'replica; razoes finais; preposicao; substabelecimento' },
                ],
            },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_replica_conhec',
            grupo: 'apagar',
            nome: 'Apagar: Réplica em Conhecimento',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'replica' },
                    { campo: 'fase', op: 'contem', valor: 'conhecimento' },
                ],
            },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_aguard_acordo',
            grupo: 'apagar',
            nome: 'Apagar: Tarefa Aguardando cumprimento de acordo',
            analise: { combinador: 'E', condicoes: [{ campo: 'tarefa', op: 'contem', valor: 'aguardando cumprimento de acordo' }] },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_manif_prep_subst',
            grupo: 'apagar',
            nome: 'Apagar: Manifestação (carta de preposição / substabelecimento)',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'manifestacao' },
                    { campo: 'descricao', op: 'contem_qualquer', valor: 'carta de preposicao; substabelecimento' },
                ],
            },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_subst_reserva',
            grupo: 'apagar',
            nome: 'Apagar: Substabelecimento com reserva',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'substabelecimento com reserva' }] },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_triagem_inicial',
            grupo: 'apagar',
            nome: 'Apagar: Fase Triagem inicial',
            analise: { combinador: 'E', condicoes: [{ campo: 'fase', op: 'contem', valor: 'triagem inicial' }] },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_apagar_contestacao_conhec',
            grupo: 'apagar',
            nome: 'Apagar: Contestação em Conhecimento',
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
            acoes: [_btnGigs('Pet Apagar')],
        },

        // ── GRUPO: PERÍCIAS ──
        {
            id: 'pet_pericia_escl_liq',
            grupo: 'pericias',
            nome: 'Perícias: Esclarecimentos em Liquidação → Despacho escl rogerio',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'esclarecimentos' },
                    { campo: 'fase', op: 'contem', valor: 'liquidacao' },
                ],
            },
            acoes: [_btnDesp('escl rogerio')],
        },
        {
            id: 'pet_pericia_escl',
            grupo: 'pericias',
            nome: 'Perícias: Esclarecimentos (geral) → Despacho Pet Escl Perito',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'esclarecimentos' },
                ],
            },
            acoes: [_btnDesp('Pet Escl Perito')],
        },
        {
            id: 'pet_pericia_laudo',
            grupo: 'pericias',
            nome: 'Perícias: Apresentação de laudo pericial → Despacho Laudo',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'apresentacao de laudo pericial' },
                ],
            },
            acoes: [_btnDesp('Laudo')],
        },
        {
            id: 'pet_pericia_data',
            grupo: 'pericias',
            nome: 'Perícias: Indicação de data → GIGS Pet Aud -1 + Despacho Pet Data Pericia',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'eh_perito', op: 'contem', valor: 'sim' },
                    { campo: 'tipo', op: 'contem', valor: 'indicacao de data' },
                ],
            },
            acoes: [_btnGigs('Pet Aud -1'), _btnDesp('Pet Data Pericia')],
        },
        {
            id: 'pet_pericia_geral',
            grupo: 'pericias',
            nome: 'Perícias: Outra petição de perito → Despacho Laudo',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'eh_perito', op: 'contem', valor: 'sim' }],
            },
            acoes: [_btnDesp('Laudo')],
        },

        // ── GRUPO: RECURSO ──
        {
            id: 'pet_rec_ai_liq_exec',
            grupo: 'recurso',
            nome: 'Recurso: Agravo de Instrumento (Liq./Exec.) → Pet AI Liq/Exec',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'agravo de instrumento' },
                    { campo: 'fase', op: 'contem_qualquer', valor: 'liquidacao; execucao' },
                ],
            },
            acoes: [_btnDesp('Pet AI Liq/Exec')],
        },
        {
            id: 'pet_rec_ai_conhec',
            grupo: 'recurso',
            nome: 'Recurso: Agravo de Instrumento (Conhecimento) → Pet AI Conhec',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'tipo', op: 'contem', valor: 'agravo de instrumento' }],
            },
            acoes: [_btnDesp('Pet AI Conhec')],
        },
        {
            id: 'pet_rec_agp_idpj',
            grupo: 'recurso',
            nome: 'Recurso: Agravo de Petição (Sentença IDPJ) → Pet AGP IDPJ',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'agravo de peticao' },
                    { campo: 'tl_ultimo_ato_tipo', op: 'contem', valor: 'sentenca' },
                    { campo: 'tl_ultimo_ato_texto', op: 'contem', valor: 'desconsideracao', atoTipo: 'sentenca', atoQtd: 1 },
                    { campo: 'tl_ultimo_ato_texto', op: 'contem_qualquer', valor: 'defiro; indefiro', atoTipo: 'sentenca', atoQtd: 1 },
                ],
            },
            acoes: [_btnDesp('Pet AGP IDPJ')],
        },
        {
            id: 'pet_rec_agp_sentenca',
            grupo: 'recurso',
            nome: 'Recurso: Agravo de Petição (Sentença geral) → Pet AGP',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'agravo de peticao' },
                    { campo: 'tl_ultimo_ato_tipo', op: 'contem', valor: 'sentenca' },
                ],
            },
            acoes: [_btnDesp('Pet AGP')],
        },
        {
            id: 'pet_rec_agp_interloc',
            grupo: 'recurso',
            nome: 'Recurso: Agravo de Petição (Decisão/Despacho interloc.) → Pet AGP Interloc',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'agravo de peticao' },
                    { campo: 'tl_ultimo_ato_tipo', op: 'nao_contem', valor: 'sentenca' },
                ],
            },
            acoes: [_btnDesp('Pet AGP Interloc')],
        },

        // ── GRUPO: DIRETOS ──
        {
            id: 'pet_dir_hab_div_excl',
            grupo: 'diretos',
            nome: 'Diretos: Habilitação (adv. diverso + pede exclusão) → Pet Hab Div+Excl',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'habilitacao' },
                    { campo: 'pet_assinante_eh_adv', op: 'contem', valor: 'nao' },
                    { campo: 'texto', op: 'contem_qualquer', valor: 'excluir; exclusao' },
                ],
            },
            acoes: [_btnGigs('Pet Hab Div+Excl')],
        },
        {
            id: 'pet_dir_hab_div',
            grupo: 'diretos',
            nome: 'Diretos: Habilitação (adv. diverso) → Pet Hab Adv Div',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'habilitacao' },
                    { campo: 'pet_assinante_eh_adv', op: 'contem', valor: 'nao' },
                ],
            },
            acoes: [_btnGigs('Pet Hab Adv Div')],
        },
        {
            id: 'pet_dir_hab_excl',
            grupo: 'diretos',
            nome: 'Diretos: Habilitação (pede exclusão) → Pet Hab Exclusao',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'habilitacao' },
                    { campo: 'texto', op: 'contem_qualquer', valor: 'excluir; exclusao' },
                ],
            },
            acoes: [_btnGigs('Pet Hab Exclusao')],
        },
        {
            id: 'pet_dir_hab_cejusc',
            grupo: 'diretos',
            nome: 'Diretos: Habilitação (com Ata de Audiência na timeline) → Pet CEJUSC',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'habilitacao' },
                    { campo: 'tl_existe_doc', op: 'contem_todos', valor: 'ata; audiencia' },
                ],
            },
            acoes: [_btnDesp('Pet CEJUSC')],
        },
        {
            id: 'pet_dir_ratificacao_acordo',
            grupo: 'diretos',
            nome: 'Diretos: Ratificação do acordo → Pet Hom Acordo',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'ratificacao do acordo' }] },
            acoes: [_btnDesp('Pet Hom Acordo')],
        },
        {
            id: 'pet_dir_quesitos_assist',
            grupo: 'diretos',
            nome: 'Diretos: Quesitos em Conhecimento (indica assistente, sem despacho futuro) → Assist',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'fase', op: 'contem', valor: 'conhecimento' },
                    {
                        combinador: 'OU',
                        condicoes: [
                            { campo: 'tipo', op: 'contem', valor: 'quesitos' },
                            { campo: 'descricao', op: 'contem', valor: 'quesitos' },
                        ],
                    },
                    { campo: 'texto', op: 'contem_qualquer', valor: 'indicar assistente; indicar assistentes; assistente tecnico; assistentes tecnicos' },
                    { campo: 'tl_ultimo_ato_texto', op: 'nao_contem', valor: 'venham a ser nomeados futuramente', atoTipo: 'despacho', atoQtd: 2 },
                ],
            },
            acoes: [_btnDesp('Assist')],
        },
        {
            id: 'pet_dir_coaf',
            grupo: 'diretos',
            nome: 'Diretos: COAF → Pet Nao COAF',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'coaf' }] },
            acoes: [_btnDesp('Pet Nao COAF')],
        },
        {
            id: 'pet_dir_simba',
            grupo: 'diretos',
            nome: 'Diretos: SIMBA → Pet Nao SIMBA',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'simba' }] },
            acoes: [_btnDesp('Pet Nao SIMBA')],
        },
        {
            id: 'pet_dir_teimosinha',
            grupo: 'diretos',
            nome: 'Diretos: Teimosinha / SISBAJUD → GIGS Pet Teimosinha + Despacho Teim',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem_qualquer', valor: 'teimosinha; sisbajud' }] },
            acoes: [_btnGigs('Pet Teimosinha'), _btnDesp('Teim')],
        },
        {
            id: 'pet_dir_recurso_adesivo',
            grupo: 'diretos',
            nome: 'Diretos: Recurso Adesivo → Pet Rec Adesivo',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'recurso adesivo' }] },
            acoes: [_btnDesp('Pet Rec Adesivo')],
        },
        {
            id: 'pet_dir_calc_contestar',
            grupo: 'diretos',
            nome: 'Diretos: Cálculos (despacho p/ cálculos + réu com adv.) → Pet Contestar Calc',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'calculos' },
                    { campo: 'tl_ultimo_ato_texto', op: 'contem', valor: 'para apresentar calculos de liquidacao', atoTipo: 'despacho', atoQtd: 1 },
                    { campo: 'partes_reu_tem_adv', op: 'contem', valor: 'sim' },
                ],
            },
            acoes: [_btnDesp('Pet Contestar Calc')],
        },
        {
            id: 'pet_dir_calc_revel',
            grupo: 'diretos',
            nome: 'Diretos: Cálculos (despacho p/ cálculos + réu revel) → Pet Revel Calc',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'calculos' },
                    { campo: 'tl_ultimo_ato_texto', op: 'contem', valor: 'para apresentar calculos de liquidacao', atoTipo: 'despacho', atoQtd: 1 },
                    { campo: 'partes_reu_tem_adv', op: 'contem', valor: 'nao' },
                ],
            },
            acoes: [_btnDesp('Pet Revel Calc')],
        },
        {
            id: 'pet_dir_calculos',
            grupo: 'diretos',
            nome: 'Diretos: Cálculos (geral) → Pet Resp Calc',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'calculos' }] },
            acoes: [_btnDesp('Pet Resp Calc')],
        },
        {
            id: 'pet_dir_assistente',
            grupo: 'diretos',
            nome: 'Diretos: Assistente (tipo) → GIGS Pet Aud 1 + Despacho Assist',
            analise: { combinador: 'E', condicoes: [{ campo: 'tipo', op: 'contem', valor: 'assistente' }] },
            acoes: [_btnGigs('Pet Aud 1'), _btnDesp('Assist')],
        },
        {
            id: 'pet_dir_impugnacao_liq',
            grupo: 'diretos',
            nome: 'Diretos: Impugnação em Liquidação (1 réu c/ adv, sem perito/Rogério) → Concordar',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'tipo', op: 'contem', valor: 'impugnacao' },
                    { campo: 'fase', op: 'contem', valor: 'liquidacao' },
                    { campo: 'partes_qtd_reus', op: 'eq', valor: '1' },
                    { campo: 'partes_reu_tem_adv', op: 'contem', valor: 'sim' },
                    { campo: 'partes_terceiro_termo', op: 'nao_contem', valor: 'perito' },
                    { campo: 'partes_nome_termo', op: 'nao_contem', valor: 'rogerio' },
                ],
            },
            acoes: [_btnDesp('Concordar')],
        },
        {
            id: 'pet_dir_caged',
            grupo: 'diretos',
            nome: 'Diretos: CAGED → GIGS pec + Despacho Pet Prevjud',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'contem', valor: 'caged' }] },
            acoes: [_btnGigs('pec'), _btnDesp('Pet Prevjud')],
        },
        {
            id: 'pet_dir_concordancia_liq',
            grupo: 'diretos',
            nome: 'Diretos: Concordância em Liquidação → GIGS Pet Homologacao',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'descricao', op: 'contem', valor: 'concordancia' },
                    { campo: 'fase', op: 'contem', valor: 'liquidacao' },
                ],
            },
            acoes: [_btnGigs('Pet Homologacao')],
        },
        {
            id: 'pet_dir_comprovante',
            grupo: 'diretos',
            nome: 'Diretos: Comprovante / Depósito / Pagamento / Guia → GIGS Pet Bruna Lib',
            analise: { combinador: 'E', condicoes: [{ campo: 'descricao', op: 'regex', valor: 'comprovante|deposito|pagamento|guia' }] },
            acoes: [_btnGigs('Pet Bruna Lib')],
        },

        // ── GRUPO: PADRÃO ANÁLISE (texto da petição — _detectar_acao_analise) ──
        {
            id: 'pet_analise_conv_triplo',
            grupo: 'analise',
            nome: 'Análise: CCS + CENSEC + INFOJUD → GIGS Pet Cumprir + Despacho Pet Conv Triplo',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem_todos', valor: 'ccs; censec; infojud' }],
            },
            acoes: [_btnGigs('Pet Cumprir'), _btnDesp('Pet Conv Triplo')],
        },
        {
            id: 'pet_analise_censec_sem_ccs',
            grupo: 'analise',
            nome: 'Análise: CENSEC (sem CCS) → GIGS Pet CENSEC + Despacho Pet Def CENSEC',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'texto', op: 'contem', valor: 'censec' },
                    { campo: 'texto', op: 'nao_contem', valor: 'ccs' },
                ],
            },
            acoes: [_btnGigs('Pet CENSEC'), _btnDesp('Pet Def CENSEC')],
        },
        {
            id: 'pet_analise_ccs',
            grupo: 'analise',
            nome: 'Análise: CCS → GIGS Pet CCS + Despacho Pet Def CCS',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem', valor: 'ccs' }],
            },
            acoes: [_btnGigs('Pet CCS'), _btnDesp('Pet Def CCS')],
        },
        {
            id: 'pet_analise_plataformas',
            grupo: 'analise',
            nome: 'Análise: Plataformas digitais / Uber / iFood → Despacho Pet Uber',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem_qualquer', valor: 'plataformas digitais; uber; ifood' }],
            },
            acoes: [_btnDesp('Pet Uber')],
        },
        {
            id: 'pet_analise_crcjud',
            grupo: 'analise',
            nome: 'Análise: CRC-JUD → GIGS Pet SERP + Despacho Pet Def SERP',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem_qualquer', valor: 'crcjud; crc-jud; crc jud' }],
            },
            acoes: [_btnGigs('Pet SERP'), _btnDesp('Pet Def SERP')],
        },
        {
            id: 'pet_analise_discordancia_escl',
            grupo: 'analise',
            nome: 'Análise: Discordância aos esclarecimentos → GIGS Pet Apagar',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem', valor: 'discordancia aos esclarecimentos' }],
            },
            acoes: [_btnGigs('Pet Apagar')],
        },
        {
            id: 'pet_analise_assistente_texto',
            grupo: 'analise',
            nome: 'Análise: Assistente técnico (no texto) → Despacho Assist',
            analise: {
                combinador: 'E',
                condicoes: [{ campo: 'texto', op: 'contem', valor: 'assistente tecnico' }],
            },
            acoes: [_btnDesp('Assist')],
        },
        {
            id: 'pet_analise_comprovante_exec',
            grupo: 'analise',
            nome: 'Análise: Comprovante de pagamento em Execução → GIGS Pet Bruna Lib',
            analise: {
                combinador: 'E',
                condicoes: [
                    { campo: 'texto', op: 'contem', valor: 'comprovante de pagamento' },
                    { campo: 'fase', op: 'contem', valor: 'execucao' },
                ],
            },
            acoes: [_btnGigs('Pet Bruna Lib')],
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

    function converterRegraProntaParaRobo(rg) {
        if (!rg) return null;
        return {
            id: `regra_${rg.id}`,
            nome: rg.nome,
            ativa: true,
            gatilho: 'ao_abrir_processo',
            etapa2: {
                tipo: 'ler_ultima_peticao',
                filtro: '',
                rotinaId: 'resumo_processo',
                modoPeticao: 'analise',
                grupoPeticao: rg.grupo || 'analise',
                analise: JSON.parse(JSON.stringify(rg.analise || { combinador: 'E', condicoes: [] })),
            },
            acoes: JSON.parse(JSON.stringify(rg.acoes || [])),
        };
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
        extrairNomeAssinante,
        OPERADORES_TEXTO,
        OPERADORES_NUM,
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
        obterRegrasDoGrupo,
        obterRegraPorId,
        avaliarGrupoPeticao,
        converterRegraProntaParaRobo,
    };
})();
