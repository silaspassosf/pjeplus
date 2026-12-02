'use strict';
// Script/pjeactions/triagem_rotina.js — Migração do módulo Bianca/Triagem para o Robô PJe (PJeActions)
// Arquitetura:
//   1) Rotina geral `triagem_inicial` registrada em window.PjeRobo (coleta + regras B1..B14 via API, com cache por idProc)
//   2) Ações pós-triagem (fluxos) como regras separadas no Robô PJe, filtrando pelo parâmetro da rotina
//      (ex.: b2_incompetencia, e_menor, c_pedidos, d_docs, b6_tutela, b1_normal, pjdp, segredo, art611b, ...)

(function () {
    const SALARIO_MINIMO = 1622.00;
    const RITO_SUMARISSIMO_MAX = SALARIO_MINIMO * 40;
    const CACHE_TTL_MS = 30000;

    // Faixas oficiais de CEP do TRT2 (bianca/config.py)
    const ZONA_SUL_CEPS = [
        [4307000, 4314999], [4316000, 4477999], [4603000, 4620999],
        [4624000, 4703999], [4708000, 4967999], [5640000, 5642999],
        [5657000, 5665999], [5692000, 5692999], [5703000, 5743999],
        [5745000, 5750999], [5752000, 5895999],
    ];
    const ZONA_LESTE_CEPS = [
        [3125000, 3147999], [3150000, 3156999], [3201000, 3216999],
        [3220000, 3221999], [3224000, 3224999], [3226000, 3272999],
        [3275000, 3295999], [3317000, 3317999], [3333000, 3333999],
        [3335000, 3335999], [3337000, 3338999], [3374000, 3390999],
        [3402000, 3989999], [8010000, 8491999],
    ];
    const RUI_BARBOSA_CEPS = [
        [1001000, 1553999], [3001000, 3124999], [3149000, 3149999],
        [3157000, 3195999], [3222000, 3223999], [3225000, 3225999],
        [3273000, 3274999], [3301000, 3316999], [3318000, 3332999],
        [3334000, 3334999], [3336000, 3336999], [3340000, 3373999],
        [3401000, 3401999], [4001000, 4306999], [4315000, 4315999],
        [4501000, 4602999], [4621000, 4623999], [4704000, 4707999],
        [5001000, 5095999], [5102000, 5109999], [5114000, 5118999],
        [5301000, 5338999], [5343000, 5348999], [5401000, 5477999],
        [2001000, 2998999], [5101000, 5101999], [5110000, 5110999],
        [5112000, 5113999], [5119000, 5289999], [5339000, 5340999],
        [5350000, 5399999], [5501000, 5639999], [5650000, 5656999],
        [5670000, 5691999], [5693000, 5693999],
    ];

    const _cache = new Map(); // idProc -> { ts, resultado }
    let _ultimoResultado = null;

    function _norm(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
    }

    function _getCookie(name) {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith(name.toLowerCase() + '='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }

    function _toast(msg, cor = '#0f172a', ms = 4500) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor, ms);
        } else {
            console.log('[PjeTriagem]', msg);
        }
    }

    function _cepEmFaixas(cepNum, faixas) {
        for (const [lo, hi] of faixas) {
            if (cepNum >= lo && cepNum <= hi) return [lo, hi];
        }
        return null;
    }

    function _classificarForoCep(cepStr) {
        const dig = String(cepStr || '').replace(/\D/g, '');
        if (dig.length !== 8) return null;
        const n = parseInt(dig, 10);
        const fmt = `${dig.slice(0, 2)}.${dig.slice(2, 5)}-${dig.slice(5)}`;
        const zs = _cepEmFaixas(n, ZONA_SUL_CEPS);
        if (zs) return { cep: fmt, num: n, zonaSul: true, foro: 'Zona Sul', faixa: zs };
        if (_cepEmFaixas(n, ZONA_LESTE_CEPS)) return { cep: fmt, num: n, zonaSul: false, foro: 'Zona Leste' };
        if (_cepEmFaixas(n, RUI_BARBOSA_CEPS)) return { cep: fmt, num: n, zonaSul: false, foro: 'Fórum Ruy Barbosa' };
        return { cep: fmt, num: n, zonaSul: false, foro: 'Outro município / fora de SP-ZS' };
    }

    async function _baixarTextoDocumento(idProc, idDoc, maxPaginas = 12) {
        if (!idProc || !idDoc) return '';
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
                const lim = Math.min(pdf.numPages || 1, maxPaginas);
                const partes = [];
                for (let p = 1; p <= lim; p++) {
                    const page = await pdf.getPage(p);
                    const tc = await page.getTextContent();
                    partes.push((tc.items || []).map(i => i.str || '').join(' '));
                    try { page.cleanup(); } catch (_) {}
                }
                try { await pdf.destroy(); } catch (_) {}
                return partes.join('\n').replace(/\s+/g, ' ').trim();
            } catch (e) {
                console.warn('[PjeTriagem] Falha ao extrair PDF:', e);
                return '';
            }
        }
        const rawText = new TextDecoder('utf-8').decode(buf);
        const div = document.createElement('div');
        div.innerHTML = rawText;
        return (div.textContent || div.innerText || '').replace(/\s+/g, ' ').trim();
    }

    function _extrairCepParte(parte) {
        if (!parte || typeof parte !== 'object') return '';
        const end = parte.endereco || (Array.isArray(parte.enderecos) ? parte.enderecos[0] : null) || {};
        return String(end.cep || parte.cep || '').replace(/\D/g, '');
    }

    function _extrairDocParte(parte) {
        if (!parte || typeof parte !== 'object') return '';
        return String(parte.documento || parte.cpfCnpj || parte.numeroDocumento || '').replace(/\D/g, '');
    }

    function _ehPjdpParte(parte) {
        if (!parte || typeof parte !== 'object') return false;
        const tipoPessoa = _norm(parte.tipoPessoa || parte.tipo || '');
        if (tipoPessoa.includes('direito publico') || tipoPessoa.includes('autoridade') || tipoPessoa.includes('ente publico')) {
            return true;
        }
        const nome = _norm(parte.nome || '');
        return /\b(uniao federal|estado de sao paulo|fazenda publica|municipio de|prefeitura municipal|autarquia|fundacao publica|inss|instituto nacional do seguro social|universidade de sao paulo|usp|unesp|unicamp|hospital das clinicas|detran|der|febem|fundacao casa)\b/.test(nome);
    }

    function _idadeAnos(dataNascStr) {
        if (!dataNascStr) return null;
        const s = String(dataNascStr).trim();
        let d = null;
        const mIso = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (mIso) d = new Date(Number(mIso[1]), Number(mIso[2]) - 1, Number(mIso[3]));
        const mBr = s.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
        if (!d && mBr) d = new Date(Number(mBr[3]), Number(mBr[2]) - 1, Number(mBr[1]));
        if (!d || isNaN(d.getTime())) return null;
        const hoje = new Date();
        let idade = hoje.getFullYear() - d.getFullYear();
        const mDiff = hoje.getMonth() - d.getMonth();
        if (mDiff < 0 || (mDiff === 0 && hoje.getDate() < d.getDate())) idade--;
        return idade;
    }

    // ── Coleta + Análise Geral (Bianca/Triagem via API) ──────────────────────
    async function executarTriagemGeral(idProc, { forcar = false } = {}) {
        const api = window.PjeActionsApi;
        if (!api || typeof api.pjeFetch !== 'function') {
            throw new Error('PjeActionsApi indisponível');
        }
        if (!idProc) throw new Error('idProc inválido');

        const hit = _cache.get(String(idProc));
        if (!forcar && hit && (Date.now() - hit.ts) < CACHE_TTL_MS) {
            return hit.resultado;
        }

        const [resProc, resPartes, tlRaw, resAud, resAssoc] = await Promise.all([
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`).catch(() => ({ data: {} })),
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`).catch(() => ({ data: {} })),
            api.getTimelineCacheada(idProc).catch(() => []),
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/audiencias`).catch(() => ({ data: [] })),
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/associados`).catch(() => ({ data: [] })),
        ]);

        const proc = (resProc && resProc.data && typeof resProc.data === 'object') ? resProc.data : {};
        const partesData = (resPartes && resPartes.data) || {};
        const ativos = Array.isArray(partesData.ATIVO) ? partesData.ATIVO
            : (Array.isArray(partesData.ativo) ? partesData.ativo : []);
        const passivos = Array.isArray(partesData.PASSIVO) ? partesData.PASSIVO
            : (Array.isArray(partesData.passivo) ? partesData.passivo : []);

        const timeline = Array.isArray(tlRaw) ? tlRaw : [];
        const docs = timeline.filter(it => it && (it.id || it.idDocumento));
        // Timeline vem do mais recente para o mais antigo; petição inicial costuma estar no final
        const docsCrono = docs.slice().reverse();
        const docInicial = docsCrono.find(d => {
            const t = _norm(d.tipo || d.tipoDocumento || '');
            const tit = _norm(d.titulo || d.descricao || '');
            return t.includes('peticao inicial') || tit.includes('peticao inicial');
        }) || docsCrono[0] || null;

        const idInicial = docInicial ? (docInicial.id || docInicial.idDocumento) : null;
        const textoInicial = idInicial ? await _baixarTextoDocumento(idProc, idInicial, 14) : '';
        const textoNorm = _norm(textoInicial);

        // Anexos iniciais (documentos juntados próximos à inicial)
        const anexosIniciais = docsCrono.slice(0, 25).map(d => ({
            id: d.id || d.idDocumento,
            tipo: String(d.tipo || d.tipoDocumento || ''),
            titulo: String(d.titulo || d.descricao || ''),
        }));

        const alertas = [];
        const okItens = [];
        const flags = new Set();

        // ── B1_DOCS: Procuração + Documento de Identidade ──
        const titulosAnexos = anexosIniciais.map(a => _norm(`${a.tipo} ${a.titulo}`));
        const temProcuracao = titulosAnexos.some(t => /\b(procuracao|substabelecimento|mandato)\b/.test(t));
        const temIdentidade = titulosAnexos.some(t => /\b(rg|cnh|cpf|ctps|identidade|documento pessoal|doc pessoal|doc\.? pessoal|documento de identificacao|comprovante)\b/.test(t));
        if (!temProcuracao || !temIdentidade) {
            const faltando = [];
            if (!temProcuracao) faltando.push('procuração');
            if (!temIdentidade) faltando.push('documento de identidade');
            alertas.push(`Documentos essenciais: faltando ${faltando.join(' e ')}`);
            flags.add('d_docs');
        } else {
            okItens.push('Documentos essenciais: procuração e identidade presentes');
        }

        // ── B2_CEP: Competência Territorial (Zona Sul SP) ──
        const cepsTexto = [];
        const reCep = /\b(\d{2}\.?\d{3}-?\d{3})\b/g;
        let mCep;
        while ((mCep = reCep.exec(textoInicial)) !== null) {
            const cl = _classificarForoCep(mCep[1]);
            if (cl) cepsTexto.push(cl);
        }
        const cepAutorDig = _extrairCepParte(ativos[0]);
        const cepAutor = cepAutorDig ? _classificarForoCep(cepAutorDig) : null;
        const cepsReus = passivos.map(_extrairCepParte).filter(Boolean).map(_classificarForoCep).filter(Boolean);

        const algumZsTexto = cepsTexto.find(c => c.zonaSul);
        const algumZsReu = cepsReus.find(c => c.zonaSul);
        let competenciaLinha = '';
        if (algumZsTexto) {
            competenciaLinha = `CEP: ${algumZsTexto.cep} (${algumZsTexto.num}) - Zona Sul [petição inicial]`;
        } else if (algumZsReu) {
            competenciaLinha = `CEP: ${algumZsReu.cep} (${algumZsReu.num}) - Zona Sul [reclamada]`;
        } else if (cepAutor && cepAutor.zonaSul) {
            competenciaLinha = `CEP: ${cepAutor.cep} (${cepAutor.num}) - Zona Sul [domicílio do reclamante]`;
            alertas.unshift('Competência territorial: domicílio do reclamante como referência subsidiária (art. 651 §3º CLT)');
            flags.add('domicilio_autor');
        } else {
            const ref = cepsReus[0] || cepsTexto[0] || cepAutor;
            if (ref) {
                competenciaLinha = `CEP: ALERTA - Zona Sul não detectado - CEP ${ref.cep} (${ref.foro})`;
            } else {
                competenciaLinha = 'CEP: ALERTA - Zona Sul não detectado - nenhum CEP identificado';
            }
            alertas.push(`Incompetência territorial: ${competenciaLinha}`);
            flags.add('b2_incompetencia');
        }

        // ── B3_PARTES: Menor de idade + PJDP ──
        const rec1 = ativos[0] || {};
        const idadeAutor = _idadeAnos(rec1.dataNascimento || rec1.nascimento);
        const menorNoTexto = /\b(menor de idade|menor impubere|menor pubere|assistido por sua mae|representado por sua mae|estatuto da crianca)\b/.test(textoNorm);
        if ((idadeAutor !== null && idadeAutor < 18) || menorNoTexto) {
            alertas.push(`Partes: reclamante menor de idade${idadeAutor !== null ? ` (${idadeAutor} anos)` : ''}; intimar MPT custos legis`);
            flags.add('e_menor');
        }
        const pjdps = passivos.filter(_ehPjdpParte);
        if (pjdps.length) {
            alertas.push(`Partes: PJDP no polo passivo (${pjdps.map(p => p.nome).join(', ')})`);
            flags.add('pjdp');
        }

        // ── B4_SEGREDO ──
        const segredoCapa = Boolean(proc.segredoJustica || proc.segredoDeJustica);
        const segredoTexto = /\b(segredo de justica|tramitacao em segredo|sigilo processual)\b/.test(textoNorm);
        if (segredoCapa || segredoTexto) {
            alertas.push(`Segredo de justiça: ${segredoCapa ? 'ativo na capa' : 'requerido na inicial'}`);
            flags.add('segredo');
        }

        // ── B6_TUTELA ──
        if (/\b(tutela de urgencia|tutela provisoria|tutela antecipada|pedido liminar|medida liminar|liminarmente)\b/.test(textoNorm)) {
            alertas.push('Tutela provisória: pedido de tutela provisória / liminar detectado; encaminhar para despacho');
            flags.add('b6_tutela');
        }

        // ── B7_DIGITAL ──
        const juizo100 = Boolean(proc.juizoDigital);
        const opoeDigital = /\b(nao adere ao juizo 100%|oposicao ao juizo 100%|recusa ao juizo 100%|nao opta pelo juizo 100%)\b/.test(textoNorm);
        if (opoeDigital) {
            alertas.push('Juízo 100% digital: parte manifestou oposição na inicial');
            flags.add('opoe_digital');
        } else {
            okItens.push(`Juízo 100% digital: ${juizo100 ? 'ativo' : 'inativo'}`);
        }

        // ── B8_PEDIDOS: Pedidos liquidados ──
        const idxPedidos = Math.max(
            textoNorm.lastIndexOf('dos pedidos'),
            textoNorm.lastIndexOf('requer a condenacao'),
            textoNorm.lastIndexOf('diante do exposto'),
        );
        const trechoPedidos = idxPedidos >= 0 ? textoInicial.slice(idxPedidos) : textoInicial.slice(-4000);
        const valoresNoPedido = trechoPedidos.match(/R\$\s*[\d.,]+/gi) || [];
        if (valoresNoPedido.length === 0) {
            alertas.push('Pedidos liquidados: nenhum valor em R$ identificado na seção de pedidos (art. 840 §1º CLT)');
            flags.add('c_pedidos');
        } else {
            okItens.push(`Pedidos liquidados: ${valoresNoPedido.length} valor(es) identificado(s)`);
        }

        // ── B9_PESSOA_FISICA no polo passivo ──
        const pfPassivo = passivos.filter(p => _extrairDocParte(p).length === 11);
        if (pfPassivo.length) {
            okItens.push(`Pessoa física no polo passivo: ${pfPassivo.map(p => p.nome).join(', ')}`);
            flags.add('pessoa_fisica');
        }

        // ── B10_LITISPENDENCIA / associados ──
        const assocArr = Array.isArray(resAssoc && resAssoc.data) ? resAssoc.data : [];
        if (assocArr.length || /\b(prevencao|distribuicao por dependencia|conexao|continencia)\b/.test(textoNorm)) {
            alertas.push(`Litispendência / prevenção: ${assocArr.length ? `${assocArr.length} associado(s) no sistema` : 'menção na inicial'}`);
            flags.add('litispendencia');
        }

        // ── B11_RESPONSABILIDADE ──
        if (/\b(responsabilidade subsidiaria|responsabilidade solidaria|grupo economico|tomadora de servicos)\b/.test(textoNorm)) {
            okItens.push('Responsabilidade subsidiária / solidária mencionada');
            flags.add('responsabilidade');
        }

        // ── B12_AUD_VIRTUAL ──
        if (/\b(audiencia telepresencial|audiencia virtual|videoconferencia|balcao virtual)\b/.test(textoNorm)) {
            alertas.push('Audiência virtual / telepresencial: pedido detectado na inicial');
            flags.add('aud_virtual');
        }

        // ── B13_RITO ──
        const classeSigla = String((proc.classeJudicial && (proc.classeJudicial.sigla || proc.classeJudicial.descricao)) || proc.siglaClasse || '').toUpperCase();
        const valorCausa = Number(proc.valorDaCausa || proc.valorCausa || 0);
        if (classeSigla.includes('CARTPREC') || classeSigla.includes('CP')) {
            flags.add('carta_precatoria');
        } else if (classeSigla.includes('ATSUM')) {
            flags.add('rito_sumarissimo');
            if (pjdps.length || (valorCausa > RITO_SUMARISSIMO_MAX)) {
                alertas.push(`Rito processual: ATSum incompatível (${pjdps.length ? 'PJDP no polo passivo' : `valor R$ ${valorCausa.toFixed(2)} > 40 SM`})`);
                flags.add('rito_incompativel');
            }
        } else {
            flags.add('rito_ordinario');
        }

        // ── B14_ART611B ──
        if (/\b611[\s-]*b\b/.test(textoNorm)) {
            alertas.push('Art. 611-B CLT: menção ao art. 611-B CLT - colocar lembrete no processo');
            flags.add('art611b');
        }

        // ── Audiências designadas ──
        const auds = Array.isArray(resAud && resAud.data) ? resAud.data : [];
        const temAud = auds.some(a => a && !_norm(a.status || a.situacao || '').includes('cancel'));
        flags.add(temAud ? 'com_audiencia' : 'sem_audiencia');

        // ── Fluxo principal pós-triagem (mesma prioridade de bianca/triagem/acoes.py::_determinar_acao_pos_triagem) ──
        let fluxoPrincipal = 'b1_normal';
        if (flags.has('b2_incompetencia')) fluxoPrincipal = 'b2_incompetencia';
        else if (flags.has('e_menor')) fluxoPrincipal = 'e_menor';
        else if (flags.has('c_pedidos')) fluxoPrincipal = 'c_pedidos';
        else if (flags.has('d_docs')) fluxoPrincipal = 'd_docs';
        else if (flags.has('b6_tutela')) fluxoPrincipal = 'b6_tutela';
        else if (flags.has('carta_precatoria')) fluxoPrincipal = 'carta_precatoria';
        flags.add(fluxoPrincipal);

        const relatorioLinhas = [
            '[COMPETENCIA]',
            competenciaLinha,
            '',
            '[Alertas]',
            ...(alertas.length ? alertas.map(a => `- ${a}`) : ['- Nenhum alerta impeditivo']),
            '',
            '[Resumo]',
            `- Fluxo pós-triagem: ${fluxoPrincipal}`,
            `- Classe: ${classeSigla || '-'} | Valor da causa: R$ ${valorCausa.toFixed(2)} | Audiência: ${temAud ? 'designada' : 'não designada'}`,
            ...okItens.map(o => `- ${o}`),
        ];

        const resultado = {
            idProc: String(idProc),
            numero: proc.numero || proc.numeroProcesso || '',
            fluxoPrincipal,
            flags: Array.from(flags),
            alertas,
            okItens,
            competencia: competenciaLinha,
            relatorio: relatorioLinhas.join('\n'),
            resumo: `Fluxo=${fluxoPrincipal} | Alertas=${alertas.length} | ${competenciaLinha.slice(0, 70)}`,
        };

        _cache.set(String(idProc), { ts: Date.now(), resultado });
        _ultimoResultado = resultado;
        return resultado;
    }

    async function salvarComentarioGigs(idProc) {
        const pid = String(idProc || (window.PjeActionsApi && window.PjeActionsApi.getIdProcesso()) || '');
        if (!pid) throw new Error('Processo não identificado');
        const res = (_cache.get(pid) && _cache.get(pid).resultado) || await executarTriagemGeral(pid);
        const texto = res.relatorio;
        const r = await window.PjeActionsApi.pjeFetch('/pje-gigs-api/api/comentario', {
            method: 'POST',
            body: {
                idProcesso: Number(pid),
                descricao: texto.slice(0, 3900),
                visibilidade: 'LOCAL',
            },
        });
        if (!r || !r.ok) {
            throw new Error(`Falha ao gravar comentário GIGS (HTTP ${r ? r.status : '?'})`);
        }
        _toast('📝 Comentário de Triagem salvo no GIGS!', '#15803d', 3200);
        return r;
    }

    function copiarRelatorio() {
        if (!_ultimoResultado || !_ultimoResultado.relatorio) {
            _toast('⚠️ Execute a triagem antes de copiar o relatório.', '#b45309', 3000);
            return false;
        }
        try {
            if (typeof GM_setClipboard === 'function') GM_setClipboard(_ultimoResultado.relatorio);
            else if (navigator.clipboard) navigator.clipboard.writeText(_ultimoResultado.relatorio);
            _toast('📋 Relatório da Triagem copiado!', '#15803d', 2500);
            return true;
        } catch (_) {
            return false;
        }
    }

    // ── Preset de regras pós-triagem separadas (1 regra por fluxo) ───────────
    const REGRAS_PRESET = [
        {
            id: 'triagem_geral_relatorio',
            nome: 'Triagem — 0. Relatório Geral (sempre)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: '' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS' }],
        },
        {
            id: 'triagem_fluxo_b2_incompetencia',
            nome: 'Triagem — Fluxo B2: Incompetência Territorial',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'b2_incompetencia' },
            acoes: [],
        },
        {
            id: 'triagem_fluxo_e_menor',
            nome: 'Triagem — Fluxo E: Menor de Idade (MPT)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'e_menor' },
            acoes: [],
        },
        {
            id: 'triagem_fluxo_c_pedidos',
            nome: 'Triagem — Fluxo C: Pedidos Não Liquidados',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'c_pedidos' },
            acoes: [],
        },
        {
            id: 'triagem_fluxo_d_docs',
            nome: 'Triagem — Fluxo D: Falta Docs Essenciais',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'd_docs' },
            acoes: [],
        },
        {
            id: 'triagem_fluxo_b6_tutela',
            nome: 'Triagem — Fluxo B6: Tutela Provisória / Liminar',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'b6_tutela' },
            acoes: [],
        },
        {
            id: 'triagem_fluxo_b1_normal',
            nome: 'Triagem — Fluxo B1: Normal (Sem Alertas)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'b1_normal' },
            acoes: [],
        },
    ];

    function instalarRegrasPreset() {
        if (!window.PjeRobo || typeof window.PjeRobo.carregarRegras !== 'function') {
            _toast('⚠️ Motor Robô PJe não disponível.', '#b45309', 3500);
            return 0;
        }
        const atuais = window.PjeRobo.carregarRegras();
        const idsExist = new Set(atuais.map(r => r && r.id));
        let adicionadas = 0;
        for (const preset of REGRAS_PRESET) {
            if (!idsExist.has(preset.id)) {
                atuais.push(JSON.parse(JSON.stringify(preset)));
                adicionadas++;
            }
        }
        window.PjeRobo.salvarRegras(atuais);
        _toast(
            adicionadas
                ? `📥 ${adicionadas} regra(s) de Triagem carregadas (desativadas — configure as ações e marque para ativar).`
                : 'ℹ️ Todas as regras de Triagem (Bianca) já estão carregadas.',
            adicionadas ? '#15803d' : '#0284c7',
            4500,
        );
        return adicionadas;
    }

    // ── Registro da rotina geral no Robô PJe ─────────────────────────────────
    function _registrarNoRobo() {
        if (!window.PjeRobo || typeof window.PjeRobo.registrarRotina !== 'function') return;
        window.PjeRobo.registrarRotina('triagem_inicial', {
            nome: 'Triagem Inicial (Bianca — B1..B14 via API)',
            descricao: 'Analisa petição inicial, anexos, partes, CEP Zona Sul, tutela, pedidos liquidados e rito (com cache por processo). Parâmetro opcional: fluxo/flag (ex.: b2_incompetencia; e_menor; c_pedidos; d_docs; b6_tutela; b1_normal; pjdp; segredo; art611b).',
            fn: async (ctx) => {
                const res = await executarTriagemGeral(ctx.idProc);
                const param = String(ctx.parametro || '').trim();
                if (!param) {
                    return { casou: true, resumo: res.resumo, dados: res };
                }
                const alvos = param.split(/[;|,]/).map(_norm).filter(Boolean);
                const flagsSet = new Set(res.flags.map(_norm));
                const casou = alvos.some(a => flagsSet.has(a) || _norm(res.fluxoPrincipal) === a);
                return {
                    casou,
                    resumo: `${res.resumo} [filtro=${param} → ${casou ? 'CASOU' : 'não'}]`,
                    dados: res,
                };
            },
        });
    }

    _registrarNoRobo();

    window.PjeTriagem = {
        executar: executarTriagemGeral,
        obterUltimoResultado: () => _ultimoResultado,
        salvarComentarioGigs,
        copiarRelatorio,
        instalarRegrasPreset,
        REGRAS_PRESET,
    };
})();
