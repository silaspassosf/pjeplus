(function () {
    'use strict';
    const HCALC_DEBUG = false;
    const dbg = (...args) => { if (HCALC_DEBUG) console.log('[hcalc]', ...args); };
    const warn = (...args) => console.warn('[hcalc]', ...args);
    const err = (...args) => console.error('[hcalc]', ...args);

    // prep.js - Preparação pré-overlay para hcalc.js (API-only)
    // Sem DOM polling, sem clicks, sem sleep no fluxo principal.
    // Uso: const result = await window.executarPrep(partesData, peritosConhecimento);

    // ==========================================
    // UTILIDADES GERAIS
    // ==========================================

    function normalizeText(str) {
        return (str || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
    }

    // ==========================================
    // API HELPERS
    // ==========================================

    function _xsrf() {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith('xsrf-token='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }

    function _headers(accept) {
        const h = {
            'Accept': accept || 'application/json',
            'Content-Type': 'application/json',
            'X-Grau-Instancia': '1',
        };
        const x = _xsrf();
        if (x) h['X-XSRF-TOKEN'] = x;
        return h;
    }

    function _idProcesso() {
        const m = window.location.pathname.match(/\/processo\/(\d+)/) ||
            window.location.search.match(/processo=(\d+)/i);
        return m ? m[1] : null;
    }

    function _base(idProc) {
        return location.origin + '/pje-comum-api/api/processos/id/' + (idProc || _idProcesso());
    }

    // ISO "2024-11-17T..." -> "17/11/2024" (4 digitos de ano - obrigatorio para overlay)
    function _normData(s) {
        if (!s || typeof s !== 'string') return s;
        const m = s.match(/(\d{4})-(\d{2})-(\d{2})/);
        return m ? `${m[3]}/${m[2]}/${m[1]}` : s;
    }

    // Monta href sintetico usado pelo overlay para localizar itens na timeline
    function _montarHref(uid, idProc) {
        if (!uid) return null;
        try {
            return `${location.origin}/pjekz/processo/${idProc || _idProcesso() || ''}/detalhe?documentoId=${uid}`;
        } catch (e) { return null; }
    }

    function _normalize(str) {
        return (str || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
    }

    function _compactNormalize(str) {
        return _normalize((str || '').replace(/\s+/g, ' '));
    }

    function _windowAround(text, idx, before, after) {
        const b = before === undefined ? 120 : before;
        const a = after === undefined ? 120 : after;
        const start = Math.max(0, idx - b);
        const end = Math.min(text.length, idx + a);
        return text.slice(start, end);
    }

    function _cooccursInWindow(textNorm, termsA, termsB, windowSize) {
        const ws = windowSize === undefined ? 120 : windowSize;
        if (!textNorm) return false;
        for (const a of termsA) {
            const aNorm = _normalize(a);
            let idx = textNorm.indexOf(aNorm);
            while (idx !== -1) {
                const win = _windowAround(textNorm, idx, ws, ws);
                for (const b of termsB) {
                    if (win.includes(_normalize(b))) return true;
                }
                idx = textNorm.indexOf(aNorm, idx + aNorm.length);
            }
        }
        return false;
    }

    function _stripHtml(html) {
        const tmp = document.createElement('div');
        tmp.innerHTML = html;
        return (tmp.innerText || tmp.textContent || '').trim();
    }

    async function _get(url) {
        const resp = await fetch(url, {
            method: 'GET',
            credentials: 'include',
            headers: _headers(),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}: ${url}`);
        const txt = await resp.text();
        try { return JSON.parse(txt); } catch (_) { return txt; }
    }

    async function _getRaw(url) {
        const resp = await fetch(url, {
            method: 'GET',
            credentials: 'include',
            headers: _headers('*/*'),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}: ${url}`);
        const ct = resp.headers.get('content-type') || '';
        if (ct.includes('application/pdf') || ct.includes('octet-stream')) {
            return { tipo: 'pdf-buffer', conteudo: await resp.arrayBuffer(), contentType: ct };
        }
        const text = await resp.text();
        if (text.startsWith('%PDF')) {
            const enc = new TextEncoder();
            return { tipo: 'pdf-buffer', conteudo: enc.encode(text).buffer, contentType: ct };
        }
        if (ct.includes('application/json')) {
            try {
                const data = JSON.parse(text);
                const html = data.conteudo || data.conteudoHtml || data.html || data.conteudoBase64 || null;
                if (html) return { tipo: 'json-html', conteudo: html, raw: data, contentType: ct };
                return { tipo: 'json-raw', conteudo: text, raw: data, contentType: ct };
            } catch (_) { /* fall through */ }
        }
        return { tipo: 'html', conteudo: text, contentType: ct };
    }

    // ==========================================
    // E1 - PARTES
    // ==========================================

    function _shapePartes(dados) {
        const flatten = (partes, tipo) => (partes || []).map((p, idx) => ({
            nome: (p.nome || '').trim(),
            cpfcnpj: p.documento || '',
            tipo,
            ordem: `${idx + 1}a`,
            telefone: (() => {
                const pf = p.pessoaFisica;
                if (!pf) return '';
                return [
                    pf.dddCelular && pf.numeroCelular ? `(${pf.dddCelular}) ${pf.numeroCelular}` : '',
                    pf.dddResidencial && pf.numeroResidencial ? `(${pf.dddResidencial}) ${pf.numeroResidencial}` : '',
                ].filter(Boolean).join(' | ');
            })(),
            representantes: (p.representantes || []).map(r => ({
                nome: (r.nome || '').trim(),
                oab: r.numeroOab || '',
                tipo: r.tipo || '',
            })),
        }));
        return {
            ativo: flatten(dados.ATIVO, 'AUTOR'),
            passivo: flatten(dados.PASSIVO, 'REU'),
            outros: flatten(dados.TERCEIROS, 'TERCEIRO'),
        };
    }

    async function _fetchPartes(idProc) {
        const raw = await _get(_base(idProc) + '/partes');
        return _shapePartes(raw);
    }

    // Índice de advogados e partes:
    //   byId[idPessoa]   → [{ nomeParte, polo }]
    //   byNome[nomeNorm] → [{ nomeParte, polo }]
    // Um advogado pode representar múltiplas partes (ex: mesmo escritório para 2+ reclamadas)
    function _buildAdvogadoPartesMap(partesRaw) {
        const byId = {};
        const byNome = {};
        const ativo = [];
        const passivo = [];
        function addEntry(mapObj, key, nomeParte, polo) {
            if (!key) return;
            if (!mapObj[key]) mapObj[key] = [];
            const jaExiste = mapObj[key].some(function(e) { return e.nomeParte === nomeParte && e.polo === polo; });
            if (!jaExiste) mapObj[key].push({ nomeParte: nomeParte, polo: polo });
        }
        function registrar(lista, polo) {
            for (const parte of (lista || [])) {
                const nomeParte = (parte.nome || '').trim();
                if (!nomeParte) continue;
                if (polo === 'ATIVO') ativo.push({ nome: nomeParte });
                if (polo === 'PASSIVO') passivo.push({ nome: nomeParte });
                const idParte = parte.idPessoa || parte.id;
                addEntry(byId, idParte, nomeParte, polo);
                addEntry(byNome, _normalize(nomeParte), nomeParte, polo);
                for (const repr of (parte.representantes || [])) {
                    const id = repr.idPessoa || repr.id;
                    const nomeRep = _normalize(repr.nome || '');
                    addEntry(byId, id, nomeParte, polo);
                    addEntry(byNome, nomeRep, nomeParte, polo);
                }
            }
        }
        if (partesRaw) {
            registrar(partesRaw.ATIVO, 'ATIVO');
            registrar(partesRaw.PASSIVO, 'PASSIVO');
            registrar(partesRaw.TERCEIROS, 'TERCEIROS');
        }
        return { byId, byNome, ativo, passivo };
    }

    function _inferirPoloDasPartes(partesEncontradas) {
        if (!Array.isArray(partesEncontradas) || partesEncontradas.length === 0) return null;
        const temPassivo = partesEncontradas.some(function(p) { return p.polo === 'PASSIVO'; });
        const temAtivo = partesEncontradas.some(function(p) { return p.polo === 'ATIVO'; });
        if (temPassivo && !temAtivo) return 'PASSIVO';
        if (temAtivo && !temPassivo) return 'ATIVO';
        if (temPassivo) return 'PASSIVO';
        return partesEncontradas[0].polo || null;
    }

    // Resolve o responsável (polo + partes) de um recurso priorizando metadados da timeline:
    //   1. timeline._raw: idSignatario/idUsuario → advIndex.byId
    //   2. timeline._raw: nomeSignatario/nomeResponsavel → advIndex.byNome
    //   3. timeline._raw: tipoPolo / participacaoProcesso (ativo vs passivo)
    //   4. GET /documentos/id/{idDoc}: idPessoaInclusao / signatario / criador → advIndex
    //   5. Fallback: primeira página do PDF (somente se ainda indefinido ou PASSIVO com 2+ reclamadas)
    async function _resolverResponsavelRecurso(rec, advIndex, passivo, idProc) {
        const raw = (rec && rec._raw) ? rec._raw : {};
        const byId = (advIndex && advIndex.byId) ? advIndex.byId : {};
        const byNome = (advIndex && advIndex.byNome) ? advIndex.byNome : {};
        const ativoLista = (advIndex && advIndex.ativo) ? advIndex.ativo : [];

        // 1. idSignatario / idUsuario direto da timeline
        const idSig = raw.idSignatario || raw.idUsuario || null;
        if (idSig && byId[idSig]) {
            const partes = byId[idSig];
            return { partes, polo: _inferirPoloDasPartes(partes), metodo: 'timeline-idSignatario' };
        }

        // 2. nomeSignatario / nomeResponsavel direto da timeline (cobre 2º Grau onde idSignatario não vem)
        const nomesCandidatos = [raw.nomeSignatario, raw.nomeResponsavel, rec.nomeParte].filter(Boolean);
        for (const n of nomesCandidatos) {
            const norm = _normalize(n);
            if (norm && byNome[norm]) {
                const partes = byNome[norm];
                return { partes, polo: _inferirPoloDasPartes(partes), metodo: 'timeline-nomeSignatario' };
            }
        }

        // 3. tipoPolo / participacaoProcesso direto da timeline
        const tipoPoloNorm = _normalize(raw.tipoPolo || raw.polo || '');
        const partProcNorm = _normalize(raw.participacaoProcesso || '');
        const ehAtivoTimeline =
            tipoPoloNorm === 'ativo' ||
            (/\b(reclamante|autor|autora|exequente|requerente|impetrante)\b/.test(partProcNorm) &&
             !/\b(reclamad|reu|executad|requerid)\b/.test(partProcNorm));
        if (ehAtivoTimeline) {
            const partesAtivo = ativoLista.length > 0
                ? [{ nomeParte: ativoLista[0].nome, polo: 'ATIVO' }]
                : [];
            return { partes: partesAtivo, polo: 'ATIVO', metodo: 'timeline-tipoPolo' };
        }

        const ehPassivoTimeline =
            tipoPoloNorm === 'passivo' ||
            /\b(reclamad|reu|executad|requerid)\b/.test(partProcNorm);

        // 4. GET /documentos/id/{idDoc} → idPessoaInclusao / signatario / criador
        if (rec && rec.idDoc) {
            try {
                const meta = await _fetchDocMeta(rec.idDoc, idProc);
                if (meta) {
                    if (meta.idPessoaInclusao && byId[meta.idPessoaInclusao]) {
                        const partes = byId[meta.idPessoaInclusao];
                        return { partes, polo: _inferirPoloDasPartes(partes), metodo: 'docMeta-idPessoaInclusao' };
                    }
                    const metaNomes = [meta.signatario, meta.criador].filter(Boolean);
                    for (const mn of metaNomes) {
                        const norm = _normalize(mn);
                        if (norm && byNome[norm]) {
                            const partes = byNome[norm];
                            return { partes, polo: _inferirPoloDasPartes(partes), metodo: 'docMeta-signatario' };
                        }
                    }
                }
            } catch (e) {
                warn('[prep] docMeta falhou para idDoc=' + rec.idDoc + ':', e.message);
            }
        }

        // Se a timeline já confirmou PASSIVO e há só 1 reclamada, não precisa ler PDF
        if (ehPassivoTimeline && Array.isArray(passivo) && passivo.length === 1) {
            return {
                partes: [{ nomeParte: passivo[0].nome, polo: 'PASSIVO' }],
                polo: 'PASSIVO',
                metodo: 'timeline-tipoPolo-passivo-unico',
            };
        }

        // 5. Fallback: título × nomes das partes passivas
        var tituloNorm = _normalize((rec && rec.titulo) || '');
        var matchesTitulo = [];
        for (var p = 0; p < (passivo || []).length; p++) {
            var pNorm = _normalize(passivo[p].nome);
            var palavras = pNorm.split(/\s+/).filter(Boolean);
            if (palavras.length >= 2 &&
                tituloNorm.indexOf(palavras[0]) !== -1 &&
                tituloNorm.indexOf(palavras[palavras.length - 1]) !== -1) {
                matchesTitulo.push({ nomeParte: passivo[p].nome, polo: 'PASSIVO' });
            }
        }
        if (matchesTitulo.length > 0) {
            return { partes: matchesTitulo, polo: 'PASSIVO', metodo: 'titulo' };
        }

        // 6. Último fallback: primeira página do PDF (somente quando polo já é PASSIVO com 2+ reclamadas
        // ou quando todos os metadados da timeline/docMeta estavam ausentes)
        if (ehPassivoTimeline) {
            const resPdf = await _resolverPartePorConteudoRecurso(rec, passivo, idProc);
            if (resPdf) return { partes: resPdf.partes, polo: 'PASSIVO', metodo: resPdf.metodo };
            return { partes: [], polo: 'PASSIVO', metodo: 'timeline-tipoPolo-passivo' };
        }

        return null;
    }

    function _encontrarParteNoTexto(texto, passivo) {
        const textoNorm = _normalize(texto);
        if (!textoNorm) return null;

        let melhor = null;
        for (const parte of (passivo || [])) {
            const nomeNorm = _normalize(parte.nome);
            const tokens = nomeNorm.split(/\s+/).filter(function(token) {
                return token.length > 2 && !['da', 'das', 'de', 'do', 'dos', 'e'].includes(token);
            });
            if (!nomeNorm || tokens.length === 0) continue;

            if (textoNorm.includes(nomeNorm)) {
                return { partes: [{ nomeParte: parte.nome, polo: 'PASSIVO' }], metodo: 'conteudo-primeira-pagina', score: 1 };
            }

            const encontrados = tokens.filter(function(token) { return textoNorm.includes(token); });
            const score = encontrados.length / tokens.length;
            if (encontrados.length >= 2 && score >= 0.6 && (!melhor || score > melhor.score)) {
                melhor = {
                    partes: [{ nomeParte: parte.nome, polo: 'PASSIVO' }],
                    metodo: 'conteudo-primeira-pagina-similaridade',
                    score,
                };
            }
        }
        return melhor;
    }

    async function _resolverPartePorConteudoRecurso(rec, passivo, idProc) {
        if (!rec || !rec.idDoc || !passivo || passivo.length === 0) return null;
        try {
            const r = await _fetchDocPrimeiraPagina(rec.idDoc, idProc);
            const resolucao = _encontrarParteNoTexto(r.texto, passivo);
            if (resolucao) {
                dbg('[prep] Parte do recurso localizada na primeira página:', rec.idDoc, resolucao);
            } else {
                dbg('[prep] Nenhuma parte passiva localizada na primeira página:', rec.idDoc);
            }
            return resolucao;
        } catch (e) {
            warn('[prep] Falha ao ler primeira página do recurso idDoc=' + rec.idDoc + ':', e.message);
            return null;
        }
    }

    // ==========================================
    // E2 - TIMELINE
    // ==========================================

    function _TIMELINE_URL(idProc) {
        return _base(idProc) + '/timeline?' + new URLSearchParams({
            buscarMovimentos: 'false',
            buscarDocumentos: 'true',
            somenteDocumentosAssinados: 'false',
        });
    }

    async function _fetchTimeline(idProc) {
        return _get(_TIMELINE_URL(idProc));
    }

    // Classifica item da timeline sem tocar no DOM.
    function _classifyItem(item) {
        const tipoNorm = _normalize(item.tipo || '');
        const low = _normalize(
            (item.titulo || '') + ' ' +
            (item.nomeDocumento || '') + ' ' +
            (item.descricao || '') + ' ' +
            (item.tipo || '')
        );
        const ehNaoRecurso =
            /\b(decis[aã]o|despacho|certid[aã]o|intima[cç][aã]o|of[ií]cio|contrarraz[oõ]es|contra[\s-]*raz[oõ]es)\b/.test(tipoNorm) ||
            /\b(decis[aã]o|despacho|certid[aã]o|intima[cç][aã]o|contrarraz[oõ]es|contra[\s-]*raz[oõ]es)\b/.test(low);

        let categoria = 'outro';
        if (/senten[cç]a/.test(low)) categoria = 'sentenca';
        else if (/acord[aã]o/.test(low) && !/intima/.test(low)) categoria = 'acordao';
        else if (/despacho/.test(low) || (/decis[aã]o/.test(low) && /despacho/.test(low))) categoria = 'despacho';
        else if (!ehNaoRecurso && /recurso de revista/.test(low)) categoria = 'RR';
        else if (!ehNaoRecurso && /recurso[\s-]*adesivo/.test(low)) categoria = 'RA';
        else if (!ehNaoRecurso && /recurso ordin[aá]rio/.test(low)) categoria = 'RO';
        else if (/edital/.test(low)) categoria = 'edital';
        else if (/periciai.*aj.*jt|periciai.*aj|perito.*aj.*jt/.test(low)) categoria = 'hon_ajjt';

        return {
            categoria,
            uid: item.idUnicoDocumento || null,
            idDoc: item.id ? Number(item.id) : null,
            titulo: item.titulo || '',
            tipo: item.tipo || '',
            data: _normData(item.data || item.atualizadoEm || ''),
            polo: item.tipoPolo || item.polo || item.tipoItemTimeline || null,
            participacaoProcesso: item.participacaoProcesso || null,
            idSignatario: item.idSignatario || item.idUsuario || null,
            nomeSignatario: item.nomeSignatario || item.nomeResponsavel || null,
            nomeParte: item.nomeParte || item.nomeAutor || null,
            anexos: (item.anexos || []).map(function(a) {
                return {
                    uid: a.idUnicoDocumento || null,
                    idDoc: a.id ? Number(a.id) : null,
                    titulo: a.titulo || a.nomeDocumento || '',
                    data: _normData(a.data || a.atualizadoEm || ''),
                };
            }),
            _raw: item,
        };
    }

    // ==========================================
    // E3-E5 - CONTEUDO DE DOCUMENTO
    // ==========================================

    async function _fetchDocMeta(idDoc, idProc) {
        return _get(_base(idProc) + '/documentos/id/' + idDoc);
    }

    async function _fetchDocConteudo(idDoc, idProc) {
        const base = _base(idProc);
        const endpoints = [
            base + '/documentos/id/' + idDoc + '/conteudo',
            base + '/documentos/id/' + idDoc + '/html',
        ];
        let lastErr = null;
        for (const url of endpoints) {
            try {
                const r = await _getRaw(url);
                if (r.tipo === 'pdf-buffer') {
                    return { tipo: 'pdf', texto: null, buffer: r.conteudo, idDoc };
                }
                const texto = (r.tipo === 'json-html' || r.tipo === 'html') ? _stripHtml(r.conteudo) : (r.conteudo || '');
                if (texto.length >= 10) {
                    return { tipo: r.tipo, texto, html: r.conteudo, chars: texto.length, idDoc };
                }
            } catch (e) {
                lastErr = e;
                warn('[prep] endpoint falhou:', url, e.message);
            }
        }
        throw lastErr || new Error('Nenhum endpoint retornou conteudo para idDoc=' + idDoc);
    }

    async function _pdfToText(arrayBuffer, primeiraPagina) {
        let lib = window.pdfjsLib;
        if (!lib) {
            try {
                await new Promise(function(res, rej) {
                    const s = document.createElement('script');
                    s.src = location.origin + '/pjekz/assets/pdf/build/pdf.js';
                    s.onload = res; s.onerror = rej;
                    document.head.appendChild(s);
                });
                lib = window.pdfjsLib;
            } catch (_) { /* prosseguir para CDN */ }
        }
        if (!lib) {
            await new Promise(function(res, rej) {
                const s = document.createElement('script');
                s.src = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.min.js';
                s.onload = res; s.onerror = rej;
                document.head.appendChild(s);
            });
            lib = window.pdfjsLib;
        }
        if (!lib) throw new Error('pdf.js nao disponivel');
        // Worker sempre na MESMA versão da API (2.16.105). O worker do PJe
        // (/pjekz/assets/pdf/build/pdf.worker.js) é 2.9.359 → mismatch de versão.
        lib.GlobalWorkerOptions.workerSrc =
            'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.worker.min.js';
        const pdf = await lib.getDocument({ data: arrayBuffer }).promise;
        const pages = [];
        const paginaInicial = primeiraPagina ? 1 : 1;
        const paginaFinal = primeiraPagina ? 1 : pdf.numPages;
        for (let p = paginaInicial; p <= paginaFinal; p++) {
            const content = await (await pdf.getPage(p)).getTextContent();
            const linesMap = {};
            content.items.filter(function(it) { return it.str && it.str.trim(); }).forEach(function(it) {
                const y = Math.round(it.transform[5]);
                const k = Object.keys(linesMap).find(function(k) { return Math.abs(parseInt(k) - y) <= 4; }) || String(y);
                if (!linesMap[k]) linesMap[k] = [];
                linesMap[k].push({ str: it.str, x: Math.round(it.transform[4]) });
            });
            pages.push(
                Object.keys(linesMap).map(Number).sort(function(a, b) { return b - a; })
                    .map(function(y) { return linesMap[y].sort(function(a, b) { return a.x - b.x; }).map(function(it) { return it.str.trim(); }).filter(Boolean).join(' '); })
                    .join('\n')
            );
        }
        return pages.join('\n\n--- PAGINA ---\n\n').trim();
    }

    async function _fetchDocHtml(idDoc, idProc) {
        const r = await _fetchDocConteudo(idDoc, idProc);
        if (r.tipo === 'pdf' && r.buffer) {
            const texto = await _pdfToText(r.buffer);
            return { tipo: 'pdf-extraido', texto, chars: texto.length, idDoc };
        }
        return r;
    }

    async function _fetchDocPrimeiraPagina(idDoc, idProc) {
        const r = await _fetchDocConteudo(idDoc, idProc);
        if (r.tipo === 'pdf' && r.buffer) {
            const texto = await _pdfToText(r.buffer, true);
            return { tipo: 'pdf-extraido-primeira-pagina', texto, chars: texto.length, idDoc };
        }
        const texto = String(r.texto || '');
        const primeiraPagina = texto.split(/---\s*P[ÁA]GINA\s*---|page-break-before|page-break-after/i)[0].trim();
        return { ...r, texto: primeiraPagina, chars: primeiraPagina.length, idDoc };
    }

    function _escapeRegExp(str) {
        return String(str || '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    }

    function _compactSpaces(str) {
        return String(str || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();
    }

    function _ordemAliases(ordem) {
        const byWord = {
            1: ['1a', '1ª', 'primeira', 'primeiro'],
            2: ['2a', '2ª', 'segunda', 'segundo'],
            3: ['3a', '3ª', 'terceira', 'terceiro'],
            4: ['4a', '4ª', 'quarta', 'quarto'],
            5: ['5a', '5ª', 'quinta', 'quinto'],
            6: ['6a', '6ª', 'sexta', 'sexto'],
            7: ['7a', '7ª', 'setima', 'sétima', 'setimo', 'sétimo'],
            8: ['8a', '8ª', 'oitava', 'oitavo'],
            9: ['9a', '9ª', 'nona', 'nono'],
            10: ['10a', '10ª', 'decima', 'décima', 'decimo', 'décimo'],
        };
        return byWord[ordem] || [`${ordem}a`, `${ordem}ª`];
    }

    function _extrairSecaoDispositivo(texto) {
        const original = String(texto || '').replace(/\r\n?/g, '\n');
        const headingRe = /(?:^|\n)\s*(?:[IVXLCDM]+\s*[–-]\s*)?DISPOSITIVO\b[^\n]*/i;
        const found = headingRe.exec(original);
        if (!found) {
            return {
                encontrado: false,
                textoDispositivo: '',
                primeiroParagrafo: '',
            };
        }

        const bloco = original.slice(found.index + found[0].length).replace(/^\s+/, '');

        const lines = bloco.split(/\n+/)
            .map(function(line) { return line.trim(); })
            .filter(Boolean)
            .filter(function(line) {
                const norm = _normalize(line);
                return !/^(poder judiciario|justica do trabalho|tribunal regional do trabalho|pagina\s+\d+)/.test(norm);
            });

        const paragraphs = [];
        let current = [];
        lines.forEach(function(line) {
            current.push(line);
            const joined = current.join(' ').trim();
            const breakByPunctuation = /[.!?;]$/.test(line) || (/:$/.test(line) && joined.length > 220);
            if (breakByPunctuation || joined.length >= 1100) {
                paragraphs.push(joined);
                current = [];
            }
        });
        if (current.length) paragraphs.push(current.join(' ').trim());

        const textoDispositivo = _compactSpaces(lines.join(' '));
        const primeiroParagrafo = _compactSpaces(paragraphs[0] || textoDispositivo.slice(0, 1200));

        return {
            encontrado: true,
            textoDispositivo,
            primeiroParagrafo,
        };
    }

    function _extrairNomesNoTrecho(trechoNorm, passivo) {
        const nomes = [];
        (passivo || []).forEach(function(parte) {
            if (!parte || !parte.nome) return;
            const nomeNorm = _compactNormalize(parte.nome);
            if (!nomeNorm) return;
            if (trechoNorm.includes(nomeNorm)) nomes.push(parte.nome);
        });
        return nomes;
    }

    function _extrairOrdensNoTrecho(trechoNorm, passivo) {
        const nomes = [];
        (passivo || []).forEach(function(parte, idx) {
            const aliases = _ordemAliases(idx + 1).map(function(alias) { return _normalize(alias); });
            const found = aliases.some(function(alias) {
                return new RegExp('(^|\\W)' + _escapeRegExp(alias) + '(?:\\s+reclamad[aoas]?)?(?=\\W|$)', 'i').test(trechoNorm);
            });
            if (found) nomes.push(parte.nome);
        });
        return nomes;
    }

    function _analisarResponsabilidade(texto, passivo) {
        const principal = passivo[0] ? passivo[0].nome : '';
        const base = {
            tipoGlobal: null,
            principal,
            extrasSubsidiarias: [],
            extrasSolidarias: [],
            mencionadas: [],
            trechoFonte: '',
            escopoFonte: null,
            estrategias: [],
            dispositivoEncontrado: false,
            primeiroParagrafoPreview: '',
        };

        if (!texto || !Array.isArray(passivo) || passivo.length <= 1) return base;

        const secao = _extrairSecaoDispositivo(texto);
        base.dispositivoEncontrado = !!secao.encontrado;
        base.primeiroParagrafoPreview = (secao.primeiroParagrafo || '').slice(0, 600);

        const scopes = [];
        if (secao.primeiroParagrafo) scopes.push({ nome: 'primeiroParagrafoDispositivo', texto: secao.primeiroParagrafo });
        if (secao.textoDispositivo && secao.textoDispositivo !== secao.primeiroParagrafo) scopes.push({ nome: 'dispositivo', texto: secao.textoDispositivo });
        scopes.push({ nome: 'textoIntegral', texto: _compactSpaces(texto) });

        const atribuicoes = new Map();
        const estrategias = new Set();

        function atribuir(tipo, alvos) {
            alvos.forEach(function(nome) {
                if (!nome || nome === principal) return;
                atribuicoes.set(nome, tipo);
            });
        }

        function finalizou() {
            return Array.from(atribuicoes.keys()).length > 0;
        }

        for (const scope of scopes) {
            const textoCompacto = _compactSpaces(scope.texto);
            if (!textoCompacto) continue;

            const matches = [];
            const patterns = [
                { tipo: 'subsidiaria', re: /subsidi[aá]ri(?:a|amente|as|os)/gi },
                { tipo: 'solidaria', re: /solid[aá]ri(?:a|amente|as|os)/gi },
            ];
            patterns.forEach(function(pattern) {
                let match;
                while ((match = pattern.re.exec(textoCompacto)) !== null) {
                    matches.push({ tipo: pattern.tipo, index: match.index });
                }
            });
            matches.sort(function(a, b) { return a.index - b.index; });

            for (const item of matches) {
                const winRaw = _windowAround(textoCompacto, item.index, 160, 160);
                const winNorm = _compactNormalize(winRaw);

                if (/(afast|exclu|retir|improced|absolv).{0,40}(subsidi|solid)|(?:subsidi|solid).{0,40}(afast|exclu|retir|improced|absolv)/.test(winNorm)) {
                    continue;
                }

                let alvos = [];
                const nomes = _extrairNomesNoTrecho(winNorm, passivo);
                const ordens = _extrairOrdensNoTrecho(winNorm, passivo);
                nomes.concat(ordens).forEach(function(nome) {
                    if (!alvos.includes(nome)) alvos.push(nome);
                });

                if (alvos.length > 0) {
                    if (nomes.length > 0) estrategias.add('nome');
                    if (ordens.length > 0) estrategias.add('ordinal');
                } else if (/\bas\s+demais\b/.test(winNorm)) {
                    alvos = passivo.slice(1).map(function(p) { return p.nome; });
                    estrategias.add('demais');
                } else if (/(?:todas\s+as|ambas\s+as|as)\s+reclamadas?/.test(winNorm) || /reclamadas?\b/.test(winNorm) && /(solidari|subsidiari)/.test(winNorm)) {
                    alvos = passivo.slice(1).map(function(p) { return p.nome; });
                    estrategias.add('coletiva');
                }

                if (alvos.length > 0) {
                    atribuir(item.tipo, alvos);
                    if (!base.trechoFonte) base.trechoFonte = winRaw;
                    if (!base.escopoFonte) base.escopoFonte = scope.nome;
                }
            }

            if (finalizou()) break;
        }

        const extrasSubsidiarias = [];
        const extrasSolidarias = [];
        passivo.slice(1).forEach(function(parte) {
            const tipo = atribuicoes.get(parte.nome);
            if (tipo === 'subsidiaria') extrasSubsidiarias.push(parte.nome);
            if (tipo === 'solidaria') extrasSolidarias.push(parte.nome);
        });

        base.extrasSubsidiarias = extrasSubsidiarias;
        base.extrasSolidarias = extrasSolidarias;
        base.mencionadas = Array.from(new Set(extrasSubsidiarias.concat(extrasSolidarias)));
        base.estrategias = Array.from(estrategias);

        if (extrasSubsidiarias.length > 0) base.tipoGlobal = 'subsidiaria';
        else if (extrasSolidarias.length > 0) base.tipoGlobal = 'solidaria';

        return base;
    }

    // ==========================================
    // EXTRACAO DE DADOS DA SENTENCA
    // ==========================================

    function _extrairDadosSentenca(texto, passivo) {
        const result = {
            custas: null,
            hsusp: false,
            trteng: false,
            trtmed: false,
            responsabilidade: null,
            honorariosPericiais: [],
            responsabilidadeDetalhe: {
                tipoGlobal: null,
                principal: passivo && passivo[0] ? passivo[0].nome : '',
                extrasSubsidiarias: [],
                extrasSolidarias: [],
                mencionadas: [],
                trechoFonte: '',
                escopoFonte: null,
                estrategias: [],
                dispositivoEncontrado: false,
                primeiroParagrafoPreview: '',
            },
        };

        const custasMatch =
            texto.match(/no\s+importe\s+(?:m[ii]nim[oa]\s+|m[aa]xim[oa]\s+|total\s+)?de\s+R\$\s*([\d.,]+),?\s*calculadas\s+sobre/i) ||
            texto.match(/[Cc]ustas[^,]*,\s*(?:pela\s+)?[Rr]eclamad[ao][^,]*,\s*no\s+importe\s+(?:m[ii]nim[oa]\s+|m[aa]xim[oa]\s+|total\s+)?de\s+R\$\s*([\d.,]+)/i) ||
            texto.match(/[Cc]ustas[^,]*de\s+R\$\s*([\d.,]+)/i);
        if (custasMatch) result.custas = custasMatch[1].replace(/[.,]+$/, '');

        result.hsusp = /obriga[cç][aã]o\s+ficar[aá]\s+sob\s+condi[cç][aã]o\s+suspensiva/i.test(texto);
        result.trteng =
            /honor[aá]rios\s+periciais\s+t[eé]cnicos.*pagos\s+pelo\s+Tribunal/i.test(texto) ||
            /pagos\s+pelo\s+Tribunal\s+Regional.*periciais\s+t[eé]cnicos/i.test(texto);
        result.trtmed =
            /honor[aá]rios\s+periciais\s+m[eé]dicos.*pagos\s+pelo\s+Tribunal/i.test(texto) ||
            /pagos\s+pelo\s+Tribunal\s+Regional.*periciais\s+m[eé]dicos/i.test(texto);

        result.responsabilidadeDetalhe = _analisarResponsabilidade(texto, passivo || []);
        result.responsabilidade = result.responsabilidadeDetalhe.tipoGlobal;
        if (!result.responsabilidade) {
            if (/condenar\s+(de\s+forma\s+)?subsidi[aá]ri/i.test(texto)) result.responsabilidade = 'subsidiaria';
            else if (/condenar\s+(de\s+forma\s+)?solid[aá]ri/i.test(texto)) result.responsabilidade = 'solidaria';
        }

        const reHon = /honor[aá]rios\s+periciais[^.]*?R\$\s*([\d.,]+)[^.]*?\./gi;
        let m;
        while ((m = reHon.exec(texto)) !== null) {
            const trt = /pagos?\s+pelo\s+Tribunal/i.test(m[0]) || /TRT/i.test(m[0]);
            result.honorariosPericiais.push({ valor: m[1], trt });
        }

        return result;
    }

    // ==========================================
    // EXTRACAO DE PERITOS EM DOC AJ-JT
    // ==========================================

    async function _lerPeritosAjJt(ajJtItems, peritosConhecimento) {
        const encontrados = [];
        const jaAchados = new Set();
        for (const item of ajJtItems) {
            if (jaAchados.size >= peritosConhecimento.length) break;
            if (!item.idDoc) continue;
            try {
                const r = await _fetchDocHtml(item.idDoc);
                if (!r.texto) continue;
                const textoNorm = _normalize(r.texto);
                for (const perito of peritosConhecimento) {
                    if (jaAchados.has(perito)) continue;
                    const pNorm = _normalize(perito);
                    const partes = pNorm.split(/\s+/).filter(Boolean);
                    const found = textoNorm.includes(pNorm) ||
                        (partes.length > 1 && textoNorm.includes(partes[0]) && textoNorm.includes(partes[partes.length - 1]));
                    if (found) {
                        encontrados.push({ nome: perito, trt: true, idAjJt: item.idDoc });
                        jaAchados.add(perito);
                    }
                }
            } catch (e) {
                warn('[prep] AJ-JT idDoc=' + item.idDoc + ' falhou:', e.message);
            }
        }
        return encontrados;
    }

    // ==========================================
    // EXTRACAO DE PERITO CONTABIL POR PLANILHA JUNTADA
    // ==========================================

    const _PERITO_CONTABIL_NOME = 'ROGERIO APARECIDO ROSA';

    async function _detectarPeritoContabilPlanilha(items) {
        // O perito contábil nem sempre aparece na busca de partes. Detecção extra:
        // a planilha juntada é assinada eletronicamente pelo perito — se o texto do
        // documento contém "eletronicamente por ROGERIO APARECIDO ROSA", trata-se do
        // perito contábil (mesmo efeito de perito detectado no prep).
        const candidatos = [];
        for (const item of items || []) {
            if (/planilha|calculo/.test(_normalize(item.titulo || '')) && item.idDoc) {
                candidatos.push({ idDoc: item.idDoc, titulo: item.titulo });
            }
            for (const anexo of (item.anexos || [])) {
                if (/planilha|calculo/.test(_normalize(anexo.titulo || '')) && anexo.idDoc) {
                    candidatos.push({ idDoc: anexo.idDoc, titulo: anexo.titulo });
                }
            }
        }
        for (const cand of candidatos) {
            try {
                const r = await _fetchDocHtml(cand.idDoc);
                if (!r.texto) continue;
                const textoNorm = _normalize(r.texto);
                const assinadoRogerio =
                    textoNorm.includes('eletronicamente por rogerio aparecido rosa') ||
                    textoNorm.includes('rogerio aparecido rosa');
                if (assinadoRogerio) {
                    return { nome: _PERITO_CONTABIL_NOME, idDoc: cand.idDoc };
                }
            } catch (e) {
                warn('[prep] Planilha idDoc=' + cand.idDoc + ' falhou:', e.message);
            }
        }
        return null;
    }

    // ==========================================
    // DETECCAO DE PLANILHA/CALCULOS VIA API DO PJE
    // ==========================================

    async function _verificarCalculosProcesso() {
        const id = _idProcesso();
        if (!id) return false;
        try {
            const url = `${location.origin}/pje-comum-api/api/calculos/processo?pagina=1&tamanhoPagina=10&ordenacaoCrescente=true&idProcesso=${id}&incluirCalculosHomologados=true`;
            const res = await _get(url);
            if (!res) return false;
            if (typeof res.totalRegistros === 'number') {
                return res.totalRegistros > 0;
            }
            if (Array.isArray(res.calculos)) {
                return res.calculos.length > 0;
            }
            if (Array.isArray(res.itens)) {
                return res.itens.length > 0;
            }
            if (Array.isArray(res.resultado)) {
                return res.resultado.length > 0;
            }
            if (Array.isArray(res)) {
                return res.length > 0;
            }
            return false;
        } catch (e) {
            warn('[prep] _verificarCalculosProcesso falhou:', e.message);
            return false;
        }
    }

    // ==========================================
    // DETECCAO DE PARTES EM EDITAL
    // ==========================================

    async function _lerPartesEdital(editais, passivo) {
        if (passivo.length === 1) return [passivo[0].nome];
        const intimadas = new Set();
        const reclamadas = passivo.map(function(p) { return { nome: p.nome, norm: _normalize(p.nome) }; });
        for (const edital of editais) {
            if (intimadas.size >= passivo.length || !edital.idDoc) continue;
            try {
                const r = await _fetchDocHtml(edital.idDoc);
                if (!r.texto) continue;
                const textoNorm = _normalize(r.texto);
                for (const r2 of reclamadas) {
                    if (!intimadas.has(r2.nome) && textoNorm.includes(r2.norm)) {
                        intimadas.add(r2.nome);
                    }
                }
            } catch (e) {
                warn('[prep] Edital idDoc=' + edital.idDoc + ' falhou:', e.message);
            }
        }
        return Array.from(intimadas);
    }

    // ==========================================
    // DETECCAO DE POLO PASSIVO SEM DOM
    // ==========================================

    function _detectarPoloPassivo(itemRaw, passivo) {
        if (itemRaw.polo) return itemRaw.polo;
        if (itemRaw.nomeParte) {
            const norm = _normalize(itemRaw.nomeParte);
            return passivo.some(function(p) { return _normalize(p.nome).includes(norm) || norm.includes(_normalize(p.nome)); })
                ? 'PASSIVO' : 'ATIVO';
        }
        const tituloNorm = _normalize(itemRaw.titulo || '');
        const temReclamada = passivo.some(function(p) {
            const nomeNorm = _normalize(p.nome);
            const partes = nomeNorm.split(/\s+/).filter(Boolean);
            return partes.length >= 2 &&
                (tituloNorm.includes(nomeNorm) ||
                    (tituloNorm.includes(partes[0]) && tituloNorm.includes(partes[partes.length - 1])));
        });
        return temReclamada ? 'PASSIVO' : null;
    }

    // ==========================================
    // CONFERENCIA DE ACORDAO
    // ==========================================

    async function _conferirAcordao() {
        const partes = await _fetchPartes();
        const raw = await _fetchTimeline();
        const items = raw.map(_classifyItem);

        const acordaoIdxs = items.map(function(it, idx) { return it.categoria === 'acordao' ? idx : -1; }).filter(function(i) { return i >= 0; });
        if (!acordaoIdxs.length) return { ok: false, erro: 'Nenhum acordao encontrado na timeline' };

        const targetAcordaoIdx = Math.max.apply(null, acordaoIdxs);
        const targetAcordao = items[targetAcordaoIdx];

        function isDespachoLike(it) { return it && it.categoria === 'despacho'; }

        function isFirstInstance(it) {
            if (!it || !it._raw) return false;
            const raw = it._raw;
            const candidates = ['grauInstancia', 'grau', 'instancia', 'grau_instancia', 'grauInst'];
            for (const k of candidates) {
                if (raw[k] !== undefined && raw[k] !== null) {
                    const v = String(raw[k]).replace(/[^0-9]/g, '');
                    if (v === '1') return true;
                    if (v) return false;
                }
            }
            const unitKeys = ['unidade', 'nomeUnidade', 'unidadeJudiciaria', 'orgaoJudicial', 'local'];
            for (const k of unitKeys) {
                if (raw[k] && typeof raw[k] === 'string' && /vara/i.test(raw[k])) return true;
            }
            return true; // sem dado de instância: assume 1ª instância
        }

        async function readTextoFor(it) {
            try {
                if (!it) return { texto: '' };
                if (typeof window.pjeExtrairApi === 'function' && it.uid) {
                    try {
                        const ext = await window.pjeExtrairApi(it.uid, { idProcesso: _idProcesso() });
                        if (ext && ext.sucesso) {
                            if (ext.conteudo) return { texto: String(ext.conteudo) };
                            if (ext.conteudo_bruto) return { texto: String(ext.conteudo_bruto) };
                        }
                    } catch (e) { /* fallback */ }
                }
                if (it.idDoc) {
                    try {
                        const r = await _fetchDocHtml(it.idDoc);
                        if (r && r.texto) return { texto: r.texto };
                    } catch (e) { /* ignore */ }
                }
            } catch (e) { warn('[prep] readTextoFor falhou:', e.message); }
            return { texto: '' };
        }

        let despachoItem = null;
        const requiredPhrase = _compactNormalize('ante o retorno');

        for (let i = targetAcordaoIdx - 1; i >= 0; i--) {
            const it = items[i];
            if (!isDespachoLike(it)) continue;
            if (!isFirstInstance(it)) continue;
            const res = await readTextoFor(it);
            const textoCand = res.texto || '';
            if (!textoCand) continue;
            if (_compactNormalize(textoCand).includes(requiredPhrase)) {
                despachoItem = it;
                break;
            }
        }

        if (!despachoItem) {
            return { ok: false, erro: 'Nenhum despacho relevante encontrado apos o acordao alvo', lastAcordao: targetAcordao };
        }

        let texto = '';
        try {
            if (typeof window.pjeExtrairApi === 'function' && despachoItem.uid) {
                const ext = await window.pjeExtrairApi(despachoItem.uid, { idProcesso: _idProcesso() });
                if (ext && ext.sucesso && ext.conteudo_bruto) texto = ext.conteudo_bruto;
            }
        } catch (e) { /* ignore */ }
        if (!texto && despachoItem.idDoc) {
            try { const r = await _fetchDocHtml(despachoItem.idDoc); texto = r.texto || ''; } catch (e) { /* ignore */ }
        }

        const mantida = /manuten[cç][aã]o|mantida a senten[cç]a|mantido o julgado|mant(e|e)m? a senten[cç]a/i.test(texto);
        const rearbitramento = /rearbitrad.*custas|custas.*rearbitrad|rearbitradas.*custas/i.test(texto);

        function detectarExclusoes(texto, passivo) {
            const tnorm = _normalize(texto || '');
            const exclusoesSet = new Set();
            const numRe = /(\d+)\s*[aAoO]?\s*reclamad[aoas]/g;
            let mm;
            while ((mm = numRe.exec(tnorm)) !== null) {
                const win = _windowAround(tnorm, mm.index, 120, 120);
                if (/(afast|exclu|retir)/.test(win) && /(subsidi|solidar)/.test(win)) {
                    const n = parseInt(mm[1], 10);
                    if (passivo[n - 1]) exclusoesSet.add(passivo[n - 1].nome);
                }
            }
            for (const p of (passivo || [])) {
                if (!p || !p.nome) continue;
                const nomeNorm = _normalize(p.nome);
                let idx2 = tnorm.indexOf(nomeNorm);
                while (idx2 !== -1) {
                    const win = _windowAround(tnorm, idx2, 120, 120);
                    if (/(afast|exclu|retir)/.test(win) && /(subsidi|solidar)/.test(win)) {
                        exclusoesSet.add(p.nome); break;
                    }
                    idx2 = tnorm.indexOf(nomeNorm, idx2 + nomeNorm.length);
                }
            }
            return Array.from(exclusoesSet);
        }

        const exclusoes = detectarExclusoes(texto, partes.passivo || []);
        const tnorm = _normalize(texto);
        const ctpsDespacho = _cooccursInWindow(tnorm,
            ['ctps', 'carteira de trabalho', 'carteira profissional'],
            ['anotar', 'retificar', 'anotacao', 'anotacao', 'retifica', 'registrar', 'lancar', 'lancar'], 120) ||
            _cooccursInWindow(tnorm,
                ['ctps', 'carteira de trabalho'],
                ['dever', 'devera', 'determina', 'determinar', 'ordem', 'ordenar'], 120);
        const fgtsDespacho = _cooccursInWindow(tnorm,
            ['fgts'],
            ['deposito', 'depositar', 'recolhimento', 'recolher', 'guia', 'darf', 'gps', 'conta vinculada', 'vinculada'], 120);

        return {
            ok: true,
            lastAcordao: { data: targetAcordao.data, idDoc: targetAcordao.idDoc, uid: targetAcordao.uid, titulo: targetAcordao.titulo },
            despacho: { data: despachoItem.data, idDoc: despachoItem.idDoc, uid: despachoItem.uid, titulo: despachoItem.titulo },
            analise: {
                mantidaSentenca: !!mantida,
                exclusaoReclamadas: exclusoes,
                rearbitramentoCustas: !!rearbitramento,
                ctpsAnotacao: !!ctpsDespacho,
                fgtsDeposito: !!fgtsDespacho,
            },
        };
    }

    // ==========================================
    // CLASSIFICACAO DE ANEXOS
    // ==========================================

    function classificarAnexo(textoAnexo) {
        const t = (textoAnexo || '').toLowerCase();
        if (/jurisprudencia|jurisprudência|sentenca|sentença|isencao|isenção/.test(t)) return { tipo: 'Anexo', ordem: 4 };
        if (/deposito|depósito|preparo/.test(t)) return { tipo: 'Depósito', ordem: 1 };
        if (/gru|custas/.test(t)) return { tipo: 'Custas', ordem: 2 };
        if (/garantia|seguro|susep|apolice|apólice/.test(t)) return { tipo: 'Garantia', ordem: 3 };
        return { tipo: 'Anexo', ordem: 4 };
    }

    // ==========================================
    // DOM-UI HELPERS (usados pelo overlay pos-carga - manter)
    // ==========================================

    function safeDispatch(el, type, opts) {
        try { el.dispatchEvent(new MouseEvent(type, opts || {})); return true; }
        catch (e) {
            try {
                const safeOpts = Object.assign({}, opts || {});
                if ('view' in safeOpts) delete safeOpts.view;
                el.dispatchEvent(new MouseEvent(type, safeOpts));
                return true;
            } catch (e2) { try { el.click(); return true; } catch (e3) { /* ignore */ } }
        }
        return false;
    }

    function getTimelineItems() {
        const selectors = ['li.tl-item-container', '.tl-data .tl-item-container', '.timeline-item'];
        for (const sel of selectors) {
            const items = Array.from(document.querySelectorAll(sel));
            if (items.length > 0) return items;
        }
        return [];
    }

    function encontrarItemTimeline(href) {
        if (!href) return null;
        let uid = null;
        try { uid = new URL(href).searchParams.get('documentoId'); } catch (e) { /* ignore */ }
        if (!uid) return null;
        const items = getTimelineItems();
        for (const item of items) {
            const textLink = item.querySelector('a.tl-documento:not([target="_blank"])');
            if (!textLink) continue;
            const m = textLink.textContent.trim().match(/\s-\s([A-Za-z0-9]+)$/);
            if (m && m[1] === uid) return item;
        }
        return null;
    }

    async function expandirAnexos(container) {
        const sleep = function(ms) { return new Promise(function(r) { setTimeout(r, ms); }); };
        try {
            const anexosRoot = container.querySelector('pje-timeline-anexos');
            if (!anexosRoot) return false;
            const toggle = anexosRoot.querySelector('div[name="mostrarOuOcultarAnexos"]');
            if (!toggle) return false;
            if (toggle.getAttribute('aria-pressed') === 'true') return true;
            toggle.click();
            await sleep(400);
            return true;
        } catch (error) {
            err('Erro ao expandir anexos:', error);
            return false;
        }
    }

    function destacarElementoNaTimeline(href) {
        const container = encontrarItemTimeline(href);
        if (!container) { warn('Elemento nao encontrado para href:', href); return; }
        try {
            container.scrollIntoView({ behavior: 'smooth', block: 'center' });
            const orig = {
                border: container.style.border,
                background: container.style.background,
                transition: container.style.transition,
            };
            container.style.transition = 'all 0.3s ease';
            container.style.border = '2px solid #fbbf24';
            container.style.background = '#fffbeb';
            setTimeout(function() { expandirAnexos(container); }, 500);
            setTimeout(function() {
                container.style.transition = 'all 0.5s ease';
                container.style.border = orig.border;
                container.style.background = orig.background;
                setTimeout(function() { container.style.transition = orig.transition; }, 500);
            }, 3000);
        } catch (error) { err('Erro ao destacar elemento:', error); }
    }

    // ==========================================
    // PROCESSOS RELACIONADOS & EXTRAÇÃO COMPARTILHADA
    // ==========================================

    const _CNJ_REGEX = /\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}/;

    function _extrairNumeroProcessoDoDom() {
        try {
            const fontes = [
                document.querySelector('pje-cabecalho')?.textContent,
                document.querySelector('h1, .numero-processo, [class*="numero-processo"]')?.textContent,
                document.title,
            ];
            for (const txt of fontes) {
                const m = String(txt || '').match(_CNJ_REGEX);
                if (m) return m[0];
            }
        } catch (e) { /* ignore */ }
        return null;
    }

    async function _obterNumeroProcesso(idProc) {
        const id = idProc || _idProcesso();
        if (id) {
            try {
                const res = await _get(_base(id));
                const candidatos = [
                    res && res.numero,
                    res && res.numeroProcesso,
                    res && res.numeroFormatado,
                    res && res.dadosBasicos && res.dadosBasicos.numero,
                ];
                for (const c of candidatos) {
                    const m = String(c || '').match(_CNJ_REGEX);
                    if (m) return m[0];
                    if (c && String(c).trim().length >= 20) return String(c).trim();
                }
            } catch (e) {
                warn('[prep] Falha ao obter numero do processo via API:', e.message);
            }
        }
        return _extrairNumeroProcessoDoDom();
    }

    async function _buscarProcessosRelacionados(idProc) {
        const idAtivo = String(idProc || _idProcesso() || '');
        const numeroAtivo = await _obterNumeroProcesso(idAtivo);
        if (!numeroAtivo) {
            throw new Error('Número do processo ativo não encontrado para buscar relacionados');
        }
        const url = `${location.origin}/pje-comum-api/api/processos/numero/${encodeURIComponent(numeroAtivo)}/relacionados?` +
            new URLSearchParams({ pagina: '1', tamanhoPagina: '10' });
        const res = await _get(url);
        const listaRaw = Array.isArray(res)
            ? res
            : (Array.isArray(res && res.resultado)
                ? res.resultado
                : (Array.isArray(res && res.itens) ? res.itens : []));

        const relacionados = listaRaw
            .map(function(item) {
                return {
                    id: item && item.id != null ? String(item.id) : null,
                    numero: (item && (item.numero || item.numeroProcesso)) || '',
                    descricaoAssunto: (item && item.descricaoAssunto) || '',
                    autuadoEm: _normData((item && item.autuadoEm) || ''),
                    faseProcessual: (item && item.faseProcessual) || '',
                    idOrgaoJulgador: (item && item.idOrgaoJulgador) || null,
                    descricaoOrgaoJulgador: (item && item.descricaoOrgaoJulgador) || '',
                    partesPoloAtivo: (item && item.partesPoloAtivo) || [],
                    partesPoloPassivo: (item && item.partesPoloPassivo) || [],
                    _raw: item,
                };
            })
            .filter(function(item) {
                return item.id && item.id !== idAtivo;
            });

        return {
            idAtivo,
            numeroAtivo,
            relacionados,
        };
    }

    async function _extrairSentencaDaTimeline(items, passivo, idProc) {
        const sentencas = (items || []).filter(function(i) { return i.categoria === 'sentenca'; });
        const sentencaAlvo = sentencas.length > 0 ? sentencas[sentencas.length - 1] : null;
        let sentencaDados = {
            custas: null,
            hsusp: false,
            trteng: false,
            trtmed: false,
            responsabilidade: null,
            honorariosPericiais: [],
            responsabilidadeDetalhe: {
                tipoGlobal: null,
                principal: passivo[0] ? passivo[0].nome : '',
                extrasSubsidiarias: [],
                extrasSolidarias: [],
                mencionadas: [],
                trechoFonte: '',
                escopoFonte: null,
                estrategias: [],
                dispositivoEncontrado: false,
                primeiroParagrafoPreview: '',
            },
        };
        if (sentencaAlvo && sentencaAlvo.idDoc) {
            try {
                let texto = null;
                const procIdEfetivo = idProc || _idProcesso();
                if (typeof window.pjeExtrairApi === 'function' && sentencaAlvo.uid) {
                    try {
                        const ext = await window.pjeExtrairApi(sentencaAlvo.uid, { idProcesso: procIdEfetivo });
                        if (ext && ext.sucesso) texto = ext.conteudo_bruto || ext.conteudo || null;
                    } catch (e) { /* fallback */ }
                }
                if (!texto) {
                    const r = await _fetchDocHtml(sentencaAlvo.idDoc, procIdEfetivo);
                    texto = r.texto || null;
                }
                if (texto) sentencaDados = _extrairDadosSentenca(texto, passivo);
                dbg('[prep] Sentenca extraida (idProc=' + procIdEfetivo + '):', sentencaDados);
            } catch (e) { warn('[prep] Falha ao ler sentenca:', e.message); }
        }
        return { sentencaAlvo, sentencaDados };
    }

    async function _extrairDepositosDaTimeline(items, passivo, idProc, advIndex) {
        const procIdEfetivo = idProc || _idProcesso();
        const todosRecursos = (items || []).filter(function(i) {
            return i.categoria === 'RO' || i.categoria === 'RR' || i.categoria === 'RA';
        });
        const acordaoItemIndices = (items || [])
            .map(function(it, idx) { return it.categoria === 'acordao' ? idx : -1; })
            .filter(function(i) { return i >= 0; });
        const oldestAcordaoItemIdx = acordaoItemIndices.length > 0 ? Math.max.apply(null, acordaoItemIndices) : -1;

        const depositos = [];
        const recursosPassivo = [];
        for (const rec of todosRecursos) {
            const recItemIdx = items.indexOf(rec);
            const ocorreuDepoisDoAcordao = oldestAcordaoItemIdx !== -1 && recItemIdx < oldestAcordaoItemIdx;

            const resolucao = await _resolverResponsavelRecurso(rec, advIndex, passivo, procIdEfetivo);
            const polo = (resolucao && resolucao.polo)
                ? resolucao.polo
                : _detectarPoloPassivo(rec._raw, passivo);
            const partesPassivas = resolucao
                ? (resolucao.partes || []).filter(function(p) { return p.polo === 'PASSIVO'; })
                : [];
            const nomesPartes = partesPassivas.length > 0
                ? partesPassivas.map(function(p) { return p.nomeParte; }).join(' + ')
                : (resolucao && resolucao.partes ? resolucao.partes.map(function(p) { return p.nomeParte; }).join(' + ') : '');

            dbg('[prep] Recurso', rec.categoria, '(idProc=' + procIdEfetivo + ') → parte:', nomesPartes, '(' + polo + ') via', resolucao ? resolucao.metodo : 'não localizada');

            if (polo === 'ATIVO') continue;

            if (polo === 'PASSIVO') {
                recursosPassivo.push({
                    tipo: rec.categoria,
                    texto: rec.titulo,
                    href: _montarHref(rec.uid, procIdEfetivo),
                    data: rec.data,
                    depositante: nomesPartes,
                });
            }

            if (!ocorreuDepoisDoAcordao && polo !== 'PASSIVO') continue;
            if (rec.anexos.length === 0) continue;

            depositos.push({
                tipo: rec.categoria,
                texto: rec.titulo,
                href: _montarHref(rec.uid, procIdEfetivo),
                idProcesso: procIdEfetivo,
                data: rec.data,
                depositante: nomesPartes,
                polo: polo,
                anexos: rec.anexos.filter(function(a, idx, self) {
                    return self.findIndex(function(t) {
                        return (t.uid && t.uid === a.uid) || (t.idDoc && t.idDoc === a.idDoc);
                    }) === idx;
                }).map(function(a) {
                    const cls = classificarAnexo(a.titulo);
                    return {
                        texto: a.titulo,
                        id: a.uid || (a.idDoc ? String(a.idDoc) : null),
                        tipo: cls.tipo,
                        ordem: cls.ordem,
                    };
                }).sort(function(a, b) { return a.ordem - b.ordem; }),
            });
        }

        depositos.sort(function(a, b) {
            const ts = function(s) {
                if (!s) return 0;
                const p = s.split('/');
                if (p.length < 3) return 0;
                return new Date(parseInt(p[2]), parseInt(p[1]) - 1, parseInt(p[0])).getTime();
            };
            return ts(a.data) - ts(b.data);
        });

        return { depositos, recursosPassivo };
    }

    async function executarPrepProcessoRelacionado(idProcessoRelacionado, partesDataFallback) {
        const idRel = String(idProcessoRelacionado || '');
        if (!idRel) throw new Error('ID do processo relacionado não informado');

        console.log('[prep.js] Iniciando extração de custas e depósitos do processo relacionado id=' + idRel);
        let partesRel = { ativo: [], passivo: [], outros: [] };
        let advIndexRel = null;
        try {
            const partesRawRel = await _get(_base(idRel) + '/partes');
            partesRel = _shapePartes(partesRawRel);
            advIndexRel = _buildAdvogadoPartesMap(partesRawRel);
        } catch (e) {
            warn('[prep] Falha ao buscar partes do relacionado id=' + idRel + ':', e.message);
        }
        const passivoRel = (partesRel.passivo && partesRel.passivo.length > 0)
            ? partesRel.passivo
            : ((partesDataFallback && Array.isArray(partesDataFallback.passivo)) ? partesDataFallback.passivo : []);

        const rawItems = await _fetchTimeline(idRel);
        const items = rawItems.map(_classifyItem);
        const acordaos = items.filter(function(i) { return i.categoria === 'acordao'; });

        const { sentencaAlvo, sentencaDados } = await _extrairSentencaDaTimeline(items, passivoRel, idRel);
        const { depositos, recursosPassivo } = await _extrairDepositosDaTimeline(items, passivoRel, idRel, advIndexRel);

        return {
            origem: 'relacionado',
            idProcesso: idRel,
            partes: partesRel,
            sentenca: {
                data: sentencaAlvo ? sentencaAlvo.data : null,
                href: sentencaAlvo ? _montarHref(sentencaAlvo.uid, idRel) : null,
                custas: sentencaDados.custas,
                hsusp: sentencaDados.hsusp,
                responsabilidade: sentencaDados.responsabilidade,
                responsabilidadeDetalhe: sentencaDados.responsabilidadeDetalhe,
                honorariosPericiais: sentencaDados.honorariosPericiais,
            },
            acordaos: acordaos.map(function(a) {
                return { data: a.data, href: _montarHref(a.uid, idRel), id: a.uid || String(a.idDoc || '') };
            }),
            depositos,
            recursosPassivo,
        };
    }

    // ==========================================
    // ORQUESTRADOR PRINCIPAL - API puro
    // ==========================================

    async function executarPrep(partesData, peritosConhecimento) {
        if (window.hcalcPrepRunning) {
            console.log('[prep.js] Prep ja em execucao, ignorando chamada duplicada');
            return;
        }
        window.hcalcPrepRunning = true;

        try {
            console.log('[prep.js] Iniciando preparacao via API...');
            const promCalculos = _verificarCalculosProcesso();

            // 1. Partes - buscar raw para construir mapa de advogados
            const partesRaw = await _get(_base() + '/partes');
            const partes = _shapePartes(partesRaw);
            let passivo = (partesData && Array.isArray(partesData.passivo) && partesData.passivo.length > 0)
                ? partesData.passivo
                : partes.passivo || [];
            const advMap = _buildAdvogadoPartesMap(partesRaw);
            dbg('[prep] Passivo:', passivo.length, 'parte(s), advMap:', Object.keys(advMap.byId).length, 'id(s) /', Object.keys(advMap.byNome).length, 'nome(s)');

            // 2. Timeline via API
            const rawItems = await _fetchTimeline();
            const items = rawItems.map(_classifyItem);
            console.log('[prep.js] Timeline:', rawItems.length, 'itens classificados:', {
                sentencas: items.filter(function(i) { return i.categoria === 'sentenca'; }).length,
                acordaos: items.filter(function(i) { return i.categoria === 'acordao'; }).length,
                RO: items.filter(function(i) { return i.categoria === 'RO'; }).length,
                RR: items.filter(function(i) { return i.categoria === 'RR'; }).length,
                editais: items.filter(function(i) { return i.categoria === 'edital'; }).length,
                honAjJt: items.filter(function(i) { return i.categoria === 'hon_ajjt'; }).length,
            });

            // 3. Classificar por categoria
            const acordaos = items.filter(function(i) { return i.categoria === 'acordao'; });
            const editais = items.filter(function(i) { return i.categoria === 'edital'; });
            const honAjJt = items.filter(function(i) { return i.categoria === 'hon_ajjt'; });

            // 4. Sentenca - mais antiga = ultimo no array (timeline DESC)
            const { sentencaAlvo, sentencaDados } = await _extrairSentencaDaTimeline(items, passivo);

            // 5. Peritos AJ-JT
            let peritosComAjJt = [];
            if (Array.isArray(peritosConhecimento) && peritosConhecimento.length > 0) {
                peritosComAjJt = await _lerPeritosAjJt(honAjJt, peritosConhecimento);
            }

            // 5.1 Perito contábil por PLANILHA JUNTADA (detecção extra quando o perito
            // não aparece na busca de partes): se a planilha foi assinada eletronicamente
            // por ROGERIO APARECIDO ROSA, trata-se do perito contábil — mesmo efeito de
            // perito detectado no prep (peritosComAjJt + hcalcPeritosDetectados).
            try {
                const peritoContabil = await _detectarPeritoContabilPlanilha(items);
                if (peritoContabil) {
                    const jaPresente = peritosComAjJt.some(function(p) { return p.nome === peritoContabil.nome; });
                    if (!jaPresente) {
                        peritosComAjJt.push({
                            nome: peritoContabil.nome,
                            trt: true,
                            idAjJt: peritoContabil.idDoc,
                            origem: 'planilha_juntada',
                        });
                    }
                    // Garante o efeito de perito contábil no overlay (isNomeRogerio)
                    const detectados = Array.isArray(window.hcalcPeritosDetectados)
                        ? window.hcalcPeritosDetectados.slice()
                        : [];
                    if (!detectados.some(function(n) { return /rogerio/i.test(n || ''); })) {
                        detectados.unshift(peritoContabil.nome);
                        window.hcalcPeritosDetectados = detectados;
                    }
                    if (typeof window.hcalcAplicarRegrasPeritosDetectados === 'function') {
                        try { window.hcalcAplicarRegrasPeritosDetectados(window.hcalcPeritosDetectados); }
                        catch (e2) { warn('[prep] reaplicar regras peritos falhou:', e2.message); }
                    }
                    dbg('[prep] Perito contábil detectado via planilha juntada:', peritoContabil.nome);
                }
            } catch (e) {
                warn('[prep] Falha na detecção de perito contábil por planilha:', e.message);
            }

            // 5.2 Esclarecimentos ao Laudo Pericial especificamente do perito Rogério
            let esclarecimentosRogerio = null;
            try {
                const hitEscl = (rawItems || []).find(function(it) {
                    const tipoNorm = _normalize((it && (it.tipo || it.tipoDocumento || '')) || '');
                    const tituloNorm = _normalize((it && it.titulo) || '');
                    const ehEsclarecimento =
                        tipoNorm.includes('apresentacao de esclarecimentos ao laudo pericial') ||
                        tituloNorm.includes('apresentacao de esclarecimentos ao laudo pericial');
                    if (!ehEsclarecimento) return false;
                    const respNorm = _normalize((it && (it.nomeResponsavel || it.nomeSignatario || '')) || '');
                    return respNorm.includes('rogerio');
                });
                if (hitEscl) {
                    esclarecimentosRogerio = {
                        uid: String(hitEscl.idUnicoDocumento || hitEscl.id || '').trim(),
                        id: hitEscl.id || null,
                        data: hitEscl.data || null,
                        responsavel: hitEscl.nomeResponsavel || hitEscl.nomeSignatario || '',
                    };
                    dbg('[prep] Esclarecimentos do perito Rogério encontrados:', esclarecimentosRogerio);
                }
            } catch (e) {
                warn('[prep] Falha ao buscar esclarecimentos do perito Rogério:', e.message);
            }

            // 6. Depositos - mesma funcao compartilhada com processo relacionado
            const { depositos, recursosPassivo } = await _extrairDepositosDaTimeline(items, passivo, null, advMap);

            // 7. Editais - partes intimadas
            let partesIntimadasEdital = [];
            if (editais.length > 0 && passivo.length > 0) {
                partesIntimadasEdital = await _lerPartesEdital(editais, passivo);
            }

            // 8. Conferencia de acordao
            let conferenciaAcordao = null;
            try {
                conferenciaAcordao = await _conferirAcordao();
            } catch (e) {
                warn('[prep] _conferirAcordao falhou:', e.message);
                conferenciaAcordao = { ok: false, erro: e.message };
            }

            // 8.1 Verificacao de calculos no PJe (/pje-comum-api/api/calculos/processo)
            let temCalculoPje = false;
            try {
                temCalculoPje = await promCalculos;
            } catch (e) {
                warn('[prep] _verificarCalculosProcesso falhou:', e.message);
                temCalculoPje = false;
            }
            window.hcalcTemCalculoPje = temCalculoPje;

            // 9. Montar prepResult - shape 100% compativel com overlay (+ conferenciaAcordao + temCalculoPje)
            const prepResult = {
                sentenca: {
                    data: sentencaAlvo ? sentencaAlvo.data : null,
                    href: sentencaAlvo ? _montarHref(sentencaAlvo.uid) : null,
                    custas: sentencaDados.custas,
                    hsusp: sentencaDados.hsusp,
                    responsabilidade: sentencaDados.responsabilidade,
                    responsabilidadeDetalhe: sentencaDados.responsabilidadeDetalhe,
                    honorariosPericiais: sentencaDados.honorariosPericiais,
                },
                pericia: {
                    trteng: sentencaDados.trteng,
                    trtmed: sentencaDados.trtmed,
                    peritosComAjJt,
                },
                acordaos: acordaos.map(function(a) {
                    return { data: a.data, href: _montarHref(a.uid), id: a.uid || String(a.idDoc || '') };
                }),
                depositos,
                recursosPassivo,
                editais: editais.map(function(e) { return { data: e.data, href: _montarHref(e.uid) }; }),
                partesIntimadasEdital,
                conferenciaAcordao,
                temCalculoPje,
                esclarecimentosRogerio,
            };

            console.log('[prep.js] prepResult montado:', {
                sentencaData: prepResult.sentenca.data,
                acordaos: prepResult.acordaos.length,
                depositos: prepResult.depositos.length,
                editais: prepResult.editais.length,
                partesIntimadasEdital: prepResult.partesIntimadasEdital.length,
                conferenciaOk: prepResult.conferenciaAcordao ? prepResult.conferenciaAcordao.ok : null,
                temCalculoPje: prepResult.temCalculoPje,
                esclarecimentosRogerio: prepResult.esclarecimentosRogerio ? prepResult.esclarecimentosRogerio.uid : null,
            });

            window.hcalcPrepResult = prepResult;
            return prepResult;
        } finally {
            window.hcalcPrepRunning = false;
        }
    }

    // ==========================================
    // EXPORTS
    // ==========================================
    window.executarPrep = executarPrep;
    window.hcalcBuscarProcessosRelacionados = _buscarProcessosRelacionados;
    window.hcalcExecutarPrepRelacionado = executarPrepProcessoRelacionado;
    window.destacarElementoNaTimeline = destacarElementoNaTimeline;
    window.encontrarItemTimeline = encontrarItemTimeline;
    window.expandirAnexos = expandirAnexos;
    window.hcalcVerificarCalculosProcesso = _verificarCalculosProcesso;

})();