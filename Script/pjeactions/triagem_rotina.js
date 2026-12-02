'use strict';
// Script/pjeactions/triagem_rotina.js — Migração completa do módulo Bianca/Triagem para o Robô PJe (PJeActions)
// Arquitetura:
//   1) Função geral de triagem (`executarTriagemGeral` / rotina `triagem_inicial`): coleta via API + regras B1..B14 + def_citacao.
//   2) Fluxos pós-triagem separados (`FLUXOS_TRIAGEM`: b2_incompetencia, e_menor, c_pedidos, d_docs, b6_tutela,
//      carta_precatoria, bucket_a, bucket_b, bucket_c, bucket_d), cada um encapsulando suas ações nativas PJeActions
//      (GIGS, comentário, despachos ato_v100/ato_100/ato_vpp, PEC pec_ord/sum/ordc/sumc, Ag Aud e PjeMarcarAud).
//   3) Modo automático (parâmetro vazio ou 'auto'): faz a triagem, grava o comentário de relatório no GIGS,
//      decide sozinho o fluxo que se encaixou e executa todas as ações dele.
//   4) Modo por regra separada (parâmetro = código do fluxo, ex.: 'bucket_b', 'b2_incompetencia'):
//      permite configurar/sobrescrever ações de cada fluxo separadamente no Robô PJe.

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

    // Wrappers Python -> configurações nativas PJeActionsApi.executarAcao
    const CFG_DESPACHOS = {
        ato_100: {
            acaoTipo: 'despacho',
            nm_botao: 'ato_100',
            tipo: 'Despacho',
            descricao: 'Despacho 100% digital',
            sigilo: 'nao',
            modelo: 'aud100',
            assinar: 'nao',
            comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;]',
        },
        ato_v100: {
            acaoTipo: 'despacho',
            nm_botao: 'ato_v100',
            tipo: 'Despacho',
            descricao: 'Despacho 100% digital (seg/ter/sex)',
            sigilo: 'nao',
            modelo: 'Dr. Victor -Aud p',
            assinar: 'nao',
            comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;]',
        },
        ato_vpp: {
            acaoTipo: 'despacho',
            nm_botao: 'ato_vpp',
            tipo: 'Despacho',
            descricao: 'Despacho audiência (seg/ter/sex)',
            sigilo: 'nao',
            modelo: 'Dr. Victor -Aud u',
            assinar: 'nao',
            comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;]',
        },
        ato_unap: {
            acaoTipo: 'despacho',
            nm_botao: 'ato_unap',
            tipo: 'Despacho',
            descricao: 'Despacho audiência presencial (qua/qui)',
            sigilo: 'nao',
            modelo: 'aud una presenc',
            assinar: 'nao',
            comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;]',
        },
    };

    const CFG_PECS = {
        pec_ord: {
            acaoTipo: 'comunicacao',
            nm_botao: 'ordD',
            tipo: 'Notificação Inicial',
            subtipo: 'Notificação',
            tipo_prazo: 'Dias Úteis',
            prazo: '5',
            descricao: '',
            sigilo: 'nao',
            modelo: 'zordd',
            salvar: 'nao',
            comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;destinatarios:somente_domicilio;]',
        },
        pec_sum: {
            acaoTipo: 'comunicacao',
            nm_botao: 'sumD',
            tipo: 'Notificação Inicial',
            subtipo: 'Notificação',
            tipo_prazo: 'Dias Úteis',
            prazo: '5',
            descricao: 'Not UNA',
            sigilo: 'nao',
            modelo: 'zsumd',
            salvar: 'nao',
            comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;destinatarios:somente_domicilio;]',
        },
        pec_ordv: {
            acaoTipo: 'comunicacao',
            nm_botao: 'ordVD',
            tipo: 'Notificação Inicial',
            subtipo: 'Notificação',
            tipo_prazo: 'Dias Úteis',
            prazo: '5',
            descricao: '',
            sigilo: 'nao',
            modelo: 'vord.',
            salvar: 'nao',
            comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;destinatarios:somente_domicilio;]',
        },
        pec_sumv: {
            acaoTipo: 'comunicacao',
            nm_botao: 'sumVD',
            tipo: 'Notificação Inicial',
            subtipo: 'Notificação',
            tipo_prazo: 'Dias Úteis',
            prazo: '5',
            descricao: 'Not UNA',
            sigilo: 'nao',
            modelo: 'v.sum',
            salvar: 'nao',
            comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;destinatarios:somente_domicilio;]',
        },
    };

    const CFG_MOV_AUD = {
        acaoTipo: 'movimento',
        nm_botao: 'Ag Aud',
        destino: 'Aguardando Audiência',
    };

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

    function _toast(msg, cor = '#0f172a', ms = 4800) {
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

    function _parseDataObj(val) {
        if (!val) return null;
        if (val instanceof Date && !isNaN(val.getTime())) return val;
        const s = String(val).trim();
        const mIso = s.match(/(\d{4})-(\d{2})-(\d{2})/);
        if (mIso) return new Date(Number(mIso[1]), Number(mIso[2]) - 1, Number(mIso[3]));
        const mBr = s.match(/(\d{1,2})[/-](\d{1,2})[/-](\d{4})/);
        if (mBr) return new Date(Number(mBr[3]), Number(mBr[2]) - 1, Number(mBr[1]));
        return null;
    }

    // 0=seg .. 6=dom (mesma convenção do Python date.weekday())
    function _diaSemanaPython(dt) {
        if (!dt) return null;
        return (dt.getDay() + 6) % 7;
    }

    async function _baixarTextoDocumento(idProc, idDoc, maxPaginas = 14) {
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
                if (pdfLib.GlobalWorkerOptions && !pdfLib.GlobalWorkerOptions.workerSrc) {
                    pdfLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.worker.min.js';
                }
                const task = pdfLib.getDocument({ data: new Uint8Array(buf), disableWorker: true, verbosity: 0 });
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
        return String(end.nroCep || end.cep || parte.nroCep || parte.cep || '').replace(/\D/g, '');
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
        const d = _parseDataObj(dataNascStr);
        if (!d) return null;
        const hoje = new Date();
        let idade = hoje.getFullYear() - d.getFullYear();
        const mDiff = hoje.getMonth() - d.getMonth();
        if (mDiff < 0 || (mDiff === 0 && hoje.getDate() < d.getDate())) idade--;
        return idade;
    }

    // ── def_citacao via API (paridade 1:1 com bianca/triagem/citacao.py + Fix/variaveis.py) ──
    async function _checarDomicilioParteApi(idPessoa, idParte) {
        const api = window.PjeActionsApi;
        // Endpoint oficial espera idPessoa (PJ); só recorre a idParte se idPessoa estiver ausente
        const idAlvo = String(idPessoa || idParte || '').trim();
        if (!idAlvo || idAlvo === '0') return false;
        try {
            const r = await api.pjeFetch(`/pje-comum-api/api/pessoajuridicadomicilioeletronico/${idAlvo}`);
            if (r && (r.ok || (r.status >= 200 && r.status < 300)) && r.data !== undefined && r.data !== null) {
                if (typeof r.data === 'boolean') return r.data;
                if (typeof r.data === 'object') {
                    const fl = r.data.habilitada ?? r.data.habilitado ?? r.data.ativo ?? r.data.domicilioEletronico ?? r.data.possuiDomicilioEletronico;
                    if (typeof fl === 'boolean') return fl;
                }
            }
        } catch (_) {}
        return false;
    }

    async function calcularCitacao(idProc, { passivos, tipoClasse, dataAudiencia }) {
        const base = String(tipoClasse || '').toUpperCase().includes('ATSUM') ? 'sum' : 'ord';
        const lista = Array.isArray(passivos) ? passivos : [];
        if (!lista.length) {
            return { sucesso: false, gigs_obs: [], pec_wrappers: [], com_domicilio: 0, sem_domicilio: 0, total: 0, dia_sem: null, is_seg_ter_sex: false };
        }
        let comDom = 0;
        let semDom = 0;
        for (const parte of lista) {
            const inline = parte.domicilioEletronico ?? parte.possuiDomicilioEletronico;
            if (inline === true) {
                comDom++;
                continue;
            }
            // Pessoa física (CPF 11 dígitos) não possui Domicílio Judicial Eletrônico PJ
            const docParte = _extrairDocParte(parte);
            if (docParte.length === 11) {
                semDom++;
                continue;
            }
            const idPessoa = parte.idPessoa || '';
            const idParte = parte.id || parte.idParte || parte.idParticipante || '';
            const hab = await _checarDomicilioParteApi(idPessoa, idParte);
            if (hab) comDom++;
            else semDom++;
        }

        const dtAud = _parseDataObj(dataAudiencia);
        const diaSem = _diaSemanaPython(dtAud);
        const isSegTerSex = diaSem === 0 || diaSem === 1 || diaSem === 4;

        const pecDomicilio = isSegTerSex
            ? (base === 'ord' ? 'pec_ordv' : 'pec_sumv')
            : (base === 'ord' ? 'pec_ord' : 'pec_sum');

        let modoCitacao = 'todos_correio';
        if (comDom > 0 && semDom === 0) modoCitacao = 'todos_domicilio';
        else if (comDom > 0 && semDom > 0) modoCitacao = 'misto_domicilio_correio';

        return {
            sucesso: true,
            base,
            modoCitacao,
            pecDomicilio,
            com_domicilio: comDom,
            sem_domicilio: semDom,
            total: lista.length,
            dia_sem: diaSem,
            is_seg_ter_sex: isSegTerSex,
        };
    }

    // ── Helpers de execução via PJeActionsApi / PjeMarcarAud ─────────────────
    async function _criarComentarioGigs(idProc, texto) {
        const r = await window.PjeActionsApi.criarComentarioGigs(idProc, texto, 0);
        if (!r || !(r.ok || (r.status >= 200 && r.status < 300))) {
            throw new Error(`Falha ao gravar comentário GIGS "${texto}" (HTTP ${r ? r.status : '?'})`);
        }
        return r;
    }

    async function _executarCitacaoPosTriagem(res, dataAud) {
        const passos = [];
        const cit = await calcularCitacao(res.idProc, {
            passivos: res.passivos,
            tipoClasse: res.classeSigla,
            dataAudiencia: dataAud,
        });
        if (!cit.sucesso) {
            return { ok: false, erro: 'Polo passivo vazio', acoes: passos, citacao: cit };
        }

        if (cit.modoCitacao === 'todos_domicilio') {
            // 1) Todos por domicílio eletrônico -> executa PEC agora + comentário "Bianca assinar"
            await _executarPecTriagem(res.idProc, cit.pecDomicilio);
            passos.push(cit.pecDomicilio);
            await _criarComentarioGigs(res.idProc, 'Bianca assinar');
            passos.push('comentario:Bianca assinar');
        } else if (cit.modoCitacao === 'misto_domicilio_correio') {
            // 3) Domicílio + correio -> cria PEC apenas para os de domicílio + comentário "Bianca citação correio"
            await _executarPecTriagem(res.idProc, cit.pecDomicilio);
            passos.push(`${cit.pecDomicilio}(domicilio)`);
            await _criarComentarioGigs(res.idProc, 'Bianca citação correio');
            passos.push('comentario:Bianca citação correio');
        } else {
            // 2) Todos por correio -> comentário "Bianca Citação"
            await _criarComentarioGigs(res.idProc, 'Bianca Citação');
            passos.push('comentario:Bianca Citação');
        }

        return { ok: true, acoes: passos, citacao: cit };
    }

    async function _executarDespachoTriagem(idProc, chaveAto) {
        const cfg = CFG_DESPACHOS[chaveAto];
        if (!cfg) throw new Error(`Despacho desconhecido: ${chaveAto}`);
        return window.PjeActionsApi.executarAcao('despacho', cfg, idProc);
    }

    async function _executarPecTriagem(idProc, chavePec) {
        const cfg = CFG_PECS[chavePec];
        if (!cfg) throw new Error(`Comunicação PEC desconhecida: ${chavePec}`);
        return window.PjeActionsApi.executarAcao('comunicacao', cfg, idProc);
    }

    async function _executarMovAudTriagem(idProc) {
        return window.PjeActionsApi.executarAcao('movimento', CFG_MOV_AUD, idProc);
    }

    function _extrairListaAudiencias(raw) {
        if (Array.isArray(raw)) return raw;
        if (raw && typeof raw === 'object') {
            if (Array.isArray(raw.resultado)) return raw.resultado;
            if (Array.isArray(raw.content)) return raw.content;
        }
        return [];
    }

    function _extrairDataAudienciaItem(a) {
        if (!a || typeof a !== 'object') return '';
        return String(a.dataInicio || a.dataHoraInicio || a.data || a.dataAudiencia || '');
    }

    async function _obterAudienciaAtivaApi(idProc) {
        try {
            const r = await window.PjeActionsApi.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/audiencias`);
            const auds = _extrairListaAudiencias(r && r.data);
            const ativa = auds.find(a => a && !_norm(a.status || a.statusDescricao || a.situacao || '').includes('cancel')) || null;
            return ativa;
        } catch (_) {
            return null;
        }
    }

    async function _marcarAudienciaSeNecessario(idProc) {
        const jaTem = await _obterAudienciaAtivaApi(idProc);
        if (jaTem) return jaTem;
        if (window.PjeMarcarAud && typeof window.PjeMarcarAud.marcarAudienciaCompleta === 'function') {
            const rAud = await window.PjeMarcarAud.marcarAudienciaCompleta(idProc, { silencioso: true });
            if (rAud && rAud.ok && rAud.diaIso) {
                return { dataInicio: rAud.diaIso, _marcarRes: rAud };
            }
            return _obterAudienciaAtivaApi(idProc);
        }
        if (window.PjeMarcarAud && typeof window.PjeMarcarAud.marcarAudienciaApi === 'function') {
            const rAud = await window.PjeMarcarAud.marcarAudienciaApi(idProc, { silencioso: true });
            if (rAud && rAud.ok && rAud.diaIso) {
                return { dataInicio: rAud.diaIso, _marcarRes: rAud };
            }
            return _obterAudienciaAtivaApi(idProc);
        }
        if (window.PjeMarcarAud && typeof window.PjeMarcarAud.executarNova === 'function') {
            await window.PjeMarcarAud.executarNova();
            await new Promise(r => setTimeout(r, 1500));
            return _obterAudienciaAtivaApi(idProc);
        }
        throw new Error('PjeMarcarAud indisponível');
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

        const [resProc, resPartes, tlRaw, resAud] = await Promise.all([
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`).catch(() => ({ data: {} })),
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`, { params: { retornaEndereco: 'true' } }).catch(() => ({ data: {} })),
            api.getTimelineCacheada(idProc).catch(() => []),
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/audiencias`).catch(() => ({ data: [] })),
        ]);

        const proc = (resProc && resProc.data && typeof resProc.data === 'object') ? resProc.data : {};
        const partesData = (resPartes && resPartes.data) || {};
        const ativos = Array.isArray(partesData.ATIVO) ? partesData.ATIVO
            : (Array.isArray(partesData.ativo) ? partesData.ativo : []);
        const passivos = Array.isArray(partesData.PASSIVO) ? partesData.PASSIVO
            : (Array.isArray(partesData.passivo) ? partesData.passivo : []);

        const timeline = Array.isArray(tlRaw) ? tlRaw : [];
        const docs = timeline.filter(it => it && (it.id || it.idDocumento));
        const docsCrono = docs.slice().reverse();
        const docInicial = docsCrono.find(d => {
            const t = _norm(d.tipo || d.tipoDocumento || '');
            const tit = _norm(d.titulo || d.descricao || '');
            return t.includes('peticao inicial') || tit.includes('peticao inicial');
        }) || docsCrono[0] || null;

        const idInicial = docInicial ? (docInicial.id || docInicial.idDocumento) : null;
        // Lê toda a Petição Inicial (até 80 páginas) para nunca cortar a seção "DOS PEDIDOS"
        const textoInicial = idInicial ? await _baixarTextoDocumento(idProc, idInicial, 80) : '';
        const textoNorm = _norm(textoInicial);

        // Anexos da Petição Inicial: prioridade para docInicial.anexos (paridade com bianca/triagem/coleta.py),
        // fallback para idDocumentoPai === idInicial e documentos juntados na mesma data da inicial
        const dataPi = String((docInicial && (docInicial.data || docInicial.dataJuntada)) || '').slice(0, 10);
        const anexosRaw = [];
        const seenAnx = new Set();
        const addAnx = (d) => {
            if (!d || typeof d !== 'object') return;
            const idA = String(d.id || d.idDocumento || d.idUnicoDocumento || '');
            const key = idA || `${d.tipo || ''}|${d.titulo || ''}`;
            if (seenAnx.has(key)) return;
            seenAnx.add(key);
            anexosRaw.push({
                id: d.id || d.idDocumento || null,
                tipo: String(d.tipo || d.tipoDocumento || ''),
                titulo: String(d.titulo || d.descricao || ''),
            });
        };
        if (docInicial && Array.isArray(docInicial.anexos)) {
            docInicial.anexos.forEach(addAnx);
        }
        for (const d of docsCrono) {
            if (Array.isArray(d.anexos)) {
                const ehMesmaData = dataPi && String(d.data || d.dataJuntada || '').slice(0, 10) === dataPi;
                if (d === docInicial || ehMesmaData) d.anexos.forEach(addAnx);
            }
            if (idInicial && d.idDocumentoPai && String(d.idDocumentoPai) === String(idInicial)) {
                addAnx(d);
            }
            if (dataPi && d !== docInicial && String(d.data || d.dataJuntada || '').slice(0, 10) === dataPi) {
                addAnx(d);
            }
        }
        const anexosIniciais = anexosRaw.length ? anexosRaw : docsCrono.slice(0, 25).map(d => ({
            id: d.id || d.idDocumento,
            tipo: String(d.tipo || d.tipoDocumento || ''),
            titulo: String(d.titulo || d.descricao || ''),
        }));

        const alertas = [];
        const okItens = [];
        const flags = new Set();

        // B1_DOCS (títulos dos anexos + fallback de conteúdo da procuração para detectar RG/CNH anexado junto)
        const reProc = /\b(procuracao|substabelecimento|mandato)\b/;
        const reIdTit = /\b(rg|cnh|cpf|ctps|identidade|documento pessoal|doc pessoal|doc\.?\s*pessoal|documento de identificacao|carteira de trabalho|identificacao|comprovante de residencia|documentos pessoais)\b/;
        const reIdConteudo = /\b(carteira de identidade|registro geral|carteira nacional de habilitacao|cnh|orgao expedidor|ssp\s*[/-]?\s*[a-z]{2}|detran|filiacao|naturalidade|carteira de trabalho|ctps|documento de identificacao)\b/;

        let temProcuracao = false;
        let temIdentidade = false;
        const anexosProcIds = [];
        for (const a of anexosIniciais) {
            const rot = _norm(`${a.tipo} ${a.titulo}`);
            if (reProc.test(rot)) {
                temProcuracao = true;
                if (a.id) anexosProcIds.push(a.id);
            }
            if (reIdTit.test(rot)) {
                temIdentidade = true;
            }
        }
        // Fallback igual ao Python: se há procuração mas não achou identidade pelo título, verifica o conteúdo da procuração
        if (temProcuracao && !temIdentidade && anexosProcIds.length) {
            for (const idAnx of anexosProcIds.slice(0, 2)) {
                const txtAnx = _norm(await _baixarTextoDocumento(idProc, idAnx, 6).catch(() => ''));
                if (txtAnx && reIdConteudo.test(txtAnx)) {
                    temIdentidade = true;
                    break;
                }
            }
        }
        if (!temProcuracao || !temIdentidade) {
            const faltando = [];
            if (!temProcuracao) faltando.push('procuração');
            if (!temIdentidade) faltando.push('documento de identidade');
            alertas.push(`Documentos essenciais: faltando ${faltando.join(' e ')}`);
            flags.add('d_docs');
        } else {
            okItens.push('Documentos essenciais: procuração e identidade presentes');
        }

        // B2_CEP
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
            competenciaLinha = ref
                ? `CEP: ALERTA - Zona Sul não detectado - CEP ${ref.cep} (${ref.foro})`
                : 'CEP: ALERTA - Zona Sul não detectado - nenhum CEP identificado';
            alertas.push(`Incompetência territorial: ${competenciaLinha}`);
            flags.add('b2_incompetencia');
        }

        // B12_ENDERECO (endereço / CEP do reclamante)
        const rec1 = ativos[0] || {};
        const endRecObj = rec1.endereco || (Array.isArray(rec1.enderecos) ? rec1.enderecos[0] : null) || {};
        const ufRec = endRecObj.uf
            || (endRecObj.estado && typeof endRecObj.estado === 'object'
                ? (endRecObj.estado.sigla || endRecObj.estado.nome || '')
                : (endRecObj.estado || ''));
        const endRecPartes = [
            endRecObj.logradouro,
            endRecObj.numero,
            endRecObj.bairro,
            endRecObj.municipio || endRecObj.cidade,
            ufRec,
        ].map(v => String(v || '').trim()).filter(Boolean);
        if (cepAutor) {
            okItens.push(`Endereço do reclamante: ${endRecPartes.length ? `${endRecPartes.join(', ')} - ` : ''}CEP ${cepAutor.cep} (${cepAutor.foro})`);
        } else if (endRecPartes.length) {
            okItens.push(`Endereço do reclamante: ${endRecPartes.join(', ')}`);
        } else {
            okItens.push('Endereço do reclamante: não identificado na capa');
        }

        // B3_PARTES
        const rec1Nome = String(rec1.nome || '').trim();
        const rec1Doc = _extrairDocParte(rec1);
        if (rec1Nome) {
            okItens.push(`Partes: reclamante: ${rec1Nome}${rec1Doc ? ` | CPF/Doc: ${rec1Doc}` : ''}`);
        } else {
            okItens.push('Partes: reclamante não identificado na capa');
        }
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
        } else {
            okItens.push('Partes: sem PJDP ou menor de idade no polo');
        }

        // B4_SEGREDO
        const segredoCapa = Boolean(proc.segredoJustica || proc.segredoDeJustica);
        const segredoTexto = /\b(segredo de justica|tramitacao em segredo|sigilo processual)\b/.test(textoNorm);
        if (segredoCapa || segredoTexto) {
            alertas.push(`Segredo de justiça: ${segredoCapa ? 'ativo na capa' : 'requerido na inicial'}`);
            flags.add('segredo');
        } else {
            okItens.push('Segredo de justiça: não requerido / inativo');
        }

        // B5_RECLAMADAS
        if (passivos.length) {
            const listaRec = passivos.map(p => {
                const nm = String(p.nome || '').trim() || '(sem nome)';
                const dc = _extrairDocParte(p);
                return dc ? `${nm} (${dc})` : nm;
            }).join('; ');
            okItens.push(`Reclamadas: ${passivos.length} no polo passivo: ${listaRec}`);
        } else {
            alertas.push('Reclamadas: nenhuma reclamada identificada no polo passivo');
        }

        // B11_RESPONSABILIDADE (posicionada como no service.py)
        if (/\b(responsabilidade subsidiaria|responsabilidade solidaria|grupo economico|tomadora de servicos)\b/.test(textoNorm)) {
            okItens.push('Responsabilidade subsidiária / solidária: mencionada na inicial');
            flags.add('responsabilidade');
        } else {
            okItens.push('Responsabilidade subsidiária / solidária: não mencionada');
        }

        // B6_TUTELA (paridade com bianca/triagem/regras.py: busca apenas na seção de pedidos e no cabeçalho)
        const idxPedidosTut = Math.max(
            textoNorm.lastIndexOf('dos pedidos'),
            textoNorm.lastIndexOf('pedidos'),
            textoNorm.lastIndexOf('requerimentos'),
            textoNorm.length - 4000,
        );
        const secPedidosTut = textoNorm.slice(Math.max(0, idxPedidosTut));
        const cabecalhoTut = textoNorm.slice(0, 3000);
        const reTutela = /\b(tutela de urgencia|tutela urgencia|tutela antecipada|tutela provisoria|tutela de evidencia|tutela cautelar|medida liminar|pedido liminar|medida cautelar|medida de urgencia|tutela liminar|art\.?\s*300|art\.?\s*305|art\.?\s*311)\b/;
        if (reTutela.test(secPedidosTut) || reTutela.test(cabecalhoTut)) {
            alertas.push('Tutela provisória: pedido de tutela provisória / liminar detectado; encaminhar para despacho');
            flags.add('b6_tutela');
        } else {
            okItens.push('Tutela provisória: não requerida');
        }

        // B7_DIGITAL
        const juizo100 = Boolean(proc.juizoDigital);
        const opoeDigital = /\b(nao adere ao juizo 100%|oposicao ao juizo 100%|recusa ao juizo 100%|nao opta pelo juizo 100%)\b/.test(textoNorm);
        if (opoeDigital) {
            alertas.push('Juízo 100% digital: parte manifestou oposição na inicial');
            flags.add('opoe_digital');
        } else {
            okItens.push(`Juízo 100% digital: ${juizo100 ? 'ativo' : 'inativo'}`);
        }

        // B8_PEDIDOS (paridade com bianca/triagem/regras.py: seção de pedidos com fallback para últimos 6000 chars)
        const idxPedidos = Math.max(
            textoNorm.lastIndexOf('dos pedidos'),
            textoNorm.lastIndexOf('requerimentos finais'),
            textoNorm.lastIndexOf('requer a condenacao'),
            textoNorm.lastIndexOf('diante do exposto'),
        );
        const trechoInicialPed = (idxPedidos >= 0 && (textoInicial.length - idxPedidos) >= 400)
            ? textoInicial.slice(idxPedidos)
            : textoInicial.slice(-6000);
        let valoresNoPedido = trechoInicialPed.match(/R\$\s*[\d.,]+/gi) || [];
        if (valoresNoPedido.length < 2 && textoInicial.length > trechoInicialPed.length) {
            const valoresFim = textoInicial.slice(-8000).match(/R\$\s*[\d.,]+/gi) || [];
            if (valoresFim.length > valoresNoPedido.length) valoresNoPedido = valoresFim;
        }
        if (valoresNoPedido.length === 0) {
            alertas.push('Pedidos liquidados: nenhum valor em R$ identificado na seção de pedidos (art. 840 §1º CLT)');
            flags.add('c_pedidos');
        } else {
            okItens.push(`Pedidos liquidados: ${valoresNoPedido.length} valor(es) identificado(s)`);
        }

        // B9_PESSOA_FISICA
        const pfPassivo = passivos.filter(p => _extrairDocParte(p).length === 11);
        if (pfPassivo.length) {
            okItens.push(`Pessoa física no polo passivo: ${pfPassivo.map(p => p.nome).join(', ')}`);
            flags.add('pessoa_fisica');
        } else {
            okItens.push('Pessoa física no polo passivo: nenhuma pessoa física no polo passivo');
        }

        // B10_LITISPENDENCIA
        const assocArr = Array.isArray(proc.processosAssociados) ? proc.processosAssociados
            : (Array.isArray(proc.associados) ? proc.associados : []);
        if (assocArr.length || /\b(prevencao|distribuicao por dependencia|conexao|continencia)\b/.test(textoNorm)) {
            alertas.push(`Litispendência / prevenção: ${assocArr.length ? `${assocArr.length} associado(s) no sistema` : 'menção na inicial'}`);
            flags.add('litispendencia');
        } else {
            okItens.push('Litispendência / prevenção: sem processos associados ou menção');
        }

        // B12_AUD_VIRTUAL
        if (/\b(audiencia telepresencial|audiencia virtual|videoconferencia|balcao virtual)\b/.test(textoNorm)) {
            alertas.push('Audiência virtual / telepresencial: pedido detectado na inicial');
            flags.add('aud_virtual');
        } else {
            okItens.push('Audiência virtual / telepresencial: não requerida');
        }

        // B13_RITO / Classe
        const classeSigla = String((proc.classeJudicial && (proc.classeJudicial.sigla || proc.classeJudicial.descricao)) || proc.siglaClasse || '').toUpperCase();
        const valorCausa = Number(proc.valorDaCausa || proc.valorCausa || 0);
        const ehCP = classeSigla.includes('CARTPREC') || classeSigla === 'CP' || classeSigla.includes('CARTA PRECATORIA');
        const ehHTE = classeSigla.includes('HTE') || classeSigla.includes('HOMOLOGACAO DE TRANSACAO');
        if (ehCP) {
            flags.add('carta_precatoria');
            okItens.push(`Rito processual: Carta Precatória (${classeSigla || 'CP'})`);
        } else if (ehHTE) {
            flags.add('bucket_d');
            okItens.push(`Rito processual: Homologação de Transação Extrajudicial (${classeSigla || 'HTE'}) | Valor da causa: R$ ${valorCausa.toFixed(2)}`);
        } else if (classeSigla.includes('ATSUM')) {
            flags.add('rito_sumarissimo');
            if (pjdps.length || (valorCausa > RITO_SUMARISSIMO_MAX)) {
                alertas.push(`Rito processual: ATSum incompatível (${pjdps.length ? 'PJDP no polo passivo' : `valor R$ ${valorCausa.toFixed(2)} > 40 SM`})`);
                flags.add('rito_incompativel');
            } else {
                okItens.push(`Rito processual: ${classeSigla} (Sumaríssimo) | Valor da causa: R$ ${valorCausa.toFixed(2)} (compatível, <= 40 SM)`);
            }
        } else {
            flags.add('rito_ordinario');
            okItens.push(`Rito processual: ${classeSigla || 'ATOrd'} (Ordinário) | Valor da causa: R$ ${valorCausa.toFixed(2)}`);
        }

        // B14_ART611B
        if (/\b611[\s-]*b\b/.test(textoNorm)) {
            alertas.push('Art. 611-B CLT: menção ao art. 611-B CLT - colocar lembrete no processo');
            flags.add('art611b');
        } else {
            okItens.push('Art. 611-B CLT: sem menção');
        }

        // Audiência ativa
        const auds = _extrairListaAudiencias(resAud && resAud.data);
        const audAtiva = auds.find(a => a && !_norm(a.status || a.statusDescricao || a.situacao || '').includes('cancel')) || null;
        const dataAudiencia = _extrairDataAudienciaItem(audAtiva) || String(proc.dataProximaAudiencia || '');
        const temAud = Boolean(audAtiva || dataAudiencia);
        flags.add(temAud ? 'com_audiencia' : 'sem_audiencia');
        if (juizo100) flags.add('juizo_100_digital');
        okItens.push(`Audiência: ${temAud ? (String(dataAudiencia).slice(0, 10) || 'designada') : 'não designada'}`);

        // Sub-bucket normal (paridade 1:1 com bianca/triagem/acoes.py)
        let bucketNormal = 'bucket_c';
        if (ehCP) bucketNormal = 'carta_precatoria';
        else if (ehHTE) bucketNormal = 'bucket_d';
        else if (!temAud) bucketNormal = 'bucket_a';
        else if (juizo100) bucketNormal = 'bucket_b';
        else bucketNormal = 'bucket_c';

        // Fluxo principal pós-triagem (ordem de prioridade de _determinar_acao_pos_triagem)
        let fluxoPrincipal = bucketNormal;
        if (flags.has('b2_incompetencia')) fluxoPrincipal = 'b2_incompetencia';
        else if (flags.has('e_menor')) fluxoPrincipal = 'e_menor';
        else if (flags.has('c_pedidos')) fluxoPrincipal = 'c_pedidos';
        else if (flags.has('d_docs')) fluxoPrincipal = 'd_docs';
        else if (flags.has('b6_tutela')) fluxoPrincipal = 'b6_tutela';
        else {
            flags.add('b1_normal');
            flags.add(bucketNormal);
        }
        flags.add(fluxoPrincipal);

        const fluxoExplicito = _descreverFluxoExplicito(fluxoPrincipal, { juizo100, temAud });
        okItens.push(`Fluxo: ${fluxoExplicito} (${fluxoPrincipal})`);

        const relatorioLinhas = [
            '[COMPETENCIA]',
            competenciaLinha,
            '',
            '[Alertas]',
            ...(alertas.length ? alertas.map(a => `- ${a}`) : ['- nenhum alerta identificado']),
            '',
            '[ITENS OK]',
            ...(okItens.length ? okItens.map(o => `- ${o}`) : ['- nenhum item concluído com OK/INFO']),
        ];

        const resultado = {
            idProc: String(idProc),
            numero: proc.numero || proc.numeroProcesso || '',
            classeSigla,
            juizo100,
            temAud,
            dataAudiencia,
            passivos,
            bucketNormal,
            fluxoPrincipal,
            fluxoExplicito,
            flags: Array.from(flags),
            alertas,
            okItens,
            competencia: competenciaLinha,
            relatorio: relatorioLinhas.join('\n'),
            resumo: `${fluxoExplicito} | Alertas=${alertas.length}`,
            comentarioSalvo: false,
        };

        _cache.set(String(idProc), { ts: Date.now(), resultado });
        _ultimoResultado = resultado;
        return resultado;
    }

    async function salvarComentarioGigs(idProc) {
        const pid = String(idProc || (window.PjeActionsApi && window.PjeActionsApi.getIdProcesso()) || '');
        if (!pid) throw new Error('Processo não identificado');
        const res = (_cache.get(pid) && _cache.get(pid).resultado) || await executarTriagemGeral(pid);
        if (res.comentarioSalvo) return { ok: true, jaSalvo: true };
        const r = await _criarComentarioGigs(pid, res.relatorio);
        res.comentarioSalvo = true;
        return r;
    }

    // ── Fluxos Pós-Triagem Separados (lógica completa migrada de bianca/triagem/acoes.py) ──
    const FLUXOS_TRIAGEM = {
        b2_incompetencia: {
            nome: 'Fluxo B2 — Incompetência Territorial',
            descricao: 'Registra comentário de triagem e não prossegue para audiência/citação.',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (alerta incompetência territorial)'] };
            },
        },
        e_menor: {
            nome: 'Fluxo E — Menor de Idade (MPT)',
            descricao: 'Registra comentário de triagem alertando intimação do MPT.',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (menor de idade — intimar MPT)'] };
            },
        },
        c_pedidos: {
            nome: 'Fluxo C — Pedidos Não Liquidados',
            descricao: 'Registra comentário de triagem alertando ausência de liquidação dos pedidos.',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (pedidos não liquidados)'] };
            },
        },
        d_docs: {
            nome: 'Fluxo D — Falta Documentos Essenciais',
            descricao: 'Registra comentário de triagem alertando falta de procuração/documento pessoal.',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (falta docs essenciais)'] };
            },
        },
        b6_tutela: {
            nome: 'Fluxo B6 — Tutela Provisória / Liminar',
            descricao: 'Registra comentário de triagem alertando pedido de tutela/liminar para despacho.',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (tutela provisória / liminar)'] };
            },
        },
        carta_precatoria: {
            nome: 'Fluxo CP — Carta Precatória',
            descricao: 'Apenas registra o comentário de triagem (Carta Precatória).',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (Carta Precatória)'] };
            },
        },
        bucket_d: {
            nome: 'Fluxo Bucket D — HTE',
            descricao: 'Apenas registra o comentário de triagem (HTE).',
            executar: async (res) => {
                return { ok: true, acoes: ['comentario_gigs (HTE)'] };
            },
        },
        bucket_a: {
            nome: 'Fluxo Bucket A — Sem Audiência (Marcar Aud + Citação + Despacho)',
            descricao: 'Marca audiência (inclui 100% digital), executa citação (domicílio -> PEC + comentário; correio -> comentário) e elabora despacho (ato_v100 / ato_100 / ato_vpp).',
            executar: async (res) => {
                const passos = [];
                const audNova = await _marcarAudienciaSeNecessario(res.idProc);
                passos.push('marcar_audiencia');
                const dataAud = (audNova && (audNova.dataInicio || audNova.data || audNova.dataAudiencia)) || res.dataAudiencia;
                const rCit = await _executarCitacaoPosTriagem(res, dataAud);
                passos.push(...rCit.acoes);
                if (!rCit.ok) return { ok: false, erro: rCit.erro, acoes: passos };

                const chaveAto = rCit.citacao.is_seg_ter_sex
                    ? (res.juizo100 ? 'ato_v100' : 'ato_vpp')
                    : 'ato_100';
                await _executarDespachoTriagem(res.idProc, chaveAto);
                passos.push(chaveAto);
                return { ok: true, acoes: passos, citacao: rCit.citacao };
            },
        },
        bucket_b: {
            nome: 'Fluxo Bucket B — Com Audiência + 100% Digital',
            descricao: 'Executa citação (domicílio -> PEC + comentário; correio -> comentário) e elabora ato_v100 (seg/ter/sex) ou ato_100 (qua/qui).',
            executar: async (res) => {
                const passos = [];
                const rCit = await _executarCitacaoPosTriagem(res, res.dataAudiencia);
                passos.push(...rCit.acoes);
                if (!rCit.ok) return { ok: false, erro: rCit.erro, acoes: passos };

                const chaveAto = rCit.citacao.is_seg_ter_sex ? 'ato_v100' : 'ato_100';
                await _executarDespachoTriagem(res.idProc, chaveAto);
                passos.push(chaveAto);
                return { ok: true, acoes: passos, citacao: rCit.citacao };
            },
        },
        bucket_c: {
            nome: 'Fluxo Bucket C — Com Audiência, Sem 100% Digital',
            descricao: 'Executa citação (domicílio -> PEC + comentário; correio -> comentário). Seg/ter/sex: ato_vpp. Qua/qui (todos domicílio): Ag Aud.',
            executar: async (res) => {
                const passos = [];
                const rCit = await _executarCitacaoPosTriagem(res, res.dataAudiencia);
                passos.push(...rCit.acoes);
                if (!rCit.ok) return { ok: false, erro: rCit.erro, acoes: passos };

                if (rCit.citacao.is_seg_ter_sex) {
                    await _executarDespachoTriagem(res.idProc, 'ato_vpp');
                    passos.push('ato_vpp');
                    return { ok: true, acoes: passos, citacao: rCit.citacao };
                }

                if (rCit.citacao.modoCitacao === 'todos_domicilio') {
                    await _executarMovAudTriagem(res.idProc);
                    passos.push('mov_aud');
                }
                return { ok: true, acoes: passos, citacao: rCit.citacao };
            },
        },
    };

    const STORAGE_FLUXOS_KEY = 'pjeactions_triagem_fluxos_v1';
    const MODAL_CONFIG_ID = 'pjeactions-triagem-config-modal';

    function _descreverFluxoExplicito(fluxoId, { juizo100 = false, temAud = false } = {}) {
        const modDig = juizo100 ? '100% Digital' : 'Presencial/Híbrida';
        switch (fluxoId) {
            case 'bucket_a':
                return `${modDig} - Marcada nova Audiência - Despachado e feita a citação`;
            case 'bucket_b':
                return '100% Digital - Audiência já designada - Despachado e feita a citação';
            case 'bucket_c':
                return 'Presencial/Híbrida - Audiência já designada - Feita a citação e despacho/movimento';
            case 'b2_incompetencia':
                return 'Incompetência Territorial detectada - Relatório salvo em GIGS (sem audiência/citação)';
            case 'e_menor':
                return 'Menor de Idade (MPT) - Relatório salvo em GIGS (intimar MPT)';
            case 'c_pedidos':
                return 'Pedidos Não Liquidados - Relatório salvo em GIGS';
            case 'd_docs':
                return 'Não achou documento essencial (procuração/identidade) - Relatório salvo em GIGS';
            case 'b6_tutela':
                return 'Tutela Provisória / Liminar detectada - Relatório salvo em GIGS (encaminhar para despacho)';
            case 'litispendencia':
                return 'Constou Litispendência / Prevenção - Relatório salvo em GIGS';
            case 'carta_precatoria':
                return 'Carta Precatória - Relatório salvo em GIGS';
            case 'bucket_d':
                return 'HTE (Homologação de Transação) - Relatório salvo em GIGS';
            default:
                return `${modDig} - ${temAud ? 'Com audiência' : 'Sem audiência'} (${fluxoId})`;
        }
    }

    const ETAPAS_NATIVAS_TRIAGEM = [
        { tipo: 'tri_comentario', label: '📋 Gravar comentário GIGS (Relatório da Triagem)' },
        { tipo: 'tri_marcar_aud', label: '📅 Checagem 100% + Marcação de Audiência (PjeMarcarAud)' },
        { tipo: 'tri_citacao', label: '📨 Citação / GIGS (Domicílio→PEC+Bianca assinar | Misto→PEC+correio | Correio→Bianca Citação)' },
        { tipo: 'tri_despacho_auto', label: '⚖️ Despacho automático (ato_v100 / ato_vpp / ato_100)' },
        { tipo: 'tri_mov_aud', label: '➡️ Movimento Ag Aud (Aguardando Audiência)' },
    ];

    function _defaultConfigFluxos() {
        return [
            {
                id: 'bucket_a',
                titulo: 'Fluxo Normal — Sem Audiência',
                diferencial: 'Sem alertas impeditivos • Sem audiência designada',
                cor: '#15803d',
                ativo: true,
                estagios: [
                    { tipo: 'tri_comentario', ativo: true },
                    { tipo: 'tri_marcar_aud', ativo: true },
                    { tipo: 'tri_citacao', ativo: true },
                    { tipo: 'tri_despacho_auto', ativo: true },
                ],
            },
            {
                id: 'bucket_b',
                titulo: 'Fluxo Normal — Com Audiência + 100% Digital',
                diferencial: 'Sem alertas • Audiência já marcada • Juízo 100% Digital',
                cor: '#0284c7',
                ativo: true,
                estagios: [
                    { tipo: 'tri_comentario', ativo: true },
                    { tipo: 'tri_citacao', ativo: true },
                    { tipo: 'tri_despacho_auto', ativo: true },
                ],
            },
            {
                id: 'bucket_c',
                titulo: 'Fluxo Normal — Com Audiência (Sem 100% Digital)',
                diferencial: 'Sem alertas • Audiência já marcada • Presencial/Híbrida',
                cor: '#0f766e',
                ativo: true,
                estagios: [
                    { tipo: 'tri_comentario', ativo: true },
                    { tipo: 'tri_citacao', ativo: true },
                    { tipo: 'tri_despacho_auto', ativo: true },
                    { tipo: 'tri_mov_aud', ativo: true },
                ],
            },
            {
                id: 'b2_incompetencia',
                titulo: 'Incompetência Territorial',
                diferencial: 'Incompetência detectada (CEP fora da Zona Sul)',
                cor: '#b91c1c',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'd_docs',
                titulo: 'Falta Documentos Essenciais',
                diferencial: 'Não achou documento (procuração e/ou identidade)',
                cor: '#b45309',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'c_pedidos',
                titulo: 'Pedidos Não Liquidados',
                diferencial: 'Sem valores em R$ nos pedidos (art. 840 §1º CLT)',
                cor: '#b45309',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'e_menor',
                titulo: 'Menor de Idade (MPT)',
                diferencial: 'Reclamante menor de 18 anos — intimar MPT',
                cor: '#7c3aed',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'b6_tutela',
                titulo: 'Tutela Provisória / Liminar',
                diferencial: 'Pedido de tutela/liminar detectado',
                cor: '#c2410c',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'litispendencia',
                titulo: 'Litispendência / Prevenção',
                diferencial: 'Constou litispendência / processo associado',
                cor: '#6d28d9',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'carta_precatoria',
                titulo: 'Carta Precatória',
                diferencial: 'Classe Carta Precatória',
                cor: '#475569',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
            {
                id: 'bucket_d',
                titulo: 'HTE (Homologação de Transação)',
                diferencial: 'Classe HTE',
                cor: '#475569',
                ativo: true,
                estagios: [{ tipo: 'tri_comentario', ativo: true }],
            },
        ];
    }

    function carregarConfigFluxos() {
        const padrao = _defaultConfigFluxos();
        try {
            const raw = localStorage.getItem(STORAGE_FLUXOS_KEY);
            if (!raw) return padrao;
            const salvo = JSON.parse(raw);
            if (!Array.isArray(salvo) || !salvo.length) return padrao;
            // Garante que novos fluxos do padrão sempre apareçam
            const mapSalvo = new Map(salvo.map(f => [f.id, f]));
            return padrao.map(def => {
                const s = mapSalvo.get(def.id);
                if (!s) return def;
                return {
                    ...def,
                    ativo: s.ativo !== false,
                    estagios: Array.isArray(s.estagios) ? s.estagios : def.estagios,
                };
            });
        } catch (_) {
            return padrao;
        }
    }

    function salvarConfigFluxos(lista) {
        try {
            localStorage.setItem(STORAGE_FLUXOS_KEY, JSON.stringify(Array.isArray(lista) ? lista : _defaultConfigFluxos()));
        } catch (e) {
            console.warn('[PjeTriagem] Erro ao salvar config de fluxos:', e);
        }
    }

    function resetarConfigFluxos() {
        const padrao = _defaultConfigFluxos();
        salvarConfigFluxos(padrao);
        return padrao;
    }

    async function executarFluxoAutomatico(idProc, { fluxoForcado = '', pularComentario = false } = {}) {
        const pid = String(idProc || (window.PjeActionsApi && window.PjeActionsApi.getIdProcesso()) || '');
        if (!pid) throw new Error('Processo não identificado');

        const prog = (window.PjeActionsUI && typeof window.PjeActionsUI.criarCardProgresso === 'function')
            ? window.PjeActionsUI.criarCardProgresso('🧭 Triagem em andamento…', [
                { id: 'analise', label: 'Analisando Petição Inicial e anexos (B1..B14)', status: 'andamento' },
            ])
            : null;

        let res;
        try {
            res = await executarTriagemGeral(pid);
        } catch (errAnalise) {
            if (prog) {
                prog.setEtapa('analise', 'erro', errAnalise && errAnalise.message ? errAnalise.message : String(errAnalise));
                prog.finalizar(false, '❌ Falha na análise da petição inicial.', 0);
            }
            throw errAnalise;
        }

        const chaveFluxo = fluxoForcado || res.fluxoPrincipal;
        const cfgFluxos = carregarConfigFluxos();
        const cfg = cfgFluxos.find(f => f.id === chaveFluxo);

        if (prog) {
            prog.setEtapa('analise', 'concluido', res.numero ? `${res.numero} • ${res.competencia.slice(0, 55)}` : res.competencia.slice(0, 60));
            prog.setSubtitulo(`Fluxo: ${(cfg && cfg.titulo) || chaveFluxo}`);
        }

        if (cfg && cfg.ativo === false) {
            if (prog) prog.finalizar(true, `⏭️ Fluxo [${cfg.titulo}] desativado nas configurações.`, 4000);
            _toast(`🧭 Triagem [${cfg.titulo}] está desativado nas configurações.`, '#64748b', 3600);
            return { ok: true, fluxo: chaveFluxo, acoes: [], triagem: res, desativado: true };
        }

        const estagios = (cfg && Array.isArray(cfg.estagios))
            ? cfg.estagios.filter(e => e && e.ativo !== false)
            : [{ tipo: 'tri_comentario', ativo: true }];

        const LABEL_EST = {
            tri_comentario: 'Gravar relatório da Triagem no GIGS',
            tri_marcar_aud: 'Marcar audiência (100% digital + pauta)',
            tri_citacao: 'Citação (Domicílio Eletrônico / Comentário GIGS)',
            tri_despacho_auto: 'Elaborar despacho automático',
            tri_mov_aud: 'Movimentar para Aguardando Audiência',
        };
        if (prog) {
            estagios.forEach((est, idx) => {
                const lbl = est.tipo === 'pjeaction' ? `Ação: ${est.acaoNome || '-'}` : (LABEL_EST[est.tipo] || est.tipo);
                prog.addEtapa(`est_${idx}`, lbl, 'pendente');
            });
        }

        const passos = [];
        let dataAud = res.dataAudiencia;
        let citacaoInfo = null;

        try {
            for (let idx = 0; idx < estagios.length; idx++) {
                const est = estagios[idx];
                const etId = `est_${idx}`;
                if (prog) prog.setEtapa(etId, 'andamento');

                if (est.tipo === 'tri_comentario') {
                    if (!pularComentario) {
                        await salvarComentarioGigs(pid);
                        passos.push('comentario_gigs');
                        if (prog) prog.setEtapa(etId, 'concluido', 'Relatório salvo');
                    } else if (prog) {
                        prog.setEtapa(etId, 'pulado');
                    }
                } else if (est.tipo === 'tri_marcar_aud') {
                    const audNova = await _marcarAudienciaSeNecessario(res.idProc);
                    const dataNova = audNova && (audNova.dataInicio || audNova.data || audNova.dataAudiencia);
                    if (!audNova && !dataAud) {
                        if (prog) {
                            prog.setEtapa(etId, 'erro', 'Falha ao marcar audiência');
                            prog.finalizar(false, '❌ Interrompido: falha ao marcar audiência.', 0);
                        }
                        _toast(`⚠️ Triagem [${chaveFluxo}] interrompida: falha ao marcar audiência.`, '#b45309', 4800);
                        return { ok: false, fluxo: chaveFluxo, erro: 'Falha ao marcar audiência', acoes: passos, triagem: res };
                    }
                    dataAud = dataNova || dataAud;
                    passos.push('marcar_audiencia');
                    if (prog) prog.setEtapa(etId, 'concluido', dataAud ? `Data: ${String(dataAud).slice(0, 10)}` : 'OK');
                } else if (est.tipo === 'tri_citacao') {
                    const rCit = await _executarCitacaoPosTriagem(res, dataAud);
                    passos.push(...(rCit.acoes || []));
                    citacaoInfo = rCit.citacao;
                    if (!rCit.ok) {
                        if (prog) {
                            prog.setEtapa(etId, 'erro', rCit.erro);
                            prog.finalizar(false, `❌ Interrompido na citação: ${rCit.erro}`, 0);
                        }
                        _toast(`⚠️ Triagem [${chaveFluxo}] interrompida na citação: ${rCit.erro}`, '#b45309', 4800);
                        return { ok: false, fluxo: chaveFluxo, erro: rCit.erro, acoes: passos, triagem: res };
                    }
                    if (prog) prog.setEtapa(etId, 'concluido', (rCit.acoes || []).join(' → '));
                } else if (est.tipo === 'tri_despacho_auto') {
                    const isSegTerSex = citacaoInfo ? citacaoInfo.is_seg_ter_sex : (() => {
                        const d = _diaSemanaPython(_parseDataObj(dataAud));
                        return d === 0 || d === 1 || d === 4;
                    })();
                    if (chaveFluxo === 'bucket_c' && !isSegTerSex) {
                        if (prog) prog.setEtapa(etId, 'pulado', 'Qua/qui sem despacho');
                        continue;
                    }
                    const chaveAto = chaveFluxo === 'bucket_b'
                        ? (isSegTerSex ? 'ato_v100' : 'ato_100')
                        : (chaveFluxo === 'bucket_c'
                            ? 'ato_vpp'
                            : (res.juizo100
                                ? (isSegTerSex ? 'ato_v100' : 'ato_100')
                                : (isSegTerSex ? 'ato_vpp' : 'ato_unap')));
                    await _executarDespachoTriagem(res.idProc, chaveAto);
                    passos.push(chaveAto);
                    if (prog) prog.setEtapa(etId, 'concluido', chaveAto);
                } else if (est.tipo === 'tri_mov_aud') {
                    const isSegTerSexMov = citacaoInfo ? citacaoInfo.is_seg_ter_sex : (() => {
                        const d = _diaSemanaPython(_parseDataObj(dataAud));
                        return d === 0 || d === 1 || d === 4;
                    })();
                    if (chaveFluxo === 'bucket_c' && isSegTerSexMov) {
                        if (prog) prog.setEtapa(etId, 'pulado', 'Mantido concluso (ato_vpp)');
                        continue;
                    }
                    const deveMov = !citacaoInfo || citacaoInfo.modoCitacao === 'todos_domicilio';
                    if (deveMov) {
                        await _executarMovAudTriagem(res.idProc);
                        passos.push('Ag Aud');
                        if (prog) prog.setEtapa(etId, 'concluido', 'Aguardando Audiência');
                    } else if (prog) {
                        prog.setEtapa(etId, 'pulado', 'Aguardando citação correio');
                    }
                } else if (est.tipo === 'pjeaction' && est.acaoNome) {
                    if (window.PjeActionsApi && typeof window.PjeActionsApi.executarPorNome === 'function') {
                        await window.PjeActionsApi.executarPorNome('', est.acaoNome, { toastFn: _toast });
                        passos.push(est.acaoNome);
                        if (prog) prog.setEtapa(etId, 'concluido', est.acaoNome);
                    }
                }
            }
        } catch (errEst) {
            if (prog) {
                prog.finalizar(false, `❌ Erro: ${errEst && errEst.message ? errEst.message : String(errEst)}`, 0);
            }
            throw errEst;
        }

        const tituloFl = (cfg && cfg.titulo) || chaveFluxo;
        if (prog) prog.finalizar(true, `✅ Triagem concluída (${passos.length} etapa(s)).`, 8000);
        const passosTxt = passos.join(' → ');
        _toast(
            `🧭 Triagem [${tituloFl}]\n${res.fluxoExplicito}${passosTxt ? '\nEtapas: ' + passosTxt : ''}`,
            '#15803d',
            5600,
        );
        return { ok: true, fluxo: chaveFluxo, acoes: passos, triagem: res };
    }

    function _listarAcoesPjeActionsParaSelect() {
        const out = [];
        try {
            const cfg = window.PjeActionsConfig && typeof window.PjeActionsConfig.load === 'function'
                ? window.PjeActionsConfig.load()
                : { grupos: [] };
            for (const g of (cfg.grupos || [])) {
                const itens = (g.itens || []).filter(i => i && i.nm_botao).map(i => ({
                    nome: i.nm_botao,
                    label: `${i.nm_botao}${i.acaoTipo ? ` [${i.acaoTipo}]` : ''}`,
                }));
                if (itens.length) out.push({ grupo: `⚡ ${g.nome}`, itens });
            }
        } catch (_) {}
        return out;
    }

    // ── Modal de Configuração Discriminada dos Fluxos da Triagem (⚙️) ─────────
    function abrirModalConfig(onChanged) {
        const prev = document.getElementById(MODAL_CONFIG_ID);
        if (prev) prev.remove();

        let fluxosState = carregarConfigFluxos();
        const catalogoActions = _listarAcoesPjeActionsParaSelect();

        const overlay = document.createElement('div');
        overlay.id = MODAL_CONFIG_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:720px;max-width:96vw;max-height:92vh;background:#fff;border-radius:12px;' +
            'box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:12px 16px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:8px;';
        const tit = document.createElement('div');
        tit.innerHTML = '🧭 Rotina Triagem — Fluxos e Ações Configuráveis';
        tit.style.cssText = 'font:700 13.5px system-ui;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
        hdr.append(tit, btnX);

        const barra = document.createElement('div');
        barra.style.cssText = 'padding:9px 14px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;';
        const infoTop = document.createElement('div');
        infoTop.textContent = 'Etapa 1 (Leitura da Petição Inicial + Geração do Relatório) é sempre automática. Configure abaixo a caixinha de ações de cada fluxo.';
        infoTop.style.cssText = 'font:11px system-ui;color:#475569;flex:1;';
        const btnReset = document.createElement('button');
        btnReset.type = 'button';
        btnReset.textContent = '↺ Restaurar padrão';
        btnReset.style.cssText = 'padding:5px 9px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#334155;font:600 11px system-ui;cursor:pointer;';
        barra.append(infoTop, btnReset);

        const listaEl = document.createElement('div');
        listaEl.style.cssText = 'padding:12px 14px;overflow-y:auto;display:flex;flex-direction:column;gap:10px;flex:1;';

        function persistir() {
            salvarConfigFluxos(fluxosState);
            if (typeof onChanged === 'function') onChanged();
        }

        function renderFluxos() {
            listaEl.innerHTML = '';
            fluxosState.forEach((fl) => {
                const card = document.createElement('div');
                card.style.cssText = `border:1px solid #cbd5e1;border-left:5px solid ${fl.cor || '#1d4ed8'};border-radius:8px;background:#fff;padding:9px 11px;display:flex;flex-direction:column;gap:7px;`;

                const top = document.createElement('div');
                top.style.cssText = 'display:flex;align-items:center;gap:7px;flex-wrap:wrap;';

                const cbFl = document.createElement('input');
                cbFl.type = 'checkbox';
                cbFl.checked = fl.ativo !== false;
                cbFl.title = 'Ativar/desativar execução automática deste fluxo';
                cbFl.style.cssText = 'cursor:pointer;';
                cbFl.onchange = () => { fl.ativo = cbFl.checked; persistir(); };

                const nmFl = document.createElement('div');
                nmFl.textContent = fl.titulo;
                nmFl.style.cssText = 'font:700 12.5px system-ui;color:#0f172a;';

                const badgeDif = document.createElement('span');
                badgeDif.textContent = fl.diferencial;
                badgeDif.style.cssText = `font:600 10.5px system-ui;padding:2px 7px;border-radius:999px;background:#f1f5f9;color:${fl.cor || '#334155'};border:1px solid #e2e8f0;`;

                const btnAdd = document.createElement('button');
                btnAdd.type = 'button';
                btnAdd.textContent = '➕ Ação';
                btnAdd.title = 'Adicionar estágio ou botão do PJeActions a este fluxo';
                btnAdd.style.cssText = 'margin-left:auto;padding:3px 8px;border:none;border-radius:5px;background:#15803d;color:#fff;font:700 10.5px system-ui;cursor:pointer;';
                btnAdd.onclick = () => {
                    fl.estagios.push({ tipo: 'tri_comentario', ativo: true });
                    persistir();
                    renderFluxos();
                };

                top.append(cbFl, nmFl, badgeDif, btnAdd);

                // Estágio 1 fixo (sempre automático)
                const fixo = document.createElement('div');
                fixo.textContent = '🔒 1. Leitura da Petição Inicial + Geração do Relatório (sempre automático)';
                fixo.style.cssText = 'font:600 11px system-ui;color:#1d4ed8;background:#eff6ff;border:1px solid #bfdbfe;border-radius:6px;padding:5px 8px;';

                // Caixinha de ações/estágios editáveis
                const caixa = document.createElement('div');
                caixa.style.cssText = 'display:flex;flex-direction:column;gap:5px;padding:6px 8px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;';

                fl.estagios.forEach((est, eIdx) => {
                    const rowE = document.createElement('div');
                    rowE.style.cssText = 'display:flex;align-items:center;gap:6px;';

                    const cbE = document.createElement('input');
                    cbE.type = 'checkbox';
                    cbE.checked = est.ativo !== false;
                    cbE.title = 'Ativar/desativar este estágio';
                    cbE.style.cssText = 'cursor:pointer;';
                    cbE.onchange = () => { est.ativo = cbE.checked; persistir(); };

                    const num = document.createElement('span');
                    num.textContent = `${eIdx + 2}.`;
                    num.style.cssText = 'font:700 11px system-ui;color:#64748b;min-width:16px;';

                    const sel = document.createElement('select');
                    sel.style.cssText = 'flex:1;padding:5px 7px;border:1px solid #cbd5e1;border-radius:5px;font-size:11.5px;background:#fff;';

                    const ogNat = document.createElement('optgroup');
                    ogNat.label = '🧭 Etapas Nativas da Triagem';
                    for (const nat of ETAPAS_NATIVAS_TRIAGEM) {
                        const o = document.createElement('option');
                        o.value = JSON.stringify({ tipo: nat.tipo });
                        o.textContent = nat.label;
                        if (est.tipo === nat.tipo) o.selected = true;
                        ogNat.appendChild(o);
                    }
                    sel.appendChild(ogNat);

                    for (const g of catalogoActions) {
                        const og = document.createElement('optgroup');
                        og.label = g.grupo;
                        for (const it of g.itens) {
                            const o = document.createElement('option');
                            o.value = JSON.stringify({ tipo: 'pjeaction', acaoNome: it.nome });
                            o.textContent = it.label;
                            if (est.tipo === 'pjeaction' && est.acaoNome === it.nome) o.selected = true;
                            og.appendChild(o);
                        }
                        sel.appendChild(og);
                    }

                    sel.onchange = () => {
                        try {
                            const parsed = JSON.parse(sel.value);
                            est.tipo = parsed.tipo;
                            if (parsed.acaoNome) est.acaoNome = parsed.acaoNome;
                            else delete est.acaoNome;
                            persistir();
                        } catch (_) {}
                    };

                    const btnRem = document.createElement('button');
                    btnRem.type = 'button';
                    btnRem.textContent = '✕';
                    btnRem.title = 'Remover estágio';
                    btnRem.style.cssText = 'padding:3px 7px;border:1px solid #fecaca;border-radius:5px;background:#fff5f5;color:#b91c1c;font:700 11px system-ui;cursor:pointer;';
                    btnRem.onclick = () => {
                        fl.estagios.splice(eIdx, 1);
                        persistir();
                        renderFluxos();
                    };

                    rowE.append(cbE, num, sel, btnRem);
                    caixa.appendChild(rowE);
                });

                card.append(top, fixo, caixa);
                listaEl.appendChild(card);
            });
        }

        btnReset.onclick = () => {
            if (!confirm('Restaurar todos os fluxos e estágios padrão da Triagem?')) return;
            fluxosState = resetarConfigFluxos();
            renderFluxos();
            if (typeof onChanged === 'function') onChanged();
            _toast('↺ Fluxos padrão da Triagem restaurados.', '#1d4ed8', 2800);
        };

        function fechar() {
            document.removeEventListener('keydown', onEsc);
            overlay.remove();
        }
        function onEsc(e) { if (e.key === 'Escape') fechar(); }
        document.addEventListener('keydown', onEsc);
        btnX.onclick = fechar;
        overlay.addEventListener('click', e => { if (e.target === overlay) fechar(); });

        renderFluxos();
        dlg.append(hdr, barra, listaEl);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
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

    // ── Preset de regras: 1 regra automática completa + fluxos separados configuráveis ──
    const REGRAS_PRESET = [
        {
            id: 'triagem_auto_completa',
            nome: 'Triagem Bianca — Automática Completa (Triagem + Comentário + Fluxo)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'auto' },
            acoes: [],
        },
        {
            id: 'triagem_fluxo_bucket_a',
            nome: 'Triagem — Fluxo Bucket A (Sem Audiência)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'bucket_a' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_executar_fluxo', nome: 'Triagem: Executar fluxo automático' }],
        },
        {
            id: 'triagem_fluxo_bucket_b',
            nome: 'Triagem — Fluxo Bucket B (Com Aud + 100% Digital)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'bucket_b' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_executar_fluxo', nome: 'Triagem: Executar fluxo automático' }],
        },
        {
            id: 'triagem_fluxo_bucket_c',
            nome: 'Triagem — Fluxo Bucket C (Com Aud, Sem 100% Digital)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'bucket_c' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_executar_fluxo', nome: 'Triagem: Executar fluxo automático' }],
        },
        {
            id: 'triagem_fluxo_b2_incompetencia',
            nome: 'Triagem — Fluxo B2: Incompetência Territorial',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'b2_incompetencia' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS' }],
        },
        {
            id: 'triagem_fluxo_e_menor',
            nome: 'Triagem — Fluxo E: Menor de Idade (MPT)',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'e_menor' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS' }],
        },
        {
            id: 'triagem_fluxo_c_pedidos',
            nome: 'Triagem — Fluxo C: Pedidos Não Liquidados',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'c_pedidos' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS' }],
        },
        {
            id: 'triagem_fluxo_d_docs',
            nome: 'Triagem — Fluxo D: Falta Docs Essenciais',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'd_docs' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS' }],
        },
        {
            id: 'triagem_fluxo_b6_tutela',
            nome: 'Triagem — Fluxo B6: Tutela Provisória / Liminar',
            ativa: false,
            gatilho: 'ao_abrir_processo',
            etapa2: { tipo: 'executar_rotina', rotinaId: 'triagem_inicial', filtro: 'b6_tutela' },
            acoes: [{ origem: 'modulo', id: 'mod_triagem_comentar', nome: 'Triagem: Salvar comentário GIGS' }],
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
                ? `📥 ${adicionadas} regra(s) de Triagem Bianca carregadas (use "Automática Completa" ou ative os fluxos separados).`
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
            nome: 'Triagem Inicial (Bianca — Auto + Fluxos)',
            descricao: 'Parâmetro "auto" (ou vazio): faz triagem B1..B14, grava comentário GIGS e EXECUTA automaticamente o fluxo detectado (bucket_a/b/c/d ou alertas). Parâmetro com nome de fluxo (ex.: bucket_a; bucket_b; bucket_c; b2_incompetencia; e_menor; c_pedidos; d_docs; b6_tutela): apenas testa se o processo caiu naquele fluxo.',
            fn: async (ctx) => {
                const param = String(ctx.parametro || '').trim();
                const paramNorm = _norm(param);

                // Modo automático completo: triagem + comentário + executa fluxo correspondente
                if (!paramNorm || paramNorm === 'auto') {
                    const execRes = await executarFluxoAutomatico(ctx.idProc);
                    return {
                        casou: true,
                        resumo: `${execRes.triagem.resumo} → Executado [${execRes.fluxo}]: ${(execRes.acoes || []).join(' → ') || 'ok'}`,
                        dados: execRes,
                    };
                }

                // Modo filtro por fluxo/flag (para regras separadas configuráveis)
                const res = await executarTriagemGeral(ctx.idProc);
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
        executarFluxoAutomatico,
        calcularCitacao,
        obterUltimoResultado: () => _ultimoResultado,
        salvarComentarioGigs,
        copiarRelatorio,
        instalarRegrasPreset,
        carregarConfigFluxos,
        salvarConfigFluxos,
        resetarConfigFluxos,
        abrirModalConfig,
        FLUXOS_TRIAGEM,
        REGRAS_PRESET,
    };
})();
