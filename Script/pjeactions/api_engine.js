'use strict';
// Script/pjeactions/api_engine.js — Motor 100% API REST para ações automatizadas do PJe (substitui DOM do +PJe)

(function () {
    const _cacheModelos = { lista: null, carregando: null };
    const _cacheUsuariosGigs = { lista: null };

    function _norm(s) {
        return String(s || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/\s+/g, ' ')
            .trim()
            .toLowerCase();
    }

    function _xsrf() {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith('xsrf-token='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }

    function _obterUsuarioJwt() {
        try {
            const c = document.cookie.split(';').map(s => s.trim())
                .find(s => s.toLowerCase().startsWith('access_token='));
            if (!c) return null;
            const tok = decodeURIComponent(c.split('=').slice(1).join('='));
            const partes = tok.split('.');
            if (partes.length < 2) return null;
            const b64 = partes[1].replace(/-/g, '+').replace(/_/g, '/');
            const pad = '='.repeat((4 - (b64.length % 4)) % 4);
            const d = JSON.parse(atob(b64 + pad));
            const uid = d.id || d.idUsuario || d.sub;
            if (!uid || !/^\d+$/.test(String(uid))) return null;
            return {
                id: Number(uid),
                nome: d.nome || d.nomeUsuario || d.name || '',
                login: d.login || d.cpf || d.preferred_username || '',
            };
        } catch (_) {
            return null;
        }
    }

    function getIdProcesso() {
        const m = window.location.pathname.match(/\/processo\/(\d+)/);
        return m ? m[1] : null;
    }

    async function pjeFetch(path, opts = {}) {
        const method = (opts.method || 'GET').toUpperCase();
        const headers = Object.assign({
            'Accept': 'application/json, text/plain, */*',
            'X-Grau-Instancia': '1',
        }, opts.headers || {});
        const token = _xsrf();
        if (token && !headers['X-XSRF-TOKEN']) headers['X-XSRF-TOKEN'] = token;

        let url = path.startsWith('http') ? path : (window.location.origin + path);
        if (opts.params) {
            const qs = new URLSearchParams();
            for (const [k, v] of Object.entries(opts.params)) {
                if (v === undefined || v === null) continue;
                if (Array.isArray(v)) {
                    v.forEach(item => {
                        if (item !== undefined && item !== null) qs.append(k, String(item));
                    });
                } else {
                    qs.append(k, String(v));
                }
            }
            const qstr = qs.toString();
            if (qstr) url += (url.includes('?') ? '&' : '?') + qstr;
        }

        const fetchOpts = { method, credentials: 'include', headers };
        if (method === 'POST' || method === 'PUT' || method === 'PATCH') {
            if (!headers['Content-Type']) headers['Content-Type'] = 'application/json';
        }
        if (opts.body !== undefined) {
            fetchOpts.body = typeof opts.body === 'string' ? opts.body : JSON.stringify(opts.body);
        }

        const resp = await fetch(url, fetchOpts);
        const text = await resp.text();
        let data = null;
        if (text) {
            try { data = JSON.parse(text); } catch (_) { data = text; }
        }
        if (!resp.ok) {
            const msg = (data && (data.mensagem || data.message)) || text.slice(0, 240) || `HTTP ${resp.status}`;
            throw new Error(`${method} ${path} -> HTTP ${resp.status}: ${msg}`);
        }
        return { ok: true, status: resp.status, data };
    }

    function _sim(v) {
        const n = _norm(v);
        return n === 'sim' || n === 'true' || n === '1' || n === 's' || n.startsWith('sim[');
    }

    function parseComandosEspeciais(str) {
        const out = {};
        if (!str) return out;
        const inner = String(str).replace(/^\[|\]$/g, '');
        for (const part of inner.split(';')) {
            const idx = part.indexOf(':');
            if (idx === -1) continue;
            const k = _norm(part.slice(0, idx));
            const v = part.slice(idx + 1).trim();
            if (k) out[k] = v;
        }
        return out;
    }

    // ── Fase do processo (conhecimento / liquidacao / execucao) ──
    async function getFaseProcesso(idProc) {
        try {
            const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`);
            const d = r.data || {};
            const raw = _norm(d.faseProcessual || d.fase || d.labelFaseProcessual || '');
            if (raw.includes('exec')) return 'execucao';
            if (raw.includes('liq')) return 'liquidacao';
            if (raw.includes('conh')) return 'conhecimento';
            // fallback: texto da página
            const cab = document.querySelector('pje-cabecalho-processo, pje-cabecalho');
            const txt = _norm(cab ? cab.textContent : '');
            if (txt.includes('execucao')) return 'execucao';
            if (txt.includes('liquidacao')) return 'liquidacao';
            if (txt.includes('conhecimento')) return 'conhecimento';
        } catch (_) {}
        return 'todas';
    }

    // ── Árvore de modelos (cache por sessão) ──────────────────────
    function _achatarModelos(nodo, saida) {
        if (Array.isArray(nodo)) {
            nodo.forEach(i => _achatarModelos(i, saida));
            return;
        }
        if (!nodo || typeof nodo !== 'object') return;
        if (!nodo.nodoPasta && nodo.id && nodo.titulo) {
            saida.push({ id: nodo.id, titulo: String(nodo.titulo), norm: _norm(nodo.titulo) });
        }
        (nodo.nodosFilhos || []).forEach(f => _achatarModelos(f, saida));
    }

    async function buscarModelo(nome) {
        if (!_cacheModelos.lista) {
            if (!_cacheModelos.carregando) {
                _cacheModelos.carregando = pjeFetch('/pje-comum-api/api/modelosdocumentos/pastas/raiz').then(r => {
                    const lista = [];
                    _achatarModelos(r.data, lista);
                    _cacheModelos.lista = lista;
                    return lista;
                });
            }
            await _cacheModelos.carregando;
        }
        const alvo = _norm(nome);
        const lista = _cacheModelos.lista || [];
        return (
            lista.find(m => m.norm === alvo) ||
            lista.find(m => m.norm.startsWith(alvo)) ||
            lista.find(m => m.norm.includes(alvo)) ||
            null
        );
    }

    async function obterCorpoModelo(idModelo, idProc) {
        const r = await pjeFetch(`/pje-comum-api/api/modelosdocumentos/modelos/${idModelo}/corpo`, {
            method: 'POST',
            params: { substituirVariaveis: 'true', idProcesso: idProc },
            body: [],
        });
        return (r.data && r.data.conteudo) ? String(r.data.conteudo) : '';
    }

    async function _obterTemplateMinuta(idProc, codTipo, idEstrutura, idDocExistente) {
        let exData = null;
        if (idDocExistente) {
            try {
                const ex = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/${idDocExistente}`);
                if (ex.data && typeof ex.data === 'object') exData = ex.data;
            } catch (_) {}
        }

        let tmplData = null;
        if (idEstrutura) {
            for (let tent = 0; tent < 2; tent++) {
                try {
                    const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/${codTipo}/template`, {
                        method: 'POST',
                        params: { idEstruturaDocumento: idEstrutura },
                        body: '',
                    });
                    if (r.data && typeof r.data === 'object' && Array.isArray(r.data.topicos) && r.data.topicos.length) {
                        tmplData = r.data;
                        break;
                    }
                } catch (_) {}
            }
        }

        const tmplTops = (tmplData && Array.isArray(tmplData.topicos)) ? tmplData.topicos : [];
        const exTops = (exData && Array.isArray(exData.topicos)) ? exData.topicos : [];

        let topicos;
        if (tmplTops.length && exTops.length) {
            // Garante todos os tópicos obrigatórios da estrutura (evita 404 "Tópico com id=X não foi informado"),
            // preservando metadados/dataModificacao dos tópicos já persistidos na minuta.
            const exById = new Map(exTops.filter(t => t && t.id !== undefined).map(t => [String(t.id), t]));
            topicos = tmplTops.map(t => {
                const match = t && t.id !== undefined ? exById.get(String(t.id)) : null;
                return match ? Object.assign({}, t, match) : Object.assign({}, t);
            });
            // Preserva tópicos extras já existentes no servidor que não estejam no template
            const tmplIds = new Set(topicos.filter(t => t && t.id !== undefined).map(t => String(t.id)));
            for (const et of exTops) {
                if (et && et.id !== undefined && !tmplIds.has(String(et.id))) {
                    topicos.push(Object.assign({}, et));
                }
            }
        } else if (tmplTops.length) {
            topicos = tmplTops.map(t => Object.assign({}, t));
        } else {
            topicos = exTops.map(t => Object.assign({}, t));
        }

        return {
            topicos,
            conteudoCabecalho: (exData && exData.conteudoCabecalho) || (tmplData && tmplData.conteudoCabecalho) || undefined,
            version: (exData && exData.version !== undefined) ? exData.version : (tmplData ? tmplData.version : undefined),
            md5: (exData && exData.md5) ? exData.md5 : (tmplData ? tmplData.md5 : undefined),
        };
    }

    // ── Sigilo e Visibilidade em lote ─────────────────────────────
    async function aplicarSigilo(idProc, idsDocs) {
        const ids = idsDocs.map(Number).filter(Boolean);
        if (!ids.length) return;
        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/0/sigilo`, {
            method: 'POST',
            body: ids,
        });
    }

    async function removerSigilo(idProc, idsDocs) {
        const ids = idsDocs.map(Number).filter(Boolean);
        if (!ids.length) return;
        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/0/sigilo`, {
            method: 'PATCH',
            body: ids,
        });
    }

    async function atribuirVisibilidadePolo(idProc, idsDocs, polo = 'ATIVO') {
        const partes = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`)).data || {};
        const lista = partes[String(polo).toUpperCase()] || [];
        const pessoas = new Set();
        for (const p of lista) {
            if (p.idPessoa || p.id) pessoas.add(Number(p.idPessoa || p.id));
            for (const rep of (p.representantes || [])) {
                if (rep.idPessoa || rep.id) pessoas.add(Number(rep.idPessoa || rep.id));
            }
        }
        if (!pessoas.size) return;
        const payload = [];
        for (const idDoc of idsDocs.map(Number).filter(Boolean)) {
            for (const idPessoa of pessoas) {
                payload.push({ terceiro: false, visibilidade: true, idPessoa, idDocumento: idDoc });
            }
        }
        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/0/sigilo/0/visibilidadesigilo`, {
            method: 'POST',
            params: { apenasPessoaComParteENaoParte: 'true', armazenarHistorico: 'true' },
            body: payload,
        });
    }

    // ── Transição de Tarefa / CLS-API ─────────────────────────────
    async function obterTarefaAtual(idProc) {
        const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas`, { params: { maisRecente: 'true' } });
        const arr = Array.isArray(r.data) ? r.data : [];
        return arr[0] || null;
    }

    async function transitarParaDestino(idProc, destinoTexto) {
        const base = `/pje-comum-api/api/processos/id/${idProc}`;
        const nomeDe = t => (typeof t === 'string' ? t : (t.nomeTransicaoDestino || t.nome || ''));
        const obterTransicoes = async tarefa => {
            const idTarefa = Number(tarefa.idTarefa);
            const r = await pjeFetch(`${base}/tarefas/${idTarefa}/transicoes`);
            const transicoes = (Array.isArray(r.data) ? r.data : [])
                .filter(t => t && t.transicaoDisponivel !== false);
            return { idTarefa, transicoes };
        };
        const localizarTransicao = (transicoes, texto) => {
            const alvo = _norm(texto.replace(/\[.*?\]/g, ''));
            return transicoes.find(t => _norm(nomeDe(t)) === alvo) ||
                transicoes.find(t => _norm(nomeDe(t)).startsWith(alvo)) ||
                transicoes.find(t => _norm(nomeDe(t)).includes(alvo)) ||
                transicoes.find(t => alvo.includes(_norm(nomeDe(t))));
        };
        const executarTransicao = async (idTarefa, nomeTransicao) => pjeFetch(
            `${base}/tarefas/${idTarefa}/transicoes`, {
                method: 'POST',
                body: {
                    idProcesso: Number(idProc),
                    idTarefaOrigem: idTarefa,
                    nomeTransicaoDestino: nomeTransicao,
                },
            }
        );
        const reservarTarefa = async idTarefa => pjeFetch(
            `${base}/tarefas/${idTarefa}/`, {
                method: 'PUT',
                body: { idProcesso: Number(idProc) },
            }
        ).catch(() => {});

        const subMatch = String(destinoTexto || '').match(/\[([^\]]+)\]/);
        const subAcao = subMatch ? _norm(subMatch[1]) : '';
        const alvoBase = _norm(String(destinoTexto || '').replace(/\[.*?\]/g, ''));

        let tarefa = await obterTarefaAtual(idProc);
        if (!tarefa) throw new Error('Tarefa atual não encontrada');
        let { idTarefa, transicoes } = await obterTransicoes(tarefa);
        const etapas = [];

        // Na tarefa de preparação, a movimentação exige cancelar primeiro os expedientes.
        if (_norm(tarefa.nomeTarefa).includes('preparar expedientes e comunicacoes')) {
            const cancelamento = localizarTransicao(transicoes, 'Cancelar expedientes e comunicações');
            if (!cancelamento) {
                throw new Error(`A tarefa "${tarefa.nomeTarefa}" não disponibilizou a transição "Cancelar expedientes e comunicações"`);
            }
            const nomeCancelamento = nomeDe(cancelamento);
            await reservarTarefa(idTarefa);
            await executarTransicao(idTarefa, nomeCancelamento);
            etapas.push({ de: tarefa.nomeTarefa, para: nomeCancelamento });

            tarefa = await obterTarefaAtual(idProc);
            if (!tarefa) throw new Error('Tarefa atual não encontrada após cancelar expedientes e comunicações');
            if (Number(tarefa.idTarefa) === idTarefa) {
                throw new Error('O cancelamento dos expedientes não alterou a tarefa; destino não executado');
            }
            ({ idTarefa, transicoes } = await obterTransicoes(tarefa));
        }

        // Se já está em Escolher tipo de arquivamento (277) e o destino é Arquivar, não precisa transitar antes.
        const jaEmEscolherArq = idTarefa === 277 && alvoBase.includes('arquivar');
        let match = jaEmEscolherArq ? null : localizarTransicao(transicoes, destinoTexto);

        // Roteamento automático via Análise (500) quando o destino não está disponível na tarefa atual.
        if (!jaEmEscolherArq && !match) {
            if (idTarefa === 333) {
                await reservarTarefa(idTarefa);
                await pjeFetch(`${base}/sobrestamentos/tarefa/333/`, { method: 'POST', body: {} });
                await _verificarMovimentoReativadoPosFimsob(idProc);
                etapas.push({ de: tarefa.nomeTarefa, para: 'Análise (encerrar sobrestamento)' });
                tarefa = await obterTarefaAtual(idProc);
                if (!tarefa) throw new Error('Tarefa atual não encontrada após encerrar sobrestamento');
                ({ idTarefa, transicoes } = await obterTransicoes(tarefa));
                match = localizarTransicao(transicoes, destinoTexto);
            }
            if (!match && idTarefa !== 500) {
                const viaAnalise = localizarTransicao(transicoes, 'Análise');
                if (viaAnalise) {
                    const nomeAnalise = nomeDe(viaAnalise);
                    await reservarTarefa(idTarefa);
                    await executarTransicao(idTarefa, nomeAnalise);
                    etapas.push({ de: tarefa.nomeTarefa, para: nomeAnalise });
                    tarefa = await obterTarefaAtual(idProc);
                    if (!tarefa) throw new Error('Tarefa atual não encontrada após transitar para Análise');
                    ({ idTarefa, transicoes } = await obterTransicoes(tarefa));
                    match = localizarTransicao(transicoes, destinoTexto);
                }
            }
        }

        if (!jaEmEscolherArq) {
            if (!match) {
                throw new Error(`Transição "${destinoTexto}" não disponível a partir de "${tarefa.nomeTarefa}"`);
            }
            const nomeTransicao = nomeDe(match);
            await reservarTarefa(idTarefa);
            await executarTransicao(idTarefa, nomeTransicao);
            etapas.push({ de: tarefa.nomeTarefa, para: nomeTransicao });
            tarefa = await obterTarefaAtual(idProc);
        }

        // Pós-etapa para tarefa 277 (Escolher tipo de arquivamento):
        // 'C' (Arquivar carta) e 'P' (Arquivo provisório) efetivam direto via POST /arquivamento;
        // 'D' (Arquivo definitivo) em 1º grau exige assinatura de certidão na tela 277.
        if (tarefa && Number(tarefa.idTarefa) === 277 && subAcao) {
            if (subAcao.includes('carta')) {
                await pjeFetch(`${base}/arquivamento`, { method: 'POST', body: 'C' });
                etapas.push({ de: 'Escolher tipo de arquivamento', para: 'Arquivar carta' });
            } else if (subAcao.includes('provisorio')) {
                await pjeFetch(`${base}/arquivamento`, { method: 'POST', body: 'P' });
                etapas.push({ de: 'Escolher tipo de arquivamento', para: 'Arquivo provisório' });
            } else if (subAcao.includes('arquivo') || subAcao.includes('definitivo')) {
                const paraFinal = etapas.length ? etapas[etapas.length - 1].para : 'Escolher tipo de arquivamento';
                return Object.assign(
                    {
                        de: etapas.length ? etapas[0].de : tarefa.nomeTarefa,
                        para: paraFinal,
                        aviso: 'Processo em Escolher tipo de arquivamento (277) — arquivo definitivo exige assinatura de certidão na tarefa.',
                    },
                    etapas.length > 1 ? { etapas } : {}
                );
            }
        }

        // Pós-etapa para tarefa 332 (Escolher tipo de sobrestamento-suspensão) ou 333 (prazo):
        if (tarefa && Number(tarefa.idTarefa) === 332 && subAcao) {
            const paraFinal = etapas.length ? etapas[etapas.length - 1].para : 'Sobrestamento';
            return Object.assign(
                {
                    de: etapas.length ? etapas[0].de : tarefa.nomeTarefa,
                    para: paraFinal,
                    aviso: `Processo em Escolher tipo de sobrestamento (332) — selecione o motivo "${subMatch ? subMatch[1] : subAcao}".`,
                    urlConferencia: `${window.location.origin}/pjekz/processo/${idProc}/tarefa/332/sobrestamento/escolhertipo`,
                },
                etapas.length > 1 ? { etapas } : {}
            );
        }

        const deInicial = etapas.length ? etapas[0].de : (tarefa ? tarefa.nomeTarefa : '');
        const paraFinal = etapas.length ? etapas[etapas.length - 1].para : (tarefa ? tarefa.nomeTarefa : destinoTexto);
        return Object.assign({ de: deInicial, para: paraFinal }, etapas.length > 1 ? { etapas } : {});
    }

    function _familiaEsperadaConclusao(conclusaoTipo) {
        const alvo = _norm(conclusaoTipo || 'despacho');
        if (!alvo || alvo.includes('despacho')) return 503;
        if (alvo.includes('sentenc')) return 505;
        if (/decis|sobrest|suspens|bacen|idpj|homolog|admiss|extin|embarg|impugn|agrav|liminar|tutela/.test(alvo)) {
            return 504;
        }
        return null;
    }

    async function _clsParaMinutar(idProc, conclusaoTipo) {
        let tarefa = await obterTarefaAtual(idProc);
        if (!tarefa) throw new Error('Tarefa atual não encontrada');
        const nomeAtual = _norm(tarefa.nomeTarefa);
        let jaElaborar = nomeAtual.includes('elaborar despacho') || nomeAtual.includes('elaborar decisao') || nomeAtual.includes('elaborar sentenca');
        const estaAssinar = nomeAtual.includes('assinar despacho') || nomeAtual.includes('assinar decisao') || nomeAtual.includes('assinar sentenca');

        if (estaAssinar) {
            await transitarParaDestino(idProc, 'Voltar para elaboração');
            tarefa = await obterTarefaAtual(idProc);
            const nPos = _norm(tarefa && tarefa.nomeTarefa);
            jaElaborar = nPos.includes('elaborar despacho') || nPos.includes('elaborar decisao') || nPos.includes('elaborar sentenca');
        }

        // Se já está em Elaborar (503/504/505), mas de família diferente da pedida, cancela conclusão antes.
        const famEsp = _familiaEsperadaConclusao(conclusaoTipo);
        if (jaElaborar && famEsp && [503, 504, 505].includes(Number(tarefa.idTarefa)) && Number(tarefa.idTarefa) !== famEsp) {
            const base = `/pje-comum-api/api/processos/id/${idProc}`;
            const idT = Number(tarefa.idTarefa);
            const rTr = await pjeFetch(`${base}/tarefas/${idT}/transicoes`).catch(() => ({ data: [] }));
            const trs = (Array.isArray(rTr.data) ? rTr.data : []).filter(t => t && t.transicaoDisponivel !== false);
            const nomeDe = t => (typeof t === 'string' ? t : (t.nomeTransicaoDestino || t.nome || ''));
            const canc = trs.find(t => /cancelar|analise|retornar/.test(_norm(nomeDe(t))));
            if (canc) {
                await pjeFetch(`${base}/tarefas/${idT}/`, { method: 'PUT', body: { idProcesso: Number(idProc) } }).catch(() => {});
                await pjeFetch(`${base}/tarefas/${idT}/transicoes`, {
                    method: 'POST',
                    body: { idProcesso: Number(idProc), idTarefaOrigem: idT, nomeTransicaoDestino: nomeDe(canc) },
                });
                tarefa = await obterTarefaAtual(idProc);
                jaElaborar = false;
            }
        }

        if (!jaElaborar) {
            for (let hop = 0; hop < 3 && Number(tarefa.idTarefa) !== 502; hop++) {
                await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas/${tarefa.idTarefa}/`, {
                    method: 'PUT',
                    body: { idProcesso: Number(idProc) },
                }).catch(() => {});
                try {
                    await transitarParaDestino(idProc, 'Conclusão ao magistrado');
                } catch (eConc) {
                    if (hop === 0 && Number(tarefa.idTarefa) !== 500) {
                        await transitarParaDestino(idProc, 'Análise');
                    } else {
                        throw eConc;
                    }
                }
                tarefa = await obterTarefaAtual(idProc);
            }
            const mags = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas/502/conclusao/magistrados`)).data || {};
            let tipos = Array.isArray(mags.tipos) ? mags.tipos : [];
            if (!tipos.length) {
                const rt = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas/502/conclusao/tipos`);
                if (Array.isArray(rt.data)) tipos = rt.data;
            }
            const alvo = _norm(conclusaoTipo || 'Despacho');
            const nomeTipo = t => (t && (t.nomeBotao || t.titulo || t.descricao || t.nome)) || '';
            const tipoObj =
                tipos.find(t => _norm(nomeTipo(t)) === alvo) ||
                tipos.find(t => _norm(nomeTipo(t)).startsWith(alvo)) ||
                tipos.find(t => _norm(nomeTipo(t)).includes(alvo)) ||
                tipos.find(t => alvo && alvo.includes(_norm(nomeTipo(t)))) ||
                tipos.find(t => _norm(nomeTipo(t)) === 'despacho') ||
                tipos[0];
            if (!tipoObj) throw new Error(`Tipo de conclusão "${conclusaoTipo}" não encontrado`);

            const idMag = mags.idMagistradoSugerido || (mags.magistrados && mags.magistrados[0] && mags.magistrados[0].id) || '';
            const form = new URLSearchParams({
                tituloConclusao: nomeTipo(tipoObj),
                idMagistrado: String(idMag),
            }).toString();
            await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas/502/conclusao`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
                body: form,
            });
            tarefa = await obterTarefaAtual(idProc);
        }

        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas/${tarefa.idTarefa}/`, {
            method: 'PUT',
            body: { idProcesso: Number(idProc) },
        });
        return tarefa;
    }

    // ── 1. ANEXAR (API: Modelo HTML ou PDF direto do PC) ──────────
    function _lerArquivoComoBase64(file) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => {
                const res = String(reader.result || '');
                const idx = res.indexOf(',');
                resolve(idx >= 0 ? res.slice(idx + 1) : res);
            };
            reader.onerror = () => reject(new Error('Falha ao ler arquivo PDF local'));
            reader.readAsDataURL(file);
        });
    }

    async function executarAnexar(cfg, idProc) {
        const ehPdf = _norm(cfg.modo) === 'pdf'
            || _norm(cfg.tipoArquivo) === 'pdf'
            || _norm(cfg.modelo) === 'pdf';

        const params = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/A/parametros`)).data;
        const estruturas = params.estruturasDocumento || [];
        const estrutura = estruturas.find(e => e.padraoFuncionalidade) || estruturas[0];
        const tiposRec = params.tiposDocumentoProcessoRecurso || [];
        const tiposCompativeis = ehPdf
            ? tiposRec.filter(x => x && x.documentoPrincipalPdf !== false)
            : tiposRec;
        const poolTipos = tiposCompativeis.length ? tiposCompativeis : tiposRec;
        const tipoAlvo = _norm(cfg.tipo || 'Certidão');
        const tipoEntry =
            poolTipos.find(x => _norm(x.tipo && x.tipo.nomeTipoProcessoDocumento) === tipoAlvo) ||
            poolTipos.find(x => _norm(x.tipo && x.tipo.nomeTipoProcessoDocumento).includes(tipoAlvo)) ||
            poolTipos[0];
        const tipoObj = tipoEntry.tipo;

        let existing = null;
        try {
            const rEx = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/A/metadados`);
            if (rEx.data && rEx.data.id) existing = rEx.data;
        } catch (_) {}

        if (ehPdf) {
            let conteudoBase64 = cfg.conteudoBase64 || '';
            let nomeArquivo = cfg.nomeArquivo || '';
            let tamanho = Number(cfg.tamanho || 0);
            let descricaoEfetiva = (cfg.descricao || '').trim();
            let sigiloEfetivo = cfg.sigilo;

            if (!conteudoBase64 && cfg.arquivoPdf) {
                conteudoBase64 = await _lerArquivoComoBase64(cfg.arquivoPdf);
                nomeArquivo = nomeArquivo || cfg.arquivoPdf.name || 'documento.pdf';
                tamanho = tamanho || Number(cfg.arquivoPdf.size || 0);
            }

            if (!conteudoBase64) {
                const uiModal = window.PjeActionsUI && window.PjeActionsUI.abrirModalAnexarPdf;
                if (typeof uiModal !== 'function') {
                    throw new Error('Modal de upload PDF indisponível (PjeActionsUI.abrirModalAnexarPdf)');
                }
                const escolha = await uiModal({
                    tituloAcao: cfg.nm_botao || 'Anexar PDF',
                    tipo: tipoObj.nomeTipoProcessoDocumento,
                    descricao: descricaoEfetiva,
                    sigilo: sigiloEfetivo,
                });
                if (!escolha || escolha.cancelado) {
                    return { ok: false, cancelado: true, aviso: 'Anexar PDF cancelado pelo usuário.' };
                }
                conteudoBase64 = escolha.conteudoBase64;
                nomeArquivo = escolha.nomeArquivo;
                tamanho = escolha.tamanho;
                if (escolha.descricao !== undefined && escolha.descricao !== null) {
                    descricaoEfetiva = String(escolha.descricao).trim();
                }
                if (escolha.sigilo !== undefined) {
                    sigiloEfetivo = escolha.sigilo;
                }
            }

            if (conteudoBase64.startsWith('data:')) {
                const idxComma = conteudoBase64.indexOf(',');
                if (idxComma >= 0) conteudoBase64 = conteudoBase64.slice(idxComma + 1);
            }
            nomeArquivo = nomeArquivo || 'documento.pdf';
            if (!tamanho && conteudoBase64) {
                tamanho = Math.floor((conteudoBase64.length * 3) / 4);
            }
            const tituloPadrao = nomeArquivo.replace(/\.pdf$/i, '').trim() || tipoObj.nomeTipoProcessoDocumento || 'Certidão';
            const tituloFinal = (!descricaoEfetiva || descricaoEfetiva === '-') ? tituloPadrao : descricaoEfetiva;
            const sigiloOn = _sim(sigiloEfetivo);

            const metaPayload = {
                responder: true,
                estruturaDocumento: estrutura,
                numComentariosNaoLidos: 0,
                tipoArquivo: 'PDF',
                tipo: tipoObj.nomeTipoProcessoDocumento,
                anexos: [],
                titulo: tituloFinal,
                sigiloso: sigiloOn,
                conteudoBase64,
                nomeArquivo,
                persistirPDF: true,
                idTipo: Number(tipoObj.id),
                tamanho: Number(tamanho),
                mimeType: 'application/pdf',
            };
            if (existing && _norm(existing.tipoArquivo) === 'pdf') {
                for (const k of ['id', 'version', 'idProcesso']) {
                    if (existing[k] !== undefined && existing[k] !== null) metaPayload[k] = existing[k];
                }
            }

            const metaRes = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/A/metadados`, {
                method: 'POST',
                body: metaPayload,
            })).data;

            if (sigiloOn && _norm(sigiloEfetivo).includes('polo ativo')) {
                await aplicarSigilo(idProc, [metaRes.id]);
                await atribuirVisibilidadePolo(idProc, [metaRes.id], 'ATIVO');
            } else if (sigiloOn && _norm(sigiloEfetivo).includes('polo passivo')) {
                await aplicarSigilo(idProc, [metaRes.id]);
                await atribuirVisibilidadePolo(idProc, [metaRes.id], 'PASSIVO');
            }

            return {
                ok: true,
                idDoc: metaRes.id,
                tipoArquivo: 'PDF',
                nomeArquivo,
                titulo: tituloFinal,
                sigiloso: sigiloOn,
                assinarPendente: _sim(cfg.assinar),
                urlConferencia: cfg.abrirAba === false ? null : `${location.origin}/pjekz/processo/${idProc}/documento/anexar`,
            };
        }

        let html = '';
        let modeloTitulo = '';
        const htmlExtra = typeof cfg.htmlConteudo === 'string' ? cfg.htmlConteudo.trim() : '';
        if (cfg.modelo && String(cfg.modelo).trim()) {
            const modelo = await buscarModelo(cfg.modelo);
            if (!modelo) throw new Error(`Modelo "${cfg.modelo}" não encontrado`);
            modeloTitulo = modelo.titulo || cfg.modelo;
            const htmlModelo = await obterCorpoModelo(modelo.id, idProc);
            if (htmlExtra) {
                const reMarcadorP = /<p\b[^>]*>(?:\s|&nbsp;|<[^>]+>)*--(?:\s|&nbsp;|<[^>]+>)*<\/p>/i;
                if (reMarcadorP.test(htmlModelo)) {
                    html = htmlModelo.replace(reMarcadorP, htmlExtra);
                } else if (htmlModelo.includes('--')) {
                    html = htmlModelo.replace('--', htmlExtra);
                } else {
                    html = `${htmlModelo}${htmlExtra}`;
                }
            } else {
                html = htmlModelo;
            }
        } else if (htmlExtra) {
            html = htmlExtra;
            modeloTitulo = (cfg.descricao || tipoObj.nomeTipoProcessoDocumento || 'Certidão').trim();
        } else {
            throw new Error('Modelo ou conteúdo HTML não informado para anexar');
        }

        const sigiloOn = _sim(cfg.sigilo);
        const metaPayload = {
            responder: true,
            estruturaDocumento: estrutura,
            numComentariosNaoLidos: 0,
            tipoArquivo: 'HTML',
            tipo: tipoObj.nomeTipoProcessoDocumento,
            anexos: [],
            titulo: (cfg.descricao || tipoObj.nomeTipoProcessoDocumento || 'Certidão').trim(),
            idTipo: Number(tipoObj.id),
            sigiloso: sigiloOn,
        };
        if (existing) {
            for (const k of ['id', 'version', 'idBin', 'md5', 'idProcesso']) {
                if (existing[k] !== undefined && existing[k] !== null) metaPayload[k] = existing[k];
            }
        }
        const metaRes = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/A/metadados`, {
            method: 'POST',
            body: metaPayload,
        })).data;

        const idEstruturaEfetivaA = (metaRes && metaRes.estruturaDocumento && metaRes.estruturaDocumento.id) || (estrutura && estrutura.id);
        const tmpl = await _obterTemplateMinuta(idProc, 'A', idEstruturaEfetivaA, metaRes.id);
        const topicos = (tmpl.topicos || []).map(t => {
            const c = Object.assign({}, t);
            if (!c.somenteLeitura && c.conteudo === undefined) c.conteudo = '';
            return c;
        });
        if (!topicos.length) {
            topicos.push({ tipo: 'TEXTO', titulo: 'Conteúdo principal', exibirTitulo: false, somenteLeitura: false, numerado: false, conteudo: '' });
        }

        const alvoT = topicos.find(t => !t.somenteLeitura) || topicos[0];
        alvoT.conteudo = html || '<p></p>';
        const putBody = { topicos };
        const ver = tmpl.version !== undefined ? tmpl.version : metaRes.version;
        const md5 = tmpl.md5 || metaRes.md5;
        if (ver !== undefined) putBody.version = ver;
        if (md5) putBody.md5 = md5;

        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/${metaRes.id}`, {
            method: 'PUT',
            body: putBody,
        });

        if (sigiloOn && _norm(cfg.sigilo).includes('polo ativo')) {
            await aplicarSigilo(idProc, [metaRes.id]);
            await atribuirVisibilidadePolo(idProc, [metaRes.id], 'ATIVO');
        } else if (sigiloOn && _norm(cfg.sigilo).includes('polo passivo')) {
            await aplicarSigilo(idProc, [metaRes.id]);
            await atribuirVisibilidadePolo(idProc, [metaRes.id], 'PASSIVO');
        }

        return {
            ok: true,
            idDoc: metaRes.id,
            tipoArquivo: 'HTML',
            modelo: modeloTitulo,
            assinarPendente: _sim(cfg.assinar),
            urlConferencia: cfg.abrirAba === false ? null : `${location.origin}/pjekz/processo/${idProc}/documento/anexar`,
        };
    }

    function _cortarAposVistos(html) {
        if (!html) return '';
        const box = document.createElement('div');
        box.innerHTML = html;
        const filhos = Array.from(box.childNodes);
        const reVistos = /^\s*vistos\b/i;

        for (let i = 0; i < filhos.length; i++) {
            const no = filhos[i];
            const txt = (no.textContent || '').replace(/\u00a0/g, ' ').trim();
            if (!txt) continue;
            if (reVistos.test(txt)) {
                // Caso "Vistos..." e o restante estejam no mesmo bloco separados por <br>
                if (no.nodeType === 1 && no.querySelector && no.querySelector('br')) {
                    const partes = no.innerHTML.split(/<br\s*\/?>/i);
                    const idxBr = partes.findIndex(p => {
                        const tmp = document.createElement('div');
                        tmp.innerHTML = p;
                        return reVistos.test((tmp.textContent || '').replace(/\u00a0/g, ' ').trim());
                    });
                    if (idxBr >= 0 && idxBr < partes.length - 1) {
                        const restoDentro = partes.slice(idxBr + 1).join('<br>').trim();
                        if (restoDentro) {
                            const clone = no.cloneNode(false);
                            clone.innerHTML = restoDentro;
                            const out = document.createElement('div');
                            out.appendChild(clone);
                            for (let j = i + 1; j < filhos.length; j++) out.appendChild(filhos[j].cloneNode(true));
                            return out.innerHTML.trim();
                        }
                    }
                }
                const out = document.createElement('div');
                for (let j = i + 1; j < filhos.length; j++) out.appendChild(filhos[j].cloneNode(true));
                const cortado = out.innerHTML.trim();
                return cortado || html;
            }
        }
        return html;
    }

    // ── 2b. CAMADA DE MOVIMENTOS DE MINUTA (API — espelha atos/api_fluxos.py) ──
    const _MOVIMENTOS_TEXTO = {
        frustrada: 276,
        'execucao frustrada': 276,
        'sobrestamento frustrada': 276,
        bloqueio: 11382,
        'mero expediente': 11010,
    };

    function _achatarDefinicoesMovimento(lista, out) {
        if (!Array.isArray(lista)) return out;
        for (const item of lista) {
            if (!item || typeof item !== 'object') continue;
            if (item.id && !item.agrupamento) {
                out.push(item);
            }
            if (Array.isArray(item.filhos) && item.filhos.length) {
                _achatarDefinicoesMovimento(item.filhos, out);
            }
            if (Array.isArray(item.movimentos) && item.movimentos.length) {
                _achatarDefinicoesMovimento(item.movimentos, out);
            }
        }
        return out;
    }

    function _codigoDefinicaoMov(d) {
        if (!d || typeof d !== 'object') return '';
        const v = d.codigo !== undefined && d.codigo !== null
            ? d.codigo
            : (d.codEvento !== undefined && d.codEvento !== null ? d.codEvento : d.codigoEvento);
        return v !== undefined && v !== null ? String(v).trim() : '';
    }

    function _temComplementoObrigatorio(d) {
        if (!d || typeof d !== 'object') return false;
        if (d.possuiComplemento === true || d.temComplemento === true || d.exigeComplemento === true) return true;
        if (Array.isArray(d.complementos) && d.complementos.length > 0) return true;
        return false;
    }

    async function _resolverComplementosMovimento(idProc, idMov, termos) {
        if (!termos || !termos.length) return [];
        let defsComp = [];
        try {
            const rc = await pjeFetch(`/pje-comum-api/api/lancadormovimentos/${idProc}/${idMov}/complementos`, {
                params: { filtrarLancamentoManual: 'true' },
            });
            if (Array.isArray(rc && rc.data)) defsComp = rc.data;
        } catch (eComp) {
            console.warn('[PjeActions][Movimento] Falha ao buscar complementos:', eComp && eComp.message || eComp);
        }

        const out = [];
        const usados = new Set();
        const excluidos = new Set();

        for (const termo of termos) {
            const limpo = String(termo || '').replace(/[()]+/g, '').trim();
            if (!limpo) continue;
            const tNorm = _norm(limpo);
            const tDig = limpo.replace(/\D+/g, '');

            const buscarMatch = (modoExato) => {
                for (const cdef of defsComp) {
                    if (!cdef || typeof cdef !== 'object' || usados.has(cdef.id)) continue;
                    const cdesc = _norm(cdef.descricao || cdef.nomeParametrizado || '');
                    if (cdesc && excluidos.has(cdesc)) continue;
                    const ops = Array.isArray(cdef.opcoes) ? cdef.opcoes : [];
                    for (const op of ops) {
                        if (!op || typeof op !== 'object') continue;
                        const opCod = String(op.codigo || '').trim();
                        const opId = String(op.id || '').trim();
                        const opVal = _norm(op.valor || '');
                        if (modoExato) {
                            if ((tDig && (opCod === tDig || opId === tDig)) || (tNorm && opVal === tNorm)) {
                                return { cdef, op };
                            }
                        } else if (tNorm && opVal.includes(tNorm)) {
                            return { cdef, op };
                        }
                    }
                }
                return null;
            };

            const match = buscarMatch(true) || buscarMatch(false);
            if (match) {
                usados.add(match.cdef.id);
                const pe = _norm(match.cdef.parExcludente || '');
                if (pe) excluidos.add(pe);
                out.push({
                    id: match.cdef.id,
                    idOpcao: match.op.id,
                    tipoComplemento: match.cdef.tipoComplemento,
                });
            } else {
                const livre = defsComp.find(c =>
                    c && typeof c === 'object'
                    && !usados.has(c.id)
                    && String(c.tipoComplemento || '').toUpperCase() === 'LIVRE'
                );
                if (livre) {
                    usados.add(livre.id);
                    out.push({
                        id: livre.id,
                        valor: limpo,
                        tipoComplemento: livre.tipoComplemento,
                    });
                } else {
                    console.warn(`[PjeActions][Movimento] Complemento "${termo}" não encontrado para movimento ${idMov}`);
                }
            }
        }
        return out;
    }

    async function _lancarMovimentosMinuta({ idProc, idDoc, params, cfg, cmd, tarefa, tipoObj, querAssinar }) {
        const rawMov = String((cmd && cmd.movimento) || '').trim();
        const temMovExplicito = Boolean(rawMov) && _norm(rawMov) !== 'nenhum';
        if (!temMovExplicito && !querAssinar) {
            return { movsLancados: [], movBodyEnviado: null };
        }

        let _defsPossiveisCache = null;
        const carregarDefsPossiveis = async () => {
            if (_defsPossiveisCache !== null) return _defsPossiveisCache;
            const rawPoss = Array.isArray(params && params.movimentosPossiveis) ? params.movimentosPossiveis : [];
            if (!rawPoss.length) {
                _defsPossiveisCache = [];
                return _defsPossiveisCache;
            }
            try {
                const rPoss = await pjeFetch('/pje-comum-api/api/definicaomovimentos', {
                    method: 'POST',
                    params: { agrupamento: 'true' },
                    body: rawPoss,
                });
                const dados = Array.isArray(rPoss && rPoss.data) ? rPoss.data : [];
                const achatados = _achatarDefinicoesMovimento(dados, []);
                _defsPossiveisCache = achatados.length ? achatados : dados.filter(d => d && typeof d === 'object' && Number(d.id));
            } catch (ePoss) {
                console.warn('[PjeActions][Movimento] Falha ao expandir movimentosPossiveis:', ePoss && ePoss.message || ePoss);
                _defsPossiveisCache = [];
            }
            return _defsPossiveisCache;
        };

        const resolverIdPorCodigo = async (codMov) => {
            const codNum = Number(codMov);
            if (!codNum) return null;
            try {
                const rDef = await pjeFetch('/pje-comum-api/api/definicaomovimentos', {
                    method: 'POST',
                    params: { agrupamento: 'false' },
                    body: [codNum],
                });
                const defs = Array.isArray(rDef && rDef.data) ? rDef.data : [];
                if (defs.length) {
                    const exact = defs.find(d => _codigoDefinicaoMov(d) === String(codNum) || Number(d.id) === codNum) || defs[0];
                    if (exact && Number(exact.id)) return Number(exact.id);
                }
            } catch (eDef) {
                console.warn(`[PjeActions][Movimento] Falha em definicaomovimentos(${codNum}):`, eDef && eDef.message || eDef);
            }
            const poss = await carregarDefsPossiveis();
            const foundPoss = poss.find(d => _codigoDefinicaoMov(d) === String(codNum) || Number(d.id) === codNum);
            if (foundPoss && Number(foundPoss.id)) return Number(foundPoss.id);
            console.warn(`[PjeActions][Movimento] Código ${codNum} não resolvido via definicaomovimentos`);
            return null;
        };

        const resolverIdPorTexto = async (texto) => {
            const movNorm = _norm(texto);
            if (!movNorm) return null;
            const poss = await carregarDefsPossiveis();
            if (poss.length) {
                const palavrasAlvo = movNorm.split(' ').filter(Boolean);
                let melhor = null;
                let melhorPrio = 99;
                for (const item of poss) {
                    if (!item || typeof item !== 'object' || !Number(item.id)) continue;
                    const descNorm = _norm(item.descricao || item.nome || item.textoFinal || '');
                    if (!descNorm) continue;
                    let prio = 99;
                    if (descNorm === movNorm) prio = 1;
                    else if (descNorm.includes(movNorm)) prio = 2;
                    else if (palavrasAlvo.length && palavrasAlvo.every(w => descNorm.includes(w))) prio = 3;
                    if (prio < melhorPrio) {
                        melhorPrio = prio;
                        melhor = item;
                        if (prio === 1) break;
                    }
                }
                if (melhor) return Number(melhor.id);
            }
            for (const [kTxt, vCod] of Object.entries(_MOVIMENTOS_TEXTO)) {
                if (movNorm.includes(kTxt)) {
                    return resolverIdPorCodigo(vCod);
                }
            }
            return null;
        };

        let movs = [];
        if (temMovExplicito) {
            // Espelha atos/api_fluxos.py: 1º token = movimento, demais = complementos
            // Normaliza também separador ")-" presente em presets como "(220),(7637)-POLO ATIVO"
            const partesMov = rawMov.replace(/\)\s*-\s*/g, '),').split(/[/,]/).map(s => s.trim()).filter(Boolean);
            const primeiroTok = partesMov[0] || rawMov;
            const termosComp = partesMov.slice(1);
            const mCod = primeiroTok.match(/(\d+)/);
            const idMov = mCod
                ? await resolverIdPorCodigo(Number(mCod[1]))
                : await resolverIdPorTexto(primeiroTok);

            if (idMov) {
                const comps = termosComp.length
                    ? await _resolverComplementosMovimento(idProc, idMov, termosComp)
                    : [];
                const itemMov = { id: idMov };
                if (comps.length) itemMov.complementos = comps;
                movs.push(itemMov);
            } else {
                console.warn(`[PjeActions][Movimento] Movimento "${rawMov}" não reconhecido/resolvido — ignorado`);
            }
        }

        if (!movs.length && querAssinar) {
            // Se a minuta já possui movimento(s) temporário(s) salvo(s), preserva sem re-postar
            try {
                const rTemp = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/movimentos/temporario/documento/${idDoc}`);
                if (Array.isArray(rTemp && rTemp.data) && rTemp.data.length) {
                    const existentes = rTemp.data
                        .map(m => (m && (m.codEvento || m.codigo || m.idEvento || m.id)) || null)
                        .filter(Boolean);
                    return { movsLancados: existentes, movBodyEnviado: null };
                }
            } catch (_) {}

            // Sem movimento temporário: escolhe movimento padrão REAL a partir das definições expandidas
            const poss = await carregarDefsPossiveis();
            const ehDespacho = Number(tipoObj && tipoObj.id) === 63
                || Number(tarefa && tarefa.idTarefa) === 503
                || _norm((cfg && cfg.tipo) || (tipoObj && tipoObj.nomeTipoProcessoDocumento) || '').includes('despach');

            let idPadrao = null;
            if (ehDespacho) {
                const m11010 = poss.find(d =>
                    _codigoDefinicaoMov(d) === '11010'
                    || Number(d.id) === 11010
                    || _norm(d.descricao || d.nome || '').includes('mero expediente')
                );
                idPadrao = (m11010 && Number(m11010.id)) || await resolverIdPorCodigo(11010);
            }
            if (!idPadrao && poss.length) {
                const semComp = poss.find(d => Number(d.id) && !_temComplementoObrigatorio(d));
                const primeiroValido = semComp || poss.find(d => Number(d.id));
                if (primeiroValido) idPadrao = Number(primeiroValido.id);
            }
            if (idPadrao) {
                movs.push({ id: idPadrao });
            }
        }

        if (!movs.length) {
            return { movsLancados: [], movBodyEnviado: null };
        }

        // No PJe-KZ, assinar:true no lancadormovimentos grava o movimento como temporário
        // vinculado à assinatura da minuta (igual a atos/api_fluxos.py). Quem move para a
        // tarefa Assinar é POST /tarefas/{idTarefa}/conclusao/vista.
        const movBodyEnviado = {
            idProcessoDocumento: Number(idDoc),
            assinar: true,
            movimentos: movs,
        };
        try {
            const rMov = await pjeFetch(`/pje-comum-api/api/lancadormovimentos/${idProc}`, {
                method: 'POST',
                body: movBodyEnviado,
            });
            const movsLancados = Array.isArray(rMov.data)
                ? rMov.data.map(m => m.codEvento || m.codigo || m.id)
                : movs.map(m => m.id);
            return { movsLancados, movBodyEnviado };
        } catch (eMov) {
            console.error('[PjeActions][Movimento] Erro ao lançar movimento:', movBodyEnviado, eMov);
            throw eMov;
        }
    }

    // ── 2. DESPACHO / DECISÃO (API) ───────────────────────────────
    async function executarDespacho(cfg, idProc) {
        const cmd = parseComandosEspeciais(cfg.comandosEspeciais);
        let modoSemConclusao = false;
        if (_sim(cmd.semconclusao) || _sim(cfg.semConclusao)) {
            if (typeof window.PjeActionsUiEscolherModoModelo === 'function') {
                const escolha = await window.PjeActionsUiEscolherModoModelo(cfg.nm_botao || cfg.modelo || 'Despacho');
                if (!escolha) {
                    const errCanc = new Error('Cancelado pelo usuário');
                    errCanc.cancelado = true;
                    throw errCanc;
                }
                modoSemConclusao = escolha === 'sem_conclusao';
            } else {
                modoSemConclusao = true;
            }
        }

        const tarefa = await _clsParaMinutar(idProc, cfg.tipo || 'Despacho');

        const params = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/M/parametros`)).data;
        const estruturas = params.estruturasDocumento || [];
        const estrutura = estruturas.find(e => e.padraoFuncionalidade) || estruturas[0];
        const tipoObj = (params.tiposDocumentoProcessoRecurso && params.tiposDocumentoProcessoRecurso[0] && params.tiposDocumentoProcessoRecurso[0].tipo) || { id: 63, nomeTipoProcessoDocumento: 'Despacho' };

        let existing = null;
        try {
            const rEx = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/M/metadados`);
            if (rEx.data && rEx.data.id) existing = rEx.data;
        } catch (_) {}

        const modelo = await buscarModelo(cfg.modelo);
        if (!modelo) throw new Error(`Modelo "${cfg.modelo}" não encontrado`);
        const htmlBruto = await obterCorpoModelo(modelo.id, idProc);
        const html = modoSemConclusao ? _cortarAposVistos(htmlBruto) : htmlBruto;

        const sigiloOn = _sim(cfg.sigilo);
        const metaPayload = {
            responder: true,
            estruturaDocumento: estrutura,
            numComentariosNaoLidos: 0,
            tipoArquivo: 'HTML',
            tipo: tipoObj.nomeTipoProcessoDocumento,
            anexos: [],
            idTipo: Number(tipoObj.id),
            titulo: (cfg.descricao || tipoObj.nomeTipoProcessoDocumento || 'Despacho').trim(),
            sigiloso: sigiloOn,
        };
        if (existing) {
            for (const k of ['id', 'version', 'idBin', 'md5', 'idProcesso']) {
                if (existing[k] !== undefined && existing[k] !== null) metaPayload[k] = existing[k];
            }
        }
        const metaRes = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/M/metadados`, {
            method: 'POST',
            body: metaPayload,
        })).data;

        const idEstruturaEfetivaM = (metaRes && metaRes.estruturaDocumento && metaRes.estruturaDocumento.id) || (estrutura && estrutura.id);
        const tmpl = await _obterTemplateMinuta(idProc, 'M', idEstruturaEfetivaM, metaRes.id);
        const topicos = (tmpl.topicos || []).map(t => {
            const c = Object.assign({}, t);
            if (!c.somenteLeitura && c.conteudo === undefined) c.conteudo = '';
            return c;
        });
        if (!topicos.length) {
            topicos.push({ tipo: 'TEXTO', titulo: 'Fundamentação', exibirTitulo: false, somenteLeitura: false, numerado: false, conteudo: '' });
        }

        const alvoT = topicos.find(t => !t.somenteLeitura) || topicos[0];
        const conteudoAtualTxt = String(alvoT.conteudo || '').replace(/<[^>]+>/g, '').replace(/\u00a0/g, ' ').trim();
        if (modoSemConclusao && conteudoAtualTxt) {
            alvoT.conteudo = String(alvoT.conteudo || '') + (html || '');
        } else {
            alvoT.conteudo = html || '<p></p>';
        }
        const putBody = { topicos };
        const ver = tmpl.version !== undefined ? tmpl.version : metaRes.version;
        const md5 = tmpl.md5 || metaRes.md5;
        if (ver !== undefined) putBody.version = ver;
        if (md5) putBody.md5 = md5;
        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/${metaRes.id}`, {
            method: 'PUT',
            body: putBody,
        });

        // Intimações / Prazos / PEC / Perito / Domicílio Eletrônico
        try {
            const intData = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/${metaRes.id}/intimacoes/`)).data;
            if (intData && Array.isArray(intData.intimacoes)) {
                intData.enviarPEC = _sim(cmd.enviarpec);
                const intimarOn = cmd.intimar === undefined ? true : _sim(cmd.intimar);
                const prazoNum = cmd.prazo && /^\d+$/.test(cmd.prazo.trim()) ? Number(cmd.prazo.trim()) : null;
                const destNorm = _norm(cmd.destinatario || '');
                const querPeritoFlag = _sim(cmd.perito) || destNorm.includes('perito');
                const querDomicilioFlag = _sim(cmd.domicilio);

                const _ehPerito = it => {
                    if (!it || typeof it !== 'object') return false;
                    if (Number(it.idTipoDestinatario) === 7) return true;
                    const td = _norm(it.tipoDestinatario || it.descricaoTipoDestinatario || '');
                    if (td.includes('perito')) return true;
                    return it.parte === false && !Number(it.idTipoDestinatario);
                };
                const _ehDomicilio = it => {
                    if (!it || typeof it !== 'object') return false;
                    if (it.domicilioEletronico === true || it.ehDomicilioEletronico === true) return true;
                    const meio = _norm(
                        (typeof it.meioExpedicao === 'object' && it.meioExpedicao
                            ? (it.meioExpedicao.descricao || it.meioExpedicao.sigla)
                            : it.meioExpedicao)
                        || it.descricaoMeioExpedicao
                        || it.tipoExpedicao
                        || ''
                    );
                    if (meio === 't' || meio === 'domicilio' || meio.includes('domicilio') || meio.includes('domic.')) return true;
                    const td = _norm(it.tipoDestinatario || it.descricaoTipoDestinatario || '');
                    return td.includes('domicilio');
                };

                for (const item of intData.intimacoes) {
                    const ehPerito = _ehPerito(item);
                    const ehDomicilio = _ehDomicilio(item);

                    if (!intimarOn) {
                        item.marcado = false;
                    } else if (ehPerito) {
                        item.marcado = querPeritoFlag;
                    } else if (destNorm) {
                        if (destNorm === 'todos') {
                            item.marcado = Boolean(item.parte);
                        } else {
                            const querAtivo = destNorm.includes('ativo');
                            const querPassivo = destNorm.includes('passivo');
                            item.marcado =
                                (querAtivo && Number(item.idTipoDestinatario) === 1) ||
                                (querPassivo && Number(item.idTipoDestinatario) === 2);
                        }
                    }

                    // Domicílio Eletrônico: desmarca por padrão (domicilio:não), mantém/permite se domicilio:sim
                    if (intimarOn && ehDomicilio && !querDomicilioFlag) {
                        item.marcado = false;
                    }

                    if (prazoNum !== null && item.marcado) item.prazo = prazoNum;
                }
                await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/${metaRes.id}/intimacoes/`, {
                    method: 'POST',
                    body: intData,
                });
            }
        } catch (e) {
            console.warn('[PjeActions][Despacho] Falha ao gravar intimações:', e.message);
        }

        // Movimentos da minuta via camada dedicada (espelha atos/api_fluxos.py)
        const querAssinar = _sim(cfg && cfg.assinar !== undefined ? cfg.assinar : cmd && cmd.assinar);
        let { movsLancados, movBodyEnviado } = await _lancarMovimentosMinuta({
            idProc,
            idDoc: metaRes.id,
            params,
            cfg,
            cmd,
            tarefa,
            tipoObj,
            querAssinar,
        });

        // Sentença (tarefa 505 / conclusão Sentença): após gravar movimento, recarregar metadados (F5),
        // re-gravar o movimento e re-salvar a minuta para garantir persistência no PJe.
        const ehSentenca = Number(tarefa && tarefa.idTarefa) === 505
            || _norm(cfg && cfg.tipo).includes('sentenc')
            || _norm(tarefa && tarefa.nomeTarefa).includes('sentenc');
        if (ehSentenca && movBodyEnviado && movsLancados.length) {
            try {
                const rMetaRe = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/M/metadados`);
                const metaRe = (rMetaRe && rMetaRe.data) || {};
                const rMov2 = await pjeFetch(`/pje-comum-api/api/lancadormovimentos/${idProc}`, {
                    method: 'POST',
                    body: movBodyEnviado,
                });
                if (Array.isArray(rMov2 && rMov2.data)) {
                    movsLancados = rMov2.data.map(m => m.codEvento);
                }
                const putRe = { topicos };
                if (metaRe.version !== undefined) putRe.version = metaRe.version;
                if (metaRe.md5) putRe.md5 = metaRe.md5;
                await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/${metaRes.id}`, {
                    method: 'PUT',
                    body: putRe,
                });
            } catch (eSent) {
                console.warn('[PjeActions][Sentença] Aviso no ciclo reload+movimento+salvar:', eSent && eSent.message || eSent);
            }
        }

        // Enviar para assinatura: movimenta tarefa de Elaborar (ex.: 503) para Assinar (ex.: 506)
        let tarefaFinal = tarefa;
        let enviadoParaAssinatura = false;
        if (querAssinar && tarefa && tarefa.idTarefa && !_norm(tarefa.nomeTarefa).includes('assinar')) {
            const rVista = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/tarefas/${tarefa.idTarefa}/conclusao/vista`, {
                method: 'POST',
            });
            if (rVista && rVista.data && rVista.data.idTarefa) {
                tarefaFinal = rVista.data;
            }
            enviadoParaAssinatura = true;
        }

        const rotaConferencia = enviadoParaAssinatura
            ? (tarefaFinal.caminhoRecursoTarefa || 'assinar')
            : 'minutar';
        const urlConferenciaDisponivel = `${location.origin}/pjekz/processo/${idProc}/tarefa/${tarefaFinal.idTarefa}/${rotaConferencia}`;
        const abrirConfRaw = (cfg && cfg.abrirConferencia !== undefined && String(cfg.abrirConferencia).trim() !== '')
            ? cfg.abrirConferencia
            : (cmd && cmd.abrirconferencia !== undefined ? cmd.abrirconferencia : undefined);
        // Quando já foi enviado para assinatura via POST /conclusao/vista, não abre aba DOM por padrão;
        // só abre se o botão exigir explicitamente abrirConferencia: 'sim'.
        const deveAbrirConferencia = enviadoParaAssinatura
            ? _sim(abrirConfRaw)
            : (abrirConfRaw === undefined ? true : _sim(abrirConfRaw));

        return {
            ok: true,
            idDoc: metaRes.id,
            idTarefa: tarefaFinal.idTarefa,
            tarefa: tarefaFinal.nomeTarefa,
            modelo: modelo.titulo,
            movimentos: movsLancados,
            assinarPendente: querAssinar,
            enviadoParaAssinatura,
            urlConferencia: deveAbrirConferencia ? urlConferenciaDisponivel : null,
            urlConferenciaDisponivel,
        };
    }

    // ── 3. AUTOGIGS (PRAZO / COMENTÁRIO / LEMBRETE) ───────────────
    const _cacheTiposGigs = { lista: null };

    async function _resolverIdOJ(idProc) {
        const proc = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`)).data || {};
        const oj = (proc.orgaoJulgador && proc.orgaoJulgador.id) || proc.idOrgaoJulgador;
        if (!oj) throw new Error('idOrgaoJulgador não encontrado no processo');
        return Number(oj);
    }

    async function _calcularDataPrazoGigs(prazoStr, idOJ) {
        const s = String(prazoStr || '').trim();
        const hoje = new Date().toISOString().slice(0, 10);
        if (!s) return null;
        if (s === '-1') return hoje;
        if (/^\d{2}\/\d{2}\/\d{4}$/.test(s)) {
            const [d, m, y] = s.split('/');
            return `${y}-${m}-${d}`;
        }
        if (/^[+-]?\d+$/.test(s)) {
            try {
                const r = await pjeFetch(`/pje-gigs-api/api/atividade/retorna-prazo/${s}`, {
                    params: { idOj: idOJ, dataInicio: hoje },
                });
                if (typeof r.data === 'string' && r.data) return r.data.slice(0, 10);
                if (r.data && (r.data.DATA || r.data.dataPrazo)) return String(r.data.DATA || r.data.dataPrazo).slice(0, 10);
            } catch (_) {}
            const dt = new Date();
            dt.setDate(dt.getDate() + Math.max(0, Number(s)));
            return dt.toISOString().slice(0, 10);
        }
        return null;
    }

    async function executarGigs(cfg, idProc) {
        const tipo = _norm(cfg.tipo);
        if (tipo === 'lembrete') {
            const tituloLembrete = String(cfg.tipo_atividade || cfg.nm_botao || 'Lembrete').trim();
            const textoLembrete = String(cfg.observacao || '').trim();
            const salvarAuto = cfg.salvar === undefined ? true : _sim(cfg.salvar);
            if (salvarAuto) {
                const resPostit = await criarPostit(idProc, tituloLembrete, textoLembrete);
                return {
                    ok: true,
                    tipo: 'lembrete',
                    via: 'api',
                    titulo: tituloLembrete,
                    id: resPostit && resPostit.data && resPostit.data.id,
                };
            }
            const btnPostit = document.querySelector('pje-icone-post-it button, button[aria-label*="Lembrete" i]');
            if (btnPostit) btnPostit.click();
            return { ok: true, tipo: 'lembrete', via: 'dom', aviso: 'Dialog de lembrete aberto (título: ' + tituloLembrete + ')' };
        }

        const idOJ = await _resolverIdOJ(idProc);

        if (tipo === 'comentario') {
            // Enum oficial do PJe-KZ (mod 61925): LOCAL = 0, RESTRITA = 1, GLOBAL = 2
            const visMap = {
                local: 0, l: 0, '0': 0, '': 0,
                restrita: 1, restrito: 1, privado: 1, privada: 1, r: 1, '1': 1,
                global: 2, g: 2, '2': 2,
            };
            const visKey = _norm(cfg.prazo || 'local');
            const tipoVis = Object.prototype.hasOwnProperty.call(visMap, visKey) ? visMap[visKey] : 0;
            const bodyCom = {
                idProcesso: Number(idProc),
                descricao: cfg.observacao || '',
                tipoVisibilidade: tipoVis,
                idOrgaoJulgador: idOJ,
            };
            if (tipoVis === 1) {
                const uTok = _obterUsuarioJwt();
                if (uTok && uTok.id) bodyCom.usuarios = [Number(uTok.id)];
            }
            const rCom = await pjeFetch('/pje-gigs-api/api/comentario', {
                method: 'POST',
                body: bodyCom,
            });
            return { ok: true, tipo: 'comentario', id: rCom.data && rCom.data.id, observacao: cfg.observacao };
        }

        // Atividade GIGS (prazo / preparo)
        if (!_cacheTiposGigs.lista) {
            const rt = await pjeFetch('/pje-gigs-api/api/tiposatividades');
            _cacheTiposGigs.lista = Array.isArray(rt.data) ? rt.data : [];
        }
        const tiposAtiv = _cacheTiposGigs.lista;
        const alvoTipo = _norm(cfg.tipo_atividade || 'Prazo');
        const tipoAtivObj =
            tiposAtiv.find(t => _norm(t.descricao || t.nome) === alvoTipo) ||
            tiposAtiv.find(t => _norm(t.descricao || t.nome).includes(alvoTipo)) ||
            tiposAtiv[0];

        const hoje = new Date().toISOString().slice(0, 10);
        const dataPrazo = await _calcularDataPrazoGigs(cfg.prazo, idOJ);

        const payload = {
            idProcesso: Number(idProc),
            tipoAtividade: { id: tipoAtivObj ? Number(tipoAtivObj.id) : 1 },
            tipoDiaPrazo: 'U',
            observacao: cfg.observacao || '',
            destaque: false,
            reabrir: false,
            idOrgaoJulgador: idOJ,
        };
        if (dataPrazo) {
            payload.dataPrazo = dataPrazo;
            payload.dataInicioPrazo = hoje;
        }

        if (cfg.responsavel && cfg.responsavel.trim()) {
            try {
                if (!_cacheUsuariosGigs.lista) {
                    const ru = await pjeFetch('/pje-gigs-api/api/responsaveis');
                    _cacheUsuariosGigs.lista = Array.isArray(ru.data) ? ru.data : [];
                }
                const respAlvo = _norm(cfg.responsavel);
                const u = _cacheUsuariosGigs.lista.find(x => _norm(x.nome || x.nomeUsuario || '').includes(respAlvo));
                if (u && (u.id || u.idUsuario)) {
                    payload.idUsuarioDestinatario = Number(u.id || u.idUsuario);
                    if (u.nome || u.nomeUsuario) payload.nomeUsuarioDestinatario = String(u.nome || u.nomeUsuario);
                }
            } catch (_) {}
        }

        const rAtv = await pjeFetch('/pje-gigs-api/api/atividade', {
            method: 'POST',
            body: payload,
        });
        return {
            ok: true,
            tipo: 'atividade',
            id: rAtv.data && rAtv.data.id,
            prazo: (rAtv.data && rAtv.data.dataPrazo) || dataPrazo,
            observacao: cfg.observacao,
        };
    }

    const _GIGS_REATIVADO_FALTANTE_OBS = 'xs Abrir chamado - movimento reativado faltante';

    async function _verificarMovimentoReativadoPosFimsob(idProc) {
        const checar = async () => {
            const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/timeline`, {
                params: { buscarDocumentos: 'false', buscarMovimentos: 'true' },
            });
            const itens = Array.isArray(r && r.data) ? r.data : null;
            if (!itens) return null;
            const agora = new Date();
            const hojeLocal = `${agora.getFullYear()}-${String(agora.getMonth() + 1).padStart(2, '0')}-${String(agora.getDate()).padStart(2, '0')}`;
            const hojeUtc = agora.toISOString().slice(0, 10);
            for (let i = 0; i < itens.length; i++) {
                const it = itens[i];
                if (!it || typeof it !== 'object') continue;
                const txt = _norm(it.titulo || it.descricao || it.texto || '');
                if (!txt.includes('reativado o processo')) continue;
                const dt = String(it.data || it.dataHora || it.dataInclusao || '').slice(0, 10);
                if (!dt) {
                    if (i < 3) return true;
                } else if (dt === hojeLocal || dt === hojeUtc) {
                    return true;
                }
            }
            return false;
        };

        try {
            let encontrado = await checar();
            if (encontrado === false) {
                await new Promise(resolve => setTimeout(resolve, 500));
                encontrado = await checar();
            }
            if (encontrado === false) {
                await executarGigs({
                    tipo: 'prazo',
                    tipo_atividade: 'Prazo',
                    prazo: '-1',
                    responsavel: '',
                    observacao: _GIGS_REATIVADO_FALTANTE_OBS,
                }, idProc);
                return { verificado: true, encontrado: false, gigsCriado: true };
            }
            return { verificado: encontrado !== null, encontrado: !!encontrado, gigsCriado: false };
        } catch (e) {
            console.warn('[PjeActions] Falha ao checar movimento Reativado o processo:', e && e.message ? e.message : e);
            return { verificado: false, encontrado: false, gigsCriado: false };
        }
    }

    // ── 4. MOVIMENTO (API) ────────────────────────────────────────
    async function executarMovimento(cfg, idProc) {
        const res = await transitarParaDestino(idProc, cfg.destino || cfg.nm_botao);
        return Object.assign({ ok: true }, res);
    }

    // ── Extratores inteligentes de destinatários (portados de atos/comunicacao_destinatarios.py) ──
    const _STOPWORDS_NOME = new Set([
        'de', 'da', 'do', 'dos', 'das', 'e', 'ou', 'em', 'para', 'com', 'sem',
        'ltda', 'me', 'epp', 'sa', 's/a', 'eireli', 'cia', 'advogado', 'advogados',
        'suscitado', 'suscitada', 'suscitados', 'suscitadas',
    ]);

    function _decodificarConteudoDocumento(data) {
        if (!data) return '';
        let bruto = '';
        if (typeof data === 'string') {
            bruto = data;
        } else if (typeof data === 'object') {
            if (data.conteudoBase64) {
                try {
                    const bin = atob(String(data.conteudoBase64));
                    const bytes = new Uint8Array(bin.length);
                    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
                    bruto = new TextDecoder('utf-8', { fatal: false }).decode(bytes);
                } catch (_) {
                    try { bruto = atob(String(data.conteudoBase64)); } catch (__) { bruto = ''; }
                }
            } else if (data.conteudo) {
                bruto = String(data.conteudo);
            }
        }
        if (!bruto) return '';
        // Se for PDF binário (%PDF-), não há texto HTML legível direto no browser sem parser PDF
        if (bruto.startsWith('%PDF-')) return '';
        try {
            const doc = new DOMParser().parseFromString(bruto, 'text/html');
            return (doc.body && (doc.body.innerText || doc.body.textContent)) || bruto.replace(/<[^>]+>/g, ' ');
        } catch (_) {
            return bruto.replace(/<[^>]+>/g, ' ');
        }
    }

    function _casarNomeDestinatario(nomeAlvo, textoNorm) {
        const tokens = _norm(nomeAlvo)
            .replace(/[^a-z0-9\s]/g, ' ')
            .split(/\s+/)
            .filter(t => t.length >= 2 && !_STOPWORDS_NOME.has(t));
        if (tokens.length < 2) return false;
        const primeiro = tokens[0];
        const ultimo = tokens[tokens.length - 1];
        const re = new RegExp(`\\b${primeiro}\\b[\\s\\S]{0,60}\\b${ultimo}\\b`, 'i');
        return re.test(textoNorm);
    }

    function _extrairReusMencionadosNoTexto(texto, destLista, padraoProximidade) {
        if (!texto || !Array.isArray(destLista) || !destLista.length) return [];

        let textoAlvo = texto;
        if (padraoProximidade) {
            const reProx = new RegExp(padraoProximidade, 'gi');
            const trechos = [];
            let m;
            while ((m = reProx.exec(texto)) !== null) {
                const inicio = m.index + m[0].length;
                let janela = texto.slice(inicio, inicio + 600);
                const mFim = janela.match(/(\n\s*\n|\.\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ])/);
                if (mFim && typeof mFim.index === 'number') {
                    janela = janela.slice(0, mFim.index + 1);
                }
                trechos.push(janela);
                if (m[0].length === 0) reProx.lastIndex++;
            }
            if (!trechos.length) return [];
            textoAlvo = trechos.join(' ... ');
        }

        // 1) Match exato por CPF/CNPJ (prioriza CPF sobre CNPJ, igual ao Python)
        const textoDigitos = textoAlvo.replace(/\D/g, '');
        const matchCpf = [];
        const matchCnpj = [];
        const vistosDoc = new Set();

        for (const d of destLista) {
            const docRaw = String(d.documento || d.cpf || d.cnpj || '').trim();
            const dig = docRaw.replace(/\D/g, '');
            if (dig.length !== 11 && dig.length !== 14) continue;
            if ((docRaw && textoAlvo.includes(docRaw)) || textoDigitos.includes(dig)) {
                const k = `${d.idPessoa || d.id || d.nome}:${dig}`;
                if (vistosDoc.has(k)) continue;
                vistosDoc.add(k);
                if (dig.length === 11) matchCpf.push(d);
                else matchCnpj.push(d);
            }
        }
        if (matchCpf.length) return matchCpf;
        if (matchCnpj.length) return matchCnpj;

        // 2) Match por nome completo normalizado ou primeiro nome + último sobrenome
        const textoNorm = _norm(textoAlvo).replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ');
        const matched = [];
        const vistosNome = new Set();

        for (const d of destLista) {
            const nome = String(d.nome || d.nomeParte || '').trim();
            if (!nome) continue;
            const nomeNorm = _norm(nome).replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
            if (!nomeNorm || vistosNome.has(nomeNorm)) continue;

            if ((nomeNorm.length >= 5 && textoNorm.includes(nomeNorm)) || _casarNomeDestinatario(nome, textoNorm)) {
                vistosNome.add(nomeNorm);
                matched.push(d);
            }
        }
        return matched;
    }

    async function resolverDestinatariosPorDocumento(idProc, tipoDocAlvo, destLista, padraoProximidade) {
        const mapaTipos = {
            despacho: ['despacho'],
            decisao: ['decisao', 'decisão'],
            sentenca: ['sentenca', 'sentença'],
        };
        const tiposBusca = mapaTipos[_norm(tipoDocAlvo)] || [_norm(tipoDocAlvo)];

        const tl = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/timeline`, {
            params: { buscarDocumentos: 'true', buscarMovimentos: 'false', somenteDocumentosAssinados: 'false' },
        })).data || [];

        const docsFlat = [];
        for (const it of (Array.isArray(tl) ? tl : [])) {
            docsFlat.push(it);
            for (const ax of (it.anexos || [])) docsFlat.push(ax);
        }

        const candidatosDoc = docsFlat.filter(d => {
            const tp = _norm(d && d.tipo);
            return tp && tiposBusca.some(t => tp.includes(_norm(t))) && (d.id || d.idDocumento);
        }).slice(0, 2); // Mais recente e o anterior como fallback

        for (const docInfo of candidatosDoc) {
            const idDoc = docInfo.id || docInfo.idDocumento;
            try {
                const rCont = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/id/${idDoc}/conteudo`, {
                    params: { incluirAssinatura: 'false', grau: 1 },
                });
                const texto = _decodificarConteudoDocumento(rCont.data);
                if (!texto) continue;
                const matched = _extrairReusMencionadosNoTexto(texto, destLista, padraoProximidade);
                if (matched.length) {
                    return { ok: true, destinatarios: matched, idDoc, tipoDoc: docInfo.tipo };
                }
            } catch (_) {}
        }
        return { ok: false, destinatarios: [] };
    }

    async function _resolverDestinatariosUltimasCartas(_idProc, _destLista) {
        // Placeholder reservado para integração futura com últimas cartas / e-Carta
        return {
            ok: false,
            emBreve: true,
            aviso: 'Modo "Últimas cartas" em breve — implementado como gancho reservado.',
            destinatarios: [],
        };
    }

    // ── 5. COMUNICAÇÃO / PEC (API REST compatível com converterExpedienteMinutaEmProcessoExpediente) ──
    async function _resolverEnderecoTrt(idPessoa, cepTrt = '01302906') {
        const cepAlvo = String(cepTrt || '01302906').replace(/\D/g, '');
        if (idPessoa) {
            try {
                const rEnds = await pjeFetch(`/pje-comum-api/api/pessoas/${idPessoa}/enderecos`);
                const lista = Array.isArray(rEnds.data) ? rEnds.data : [];
                const hit = lista.find(e => {
                    if (!e || typeof e !== 'object') return false;
                    const c = String(e.nroCep || '').replace(/\D/g, '');
                    return (cepAlvo && c === cepAlvo) || _norm(e.logradouro || '').includes('tribunal');
                });
                if (hit) return hit;
            } catch (_) {}
        }
        let cepData = {};
        try {
            const rCep = await pjeFetch(`/pje-comum-api/api/cep/${cepAlvo}`);
            if (rCep.data && typeof rCep.data === 'object') cepData = rCep.data;
        } catch (_) {}
        const nroCep = cepData.numero || `${cepAlvo.slice(0, 5)}-${cepAlvo.slice(5)}`;
        const novoEnd = {
            logradouro: cepData.nomeLogradouro || 'TRIBUNAL REGIONAL DO TRABALHO',
            numero: '',
            complemento: '',
            bairro: cepData.nomeBairro || 'CONSOLACAO',
            idMunicipio: Number(cepData.idMunicipio || 4689),
            municipio: cepData.nomeMunicipio || 'SAO PAULO',
            estado: {
                id: Number(cepData.idEstado || 26),
                sigla: cepData.siglaUf || 'SP',
                descricao: cepData.nomeEstado || 'SÃO PAULO',
            },
            pais: { id: 271, codigo: '076', descricao: 'Brasil' },
            nroCep,
            correspondencia: false,
            situacao: 'P',
        };
        if (idPessoa) {
            novoEnd.idPessoa = Number(idPessoa);
            for (const ep of [`/pje-comum-api/api/pessoas/${idPessoa}/enderecos`, '/pje-comum-api/api/enderecos']) {
                try {
                    const rAdd = await pjeFetch(ep, { method: 'POST', body: novoEnd });
                    if (rAdd.data && rAdd.data.id) return rAdd.data;
                } catch (_) {}
            }
        }
        return novoEnd;
    }

    async function executarComunicacao(cfg, idProc) {
        const cmd = parseComandosEspeciais(cfg.comandosEspeciais);
        const nmNorm = _norm(cfg.nm_botao || '');
        const modNorm = _norm(cfg.modelo || '');
        const descNorm = _norm(cfg.descricao || '');

        const preSelecionados = Array.isArray(cfg && cfg._destinatariosPreSelecionados) && cfg._destinatariosPreSelecionados.length
            ? cfg._destinatariosPreSelecionados
            : null;
        const forcarEscolher = !preSelecionados && Boolean(cfg && cfg._forcarEscolherDestinatarios);
        const modoDestInit = forcarEscolher ? 'escolher' : _norm(cmd.destinatarios || '');
        const polosAlvo = [];
        if (!forcarEscolher && !preSelecionados) {
            if (_sim(cmd.ativo)) polosAlvo.push('A');
            if (_sim(cmd.passivo)) polosAlvo.push('P');
            if (_sim(cmd.terceiros)) polosAlvo.push('T');
        }
        if (!polosAlvo.length) {
            if (modoDestInit === 'escolher' || preSelecionados) {
                polosAlvo.push('A', 'P', 'T');
            } else if (nmNorm === 'exeq' || modNorm === 'xsexeq' || descNorm.includes('exequente')) {
                polosAlvo.push('A');
            } else {
                polosAlvo.push('P');
            }
        }

        const modelo = await buscarModelo(cfg.modelo);
        if (!modelo) throw new Error(`Modelo PEC "${cfg.modelo}" não encontrado`);

        const uLogadoRes = { data: _obterUsuarioJwt() };
        const [teRes, minExistRes, paramPRes, ...destPorPoloRes] = await Promise.all([
            pjeFetch('/pje-comum-api/api/tiposexpediente/', { params: { apenasUsuarioAssina: 'true', atoAgrupado: 'true' } }),
            pjeFetch('/pje-comum-api/api/comunicacoesprocessuais/minutas/', {
                params: { idProcesso: idProc, temporario: 'true', origemExpedientes: ['PEC_MENU', 'NOTIFICACAO_EXPRESSA'] },
            }).catch(() => ({ data: [] })),
            pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/P/parametros`),
            ...polosAlvo.map(p =>
                pjeFetch(`/pje-comum-api/api/comunicacoesprocessuais/${idProc}/destinatarios`, { params: { pagina: 1, tamanhoPagina: 50, polos: p } })
                    .then(r => ({ polo: p, data: r.data }))
            ),
        ]);

        const teAlvo = _norm(cfg.tipo || 'Intimação');
        const teObj =
            (teRes.data || []).find(t => _norm(t.descricao) === teAlvo) ||
            (teRes.data || []).find(t => _norm(t.descricao).includes(teAlvo) || teAlvo.includes(_norm(t.descricao)));
        if (!teObj) throw new Error(`Tipo expediente "${cfg.tipo}" não encontrado`);

        const [docsTeRes, papeisRes] = await Promise.all([
            pjeFetch(`/pje-comum-api/api/expedientesdocumento/${teObj.codigo}`),
            pjeFetch(`/pje-comum-api/api/papelsignatarioexpediente/${teObj.codigo}/`, { params: { idTarefa: 0 } }).catch(() => ({ data: [] })),
        ]);
        const docsTe = docsTeRes.data || [];
        const subAlvo = _norm(cfg.subtipo || cfg.tipo);
        const docEntry =
            docsTe.find(d => _norm((d.tipoDocumentoProcesso || d.tipoDocumento || d).nomeTipoProcessoDocumento) === subAlvo) ||
            docsTe.find(d => _norm((d.tipoDocumentoProcesso || d.tipoDocumento || d).nomeTipoProcessoDocumento).includes(subAlvo)) ||
            docsTe[0];
        const tipoDocObj = (docEntry && (docEntry.tipoDocumentoProcesso || docEntry.tipoDocumento)) || docEntry;
        if (!tipoDocObj || !tipoDocObj.id) throw new Error(`Subtipo "${cfg.subtipo || cfg.tipo}" inválido`);

        const papelNome = (Array.isArray(papeisRes.data) && papeisRes.data[0] && (papeisRes.data[0].nome || papeisRes.data[0].identificador)) || 'USUARIO';
        const uLogado = uLogadoRes.data;
        const usuarioAssinatura = (uLogado && (uLogado.id || uLogado.idUsuario))
            ? { id: Number(uLogado.id || uLogado.idUsuario), nome: uLogado.nome || uLogado.nomeUsuario || '', login: uLogado.login || uLogado.cpf || '' }
            : undefined;

        const MAPA_CHAVE_POLO = { A: 'ATIVO', P: 'PASSIVO', T: 'TERCEIROS' };
        const destLista = [];
        const vistosDest = new Set();
        for (const itemRes of destPorPoloRes) {
            const chaveP = MAPA_CHAVE_POLO[itemRes.polo] || 'PASSIVO';
            const listaP = (itemRes.data && itemRes.data[chaveP] && itemRes.data[chaveP].resultado) || [];
            for (const d of listaP) {
                const kDest = `${itemRes.polo}:${d.idPessoa || d.id || d.nome}`;
                if (vistosDest.has(kDest)) continue;
                vistosDest.add(kDest);
                destLista.push(Object.assign({ _poloOrigem: itemRes.polo }, d));
            }
        }
        if (!destLista.length) throw new Error(`Sem destinatário no(s) polo(s) ${polosAlvo.map(p => MAPA_CHAVE_POLO[p]).join(', ')}`);

        const paramP = paramPRes.data || {};
        const estP = (paramP.estruturasDocumento || []).find(e => e.padraoFuncionalidade) || (paramP.estruturasDocumento || [])[0] || { id: 70 };
        const [html, tmplP] = await Promise.all([
            obterCorpoModelo(modelo.id, idProc),
            _obterTemplateMinuta(idProc, 'P', estP.id, null),
        ]);

        const minutasExistentes = (forcarEscolher || preSelecionados) ? [] : (Array.isArray(minExistRes.data) ? minExistRes.data : []);
        const tpNorm = _norm(cfg.tipo_prazo || 'Dias Úteis');
        const codPrazoBase = (tpNorm.includes('sem') || String(teObj.codigo).toUpperCase() === 'M')
            ? 'S'
            : (tpNorm.includes('corrid') ? 'X' : (tpNorm.includes('certa') ? 'C' : 'D'));

        const forcarCorreios =
            nmNorm.includes('-ar') || modNorm.startsWith('ar-') || modNorm.startsWith('arv') ||
            nmNorm === 'exeq' || modNorm === 'xsexeq' || descNorm.includes('correio') || descNorm.includes('pessoal');

        const sigiloOn = _sim(cfg.sigilo);
        const tituloDoc = (cfg.descricao || tipoDocObj.nomeTipoProcessoDocumento || cfg.subtipo || 'Expediente').trim();
        const prazoCfg = Number(cfg.prazo !== undefined && cfg.prazo !== '' ? cfg.prazo : 5);

        // Resolução inteligente de destinatários (modos portados do Python + modo padrão por polo + ESCOLHER interativo)
        const modoDest = forcarEscolher ? 'escolher' : _norm(cmd.destinatarios || '');
        const proxCustom = (cmd.proximidade || '').trim();
        let alvosComQtd = destLista.map(d => ({ dest: d, qtd: 1, meio: null }));
        let avisoModoDest = '';

        if (preSelecionados) {
            alvosComQtd = preSelecionados.map(s => ({
                dest: s.dest,
                qtd: Math.max(1, Math.min(10, Number(s.qtd) || 1)),
                meio: s.meio || null,
            }));
            const totalInt = alvosComQtd.reduce((acc, s) => acc + s.qtd, 0);
            avisoModoDest = `${alvosComQtd.length} parte(s), ${totalInt} intimação(ões)`;
        } else if (modoDest === 'escolher') {
            if (typeof window.PjeActionsUiEscolherDestinatarios !== 'function') {
                throw new Error('Modal de escolha de destinatários indisponível (atualize ui_dock.js).');
            }
            const tipoExpNorm = _norm(teObj.descricao || cfg.tipo || '');
            const permitirEscolhaMeio = tipoExpNorm.includes('notifica') || tipoExpNorm.includes('intima');
            const selecionados = await window.PjeActionsUiEscolherDestinatarios(
                destLista,
                cfg.nm_botao || tituloDoc,
                {
                    naoBloqueante: Boolean(cfg && cfg._naoBloqueante),
                    permitirEscolhaMeio,
                    forcarCorreiosPadrao: forcarCorreios,
                }
            );
            if (!selecionados || !selecionados.length) {
                const errCanc = new Error('Cancelado pelo usuário');
                errCanc.cancelado = true;
                throw errCanc;
            }
            alvosComQtd = selecionados.map(s => ({
                dest: s.dest,
                qtd: Math.max(1, Math.min(10, Number(s.qtd) || 1)),
                meio: s.meio || null,
            }));
            const totalInt = alvosComQtd.reduce((acc, s) => acc + s.qtd, 0);
            avisoModoDest = `${alvosComQtd.length} parte(s), ${totalInt} intimação(ões)`;
        } else if (modoDest === 'ultimas_cartas' || modoDest === 'ultimas cartas') {
            const rUc = await _resolverDestinatariosUltimasCartas(idProc, destLista);
            if (rUc.ok && rUc.destinatarios.length) {
                alvosComQtd = rUc.destinatarios.map(d => ({ dest: d, qtd: 1 }));
            } else {
                avisoModoDest = rUc.aviso || 'Últimas cartas (em breve) — usando destinatários do polo.';
            }
        } else if (modoDest.startsWith('informado')) {
            let tipoDocBusca = 'decisao';
            if (modoDest.includes('despacho')) tipoDocBusca = 'despacho';
            else if (modoDest.includes('sentenca')) tipoDocBusca = 'sentenca';

            let regexProx = null;
            if (proxCustom) {
                regexProx = `\\b${proxCustom.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[a-zà-ú]*\\b`;
            } else if (modoDest.includes('suscitad')) {
                regexProx = '\\b(?:suscitad[oas]{1,2})\\b';
            }

            const rDoc = await resolverDestinatariosPorDocumento(idProc, tipoDocBusca, destLista, regexProx);
            if (rDoc.ok && rDoc.destinatarios.length) {
                alvosComQtd = rDoc.destinatarios.map(d => ({ dest: d, qtd: 1 }));
                avisoModoDest = `extraído(s) de ${rDoc.tipoDoc} #${rDoc.idDoc}`;
            } else {
                throw new Error(
                    `Nenhum destinatário encontrado no(a) último(a) ${tipoDocBusca}` +
                    (regexProx ? ` com padrão "${proxCustom || 'suscitado(a)(s)'}"` : '') +
                    ' — verifique o texto do documento ou use seleção por polo.'
                );
            }
        } else if (modoDest === 'somente_domicilio' || modoDest === 'domicilio') {
            const comDom = destLista.filter(d => Boolean(d && (d.domicilioEletronico === true || d.ehDomicilioEletronico === true)));
            if (!comDom.length) {
                throw new Error('Nenhum destinatário do polo possui Domicílio Eletrônico habilitado.');
            }
            alvosComQtd = comDom.map(d => ({ dest: d, qtd: 1 }));
            avisoModoDest = `${comDom.length} parte(s) com Domicílio Eletrônico`;
        } else if (modoDest === 'sem_domicilio') {
            const semDom = destLista.filter(d => d && !(d.domicilioEletronico === true || d.ehDomicilioEletronico === true));
            if (!semDom.length) {
                throw new Error('Todos os destinatários do polo possuem Domicílio Eletrônico.');
            }
            alvosComQtd = semDom.map(d => ({ dest: d, qtd: 1 }));
            avisoModoDest = `${semDom.length} parte(s) sem Domicílio (Correio)`;
        } else if (_sim(cmd.primeiro) || modoDest === 'primeiro') {
            alvosComQtd = [{ dest: destLista[0], qtd: 1 }];
        }

        const expedientes = [];
        const nomesDest = [];
        const puladosSemEnd = [];
        const minutasUsadasIdx = new Set();

        for (const alvoItem of alvosComQtd) {
            const dest = alvoItem.dest;
            const qtdInt = Math.max(1, Number(alvoItem.qtd) || 1);
            const poloDest = dest._poloOrigem || polosAlvo[0] || 'P';
            const idTipoDest = (dest.tipoDestinatario && dest.tipoDestinatario.id) || (poloDest === 'P' ? 2 : 1);
            const idPessoa = dest.idPessoa || 0;
            const meioEscolha = String(alvoItem.meio || '').toUpperCase();
            let meios = (await pjeFetch(`/pje-comum-api/api/expedientesmeioexpedicao/${idTipoDest}/${teObj.codigo}`, {
                params: {
                    idPessoaDestinatario: idPessoa,
                    pessoaHabilitadaMeioExpedicao: meioEscolha === 'C' ? 'false' : String(Boolean(dest.domicilioEletronico)),
                    idProcesso: idProc,
                },
            })).data || [];
            if (!meios.length && meioEscolha === 'C') {
                meios = (await pjeFetch(`/pje-comum-api/api/expedientesmeioexpedicao/${idTipoDest}/${teObj.codigo}`, {
                    params: {
                        idPessoaDestinatario: idPessoa,
                        pessoaHabilitadaMeioExpedicao: String(Boolean(dest.domicilioEletronico)),
                        idProcesso: idProc,
                    },
                })).data || [];
            }
            if (!meios.length) {
                puladosSemEnd.push(`${dest.nome || idPessoa} (sem meio)`);
                continue;
            }

            let meioObj;
            if (meioEscolha === 'C') {
                meioObj = meios.find(m => (m.meioExpedicao && String(m.meioExpedicao.codigo || '').toUpperCase() === 'C') || _norm(m.meioExpedicao && m.meioExpedicao.descricao).includes('correio')) || meios[0];
            } else if (meioEscolha === 'G') {
                meioObj = meios.find(m => (m.meioExpedicao && String(m.meioExpedicao.codigo || '').toUpperCase() === 'G') || _norm(m.meioExpedicao && m.meioExpedicao.descricao).includes('domicilio')) || meios[0];
            } else if (forcarCorreios) {
                meioObj = meios.find(m => (m.meioExpedicao && m.meioExpedicao.codigo === 'C') || _norm(m.meioExpedicao && m.meioExpedicao.descricao).includes('correio')) || meios[0];
            } else {
                meioObj = meios[0];
            }

            const materias = (await pjeFetch(`/pje-comum-api/api/expedientesmateria/${meioObj.id}`, { params: { idTarefa: 0 } })).data || [];
            const materiaObj = materias[0];
            if (!materiaObj) {
                puladosSemEnd.push(`${dest.nome || idPessoa} (sem matéria)`);
                continue;
            }

            const meioInner = meioObj.meioExpedicao || {};
            const codMeio = String(meioInner.codigo || '').toUpperCase();
            const tipoExpCod = String((meioInner.tipoExpedicao && meioInner.tipoExpedicao.codigo) || '').toUpperCase();
            const ehFisico = tipoExpCod === 'F' || codMeio === 'M' || codMeio === 'C';

            if (ehFisico && !dest.endereco) {
                puladosSemEnd.push(`${dest.nome || idPessoa} (sem endereço)`);
                continue;
            }

            const usarTrt = _sim(cmd.trt) || _norm(cmd.endereco) === 'trt';
            const endTrtCache = (ehFisico && usarTrt) ? await _resolverEnderecoTrt(idPessoa) : null;

            for (let rep = 0; rep < qtdInt; rep++) {
                let existente = null;
                for (let idxM = 0; idxM < minutasExistentes.length; idxM++) {
                    if (minutasUsadasIdx.has(idxM)) continue;
                    const m = minutasExistentes[idxM];
                    const eppEx = m.expedienteParteProcessual || {};
                    const idPesEx = eppEx.pessoaParte && eppEx.pessoaParte.id;
                    if (idPesEx === idPessoa && (m.tipoDocumento && m.tipoDocumento.id) === tipoDocObj.id) {
                        existente = m;
                        minutasUsadasIdx.add(idxM);
                        break;
                    }
                }

                const docMinBase = (existente && existente.documentoMinuta) || {};
                const topicosP = ((docMinBase.topicos && docMinBase.topicos.length ? docMinBase.topicos : tmplP.topicos) || []).map(t => Object.assign({}, t));
                if (!topicosP.length) {
                    topicosP.push({ tipo: 'TEXTO', titulo: 'Conteúdo principal', exibirTitulo: false, somenteLeitura: false, numerado: false, conteudo: '' });
                }
                const alvoTp = topicosP.find(t => !t.somenteLeitura) || topicosP[0];
                alvoTp.conteudo = html || '<p></p>';
                alvoTp.dataModificacao = new Date().toISOString();

                const semPrazo = codPrazoBase === 'S' || (materiaObj.tipoPrazo === 'SEM_PRAZO' && Boolean(materiaObj.bloqueiaPrazo)) || prazoCfg <= 0;
                const codigoTipoPrazo = semPrazo ? 'S' : codPrazoBase;
                const multAuto = Number(dest.prazoExpedienteAutomatico || 1);
                const prazoLegal = semPrazo ? 0 : prazoCfg * (multAuto > 0 ? multAuto : 1);

                const resumo = dest.parteProcessualResumo || {};
                const epp = {
                    codigoTipoPrazo,
                    fechado: false,
                    nomeParte: dest.nome || '',
                    prazoLegal,
                    prazoExpedienteAutomatico: multAuto,
                    pessoaParte: Object.assign({ id: idPessoa }, dest.documento ? { documentoIdentificacaoPrincipal: dest.documento } : {}),
                    idDestinatarioExpedienteDomicilioEletronico: codMeio === 'G' ? Number(dest.idDestinatarioExpedienteDomicilioEletronico || 0) : -1,
                    idDestinatarioExpedienteCorreiosEcarta: codMeio === 'C' ? -1 : 0,
                };
                if (codMeio === 'G' && meioObj.idConfiguracaoExpedicaoSistemaExterno !== undefined) {
                    epp.idConfiguracaoExpedicaoSistemaExterno = meioObj.idConfiguracaoExpedicaoSistemaExterno;
                }
                const idParteProc = resumo.idProcessoParte || dest.idParteProcesso || dest.id;
                if (idParteProc !== undefined && idParteProc !== null) epp.idParteProcessual = idParteProc;
                if (ehFisico) {
                    if (usarTrt && endTrtCache) {
                        epp.endereco = endTrtCache;
                    } else if (dest.endereco) {
                        epp.endereco = dest.endereco;
                    }
                }
                if (dest.email) epp.email = dest.email;
                if (dest.nomeFantasia) epp.nomeFantasia = dest.nomeFantasia;
                if (dest.procuradoria) epp.procuradoria = dest.procuradoria;

                if (existente && existente.expedienteParteProcessual) {
                    const eppAnt = existente.expedienteParteProcessual;
                    if (eppAnt.idProcessoParteExpediente) epp.idProcessoParteExpediente = eppAnt.idProcessoParteExpediente;
                    if (ehFisico && eppAnt.idProcessoParteExpedienteEndereco) epp.idProcessoParteExpedienteEndereco = eppAnt.idProcessoParteExpedienteEndereco;
                }

                let docPdf = null;
                let docMinuta = null;

                // NUNCA pré-criar via POST /documentos/minuta/P/metadados + PUT antes de POST /comunicacoesprocessuais:
                // isso gera documentos órfãos na timeline sem vínculo de expediente e incrementa version causando HTTP 400.
                // O próprio POST /comunicacoesprocessuais (exatamente como o Angular do PJe faz) cria e vincula
                // atomicamente tb_processo_documento + tb_processo_expediente, mantendo a minuta salva e 100% deletável via DOM.
                if (existente && existente.documentoProcessualPDF && existente.documentoProcessualPDF.id) {
                    docPdf = Object.assign({}, existente.documentoProcessualPDF, {
                        idTipoDocumento: Number(tipoDocObj.id),
                        idTipo: Number(tipoDocObj.id),
                        codigoTipoDocumento: tipoDocObj.codigoDocumento,
                        tipo: tipoDocObj.nomeTipoProcessoDocumento,
                        titulo: tituloDoc,
                        sigiloso: sigiloOn,
                    });
                    docMinuta = Object.assign({}, docMinBase, { topicos: topicosP });
                } else {
                    docPdf = {
                        idProcesso: Number(idProc),
                        tipoArquivo: 'HTML',
                        sigiloso: sigiloOn,
                        anexos: [],
                        responder: true,
                        numComentariosNaoLidos: 0,
                        estruturaDocumento: estP,
                        idTipoDocumento: Number(tipoDocObj.id),
                        idTipo: Number(tipoDocObj.id),
                        codigoTipoDocumento: tipoDocObj.codigoDocumento,
                        tipo: tipoDocObj.nomeTipoProcessoDocumento,
                        titulo: tituloDoc,
                    };
                    docMinuta = Object.assign({}, docMinBase, { topicos: topicosP });
                }
                if (tmplP.conteudoCabecalho && !docMinuta.conteudoCabecalho) {
                    docMinuta.conteudoCabecalho = tmplP.conteudoCabecalho;
                }

                const exp = {
                    processo: { id: Number(idProc) },
                    enviadoParaCentralPje2: false,
                    tipoDocumento: tipoDocObj,
                    temporario: true,
                    origemExpediente: 'PEC_MENU',
                    expedienteMateria: materiaObj,
                    urgencia: false,
                    papelAssinatura: { identificador: papelNome },
                    impresso: false,
                    expedienteParteProcessual: epp,
                    documentoProcessualPDF: docPdf,
                    documentoMinuta: docMinuta,
                    anexosPdf: (existente && existente.anexosPdf) || [],
                };
                if (existente && existente.id !== undefined && existente.id !== null) exp.id = existente.id;
                if (usuarioAssinatura) exp.usuarioAssinatura = usuarioAssinatura;

                expedientes.push(exp);
                nomesDest.push(dest.nome || '');
            }
        }

        if (!expedientes.length) {
            throw new Error(`Nenhum destinatário apto para expedição (${puladosSemEnd.join('; ') || 'lista vazia'})`);
        }

        // POST /comunicacoesprocessuais é upsert por bloco (como no Angular do PJe):
        // envia apenas os expedientes criados/atualizados agora, sem reenviar minutas antigas (evita conflito de version).
        await pjeFetch('/pje-comum-api/api/comunicacoesprocessuais', {
            method: 'POST',
            body: { expedientes },
        });

        // Salva o estado limpo do Ato Agrupado ("Elaboração de ato agrupado" no topo de /comunicacoesprocessuais/minutas)
        // para hidratar automaticamente o componente Angular quando a tela abrir (reaproveitável para novos destinatários).
        try {
            const topicosLote = (tmplP.topicos || []).map(t => Object.assign({}, t));
            if (topicosLote.length) {
                const alvoLote = topicosLote.find(t => !t.somenteLeitura) || topicosLote[0];
                alvoLote.conteudo = html || '<p></p>';
                alvoLote.dataModificacao = new Date().toISOString();
            }
            const docMinutaLote = { topicos: topicosLote };
            if (tmplP.conteudoCabecalho) docMinutaLote.conteudoCabecalho = tmplP.conteudoCabecalho;
            const semPrazoLote = codPrazoBase === 'S' || prazoCfg <= 0;
            _salvarRascunhoAto(idProc, {
                tipoExpediente: teObj,
                tipoPrazo: { id: semPrazoLote ? 'S' : codPrazoBase },
                prazoDiasUteis: semPrazoLote ? undefined : prazoCfg,
                tipoDocumento: tipoDocObj,
                documento: {
                    idProcesso: Number(idProc),
                    tipoArquivo: 'HTML',
                    sigiloso: sigiloOn,
                    anexos: [],
                    responder: true,
                    numComentariosNaoLidos: 0,
                    estruturaDocumento: estP,
                    idTipoDocumento: Number(tipoDocObj.id),
                    idTipo: Number(tipoDocObj.id),
                    codigoTipoDocumento: tipoDocObj.codigoDocumento,
                    tipo: tipoDocObj.nomeTipoProcessoDocumento,
                    titulo: tituloDoc,
                },
                documentoMinuta: docMinutaLote,
            });
        } catch (eLote) {
            console.warn('[PjeActions][PEC] Aviso ao salvar rascunho de ato agrupado:', eLote);
        }

        const avisos = [];
        if (avisoModoDest) avisos.push(avisoModoDest);
        if (puladosSemEnd.length) avisos.push(`ignorado(s): ${puladosSemEnd.join(', ')}`);
        return {
            ok: true,
            destinatario: nomesDest.filter(Boolean).join(', '),
            modelo: modelo.titulo,
            quantidade: expedientes.length,
            aviso: avisos.length ? avisos.join(' | ') : undefined,
            urlConferencia: `${location.origin}/pjekz/processo/${idProc}/comunicacoesprocessuais/minutas`,
        };
    }

    // ── Hidratação do bloco "Elaboração de ato agrupado" em /comunicacoesprocessuais/minutas ──
    const _ATO_AGRUPADO_TTL_MS = 6 * 60 * 60 * 1000; // 6 horas
    let _vigiaAtoAgrupado = null;

    function _limparAtosAgrupadosExpirados() {
        try {
            const agora = Date.now();
            const prefix = 'pjeactions_ato_agrupado_';
            for (let i = localStorage.length - 1; i >= 0; i--) {
                const k = localStorage.key(i);
                if (!k || !k.startsWith(prefix)) continue;
                try {
                    const obj = JSON.parse(localStorage.getItem(k) || 'null');
                    if (!obj || !obj.ts || (agora - obj.ts) > _ATO_AGRUPADO_TTL_MS) {
                        localStorage.removeItem(k);
                    }
                } catch (_) {
                    localStorage.removeItem(k);
                }
            }
        } catch (_) {}
    }

    function _rascunhoDoAto(idProc, ato) {
        const doc = Object.assign({}, ato.documento || {});
        delete doc.id;
        delete doc.version;
        const tpId = ato.tipoPrazo && (ato.tipoPrazo.id || ato.tipoPrazo.codigo);
        return {
            ts: Date.now(),
            idProc: String(idProc),
            codigoTipoExpediente: (ato.tipoExpediente && ato.tipoExpediente.codigo) || 'I',
            codigoTipoPrazo: String(tpId || 'D').toUpperCase(),
            prazoDiasUteis: ato.prazoDiasUteis,
            tipoDocumento: ato.tipoDocumento,
            documento: doc,
            documentoMinuta: ato.documentoMinuta,
        };
    }

    function _salvarRascunhoAto(idProc, ato) {
        if (!ato || !ato.documentoMinuta) return false;
        try {
            _limparAtosAgrupadosExpirados();
            localStorage.setItem(`pjeactions_ato_agrupado_${idProc}`, JSON.stringify(_rascunhoDoAto(idProc, ato)));
            return true;
        } catch (_) {
            return false;
        }
    }

    async function _minutasDoProcesso(idProc) {
        const r = await pjeFetch('/pje-comum-api/api/comunicacoesprocessuais/minutas/', {
            params: { idProcesso: idProc, temporario: 'true', origemExpedientes: ['PEC_MENU', 'NOTIFICACAO_EXPRESSA'] },
        });
        return Array.isArray(r.data) ? r.data : [];
    }

    async function _estruturaDocumentoPadrao(idProc) {
        try {
            const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/minuta/P/parametros`);
            const p = r.data || {};
            return (p.estruturasDocumento || []).find(e => e.padraoFuncionalidade) || (p.estruturasDocumento || [])[0] || null;
        } catch (_) {
            return null;
        }
    }

    // Reconstrói o ato agrupado a partir das minutas individuais já gravadas no PJe
    // (cobre comunicações criadas por qualquer caminho: +PJe/Python, DOM manual ou API).
    const _MINUTA_RECENTE_MS = 12 * 60 * 60 * 1000; // 12 horas
    async function _rascunhoDeMinuta(idProc, minutas) {
        const comMinuta = (minutas || []).filter(m =>
            m && m.documentoMinuta && Array.isArray(m.documentoMinuta.topicos) &&
            m.documentoMinuta.topicos.some(t => (t.conteudo || '').replace(/<[^>]*>/g, '').trim().length > 0)
        ).filter(m => {
            // Só reconstrói para minutas recém-criadas: abrir processo antigo não deve
            // reidratar um ato agrupado de outro dia sem intenção.
            const t = Date.parse((m.documentoProcessualPDF || {}).criadoEm || '');
            return !isNaN(t) && (Date.now() - t) <= _MINUTA_RECENTE_MS;
        });
        if (!comMinuta.length) return null;
        comMinuta.sort((a, b) =>
            Number((b.documentoProcessualPDF || {}).id || b.id || 0) - Number((a.documentoProcessualPDF || {}).id || a.id || 0)
        );
        const m = comMinuta[0];
        const pdf = m.documentoProcessualPDF || {};
        const epp = m.expedienteParteProcessual || {};
        const te = ((m.expedienteMateria || {}).expedienteMeioExpedicao || {}).tipoExpediente || {};
        const td = m.tipoDocumento || {};
        const codPrazo = String(epp.codigoTipoPrazo || 'D').toUpperCase();
        const est = await _estruturaDocumentoPadrao(idProc);
        const doc = {
            idProcesso: Number(idProc),
            tipoArquivo: pdf.tipoArquivo || 'HTML',
            sigiloso: Boolean(pdf.sigiloso),
            anexos: [],
            responder: true,
            numComentariosNaoLidos: 0,
            idTipoDocumento: Number(td.id || pdf.idTipoDocumento),
            idTipo: Number(td.id || pdf.idTipo),
            codigoTipoDocumento: td.codigoDocumento || pdf.codigoTipoDocumento,
            tipo: td.nomeTipoProcessoDocumento || pdf.tipo,
            titulo: pdf.titulo || td.nomeTipoProcessoDocumento || 'Expediente',
        };
        if (est) doc.estruturaDocumento = est;
        const docMin = { topicos: JSON.parse(JSON.stringify(m.documentoMinuta.topicos || [])) };
        if (m.documentoMinuta.conteudoCabecalho) docMin.conteudoCabecalho = m.documentoMinuta.conteudoCabecalho;
        return {
            ts: Date.now(),
            idProc: String(idProc),
            codigoTipoExpediente: te.codigo || 'I',
            codigoTipoPrazo: codPrazo,
            prazoDiasUteis: codPrazo === 'S' ? undefined : (epp.prazoLegal || undefined),
            tipoDocumento: td,
            documento: doc,
            documentoMinuta: docMin,
        };
    }

    function _acharCompAtoAgrupado() {
        const el = document.querySelector('pje-pec-ato-agrupado');
        if (!el || !el.__ngContext__) return null;
        for (const item of el.__ngContext__) {
            if (item && typeof item === 'object' && item.atoAgrupado && item.pecViewService) {
                return { el, comp: item };
            }
        }
        return null;
    }

    function _compAtoAgrupadoPronto(info) {
        const aa = info && info.comp && info.comp.atoAgrupado;
        return Boolean(aa && aa.ato &&
            Array.isArray(aa.tiposExpedienteAtoAgrupado) && aa.tiposExpedienteAtoAgrupado.length &&
            Array.isArray(aa.tiposPrazoAtoAgrupado) && aa.tiposPrazoAtoAgrupado.length);
    }

    function _instalarHooksAtoAgrupado(info, idProc, chave) {
        const comp = info && info.comp;
        if (!comp) return;
        const svc = comp.pecViewService;
        // Qualquer ato confeccionado (manual, +PJe/Python ou DOM) vira rascunho reaproveitável
        if (svc && !svc.__pjeActionsConfirmarHooked && typeof svc.confirmarAtoAgrupado === 'function') {
            const origConfirmar = svc.confirmarAtoAgrupado.bind(svc);
            svc.confirmarAtoAgrupado = function (atoAgrupado) {
                try {
                    const ato = atoAgrupado && atoAgrupado.ato;
                    const ctor = (ato && ato.constructor) || {};
                    const ELABORADO = ctor.ELABORADO !== undefined ? ctor.ELABORADO : 2;
                    if (ato && ato.situacao === ELABORADO && ato.documentoMinuta &&
                        Array.isArray(ato.documentoMinuta.topicos) && ato.documentoMinuta.topicos.length) {
                        _salvarRascunhoAto(idProc, ato);
                    }
                } catch (_) {}
                return origConfirmar(atoAgrupado);
            };
            svc.__pjeActionsConfirmarHooked = true;
        }
        // Lixeira do bloco também descarta o rascunho salvo
        if (!comp.__pjeActionsLimparHooked && typeof comp.limparExcluirAtoAgrupado === 'function') {
            const origLimpar = comp.limparExcluirAtoAgrupado.bind(comp);
            comp.limparExcluirAtoAgrupado = function (...args) {
                try { localStorage.removeItem(chave); } catch (_) {}
                _pararVigiaAto();
                return origLimpar(...args);
            };
            comp.__pjeActionsLimparHooked = true;
        }
    }

    function _aplicarAtoAgrupado(info, salvo) {
        const comp = info.comp;
        const ato = comp.atoAgrupado.ato;
        const ctor = ato.constructor || {};
        const PENDENTE = ctor.PENDENTE !== undefined ? ctor.PENDENTE : 1;
        const ELABORADO = ctor.ELABORADO !== undefined ? ctor.ELABORADO : 2;

        // Não sobrescreve se o usuário já confeccionou manualmente um ato agrupado nesta aba
        if (ato.situacao !== undefined && ato.situacao !== PENDENTE) {
            return { ok: true, jaConfeccionado: true };
        }

        const te = comp.atoAgrupado.tiposExpedienteAtoAgrupado.find(
            t => String(t.codigo || '').toUpperCase() === String(salvo.codigoTipoExpediente || 'I').toUpperCase()
        ) || comp.atoAgrupado.tiposExpedienteAtoAgrupado[0];

        const tp = comp.atoAgrupado.tiposPrazoAtoAgrupado.find(
            t => String(t.id || '').toUpperCase() === String(salvo.codigoTipoPrazo || 'D').toUpperCase()
        ) || comp.atoAgrupado.tiposPrazoAtoAgrupado[0];

        ato.tipoExpediente = te;
        ato.tipoPrazo = tp;
        if (salvo.codigoTipoPrazo !== 'S' && salvo.prazoDiasUteis !== undefined && salvo.prazoDiasUteis !== null) {
            ato.prazoDiasUteis = Number(salvo.prazoDiasUteis);
        } else {
            ato.prazoDiasUteis = undefined;
        }
        ato.tipoDocumento = Object.assign({}, salvo.tipoDocumento);
        ato.situacao = ELABORADO;
        ato.documento = Object.assign({}, salvo.documento);
        delete ato.documento.id;
        delete ato.documento.version;
        ato.documentoMinuta = JSON.parse(JSON.stringify(salvo.documentoMinuta));
        ato.anexosPdf = [];

        comp.pecViewService.confirmarAtoAgrupado(comp.atoAgrupado);

        // Dispara ChangeDetection do Angular dentro da Zone.js (sem abrir dropdown/modal)
        try {
            const targetEv = info.el.querySelector('mat-select, mat-radio-group, input') || info.el;
            targetEv.dispatchEvent(new FocusEvent('blur', { bubbles: true }));
            window.dispatchEvent(new Event('resize'));
        } catch (_) {}

        return { ok: true, hidratado: true, titulo: salvo.documento && salvo.documento.titulo };
    }

    function _pararVigiaAto() {
        if (_vigiaAtoAgrupado) {
            clearInterval(_vigiaAtoAgrupado);
            _vigiaAtoAgrupado = null;
        }
    }

    // Vigia: reaplica o rascunho se o componente montar/remontar depois (SPA, abas, F5 lento),
    // sem nunca sobrescrever um ato que o usuário já confeccionou ou limpou.
    function _iniciarVigiaAtoAgrupado(idProc, chave) {
        _pararVigiaAto();
        const inicio = Date.now();
        _vigiaAtoAgrupado = setInterval(() => {
            if (Date.now() - inicio > 120000) return _pararVigiaAto();
            let salvo = null;
            try { salvo = JSON.parse(localStorage.getItem(chave) || 'null'); } catch (_) { salvo = null; }
            if (!salvo || !salvo.documentoMinuta) return _pararVigiaAto();
            const info = _acharCompAtoAgrupado();
            if (!info || !_compAtoAgrupadoPronto(info)) return;
            _instalarHooksAtoAgrupado(info, idProc, chave);
            const ato = info.comp.atoAgrupado.ato;
            const ctor = (ato && ato.constructor) || {};
            const PENDENTE = ctor.PENDENTE !== undefined ? ctor.PENDENTE : 1;
            if (!ato || (ato.situacao !== undefined && ato.situacao !== PENDENTE)) return _pararVigiaAto();
            const res = _aplicarAtoAgrupado(info, salvo);
            if (res.hidratado || res.jaConfeccionado) _pararVigiaAto();
        }, 700);
    }

    async function hidratarAtoAgrupadoPec(idProcArg) {
        const idProc = String(idProcArg || getIdProcesso() || '').trim();
        if (!idProc) return { ok: false, motivo: 'sem_id_processo' };
        const chave = `pjeactions_ato_agrupado_${idProc}`;
        let salvo = null;
        try {
            salvo = JSON.parse(localStorage.getItem(chave) || 'null');
        } catch (_) {
            salvo = null;
        }
        if (salvo && (!salvo.documentoMinuta || !salvo.ts || (Date.now() - salvo.ts) > _ATO_AGRUPADO_TTL_MS)) {
            try { localStorage.removeItem(chave); } catch (_) {}
            salvo = null;
        }

        // Minutas individuais são a fonte da verdade: sem elas o rascunho não deve ressuscitar
        // um ato agrupado cujos expedientes já foram excluídos pela lixeira.
        const minutas = await _minutasDoProcesso(idProc).catch(() => []);
        if (!minutas.length) {
            try { localStorage.removeItem(chave); } catch (_) {}
            return { ok: false, motivo: 'sem_minutas' };
        }

        if (!salvo) {
            salvo = await _rascunhoDeMinuta(idProc, minutas);
            if (!salvo) return { ok: false, motivo: 'sem_rascunho' };
            try { localStorage.setItem(chave, JSON.stringify(salvo)); } catch (_) {}
        }

        // Aguarda componente <pje-pec-ato-agrupado> montar e carregar listas de tipos da API do PJe
        let info = null;
        for (let tent = 0; tent < 100; tent++) {
            info = _acharCompAtoAgrupado();
            if (_compAtoAgrupadoPronto(info)) break;
            info = null;
            await new Promise(r => setTimeout(r, 200));
        }

        if (!info) {
            _iniciarVigiaAtoAgrupado(idProc, chave);
            return { ok: false, motivo: 'componente_indisponivel' };
        }

        _instalarHooksAtoAgrupado(info, idProc, chave);
        const res = _aplicarAtoAgrupado(info, salvo);
        if (res.hidratado) _iniciarVigiaAtoAgrupado(idProc, chave);
        return res;
    }

    // ── Limpeza de rascunhos da timeline (órfãos ou vinculados) ──────────────
    function _limparRascunhosLocais(idProc) {
        let removidos = 0;
        try {
            const prefix = 'pjeactions_ato_agrupado_';
            for (let i = localStorage.length - 1; i >= 0; i--) {
                const k = localStorage.key(i);
                if (!k || !k.startsWith(prefix)) continue;
                if (idProc && k !== `${prefix}${idProc}`) continue;
                localStorage.removeItem(k);
                removidos++;
            }
        } catch (_) {}
        _pararVigiaAto();
        return removidos;
    }

    async function _timelineRascunhos(idProc) {
        const tl = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/timeline`, {
            params: { somenteDocumentosAssinados: 'false', buscarMovimentos: 'false', buscarDocumentos: 'true' },
        })).data || [];
        return tl.filter(x => x && x.id && !x.idSignatario && !x.data);
    }

    async function limparRascunhosTimeline(idProcArg) {
        const idProc = String(idProcArg || getIdProcesso() || '').trim();
        if (!idProc) throw new Error('Processo não identificado');

        const removidos = [];
        const falhas = [];
        const jaRemovidos = new Set();

        // 1) Minutas do PEC pelo caminho oficial da lixeira (DELETE /comunicacoesprocessuais/{id}) em lotes de 3
        let minutas = [];
        try { minutas = await _minutasDoProcesso(idProc); } catch (_) { minutas = []; }
        for (let i = 0; i < minutas.length; i += 3) {
            const lote = minutas.slice(i, i + 3);
            await Promise.all(lote.map(async m => {
                const docId = (m.documentoProcessualPDF || {}).id;
                try {
                    await pjeFetch(`/pje-comum-api/api/comunicacoesprocessuais/${m.id}`, { method: 'DELETE' });
                    jaRemovidos.add(String(m.id));
                    if (docId) jaRemovidos.add(String(docId));
                    removidos.push({ id: m.id, origem: 'minuta', titulo: (m.documentoProcessualPDF || {}).titulo || '' });
                } catch (e) {
                    falhas.push({ id: m.id, origem: 'minuta', erro: e.message || String(e) });
                }
            }));
        }

        // 2) Documentos não assinados da timeline (órfãos ou vinculados a expediente) em lotes de 3
        let rascunhos = [];
        try {
            rascunhos = (await _timelineRascunhos(idProc)).filter(x => !jaRemovidos.has(String(x.id)));
        } catch (e) {
            falhas.push({ id: '-', origem: 'timeline', erro: e.message || String(e) });
        }
        for (let i = 0; i < rascunhos.length; i += 3) {
            const lote = rascunhos.slice(i, i + 3);
            await Promise.all(lote.map(async r => {
                try {
                    await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/id/${r.id}`, { method: 'DELETE' });
                    removidos.push({ id: r.id, origem: 'timeline', titulo: r.titulo || '' });
                } catch (e) {
                    falhas.push({ id: r.id, origem: 'timeline', erro: e.message || String(e) });
                }
            }));
        }

        // 3) Rascunhos locais (ato agrupado salvo no navegador)
        const rascunhosLocais = _limparRascunhosLocais(idProc);

        // 4) Confere o que sobrou na timeline
        let restantes = [];
        try {
            restantes = (await _timelineRascunhos(idProc)).map(x => ({ id: x.id, titulo: x.titulo || '' }));
        } catch (_) {}

        return {
            ok: falhas.length === 0 && restantes.length === 0,
            removidos: removidos.length,
            rascunhosLocais,
            detalhes: removidos,
            falhas,
            restantes,
        };
    }

    // ── Refresh Parcial do DOM (sem F5) ───────────────────────────
    function _acharCompAngular(seletor, nomeMetodo) {
        const el = document.querySelector(seletor);
        if (!el || !el.__ngContext__) return null;
        for (const item of el.__ngContext__) {
            if (item && typeof item === 'object' && typeof item[nomeMetodo] === 'function') {
                return item;
            }
        }
        return null;
    }

    async function atualizarDomParcial(escopos, idProc) {
        const set = new Set(Array.isArray(escopos) ? escopos : [escopos]);
        const feitos = [];

        if (set.has('gigsAtividades')) {
            try {
                const c = _acharCompAngular('pje-gigs-lista-atividades', 'carregarAtividades');
                if (c) { c.carregarAtividades(); feitos.push('gigsAtividades'); }
            } catch (_) {}
        }

        if (set.has('gigsComentarios')) {
            try {
                const c = _acharCompAngular('pje-gigs-comentarios-lista', 'carregarComentarios');
                if (c) { c.carregarComentarios(); feitos.push('gigsComentarios'); }
            } catch (_) {}
        }

        if (set.has('timeline')) {
            try {
                if (typeof _tlCache !== 'undefined' && _tlCache && typeof _tlCache.delete === 'function' && idProc) {
                    _tlCache.delete(String(idProc));
                }
            } catch (_) {}
            try {
                const btnTl =
                    document.querySelector('button[aria-label*="Recarregar linha do tempo" i]') ||
                    document.querySelector('button[mattooltip*="Recarregar linha do tempo" i]') ||
                    document.querySelector('button[title*="Recarregar linha do tempo" i]');
                if (btnTl) {
                    btnTl.click();
                    feitos.push('timeline');
                }
            } catch (_) {}
        }

        if (set.has('tarefa') || set.has('cabecalho')) {
            try {
                const cDet = _acharCompAngular('pje-timeline', 'atualizarDados');
                if (cDet) { cDet.atualizarDados(); feitos.push('cabecalho'); }
            } catch (_) {}
            if (idProc) {
                try {
                    const t = await obterTarefaAtual(idProc);
                    if (t && t.nomeTarefa) {
                        const btnTarefa = document.querySelector('button[mattooltip="Abre a tarefa do processo"], button[aria-label^="Abre a tarefa" i]');
                        if (btnTarefa) {
                            const span = btnTarefa.querySelector('.mat-button-wrapper') || btnTarefa;
                            if (span.textContent.trim() !== t.nomeTarefa) {
                                span.textContent = t.nomeTarefa;
                            }
                            btnTarefa.setAttribute('aria-label', `Abre a tarefa ${t.nomeTarefa} do processo `);
                            feitos.push(`tarefa:${t.nomeTarefa}`);
                        }
                    }
                } catch (_) {}
            }
        }

        return feitos;
    }

    // ── 6. VARIADOS (API / Utilitários) ───────────────────────────
    async function executarVariados(nome, idProc) {
        const n = _norm(nome);
        if (n.includes('atualizar timeline')) {
            const feitos = await atualizarDomParcial(['timeline'], idProc);
            return { ok: true, acao: 'Atualizar Timeline', feitos };
        }
        if (n.includes('atualizar pagina')) {
            const feitos = await atualizarDomParcial(['timeline', 'gigsAtividades', 'gigsComentarios', 'tarefa'], idProc);
            if (!feitos.length) setTimeout(() => window.location.reload(), 300);
            return { ok: true, acao: 'Atualizar Parcial', feitos };
        }
        if (n.includes('fechar pagina')) {
            setTimeout(() => window.close(), 300);
            return { ok: true, acao: 'Fechar Página' };
        }
        if (n.includes('excluir partes') || n.includes('retificar excluir partes')) {
            if (!window.PjeRetificarAutuacao) throw new Error('Módulo Retificar Autuação indisponível.');
            return window.PjeRetificarAutuacao.abrirModalExcluirPartes(idProc);
        }
        if (n.includes('incluir pf') || n.includes('incluir pessoa fisica') || n.includes('retificar incluir pf')) {
            if (!window.PjeRetificarAutuacao) throw new Error('Módulo Retificar Autuação indisponível.');
            return window.PjeRetificarAutuacao.abrirModalIncluirPF(idProc);
        }
        if (n.includes('incluir pj') || n.includes('incluir pessoa juridica') || n.includes('retificar incluir pj')) {
            if (!window.PjeRetificarAutuacao) throw new Error('Módulo Retificar Autuação indisponível.');
            return window.PjeRetificarAutuacao.abrirModalIncluirPJ(idProc);
        }
        if (n.includes('incluir uniao') || n.includes('uniao (inss)') || n.includes('retificar incluir uniao')) {
            if (!window.PjeRetificarAutuacao) throw new Error('Módulo Retificar Autuação indisponível.');
            return window.PjeRetificarAutuacao.incluirUniaoInss(idProc);
        }
        if (n.includes('incluir mpt') || n.includes('retificar incluir mpt')) {
            if (!window.PjeRetificarAutuacao) throw new Error('Módulo Retificar Autuação indisponível.');
            return window.PjeRetificarAutuacao.incluirMptTerceiro(idProc);
        }
        if (n.includes('guardar dados') || n.includes('guardar partes') || n.includes('guardardados')) {
            const proc = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`)).data || {};
            const partes = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`)).data || {};
            const fmtPolo = (lista) => (Array.isArray(lista) ? lista : []).map(p => ({
                nome: p.nome || '',
                documento: p.documento || p.cpf || p.cnpj || '',
                tipo: p.tipo || '',
                email: p.email || '',
                representantes: (p.representantes || []).map(r => ({
                    nome: r.nome || '',
                    oab: r.numeroOab || '',
                    cpf: r.cpf || r.documento || '',
                    email: r.email || '',
                })),
            }));
            const resumo = {
                idProcesso: Number(idProc),
                numero: proc.numero || '',
                classe: proc.classeJudicial || '',
                valorDaCausa: proc.valorDaCausa,
                juizoDigital: Boolean(proc.juizoDigital),
                ATIVO: fmtPolo(partes.ATIVO),
                PASSIVO: fmtPolo(partes.PASSIVO),
                TERCEIROS: fmtPolo(partes.TERCEIROS),
                capturadoEm: new Date().toISOString(),
            };
            try {
                localStorage.setItem('pjeactions_dados_partes', JSON.stringify(resumo));
                localStorage.setItem('pjeplus_dados_processo', JSON.stringify(resumo));
            } catch (_) {}
            const linhas = [
                `Processo: ${resumo.numero} (ID ${idProc})`,
                `Classe: ${resumo.classe} | 100% Digital: ${resumo.juizoDigital ? 'Sim' : 'Não'}`,
                '',
                'POLO ATIVO:',
                ...resumo.ATIVO.map(p => `- ${p.nome} (${p.documento || 'sem doc'})` +
                    (p.representantes.length ? ` | Adv: ${p.representantes.map(r => `${r.nome} ${r.oab}`).join(', ')}` : '')),
                '',
                'POLO PASSIVO:',
                ...resumo.PASSIVO.map(p => `- ${p.nome} (${p.documento || 'sem doc'})` +
                    (p.representantes.length ? ` | Adv: ${p.representantes.map(r => `${r.nome} ${r.oab}`).join(', ')}` : '')),
            ];
            try {
                if (navigator.clipboard && navigator.clipboard.writeText) {
                    await navigator.clipboard.writeText(linhas.join('\n'));
                }
            } catch (_) {}
            return {
                ok: true,
                acao: 'Guardar Partes',
                aviso: `${resumo.ATIVO.length} ativo(s), ${resumo.PASSIVO.length} passivo(s) — salvo e copiado`,
                dados: resumo,
            };
        }
        if (n.includes('juizo 100 digital') || n.includes('100% digital') || n.includes('100 digital')) {
            const proc = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`)).data;
            if (!proc || !proc.id) throw new Error('Processo não encontrado na API');
            const somenteAtivar = n.includes(' on') || n.includes('ativar');
            const novoValor = somenteAtivar ? true : !Boolean(proc.juizoDigital);
            if (Boolean(proc.juizoDigital) === novoValor) {
                return { ok: true, acao: '100% Digital', aviso: `Já está ${novoValor ? 'ATIVO' : 'INATIVO'}` };
            }
            const payload = Object.assign({}, proc, { juizoDigital: novoValor });
            if (payload.processoJT) payload.processoJT = Object.assign({}, payload.processoJT, { idProcesso: payload.id });
            await pjeFetch(`/pje-comum-api/api/processos/${proc.id}?alteracaoParcial=true`, {
                method: 'PUT',
                body: payload,
            });
            await atualizarDomParcial(['cabecalho', 'timeline'], idProc);
            return { ok: true, acao: '100% Digital', aviso: novoValor ? 'Ativado via API' : 'Desativado via API' };
        }
        if (n.includes('abrir pjecalc') || n.includes('abrircalculos') || n.includes('abrir pje-calc')) {
            const proc = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`)).data || {};
            if (proc.numero && navigator.clipboard && navigator.clipboard.writeText) {
                try { await navigator.clipboard.writeText(proc.numero); } catch (_) {}
            }
            window.open(`${location.origin}/pjecalc/pages/principal.jsf`, '_blank');
            return { ok: true, acao: 'Abrir PJe-Calc', aviso: proc.numero ? `CNJ ${proc.numero} copiado` : 'Aba aberta' };
        }
        if (n.includes('atualizacao rapida') || n.includes('atualização rápida')) {
            const btnAr = document.getElementById('botao-atualizacao-rapida');
            if (btnAr) {
                btnAr.click();
                return { ok: true, acao: 'Atualização Rápida', aviso: 'Disparada via módulo Atualização Rápida' };
            }
            const proc = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`)).data || {};
            if (proc.numero && navigator.clipboard && navigator.clipboard.writeText) {
                try { await navigator.clipboard.writeText(proc.numero); } catch (_) {}
            }
            window.open(`${location.origin}/pjecalc/pages/principal.jsf`, '_blank');
            return { ok: true, acao: 'Atualização Rápida', aviso: 'PJe-Calc aberto (CNJ copiado)' };
        }
        if (n.includes('excluir bndt')) {
            const regs = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/debitostrabalhistas`)).data || [];
            if (!Array.isArray(regs) || !regs.length) {
                return { ok: true, acao: 'Excluir BNDT', aviso: 'Nenhum registro ativo no BNDT.' };
            }
            let excluidos = 0;
            for (const r of regs) {
                const idDeb = r.id || r.idDebitoTrabalhista;
                const idParte = r.idParte || (r.parte && r.parte.id);
                try {
                    if (idDeb) {
                        await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/debitostrabalhistas/${idDeb}`, { method: 'DELETE' });
                        excluidos++;
                        continue;
                    }
                } catch (_) {}
                if (idParte) {
                    await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes/${idParte}/debitostrabalhistas`, {
                        method: 'POST',
                        body: { idSituacao: 3 },
                    });
                    excluidos++;
                }
            }
            await atualizarDomParcial(['cabecalho'], idProc);
            return { ok: true, acao: 'Excluir BNDT', aviso: `${excluidos} registro(s) excluído(s)` };
        }
        if (n.includes('abrir bndt')) {
            window.open(`${location.origin}/pjekz/processo/${idProc}/bndt`, '_blank');
            return { ok: true, acao: 'Abrir BNDT' };
        }
        if (n.includes('incluir bndt')) {
            const adimp = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/debitostrabalhistas/adimplentes`, { params: { polo: 'PASSIVO' } })).data || [];
            if (!adimp.length) return { ok: true, aviso: 'Nenhuma parte adimplente no polo passivo.' };
            for (const p of adimp) {
                const idP = p.id || p.idParte;
                if (idP) {
                    await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes/${idP}/debitostrabalhistas`, {
                        method: 'POST',
                        body: { idSituacao: 1 },
                    });
                }
            }
            return { ok: true, incluidas: adimp.length };
        }
        if (n.includes('remover sigilo')) {
            const tl = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/timeline`, {
                params: { buscarDocumentos: 'true', buscarMovimentos: 'false', somenteDocumentosAssinados: 'false' },
            })).data || [];
            const docSig = tl.find(d => d && d.id && (d.sigiloso || d.documentoSigiloso)) || tl[0];
            if (!docSig || !docSig.id) return { ok: true, acao: 'Remover Sigilo', aviso: 'Nenhum documento na timeline.' };
            await removerSigilo(idProc, [docSig.id]);
            await atualizarDomParcial(['timeline'], idProc);
            return { ok: true, acao: 'Remover Sigilo', idDoc: docSig.id, aviso: `Sigilo removido do doc ${docSig.id}` };
        }
        if (n.includes('cancelar conclusao')) {
            const base = `/pje-comum-api/api/processos/id/${idProc}`;
            let tarefa = await obterTarefaAtual(idProc);
            if (!tarefa) throw new Error('Tarefa atual não encontrada');
            const etapas = [];
            for (let hop = 0; hop < 3 && Number(tarefa.idTarefa) !== 500; hop++) {
                const idT = Number(tarefa.idTarefa);
                const rTr = await pjeFetch(`${base}/tarefas/${idT}/transicoes`);
                const trs = (Array.isArray(rTr.data) ? rTr.data : []).filter(t => t && t.transicaoDisponivel !== false);
                const nomeDe = t => (typeof t === 'string' ? t : (t.nomeTransicaoDestino || t.nome || ''));
                const alvo = trs.find(t => _norm(nomeDe(t)) === 'analise')
                    || trs.find(t => /cancelar|retornar|devolver|analise/.test(_norm(nomeDe(t))));
                if (!alvo) throw new Error(`Sem transição de retorno a partir de "${tarefa.nomeTarefa}"`);
                const dest = nomeDe(alvo);
                await pjeFetch(`${base}/tarefas/${idT}/`, { method: 'PUT', body: { idProcesso: Number(idProc) } }).catch(() => {});
                await pjeFetch(`${base}/tarefas/${idT}/transicoes`, {
                    method: 'POST',
                    body: { idProcesso: Number(idProc), idTarefaOrigem: idT, nomeTransicaoDestino: dest },
                });
                etapas.push({ de: tarefa.nomeTarefa, para: dest });
                tarefa = await obterTarefaAtual(idProc);
                if (!tarefa) break;
            }
            await atualizarDomParcial(['tarefa'], idProc);
            return { ok: true, acao: 'Cancelar Conclusão', etapas, tarefaAtual: tarefa ? tarefa.nomeTarefa : '' };
        }
        if (n.includes('encerrar sobrestamento')) {
            const base = `/pje-comum-api/api/processos/id/${idProc}`;
            const tarefa = await obterTarefaAtual(idProc);
            if (!tarefa || Number(tarefa.idTarefa) !== 333) {
                return { ok: true, acao: 'Encerrar Sobrestamento', aviso: `Processo não está sobrestado (tarefa: ${tarefa ? tarefa.nomeTarefa : '-'})` };
            }
            await pjeFetch(`${base}/tarefas/333/`, { method: 'PUT', body: { idProcesso: Number(idProc) } }).catch(() => {});
            await pjeFetch(`${base}/sobrestamentos/tarefa/333/`, { method: 'POST', body: {} });
            const chk = await _verificarMovimentoReativadoPosFimsob(idProc);
            const escopos = chk && chk.gigsCriado ? ['tarefa', 'timeline', 'gigsAtividades'] : ['tarefa', 'timeline'];
            await atualizarDomParcial(escopos, idProc);
            const aviso = chk && chk.gigsCriado
                ? 'Sobrestamento encerrado → Análise (500) | Movimento "Reativado o processo" ausente — GIGS criado'
                : 'Sobrestamento encerrado → Análise (500)';
            return { ok: true, acao: 'Encerrar Sobrestamento', aviso };
        }
        if (n.includes('limpar gigs silas')) {
            const hojeLocal = new Date();
            const hojeIso = `${hojeLocal.getFullYear()}-${String(hojeLocal.getMonth() + 1).padStart(2, '0')}-${String(hojeLocal.getDate()).padStart(2, '0')}`;

            const [respRes, atvsRes, comsRes, etsRes] = await Promise.all([
                pjeFetch(`/pje-comum-api/api/processos/usuariosresponsaveis/processo/${idProc}`).catch(() => ({ data: null })),
                pjeFetch(`/pje-gigs-api/api/atividade/processo/${idProc}`).catch(() => ({ data: [] })),
                pjeFetch(`/pje-gigs-api/api/comentario/processo/${idProc}`).catch(() => ({ data: [] })),
                pjeFetch(`/pje-etiquetas-api/api/processos/${idProc}/etiquetas`).catch(() => ({ data: [] })),
            ]);

            // 1) Limpar responsável do processo (se houver)
            let respLimpo = false;
            const respAtual = respRes && respRes.data;
            const respLista = Array.isArray(respAtual)
                ? respAtual.filter(Boolean)
                : (respAtual && typeof respAtual === 'object' && (respAtual.id || respAtual.idUsuario || respAtual.usuario) ? [respAtual] : []);
            const limparRespProm = (async () => {
                if (!respLista.length) return;
                const idsResp = respLista.map(r => r.id).filter(Boolean);
                const payloads = [
                    respLista,
                    idsResp.length ? idsResp : null,
                    { idProcesso: Number(idProc) },
                    [Number(idProc)],
                ].filter(Boolean);
                for (const body of payloads) {
                    try {
                        await pjeFetch('/pje-comum-api/api/processos/usuariosresponsaveis', { method: 'PATCH', body });
                        respLimpo = true;
                        break;
                    } catch (_) {}
                }
            })();

            // 2) Atividades GIGS (mesma regra do bookmarklet GIGS_CLEANUP)
            const atvs = Array.isArray(atvsRes.data) ? atvsRes.data : [];
            const atvsAlvo = atvs.filter(a => {
                if (!a || !a.id) return false;
                const desc = String(a.descricao || a.observacao || '').trim();
                if (!desc) return false;
                const dl = desc.toLowerCase();
                const isXs1 = dl.includes('xs1');
                const dp = String(a.dataPrazo || '').slice(0, 10);
                const isSemPrazo = !dp;
                const st = _norm(a.statusAtividade || '');
                const isVencida = !isSemPrazo && (st.includes('vencid') || dp < hojeIso);
                const isVerde = !isSemPrazo && !isVencida;
                if (isVerde && !isXs1) return false;
                const hasXsOrSilas = dl.includes('xs') || dl.includes('silas');
                const hasDomE = desc.includes('Dom.E');
                return isXs1 || (isVencida && hasXsOrSilas) || (isSemPrazo && (hasXsOrSilas || hasDomE));
            });

            // 3) Comentários GIGS (xs, silas, [com)
            const coms = Array.isArray(comsRes.data) ? comsRes.data : [];
            const comsAlvo = coms.filter(c => {
                if (!c || !c.id) return false;
                const txt = String(c.descricao || c.observacao || '').trim().toLowerCase();
                return txt.includes('xs') || txt.includes('silas') || txt.includes('[com');
            });

            // 4) Chips Domicílio Eletrônico
            const ets = Array.isArray(etsRes.data) ? etsRes.data : [];
            const etsAlvo = ets.filter(e => {
                const nm = _norm((e && (e.nome || e.nomeEtiqueta || (e.etiqueta && e.etiqueta.nome))) || '');
                return nm.includes('domicil') && nm.includes('eletr');
            });

            let removedAtiv = 0, removedComent = 0, removedChips = 0;
            await Promise.all([
                limparRespProm,
                ...atvsAlvo.map(a =>
                    pjeFetch(`/pje-gigs-api/api/atividade/${a.id}`, { method: 'DELETE' })
                        .then(() => { removedAtiv++; })
                        .catch(() => {})
                ),
                ...comsAlvo.map(c =>
                    pjeFetch(`/pje-gigs-api/api/comentario/${c.id}`, { method: 'DELETE' })
                        .then(() => { removedComent++; })
                        .catch(() => {})
                ),
                ...etsAlvo.map(e => {
                    const idEt = e.id || e.idEtiqueta || (e.etiqueta && e.etiqueta.id);
                    if (!idEt) return Promise.resolve();
                    return pjeFetch(`/pje-etiquetas-api/api/processos/${idProc}/etiquetas/${idEt}`, { method: 'DELETE' })
                        .then(() => { removedChips++; })
                        .catch(() => {});
                }),
            ]);

            await atualizarDomParcial(['gigsAtividades', 'gigsComentarios', 'cabecalho'], idProc);
            const partesAviso = [
                `GIGS: ${removedAtiv}`,
                `Coment: ${removedComent}`,
                `Chips DOM: ${removedChips}`,
            ];
            if (respLista.length) partesAviso.unshift(`Resp: ${respLimpo ? 'limpo' : 'falhou'}`);
            return {
                ok: true,
                acao: 'Limpar Gigs Silas',
                respLimpo,
                removedAtiv,
                removedComent,
                removedChips,
                aviso: partesAviso.join(' · '),
            };
        }
        if (n.includes('limpar gigs vencidos') || n.includes('excluir gigs vencidos')) {
            const atvs = (await pjeFetch(`/pje-gigs-api/api/atividade/processo/${idProc}`)).data || [];
            const hojeIso = new Date().toISOString().slice(0, 10);
            const vencidas = (Array.isArray(atvs) ? atvs : []).filter(a => {
                if (!a || !a.id) return false;
                const st = _norm(a.statusAtividade || '');
                const dp = String(a.dataPrazo || '').slice(0, 10);
                return st.includes('vencid') || (dp && dp <= hojeIso);
            });
            let removidas = 0;
            for (const a of vencidas) {
                try {
                    await pjeFetch(`/pje-gigs-api/api/atividade/${a.id}`, { method: 'DELETE' });
                    removidas++;
                } catch (_) {}
            }
            await atualizarDomParcial(['gigsAtividades'], idProc);
            return { ok: true, acao: 'Limpar GIGS Vencidos', removidas, aviso: `${removidas} atividade(s) vencida(s) excluída(s)` };
        }
        if (n.includes('remover chip prazo') || n.includes('limpar chip prazo')) {
            const ets = (await pjeFetch(`/pje-etiquetas-api/api/processos/${idProc}/etiquetas`)).data || [];
            const lista = Array.isArray(ets) ? ets : [];
            const alvos = lista.filter(e => {
                const nm = _norm((e && (e.nome || e.nomeEtiqueta || (e.etiqueta && e.etiqueta.nome))) || '');
                return nm.includes('prazo vencido');
            });
            let removidas = 0;
            for (const e of alvos) {
                const idEt = e.id || e.idEtiqueta || (e.etiqueta && e.etiqueta.id);
                if (!idEt) continue;
                try {
                    await pjeFetch(`/pje-etiquetas-api/api/processos/${idProc}/etiquetas/${idEt}`, { method: 'DELETE' });
                    removidas++;
                } catch (_) {}
            }
            await atualizarDomParcial(['cabecalho'], idProc);
            return {
                ok: true,
                acao: 'Remover Chip Prazo',
                removidas,
                totalEtiquetas: lista.length,
                aviso: removidas ? `${removidas} chip(s) "Prazo vencido" removido(s)` : `Nenhum chip "Prazo vencido" (${lista.length} etiqueta(s) no processo)`,
            };
        }
        if (n.includes('argos poupa') || n.includes('reaproveitamento argos')) {
            const partes = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`)).data || {};
            const passivo = Array.isArray(partes.PASSIVO) ? partes.PASSIVO : [];
            const docs = Array.from(new Set(passivo.map(p => String(p.documento || p.cpf || p.cnpj || '').replace(/\D/g, '')).filter(Boolean)));
            if (!docs.length) {
                return { ok: true, acao: 'Argos Poupa', total: 0, aviso: 'Polo passivo sem CPF/CNPJ para consulta Argos.' };
            }
            const qs = new URLSearchParams();
            qs.set('pesquisarProcessos', 'true');
            qs.set('pesquisasRealizadasNaLocalizacaoUsuarioLogado', 'false');
            for (const d of docs) qs.append('pesquisaRapidaMultiplaTarefas', d);
            for (const cid of [2, 3, 4]) qs.append('convenio', String(cid));
            qs.set('pagina', '1');
            qs.set('tamanhoPagina', '50');
            const headersArgos = { Accept: 'application/json' };
            const tk = _xsrf();
            if (tk) headersArgos['X-XSRF-TOKEN'] = tk;
            const resp = await fetch(`${window.location.origin}/pje-argos-api/api/consulta-tarefas-reaproveitaveis?${qs.toString()}`, {
                method: 'GET',
                credentials: 'include',
                headers: headersArgos,
            });
            if (!resp.ok) {
                throw new Error(`Argos retornou HTTP ${resp.status}`);
            }
            const data = await resp.json().catch(() => ({}));
            const total = Number(data.totalRegistros || 0);
            const itens = Array.isArray(data.resultado) ? data.resultado : [];
            const convenios = Array.from(new Set(itens.map(x => x.tipoTarefa || x.tipotarefa || x.nomeTarefa || '').filter(Boolean)));
            return {
                ok: true,
                acao: 'Argos Poupa',
                docsConsultados: docs.length,
                total,
                convenios,
                aviso: total ? `${total} tarefa(s) reaproveitável(is) (${convenios.slice(0, 4).join(', ')})` : 'Nenhuma tarefa reaproveitável (RENAJUD/INFOJUD/ARISP).',
            };
        }
        if (n.includes('fechar prazos abertos') || n.includes('fechar expedientes')) {
            const exps = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/expedientes`, {
                params: { pagina: 1, tamanhoPagina: 50, instancia: 1 },
            })).data || [];
            const lista = Array.isArray(exps) ? exps : (exps.resultado || exps.content || []);
            const abertos = lista.filter(e => e && e.id && !e.fechado && !e.dataFechamento && String(e.situacao || '').toUpperCase() !== 'FECHADO');
            if (!abertos.length) {
                return { ok: true, acao: 'Fechar Prazos Abertos', fechados: 0, aviso: 'Nenhum expediente em aberto.' };
            }
            const ids = abertos.map(e => Number(e.id));
            await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/expedientes/fechamentos`, {
                method: 'PATCH',
                body: ids,
            });
            await atualizarDomParcial(['timeline', 'tarefa'], idProc);
            return { ok: true, acao: 'Fechar Prazos Abertos', fechados: ids.length, ids, aviso: `${ids.length} expediente(s) fechado(s) via API` };
        }
        if (n.includes('aplicar sigilo')) {
            const tl = (await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/timeline`, { params: { buscarDocumentos: 'true', buscarMovimentos: 'false' } })).data || [];
            const doc = tl[0];
            if (!doc || !doc.id) throw new Error('Nenhum documento na timeline');
            await aplicarSigilo(idProc, [doc.id]);
            await atribuirVisibilidadePolo(idProc, [doc.id], 'ATIVO');
            return { ok: true, idDoc: doc.id };
        }
        return { ok: true, aviso: `Variado "${nome}" ainda não migrado.` };
    }

    function _todosItensComTipo(fullCfg) {
        const saida = [];
        if (fullCfg && Array.isArray(fullCfg.grupos)) {
            for (const g of fullCfg.grupos) {
                for (const it of (g.itens || [])) {
                    if (!it) continue;
                    const tipo = _norm(it.acaoTipo || g.id || 'despacho');
                    saida.push({
                        categoria: tipo,
                        grupoId: _norm(g.id),
                        grupoNome: _norm(g.nome),
                        legacyKey: _norm(g.legacyKey || ''),
                        cfg: it,
                    });
                }
            }
            return saida;
        }
        const mapaLeg = [
            ['anexar', 'aaAnexar'],
            ['autogigs', 'aaAutogigs'],
            ['despacho', 'aaDespacho'],
            ['comunicacao', 'aaComunicacao'],
            ['movimento', 'aaMovimento'],
            ['ferramentas', 'aaFerramentas'],
            ['variados', 'aaVariados'],
        ];
        for (const [cat, key] of mapaLeg) {
            for (const it of ((fullCfg && fullCfg[key]) || [])) {
                if (it) saida.push({ categoria: cat, grupoId: cat, grupoNome: cat, legacyKey: _norm(key), cfg: it });
            }
        }
        return saida;
    }

    // ── Orquestrador de Vínculos (Pipeline automático) ────────────
    function _acharAcaoNoCatalogo(fullCfg, tipoVinculo, nomeBotao) {
        const t = _norm(tipoVinculo);
        const alvo = _norm(nomeBotao);
        if (t.includes('variado') || t.includes('atualizar pagina') || t.includes('fechar pagina')) {
            return { categoria: 'variados', cfg: { nm_botao: nomeBotao, acaoTipo: 'variados' } };
        }
        const todos = _todosItensComTipo(fullCfg);
        const tipoCanon = {
            anexar: 'anexar',
            autogigs: 'autogigs',
            gigs: 'autogigs',
            despacho: 'despacho',
            comunicacao: 'comunicacao',
            pec: 'comunicacao',
            movimento: 'movimento',
            ferramentas: 'ferramentas',
        }[t] || t;

        const hitPref = todos.find(e =>
            _norm(e.cfg.nm_botao) === alvo &&
            (e.categoria === tipoCanon || e.grupoNome === t || e.grupoId === t)
        );
        if (hitPref) return { categoria: hitPref.categoria, cfg: hitPref.cfg };

        const hitGlobal = todos.find(e => _norm(e.cfg.nm_botao) === alvo);
        return hitGlobal ? { categoria: hitGlobal.categoria, cfg: hitGlobal.cfg } : null;
    }

    async function executarAcao(categoria, cfg, idProc) {
        const tipo = _norm((cfg && cfg.acaoTipo) || categoria);
        if (tipo === 'anexar') return executarAnexar(cfg, idProc);
        if (tipo === 'despacho') return executarDespacho(cfg, idProc);
        if (tipo === 'autogigs' || tipo === 'gigs') return executarGigs(cfg, idProc);
        if (tipo === 'comunicacao' || tipo === 'pec') return executarComunicacao(cfg, idProc);
        if (tipo === 'movimento') return executarMovimento(cfg, idProc);
        if (tipo === 'variados' || tipo === 'ferramentas' || tipo === 'outros') return executarVariados(cfg.id || cfg.nm_botao, idProc);
        throw new Error(`Tipo de ação desconhecido: ${tipo}`);
    }

    async function executarComVinculos(categoria, cfg, fullCfg, onStep) {
        const idProc = getIdProcesso();
        if (!idProc) throw new Error('Abra um processo (/detalhe) para executar ações.');

        const tipoInicial = _norm((cfg && cfg.acaoTipo) || categoria);
        // Monta fila: ação principal + vínculos (sem loops)
        const fila = [{ categoria: tipoInicial, cfg }];
        const visitados = new Set([`${tipoInicial}|${_norm(cfg.nm_botao)}`]);
        let cursor = 0;
        while (cursor < fila.length && fila.length < 10) {
            const atual = fila[cursor++];
            const vincStr = atual.cfg && atual.cfg.vinculo;
            if (!vincStr || _norm(vincStr) === 'nenhum') continue;
            for (const parte of String(vincStr).split(',')) {
                const p = parte.trim();
                if (!p || _norm(p) === 'nenhum') continue;
                const [tipoV, nomeV] = p.split('|').map(x => (x || '').trim());
                if (!tipoV || !nomeV) continue;
                const found = _acharAcaoNoCatalogo(fullCfg, tipoV, nomeV);
                if (!found) continue;
                const key = `${found.categoria}|${_norm(found.cfg.nm_botao)}`;
                if (visitados.has(key)) continue;
                visitados.add(key);
                fila.push(found);
            }
        }

        // Agrupa a fila em ondas paralelas seguras:
        // - `autogigs` (exceto lembrete DOM) roda em paralelo com qualquer outra ação API;
        // - `anexar`, `comunicacao` e o par `{despacho, movimento}` (que altera tarefa jBPM)
        //   podem rodar em paralelo entre si (1 por recurso em cada onda);
        // - `variados`, `ferramentas` e `lembrete` formam barreira sequencial.
        const ondas = [];
        let ondaAtual = [];
        let recursosNaOnda = new Set();
        const _recursoDe = (passo) => {
            const tp = _norm((passo.cfg && passo.cfg.acaoTipo) || passo.categoria);
            if (tp === 'autogigs') {
                const ehLembreteDom = _norm(passo.cfg && passo.cfg.tipo) === 'lembrete'
                    && passo.cfg && passo.cfg.salvar !== undefined && !_sim(passo.cfg.salvar);
                return ehLembreteDom ? 'barreira' : 'gigs';
            }
            if (tp === 'anexar') return 'anexar';
            if (tp === 'comunicacao') return 'comunicacao';
            if (tp === 'despacho' || tp === 'movimento') return 'jbpm';
            return 'barreira';
        };
        for (let i = 0; i < fila.length; i++) {
            const passo = fila[i];
            const rec = _recursoDe(passo);
            if (rec === 'barreira') {
                if (ondaAtual.length) {
                    ondas.push(ondaAtual);
                    ondaAtual = [];
                    recursosNaOnda = new Set();
                }
                ondas.push([{ idx: i, passo }]);
                continue;
            }
            // Movimento após comunicação/despacho na mesma onda pode alterar a tarefa antes da conclusão
            const tpPasso = _norm((passo.cfg && passo.cfg.acaoTipo) || passo.categoria);
            const conflitaJbpm = (rec === 'jbpm' && recursosNaOnda.has('jbpm'))
                || (tpPasso === 'movimento' && recursosNaOnda.has('comunicacao'));
            const conflitaRec = (rec !== 'gigs' && recursosNaOnda.has(rec)) || conflitaJbpm;
            if (conflitaRec) {
                ondas.push(ondaAtual);
                ondaAtual = [];
                recursosNaOnda = new Set();
            }
            ondaAtual.push({ idx: i, passo });
            recursosNaOnda.add(rec);
        }
        if (ondaAtual.length) ondas.push(ondaAtual);

        const resultados = new Array(fila.length);
        const escoposRefresh = new Set();
        let temFecharPagina = false;
        let jaAtualizouTudo = false;
        let urlConferenciaFinal = null;
        let tipoConferenciaFinal = null;

        for (const onda of ondas) {
            await Promise.all(onda.map(async ({ idx, passo }) => {
                const tipoPasso = _norm((passo.cfg && passo.cfg.acaoTipo) || passo.categoria);
                const t0 = performance.now();
                if (onStep) onStep({ fase: 'inicio', idx: idx + 1, total: fila.length, passo });
                const res = await executarAcao(tipoPasso, passo.cfg, idProc);
                const ms = Math.round(performance.now() - t0);
                resultados[idx] = { passo, res, ms };
                if (onStep) onStep({ fase: 'ok', idx: idx + 1, total: fila.length, passo, res, ms });
            }));

            for (const { idx, passo } of onda) {
                const tipoPasso = _norm((passo.cfg && passo.cfg.acaoTipo) || passo.categoria);
                const res = resultados[idx] && resultados[idx].res;
                if (res && res.urlConferencia) {
                    urlConferenciaFinal = res.urlConferencia;
                    tipoConferenciaFinal = tipoPasso;
                } else if (tipoPasso === 'movimento' && tipoConferenciaFinal === 'despacho') {
                    urlConferenciaFinal = null;
                    tipoConferenciaFinal = null;
                }

                if (tipoPasso === 'anexar' || tipoPasso === 'comunicacao') {
                    escoposRefresh.add('timeline');
                } else if (tipoPasso === 'despacho') {
                    escoposRefresh.add('timeline');
                    escoposRefresh.add('tarefa');
                } else if (tipoPasso === 'movimento') {
                    escoposRefresh.add('tarefa');
                } else if (tipoPasso === 'autogigs') {
                    const tGigs = _norm(passo.cfg && passo.cfg.tipo);
                    if (tGigs === 'comentario') escoposRefresh.add('gigsComentarios');
                    else if (tGigs === 'lembrete') {
                        if (!passo.cfg || passo.cfg.salvar === undefined || _sim(passo.cfg.salvar)) {
                            escoposRefresh.add('cabecalho');
                        }
                    } else {
                        escoposRefresh.add('gigsAtividades');
                    }
                } else if (tipoPasso === 'variados' || tipoPasso === 'ferramentas') {
                    const nVar = _norm(passo.cfg && (passo.cfg.id || passo.cfg.nm_botao));
                    if (nVar.includes('fechar pagina')) temFecharPagina = true;
                    else if (nVar.includes('atualizar pagina')) jaAtualizouTudo = true;
                    else if (nVar.includes('aplicar sigilo')) escoposRefresh.add('timeline');
                    else if (nVar.includes('incluir bndt') || nVar.includes('excluir bndt')) escoposRefresh.add('cabecalho');
                }
            }
        }

        if (!temFecharPagina && !jaAtualizouTudo && escoposRefresh.size > 0) {
            await atualizarDomParcial([...escoposRefresh], idProc);
        }
        if (!temFecharPagina && urlConferenciaFinal) {
            const escoposRetorno = escoposRefresh.size > 0 ? [...escoposRefresh] : ['timeline'];
            if (!escoposRetorno.includes('timeline')) escoposRetorno.push('timeline');
            let jaAtualizouRetorno = false;
            const onVoltarAba = () => {
                if (jaAtualizouRetorno) return;
                if (document.visibilityState && document.visibilityState !== 'visible') return;
                jaAtualizouRetorno = true;
                window.removeEventListener('focus', onVoltarAba);
                document.removeEventListener('visibilitychange', onVoltarAba);
                setTimeout(() => { atualizarDomParcial(escoposRetorno, idProc).catch(() => {}); }, 350);
            };
            // Arma a atualização para quando o usuário voltar à aba do processo após conferir/assinar
            setTimeout(() => {
                window.addEventListener('focus', onVoltarAba);
                document.addEventListener('visibilitychange', onVoltarAba);
            }, 600);
            try {
                window.open(urlConferenciaFinal, '_blank');
            } catch (_) {}
        }
        return resultados;
    }

    const _MAPA_ICONE_CATEGORIA = {
        concluso: { categoria: 'despacho', key: 'aaDespacho' },
        despacho: { categoria: 'despacho', key: 'aaDespacho' },
        movimentar: { categoria: 'movimento', key: 'aaMovimento' },
        movimento: { categoria: 'movimento', key: 'aaMovimento' },
        gigs: { categoria: 'autogigs', key: 'aaAutogigs' },
        autogigs: { categoria: 'autogigs', key: 'aaAutogigs' },
        lembretes: { categoria: 'autogigs', key: 'aaAutogigs' },
        anexar: { categoria: 'anexar', key: 'aaAnexar' },
        anexardocumentos: { categoria: 'anexar', key: 'aaAnexar' },
        intimacao: { categoria: 'comunicacao', key: 'aaComunicacao' },
        intimacaoeexpediente: { categoria: 'comunicacao', key: 'aaComunicacao' },
        comunicacao: { categoria: 'comunicacao', key: 'aaComunicacao' },
        pec: { categoria: 'comunicacao', key: 'aaComunicacao' },
        variados: { categoria: 'variados', key: 'aaVariados' },
        outros: { categoria: 'variados', key: 'aaVariados' },
        ferramentas: { categoria: 'ferramentas', key: 'aaFerramentas' },
        guardar: { categoria: 'ferramentas', key: 'aaFerramentas' },
        guardardados: { categoria: 'ferramentas', key: 'aaFerramentas' },
        bndt: { categoria: 'ferramentas', key: 'aaFerramentas' },
        calculos: { categoria: 'ferramentas', key: 'aaFerramentas' },
        abrircalculos: { categoria: 'ferramentas', key: 'aaFerramentas' },
        retificar: { categoria: 'ferramentas', key: 'aaFerramentas' },
        retificarautuacao: { categoria: 'ferramentas', key: 'aaFerramentas' },
    };

    /**
     * Gancho público para integração direta (ex.: PJeTools / atalhos.js) sem cliques DOM.
     * Aceita alias de ícone do +PJe ("concluso", "movimentar", "gigs", "anexar", "intimacao")
     * ou categoria do PJeActions, e o nome do botão ("ag pz-", "Meios", "Siscon", etc.).
     * Retorna { ok, viaApi, categoria, item, resultados } ou { ok: false, naoEncontrada: true }.
     */
    async function executarPorNome(iconeOuCategoria, nomeAcao, opcoes = {}) {
        const cfgMgr = window.PjeActionsConfig;
        if (!cfgMgr || typeof cfgMgr.load !== 'function') {
            return { ok: false, naoEncontrada: true, erro: 'PjeActionsConfig indisponível' };
        }
        const fullCfg = cfgMgr.load();
        const icNorm = _norm(String(iconeOuCategoria || '').replace(/^#maisPJe_bt_detalhes_/i, '').replace(/^#/, ''));
        const alvoNorm = _norm(nomeAcao);
        if (!alvoNorm) {
            return { ok: false, naoEncontrada: true, erro: 'Nome de ação vazio' };
        }

        const mapa = _MAPA_ICONE_CATEGORIA[icNorm];
        const todos = _todosItensComTipo(fullCfg);
        const preferenciais = mapa
            ? todos.filter(e => e.categoria === mapa.categoria || e.grupoId === mapa.categoria || e.grupoNome === icNorm)
            : todos;
        const pools = (preferenciais.length && preferenciais.length < todos.length)
            ? [preferenciais, todos]
            : [todos];

        let encontrado = null;
        // 1º passe: casamento exato normalizado; 2º passe: contém (priorizando categoria do ícone, depois global)
        for (const pool of pools) {
            for (const criterio of [
                it => _norm(it.nm_botao) === alvoNorm,
                it => _norm(it.nm_botao).includes(alvoNorm) || alvoNorm.includes(_norm(it.nm_botao)),
            ]) {
                const hit = pool.find(e => e.cfg && e.cfg.nm_botao && criterio(e.cfg));
                if (hit) {
                    encontrado = { categoria: hit.categoria, item: hit.cfg };
                    break;
                }
            }
            if (encontrado) break;
        }

        if (!encontrado) {
            return { ok: false, naoEncontrada: true, erro: `Ação "${nomeAcao}" não encontrada em PJeActions` };
        }

        const toastFn = (!opcoes.silencioso && window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function')
            ? window.PjeActionsUI.mostrarToast
            : null;
        const logPassos = [];

        if (toastFn) toastFn(`⚡ [API] Executando ${encontrado.item.nm_botao}...`, '#1d4ed8', 0);
        try {
            const resultados = await executarComVinculos(encontrado.categoria, encontrado.item, fullCfg, ev => {
                if (!toastFn) return;
                if (ev.fase === 'inicio') {
                    toastFn(`⚡ [${ev.idx}/${ev.total}] ${ev.passo.categoria}: ${ev.passo.cfg.nm_botao}...`, '#1d4ed8', 0);
                } else if (ev.fase === 'ok') {
                    const extra = ev.res && ev.res.aviso ? ` (${ev.res.aviso})` : '';
                    logPassos.push(`[${ev.idx}/${ev.total}] ${ev.passo.cfg.nm_botao} ✓ ${(ev.ms / 1000).toFixed(2)}s${extra}`);
                }
            });
            if (toastFn) toastFn('✅ Concluído via API:\n' + logPassos.join('\n'), '#15803d', 4500);
            return { ok: true, viaApi: true, categoria: encontrado.categoria, item: encontrado.item, resultados };
        } catch (err) {
            if (toastFn) toastFn('❌ Erro API em ' + encontrado.item.nm_botao + ':\n' + err.message, '#b91c1c', 6000);
            return { ok: false, viaApi: true, erro: err.message, categoria: encontrado.categoria, item: encontrado.item };
        }
    }

    const _timelineCache = new Map();
    const _TIMELINE_TTL_MS = 30000;

    async function getTimelineCacheada(idProc, { forcar = false } = {}) {
        const key = String(idProc || getIdProcesso() || '');
        if (!key) throw new Error('ID do processo não encontrado');
        const agora = Date.now();
        const hit = _timelineCache.get(key);
        if (!forcar && hit && (agora - hit.ts) < _TIMELINE_TTL_MS) {
            return hit.data;
        }
        const r = await pjeFetch(`/pje-comum-api/api/processos/id/${key}/timeline`, {
            params: { somenteDocumentosAssinados: 'false', buscarMovimentos: 'false', buscarDocumentos: 'true' },
        });
        const data = Array.isArray(r.data) ? r.data : [];
        _timelineCache.set(key, { ts: agora, data });
        return data;
    }

    function invalidarCacheTimeline(idProc) {
        if (idProc) _timelineCache.delete(String(idProc));
        else _timelineCache.clear();
    }

    async function criarComentarioGigs(idProc, descricao, visibilidade = 0) {
        const pid = Number(idProc || getIdProcesso());
        if (!pid) throw new Error('idProcesso inválido para comentário GIGS');

        let tipoVis = 0;
        if (typeof visibilidade === 'number') {
            tipoVis = visibilidade;
        } else {
            const vNorm = _norm(visibilidade || 'local');
            if (vNorm === 'restrita' || vNorm === 'restrito' || vNorm === 'privado' || vNorm === 'privada' || vNorm === 'r' || vNorm === '1') {
                tipoVis = 1;
            } else if (vNorm === 'global' || vNorm === 'g' || vNorm === '2') {
                tipoVis = 2;
            } else {
                tipoVis = 0;
            }
        }

        const payload = {
            idProcesso: pid,
            descricao: String(descricao || '').slice(0, 3900),
            tipoVisibilidade: tipoVis,
        };
        try {
            const rp = await pjeFetch(`/pje-comum-api/api/processos/id/${pid}`);
            const dp = rp && rp.data;
            const idOj = dp && ((dp.orgaoJulgador && dp.orgaoJulgador.id) || dp.idOrgaoJulgador);
            if (idOj) payload.idOrgaoJulgador = Number(idOj);
        } catch (_) {}

        return pjeFetch('/pje-gigs-api/api/comentario', {
            method: 'POST',
            body: payload,
        });
    }

    async function listarDestinatariosProcesso(idProc) {
        const pid = idProc || getIdProcesso();
        if (!pid) throw new Error('ID do processo não identificado.');
        const polos = ['A', 'P', 'T'];
        const MAPA_CHAVE_POLO = { A: 'ATIVO', P: 'PASSIVO', T: 'TERCEIROS' };
        const resPolos = await Promise.all(
            polos.map(p =>
                pjeFetch(`/pje-comum-api/api/comunicacoesprocessuais/${pid}/destinatarios`, {
                    params: { pagina: 1, tamanhoPagina: 50, polos: p },
                }).then(r => ({ polo: p, data: r.data })).catch(() => ({ polo: p, data: {} }))
            )
        );
        const destLista = [];
        const vistos = new Set();
        for (const itemRes of resPolos) {
            const chaveP = MAPA_CHAVE_POLO[itemRes.polo] || 'PASSIVO';
            const listaP = (itemRes.data && itemRes.data[chaveP] && itemRes.data[chaveP].resultado) || [];
            for (const d of listaP) {
                const k = `${itemRes.polo}:${d.idPessoa || d.id || d.nome}`;
                if (vistos.has(k)) continue;
                vistos.add(k);
                destLista.push(Object.assign({ _poloOrigem: itemRes.polo }, d));
            }
        }
        return destLista;
    }

    // ── Camada API: etiquetas (chips), post-its, expedientes, partes, audiências ──
    // Espelha PjeApiClient (Fix/variaveis.py): etiquetas_processo / remover_etiqueta / postits / criar_postit /
    // expedientes_processo / partes / documento_por_id / data_proxima_audiencia / buscar_processos_conhecimento_dom.
    function _dadosLista(d) {
        if (Array.isArray(d)) return d;
        if (d && typeof d === 'object') {
            for (const k of ['resultado', 'content']) if (Array.isArray(d[k])) return d[k];
        }
        return [];
    }

    function _nomeEtiqueta(e) {
        return String((e && (e.nome || e.nomeEtiqueta || (e.etiqueta && e.etiqueta.nome))) || '');
    }

    function _idEtiqueta(e) {
        return (e && (e.id || e.idEtiqueta || (e.etiqueta && e.etiqueta.id))) || null;
    }

    async function listarEtiquetasProcesso(idProc) {
        const r = await pjeFetch(`/pje-etiquetas-api/api/processos/${idProc}/etiquetas`);
        return _dadosLista(r.data);
    }

    // nomesAlvo: lista de nomes (comparação sem acento/caixa, por igualdade). Retorna { removidas:[nomes], falhas:[nomes] }.
    async function removerEtiquetasPorNome(idProc, nomesAlvo) {
        const alvos = new Set((nomesAlvo || []).map(_norm));
        const lista = await listarEtiquetasProcesso(idProc);
        const removidas = [];
        const falhas = [];
        for (const e of lista) {
            const nm = _nomeEtiqueta(e);
            const idEt = _idEtiqueta(e);
            if (!idEt || !alvos.has(_norm(nm))) continue;
            try {
                await pjeFetch(`/pje-etiquetas-api/api/processos/${idProc}/etiquetas/${idEt}`, { method: 'DELETE' });
                removidas.push(nm);
            } catch (_) {
                falhas.push(nm);
            }
        }
        return { removidas, falhas, total: lista.length };
    }

    async function listarPostits(idProc) {
        const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/postits/`);
        return _dadosLista(r.data);
    }

    // POST no mesmo recurso do GET (/postits). Corpo espelha o GET: titulo, textoPostit, instancia, idOrgaoJulgador.
    async function criarPostit(idProc, titulo, textoPostit) {
        const pid = Number(idProc);
        let idOj = null;
        try {
            const rp = await pjeFetch(`/pje-comum-api/api/processos/id/${pid}`);
            const dp = rp && rp.data;
            idOj = dp && ((dp.orgaoJulgador && dp.orgaoJulgador.id) || dp.idOrgaoJulgador);
        } catch (_) {}
        const body = {
            processo: { id: pid },
            instancia: 1,
            titulo: String(titulo || '').slice(0, 100),
            textoPostit: String(textoPostit || '').slice(0, 200),
        };
        if (idOj) body.idOrgaoJulgador = Number(idOj);
        return pjeFetch(`/pje-comum-api/api/processos/id/${pid}/postits/`, { method: 'POST', body });
    }

    async function listarExpedientesProcesso(idProc, tamanhoPagina = 100) {
        const todos = [];
        for (let pagina = 1; pagina <= 50; pagina++) {
            let lista = [];
            try {
                const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/expedientes`, {
                    params: { pagina, tamanhoPagina, instancia: 1 },
                });
                lista = _dadosLista(r.data);
            } catch (_) { break; }
            todos.push(...lista);
            if (lista.length < tamanhoPagina) break;
        }
        return todos;
    }

    async function listarPartesProcesso(idProc) {
        const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/partes`);
        return r.data || {};
    }

    async function documentoPorId(idProc, idDoc) {
        if (!idDoc) return null;
        try {
            const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/documentos/id/${idDoc}`, {
                params: { incluirAssinatura: 'false', incluirAnexos: 'false', incluirMovimentos: 'false', incluirApreciacao: 'false' },
            });
            return r.data || null;
        } catch (_) { return null; }
    }

    async function proximaAudienciaIso(idProc) {
        try {
            const r = await pjeFetch(`/pje-comum-api/api/processos/id/${idProc}/audiencias`);
            for (const a of _dadosLista(r.data)) {
                if (!a || typeof a !== 'object') continue;
                const st = _norm(a.status || a.statusDescricao || a.situacao || '');
                if (st.includes('cancel')) continue;
                const v = a.dataInicio || a.dataHoraInicio;
                if (v) return String(v);
            }
        } catch (_) {}
        return null;
    }

    // Processos da fase Conhecimento que carregam algum dos chips (ids) informados. Mesmo critério de
    // PjeApiClient.buscar_processos_conhecimento_dom (chips 274/275/302 = DOM).
    async function buscarProcessosConhecimentoComChips(idsChip, { tamanhoPagina = 100, maxPaginas = 200 } = {}) {
        const alvo = new Set((idsChip || []).map(Number));
        const todos = [];
        for (let pagina = 1; pagina <= maxPaginas; pagina++) {
            const r = await pjeFetch('/pje-comum-api/api/agrupamentotarefas/processos/todos', {
                method: 'PATCH',
                body: {
                    pagina, tamanhoPagina, subCaixa: null, tipoAtividade: null, processos: null,
                    nomeConclusoMagistrado: null, usuarioResponsavel: null,
                    faseProcessualString: ['Conhecimento'], numeroProcesso: null,
                },
            });
            const lista = _dadosLista(r.data);
            todos.push(...lista);
            if (lista.length < tamanhoPagina) break;
        }
        const mapa = new Map();
        for (let i = 0; i < todos.length; i += 100) {
            const ids = todos.slice(i, i + 100).map(p => p.id).filter(Boolean);
            if (!ids.length) continue;
            try {
                const r = await pjeFetch('/pje-etiquetas-api/api/etiquetas/etiquetasprocessos', {
                    method: 'POST', body: { idsProcesso: ids },
                });
                for (const it of _dadosLista(r.data)) {
                    if (it && it.idProcesso != null) {
                        mapa.set(it.idProcesso, (it.etiquetas || []).map(e => Number(e.id)).filter(Boolean));
                    }
                }
            } catch (_) {}
        }
        return todos.filter(p => (mapa.get(p.id) || []).some(id => alvo.has(id)));
    }

    window.PjeActionsApi = {
        listarEtiquetasProcesso,
        removerEtiquetasPorNome,
        listarPostits,
        criarPostit,
        listarExpedientesProcesso,
        listarPartesProcesso,
        documentoPorId,
        proximaAudienciaIso,
        buscarProcessosConhecimentoComChips,
        getIdProcesso,
        getFaseProcesso,
        getTimelineCacheada,
        invalidarCacheTimeline,
        pjeFetch,
        criarComentarioGigs,
        buscarModelo,
        obterCorpoModelo,
        aplicarSigilo,
        removerSigilo,
        atribuirVisibilidadePolo,
        atualizarDomParcial,
        hidratarAtoAgrupadoPec,
        limparRascunhosTimeline,
        listarDestinatariosProcesso,
        resolverDestinatariosPorDocumento,
        executarAnexar,
        executarAcao,
        executarComVinculos,
        executarPorNome,
        parseComandosEspeciais,
    };
})();
