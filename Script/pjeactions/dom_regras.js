'use strict';
// Script/pjeactions/dom_regras.js — Regramento decupado do Domicílio Eletrônico (DOM), PURO (sem I/O).
// Origem: bianca/dom_engine.py (callback_bucket1/2, _checar_empresas_e_ids_api, _montar_conteudo_*,
// _determinar_bucket, escolha da PEC AR por dia da audiência).
// Esta camada só DECIDE; quem executa (API/ações) é Script/pjeactions/dom_rotina.js.
//
// Fluxos (cada um com o ato configurável em `cfg`):
//   d0_ata        — há Ata de Audiência na timeline → bucket1 (padrão: ignorar, como o run_dom_api filtrava).
//   d1_sem_alvo   — nenhuma parte-alvo com expediente DOM aberto (ou todas com advogado/PJDP) → nada a fazer.
//   d2_lembrete   — já existe lembrete DomElet/“renovei via correios” → só chips + comentário, SEM PEC.
//   d3_citar      — alvo sem lembrete → chips + comentário + lembrete DomElet + PEC AR (correios) por dia/rito.

(function () {
    const CFG_PADRAO = {
        // Lote: chips que marcam processos DOM na fase Conhecimento (PjeApiClient._DOM_CHIP_IDS).
        chipsLote: [274, 275, 302],
        // Chips removidos antes de comentário/lembrete (B2) e no bucket1.
        chipsRemoverB2: [
            'Domicilio Eletronico - Ciencia Automatica',
            'Domicilio Eletronico - Prazo de Ciencia Expirado',
            'Domicilio Eletronico - Prazo de Resposta Excedido',
        ],
        chipsRemoverB1: [
            'Domicilio Eletronico - Ciencia Automatica',
            'Domicilio Eletronico - Prazo de Ciencia Expirado',
            'Domicilio Eletronico - Prazo de Resposta Excedido',
            'Domicilio Eletronico - Erro na Transmissao',
        ],
        // 'ignorar' (parity run_dom_api: processo com ata sai da lista) | 'remover_chips' (callback_bucket1)
        acaoAta: 'ignorar',
        comentario: { padrao: 'DOM', comPjdp: 'DOM com PJDP detectado' },
        lembrete: {
            titulo: 'DomElet',
            cabecalho: 'Citação - renovei via correios: ',
            marcadoresTitulo: ['domelet', 'not. id', 'dom elet', 'domiceletr', 'dom eletronico'],
            marcadoresConteudo: ['renovei via correios', 'renovado por correio'],
            maxChars: 200,
        },
        // Dias da semana (0=seg … 6=dom) que usam o modelo “V” (bianca.triagem.acoes._DIAS_DESPACHO_NOVO).
        diasModeloV: [0, 1, 4],
        // Chaves de PEC AR (ver CFG_PEC_AR em dom_rotina.js).
        pec: {
            ordinario: 'pec_arord',
            sumarissimo: 'pec_arsum',
            ordinarioV: 'pec_arordv',
            sumarissimoV: 'pec_arsumv',
        },
        // Destinatários da PEC AR: 'passivo' (todo o polo passivo, como pec_arord/polo_passivo do Python)
        // ou 'alvos' (apenas as partes-alvo DOM sem advogado/PJDP).
        pecDestinatarios: 'passivo',
        // Por fluxo: ligar/desligar sub-etapas.
        fluxos: {
            d3_citar: { chips: true, comentario: true, lembrete: true, pec: true },
            d2_lembrete: { chips: true, comentario: true },
        },
    };

    const NOMES_DIA = ['segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo'];

    function norm(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
    }

    function mesclarCfg(base, extra) {
        const out = JSON.parse(JSON.stringify(base));
        if (!extra || typeof extra !== 'object') return out;
        for (const k of Object.keys(extra)) {
            const v = extra[k];
            if (v && typeof v === 'object' && !Array.isArray(v) && out[k] && typeof out[k] === 'object' && !Array.isArray(out[k])) {
                out[k] = mesclarCfg(out[k], v);
            } else {
                out[k] = v;
            }
        }
        return out;
    }

    // _determinar_bucket
    function bucketDe(temAudiencia, temAta) {
        return (!temAudiencia || temAta) ? 'bucket1' : 'bucket2';
    }

    // timeline → há Ata de Audiência? (_tem_ata_audiencia)
    function temAtaAudiencia(timeline) {
        for (const it of (Array.isArray(timeline) ? timeline : [])) {
            const t = `${norm(it && it.tipo)} ${norm(it && it.titulo)}`;
            if (t.includes('ata') && t.includes('audienci')) return true;
        }
        return false;
    }

    // Partes do PASSIVO: PJDP (procuradoria) e com advogado (representantes). Espelha _pjdp_do_passivo_api
    // e _partes_com_advogado_api.
    function classificarPassivo(partes) {
        let passivos = [];
        if (partes && !Array.isArray(partes)) {
            passivos = partes.PASSIVO || partes.passivo || partes.reu || [];
        } else if (Array.isArray(partes)) {
            passivos = partes.filter(p => p && (String(p.polo || p.tipoPolo || '').toUpperCase() === 'PASSIVO'
                || String(p.tipo || '').toUpperCase() === 'REU' || 'representantes' in p));
        }
        const pjdp = [];
        const comAdvogado = [];
        for (const p of passivos) {
            if (!p || typeof p !== 'object') continue;
            const nome = String(p.nome || p.nomeParte || '').trim();
            if (!nome) continue;
            if (p.procuradoria) pjdp.push(nome);
            const reps = p.representantes || p.representante || p.procuradores || [];
            if (Array.isArray(reps) ? reps.length : Boolean(reps)) comAdvogado.push(nome);
        }
        return { pjdp, comAdvogado };
    }

    // Filtra expedientes DOM abertos e separa por parte; descarta PJDP e partes com advogado.
    function candidatosPorParte(expedientes, { pjdp = [], comAdvogado = [] } = {}) {
        const pjdpN = new Set(pjdp.map(norm));
        const advN = new Set(comAdvogado.map(norm));
        const porParte = new Map();
        for (const exp of (Array.isArray(expedientes) ? expedientes : [])) {
            if (String(exp.meioExpedienteEnum || '').toUpperCase() !== 'DOMICILIO_ELETRONICO') continue;
            const nome = String(exp.nomePessoaParte || '').trim();
            if (!nome) continue;
            const cienciaSistema = Boolean(exp.cienciaViaSistema);
            const dataCiencia = exp.dataCiencia;
            if (!(cienciaSistema || dataCiencia === null || dataCiencia === undefined)) continue;
            const n = norm(nome);
            if (pjdpN.has(n) || advN.has(n)) continue;
            if (!porParte.has(nome)) porParte.set(nome, []);
            porParte.get(nome).push(exp);
        }
        return porParte;
    }

    // Pontuação do expediente (_pontuar_candidato): notificação > citação > outros > intimação.
    function pontuarExpediente(exp, doc) {
        const tit = norm((doc && doc.titulo) || '');
        const tipoExp = norm(exp.tipoExpediente || '');
        let tipo;
        if (tit.includes('notific') || tipoExp.includes('notific')) tipo = 300;
        else if (tit.includes('citac') || tipoExp.includes('citac')) tipo = 200;
        else if (tit.includes('intimac') || tipoExp.includes('intimac')) tipo = 50;
        else tipo = 100;
        const uid = (doc && doc.idUnicoDocumento) ? 50 : 0;
        const idExp = Number(exp.id) || 0;
        return [tipo, uid, idExp];
    }

    function _cmpScore(a, b) {
        for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] - b[i];
        return 0;
    }

    // docs: Map/obj idDocumento → documento. Retorna lista de alvos (um por parte).
    function montarAlvos(porParte, docs) {
        const getDoc = id => (docs instanceof Map ? docs.get(id) : (docs || {})[id]) || null;
        const alvos = [];
        for (const [nome, lista] of porParte.entries()) {
            let melhor = null;
            let melhorScore = null;
            for (const exp of lista) {
                const sc = pontuarExpediente(exp, getDoc(exp.idDocumento));
                if (!melhor || _cmpScore(sc, melhorScore) > 0) { melhor = exp; melhorScore = sc; }
            }
            const doc = getDoc(melhor.idDocumento) || {};
            alvos.push({
                empresa: nome,
                id_unico_documento: doc.idUnicoDocumento || null,
                id_documento: melhor.idDocumento,
                titulo_documento: doc.titulo || '',
                id_processo_expediente: melhor.idProcessoExpediente,
                id_expediente: melhor.id,
                tipo_expediente: melhor.tipoExpediente,
            });
        }
        return alvos;
    }

    // _montar_conteudo_lembrete_dom
    function montarConteudoLembrete(alvos, cfg) {
        const c = (cfg && cfg.lembrete) || CFG_PADRAO.lembrete;
        const partes = [];
        for (const a of (alvos || [])) {
            const nome = String((a && (a.empresa || a.nome_parte)) || '').trim();
            if (!nome) continue;
            partes.push(a.id_unico_documento ? `${nome} - ${a.id_unico_documento}` : nome);
        }
        if (!partes.length) return `${c.cabecalho}(destinatario nao identificado via API)`;
        return (c.cabecalho + partes.join(', ')).slice(0, c.maxChars || 200);
    }

    // _montar_conteudo_gigs_dom
    function montarConteudoGigs(alvos) {
        const cab = 'Domicilio eletronico - citacao renovada por correio para:';
        const vistos = new Set();
        const linhas = [cab];
        for (const a of (alvos || [])) {
            const nome = String((a && (a.nome_parte || a.empresa)) || '').trim();
            if (!nome) continue;
            const k = `${nome}|${a.id_unico_documento || ''}`;
            if (vistos.has(k)) continue;
            vistos.add(k);
            linhas.push(`- ${nome} (${a.id_unico_documento ? 'id ' + a.id_unico_documento : 'id nao identificado'})`);
        }
        return linhas.length === 1 ? `${cab} (destinatario nao identificado via API)` : linhas.join('\n');
    }

    // has_dom_eletronico_reminder sobre a lista de post-its da API (titulo/textoPostit).
    function acharLembreteDom(postits, cfg) {
        const c = (cfg && cfg.lembrete) || CFG_PADRAO.lembrete;
        for (const p of (Array.isArray(postits) ? postits : [])) {
            const t = norm(p && p.titulo);
            const x = norm(p && p.textoPostit);
            if (c.marcadoresTitulo.some(k => t.includes(norm(k))) || c.marcadoresConteudo.some(k => x.includes(norm(k)))) {
                return p;
            }
        }
        return null;
    }

    // 0=seg … 6=dom (Python date.weekday()) a partir de ISO/BR.
    function diaSemanaPython(valor) {
        if (!valor) return null;
        const s = String(valor).trim();
        let dt = null;
        const mIso = s.match(/(\d{4})-(\d{2})-(\d{2})/);
        if (mIso) dt = new Date(Number(mIso[1]), Number(mIso[2]) - 1, Number(mIso[3]));
        else {
            const mBr = s.match(/(\d{1,2})[/-](\d{1,2})[/-](\d{4})/);
            if (mBr) dt = new Date(Number(mBr[3]), Number(mBr[2]) - 1, Number(mBr[1]));
        }
        if (!dt || isNaN(dt.getTime())) return null;
        return (dt.getDay() + 6) % 7;
    }

    // Rito pela sigla da classe/tipo: ATSum → sumaríssimo; demais (ATOrd/ACum) → ordinário.
    function ehSumarissimo(tipoProcesso) {
        return String(tipoProcesso || '').includes('ATSum');
    }

    // Escolha da PEC AR (callback_bucket2): dia seg/ter/sex → modelo V; dia desconhecido → padrão (qua/qui).
    function escolherPec(tipoProcesso, diaSemana, cfg) {
        const c = cfg || CFG_PADRAO;
        const v = diaSemana !== null && diaSemana !== undefined && (c.diasModeloV || []).includes(diaSemana);
        const sum = ehSumarissimo(tipoProcesso);
        if (v) return sum ? c.pec.sumarissimoV : c.pec.ordinarioV;
        return sum ? c.pec.sumarissimo : c.pec.ordinario;
    }

    // ── Decisão central ─────────────────────────────────────────────────────
    // fatos: { temAta, alvos[], pjdp[], comAdvogado[], lembreteExiste, tipoProcesso, diaSemana }
    // retorna { fluxo, motivo, passos: [ {tipo:'chips'|'comentario'|'lembrete'|'pec', ...} ] }
    function decidir(fatos, cfgUsuario) {
        const cfg = mesclarCfg(CFG_PADRAO, cfgUsuario);
        const f = fatos || {};
        const alvos = f.alvos || [];
        const pjdp = f.pjdp || [];
        const comAdvogado = f.comAdvogado || [];

        if (f.temAta) {
            if (cfg.acaoAta === 'remover_chips') {
                return { fluxo: 'd0_ata', motivo: 'Ata de audiência na timeline (bucket1): remover chips DOM',
                    passos: [{ tipo: 'chips', nomes: cfg.chipsRemoverB1 }] };
            }
            return { fluxo: 'd0_ata', motivo: 'Ata de audiência na timeline — ignorado', passos: [] };
        }

        if (!alvos.length) {
            let m = 'Nenhuma empresa com expediente DOM pendente — nada a fazer';
            if (comAdvogado.length && !pjdp.length) m = `Alvos DOM com advogado (${comAdvogado.join(', ')}) — nada a fazer`;
            else if (pjdp.length && comAdvogado.length) m = `Alvos DOM: PJDP (${pjdp.join(', ')}) + com advogado (${comAdvogado.join(', ')}) — nada a fazer`;
            else if (pjdp.length) m = `Única reclamada com DOM é PJDP (${pjdp.join(', ')}) — nada a fazer`;
            return { fluxo: 'd1_sem_alvo', motivo: m, passos: [] };
        }

        const comentarioTxt = pjdp.length ? cfg.comentario.comPjdp : cfg.comentario.padrao;

        if (f.lembreteExiste) {
            const o = cfg.fluxos.d2_lembrete;
            const passos = [];
            if (o.chips) passos.push({ tipo: 'chips', nomes: cfg.chipsRemoverB2 });
            if (o.comentario) passos.push({ tipo: 'comentario', texto: comentarioTxt });
            return { fluxo: 'd2_lembrete', motivo: 'Lembrete DomElet já existe — sem lembrete novo, sem PEC', passos };
        }

        const o = cfg.fluxos.d3_citar;
        const passos = [];
        if (o.chips) passos.push({ tipo: 'chips', nomes: cfg.chipsRemoverB2 });
        if (o.comentario) passos.push({ tipo: 'comentario', texto: comentarioTxt });
        if (o.lembrete) passos.push({ tipo: 'lembrete', titulo: cfg.lembrete.titulo, texto: montarConteudoLembrete(alvos, cfg) });
        if (o.pec) {
            const chave = escolherPec(f.tipoProcesso, f.diaSemana, cfg);
            passos.push({
                tipo: 'pec', chave,
                alvos: alvos.map(a => a.empresa),
                diaDesc: (f.diaSemana === null || f.diaSemana === undefined) ? 'indefinido' : NOMES_DIA[f.diaSemana],
            });
        }
        return { fluxo: 'd3_citar', motivo: `${alvos.length} alvo(s) DOM sem lembrete — chips + comentário + lembrete + PEC AR`, passos };
    }

    window.PjeDomRegras = {
        CFG_PADRAO,
        NOMES_DIA,
        norm,
        mesclarCfg,
        bucketDe,
        temAtaAudiencia,
        classificarPassivo,
        candidatosPorParte,
        pontuarExpediente,
        montarAlvos,
        montarConteudoLembrete,
        montarConteudoGigs,
        acharLembreteDom,
        diaSemanaPython,
        ehSumarissimo,
        escolherPec,
        decidir,
    };
})();
