// Script/modules/sisbajud/requisicao_dados.js — Requisição de Informações SISBAJUD (tipoOrdem=2) 100% API
(function () {
    'use strict';

    var TAG = '[sisb-dados]';
    var BASE_V1 = 'https://sisbajud.pdpj.jus.br/v1';
    var BASE_V2 = 'https://sisbajud.pdpj.jus.br/v2';
    var CHAVE_TOKEN = 'pjetools_sisbajud_token';
    var CHAVE_TOKEN_REQ = 'pjetools_sisbajud_token_req';
    var CHAVE_TOKEN_RESP = 'pjetools_sisbajud_token_resp';
    var CHAVE_PROXY_REQ = 'pjetools_sisb_dados_api_req';
    var CHAVE_PROXY_RESP = 'pjetools_sisb_dados_api_resp';
    var CHAVE_JUIZ = 'pjetools_sisbajud_juiz_cpf';
    var CHAVE_SENHA = 'pjeplus_sisb_senha';
    var CHAVE_PROT = 'pjetools_sisbajud_chave_prot';
    var BRIDGE_SENHA_URL = 'http://127.0.0.1:8765/cred/sisb-senha';
    var JUIZ_PADRAO_TERMO = 'otavio augusto';
    var CODIGO_ORGAO_PADRAO = '30006';
    var P_STYLE = 'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify !important;text-indent:4.5cm;"';

    function log() {
        try { console.log.apply(console, [TAG].concat([].slice.call(arguments))); } catch (_) {}
    }

    function digitos(v) { return String(v || '').replace(/\D/g, ''); }

    function fmtDoc(doc) {
        var d = digitos(doc);
        if (d.length === 11) return d.replace(/(\d{3})(\d{3})(\d{3})(\d{2})/, '$1.$2.$3-$4');
        if (d.length === 14) return d.replace(/(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})/, '$1.$2.$3/$4-$5');
        return String(doc || '').trim();
    }

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function _gmGet(k, def) {
        try { return typeof GM_getValue === 'function' ? GM_getValue(k, def) : def; } catch (_) { return def; }
    }

    function _gmSet(k, v) {
        try { if (typeof GM_setValue === 'function') GM_setValue(k, v); } catch (_) {}
    }

    function _toast(msg, cor, ms) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor || '#0f172a', ms || 4200);
        } else {
            log(msg);
        }
    }

    function _decodeJwtPayload(token) {
        try {
            var partes = String(token || '').split('.');
            if (partes.length < 2) return null;
            var b64 = partes[1].replace(/-/g, '+').replace(/_/g, '/');
            while (b64.length % 4) b64 += '=';
            return JSON.parse(atob(b64));
        } catch (_) {
            return null;
        }
    }

    function _ehHostSisbajud() {
        return /sisbajud\.(pdpj|cnj)\.jus\.br/i.test(location.hostname || '');
    }

    function _lerTokenSisb() {
        var tok = _gmGet(CHAVE_TOKEN, '');
        if (tok) return String(tok).replace(/^Bearer\s+/i, '').trim();
        try {
            var storages = [sessionStorage, localStorage];
            for (var s = 0; s < storages.length; s++) {
                var st = storages[s];
                for (var i = 0; i < st.length; i++) {
                    var k = st.key(i);
                    var v = st.getItem(k) || '';
                    var m = v.match(/eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}/);
                    if (m) return m[0];
                }
            }
        } catch (_) {}
        return '';
    }

    function _pedirTokenParaAbaSisbajud(timeoutMs) {
        return new Promise(function (resolve) {
            if (typeof GM_setValue !== 'function' || typeof GM_addValueChangeListener !== 'function') {
                resolve(_lerTokenSisb());
                return;
            }
            var reqId = Date.now() + '_' + Math.random().toString(36).slice(2, 8);
            var done = false;
            var l1 = null;
            var l2 = null;
            var timer = null;
            function fin(val) {
                if (done) return;
                done = true;
                if (timer) clearTimeout(timer);
                try {
                    if (typeof GM_removeValueChangeListener === 'function') {
                        if (l1 != null) GM_removeValueChangeListener(l1);
                        if (l2 != null) GM_removeValueChangeListener(l2);
                    }
                } catch (_) {}
                resolve(String(val || '').replace(/^Bearer\s+/i, '').trim());
            }
            l1 = GM_addValueChangeListener(CHAVE_TOKEN_RESP, function (_n, _o, nv) {
                if (nv && nv.id === reqId && nv.token) fin(nv.token);
            });
            l2 = GM_addValueChangeListener(CHAVE_TOKEN, function (_n, _o, nv) {
                if (nv) fin(nv);
            });
            timer = setTimeout(function () { fin(_lerTokenSisb()); }, timeoutMs || 1800);
            GM_setValue(CHAVE_TOKEN_REQ, { id: reqId, ts: Date.now() });
        });
    }

    function _requisitarViaAbaSisbajud(method, url, token, body, extraHeaders, timeoutMs) {
        return new Promise(function (resolve) {
            if (typeof GM_setValue !== 'function' || typeof GM_addValueChangeListener !== 'function') {
                resolve(null);
                return;
            }
            var reqId = Date.now() + '_' + Math.random().toString(36).slice(2, 8);
            var done = false;
            var lid = null;
            var timer = null;
            function fin(val) {
                if (done) return;
                done = true;
                if (timer) clearTimeout(timer);
                try {
                    if (lid != null && typeof GM_removeValueChangeListener === 'function') {
                        GM_removeValueChangeListener(lid);
                    }
                } catch (_) {}
                resolve(val);
            }
            lid = GM_addValueChangeListener(CHAVE_PROXY_RESP, function (_n, _o, nv) {
                if (nv && nv.id === reqId) {
                    var t = String(nv.text || '');
                    var data = null;
                    try { data = t ? JSON.parse(t) : null; } catch (_) { data = t; }
                    fin({ ok: nv.status >= 200 && nv.status < 300, status: Number(nv.status || 0), data: data, text: t });
                }
            });
            timer = setTimeout(function () { fin(null); }, timeoutMs || 15000);
            GM_setValue(CHAVE_PROXY_REQ, {
                id: reqId,
                method: method,
                url: url,
                token: token || '',
                body: body !== undefined ? body : null,
                extraHeaders: extraHeaders || null,
                ts: Date.now(),
            });
        });
    }

    function _instalarProxyNaAbaSisbajud() {
        if (!_ehHostSisbajud()) return;
        if (window.__sisbDadosProxyInstalado) return;
        window.__sisbDadosProxyInstalado = true;
        if (typeof GM_addValueChangeListener !== 'function' || typeof GM_setValue !== 'function') return;

        GM_addValueChangeListener(CHAVE_PROXY_REQ, function (_n, _o, req) {
            if (!req || !req.id || !req.url) return;
            var tok = _lerTokenSisb() || req.token || '';
            var headers = Object.assign({ Accept: 'application/json' }, req.extraHeaders || {});
            if (req.body !== undefined && req.body !== null) headers['Content-Type'] = 'application/json';
            if (tok) headers.Authorization = 'Bearer ' + tok;
            var path = String(req.url).replace(/^https?:\/\/[^/]+/, '');
            fetch(location.origin + path, {
                method: req.method || 'GET',
                headers: headers,
                credentials: 'include',
                body: req.body !== undefined && req.body !== null ? JSON.stringify(req.body) : undefined,
            }).then(function (r) {
                return r.text().then(function (t) {
                    GM_setValue(CHAVE_PROXY_RESP, { id: req.id, status: r.status, text: t, ts: Date.now() });
                });
            }).catch(function (err) {
                GM_setValue(CHAVE_PROXY_RESP, { id: req.id, status: 0, text: String(err && err.message || err), ts: Date.now() });
            });
        });
    }

    function _reqSisbDirect(method, url, token, body, extraHeaders) {
        return new Promise(function (resolve, reject) {
            var headers = Object.assign({ Accept: 'application/json' }, extraHeaders || {});
            if (body !== undefined && body !== null) headers['Content-Type'] = 'application/json';
            if (token) headers.Authorization = 'Bearer ' + token;

            if (_ehHostSisbajud()) {
                var path = url.replace(/^https?:\/\/[^/]+/, '');
                fetch(location.origin + path, {
                    method: method,
                    headers: headers,
                    credentials: 'include',
                    body: body !== undefined && body !== null ? JSON.stringify(body) : undefined,
                }).then(function (r) {
                    return r.text().then(function (t) {
                        var data = null;
                        try { data = t ? JSON.parse(t) : null; } catch (_) { data = t; }
                        resolve({ ok: r.ok, status: r.status, data: data, text: t });
                    });
                }).catch(reject);
                return;
            }

            if (typeof GM_xmlhttpRequest !== 'function') {
                reject(new Error('GM_xmlhttpRequest indisponível para acessar API SISBAJUD.'));
                return;
            }
            headers.Origin = 'https://sisbajud.pdpj.jus.br';
            headers.Referer = 'https://sisbajud.pdpj.jus.br/';
            GM_xmlhttpRequest({
                method: method,
                url: url,
                headers: headers,
                data: body !== undefined && body !== null ? JSON.stringify(body) : undefined,
                anonymous: !!token,
                timeout: 25000,
                onload: function (r) {
                    var t = r.responseText || '';
                    var data = null;
                    try { data = t ? JSON.parse(t) : null; } catch (_) { data = t; }
                    resolve({ ok: r.status >= 200 && r.status < 300, status: r.status, data: data, text: t });
                },
                onerror: function () { reject(new Error('Falha de rede na API SISBAJUD (' + method + ' ' + url + ')')); },
                ontimeout: function () { reject(new Error('Timeout na API SISBAJUD (' + method + ' ' + url + ')')); },
            });
        });
    }

    async function _reqSisb(method, url, token, body, extraHeaders) {
        if (!_ehHostSisbajud()) {
            // Prioriza delegação same-origin pela aba do SISBAJUD (evita 403 Invalid CORS no Firefox)
            var viaAba = await _requisitarViaAbaSisbajud(method, url, token, body, extraHeaders, 12000);
            if (viaAba && viaAba.status > 0) {
                return viaAba;
            }
        }
        var resp = await _reqSisbDirect(method, url, token, body, extraHeaders);
        if (resp && resp.status === 403 && !_ehHostSisbajud()) {
            var retryAba = await _requisitarViaAbaSisbajud(method, url, token, body, extraHeaders, 12000);
            if (retryAba && retryAba.status > 0) return retryAba;
        }
        return resp;
    }

    _instalarProxyNaAbaSisbajud();

    async function _carregarDadosProcessoPje() {
        var api = window.PjeActionsApi;
        if (!api || typeof api.getIdProcesso !== 'function') {
            throw new Error('PjeActionsApi indisponível nesta página.');
        }
        var idProc = api.getIdProcesso();
        if (!idProc) throw new Error('Abra um processo no PJe para usar SISBAJUD DADOS.');

        var [rProc, rPartes] = await Promise.all([
            api.pjeFetch('/pje-comum-api/api/processos/id/' + idProc),
            api.pjeFetch('/pje-comum-api/api/processos/id/' + idProc + '/partes'),
        ]);
        var proc = (rProc && rProc.data) || {};
        var partes = (rPartes && rPartes.data) || {};
        var ativos = Array.isArray(partes.ATIVO) ? partes.ATIVO : (Array.isArray(partes.ativo) ? partes.ativo : []);
        var passivos = Array.isArray(partes.PASSIVO) ? partes.PASSIVO : (Array.isArray(partes.passivo) ? partes.passivo : []);

        var normalizarParte = function (p) {
            var doc = digitos(p.documento || p.cpf || p.cnpj || '');
            var repsRaw = Array.isArray(p.representantes) ? p.representantes
                : (Array.isArray(p.advogados) ? p.advogados : []);
            var advs = [];
            var seenAdv = new Set();
            repsRaw.forEach(function (r) {
                if (!r || typeof r !== 'object') return;
                var dAdv = digitos(r.documento || r.cpf || r.cnpj || '');
                var nAdv = String(r.nome || '').trim();
                if (!nAdv || !dAdv || seenAdv.has(dAdv)) return;
                seenAdv.add(dAdv);
                advs.push({
                    nome: nAdv,
                    cpfcnpj: dAdv,
                    docFormatado: fmtDoc(dAdv),
                    oab: String(r.numeroOab || r.oab || '').trim(),
                });
            });
            return {
                nome: String(p.nome || '').trim(),
                cpfcnpj: doc,
                docFormatado: fmtDoc(doc),
                advogados: advs,
            };
        };

        var autor0 = ativos[0] || {};
        var docAutor = digitos(autor0.documento || autor0.cpf || autor0.cnpj || '');
        var passivosNorm = passivos.map(normalizarParte).filter(function (p) { return p.nome && p.cpfcnpj; });
        var ativosNorm = ativos.map(normalizarParte).filter(function (p) { return p.nome && p.cpfcnpj; });

        return {
            idProc: String(idProc),
            numero: String(proc.numero || proc.numeroProcesso || '').trim(),
            autor: { nome: String(autor0.nome || '').trim(), cpfcnpj: docAutor },
            passivos: passivosNorm,
            ativos: ativosNorm,
        };
    }

    function _normTxt(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
    }

    function _obterSenhaBridge() {
        return new Promise(function (resolve) {
            if (typeof GM_xmlhttpRequest !== 'function') { resolve(''); return; }
            GM_xmlhttpRequest({
                method: 'GET',
                url: BRIDGE_SENHA_URL,
                timeout: 1500,
                onload: function (r) {
                    try {
                        var j = JSON.parse(r.responseText || '{}');
                        if (r.status === 200 && j && j.ok && j.senha) {
                            resolve(String(j.senha));
                            return;
                        }
                    } catch (_) {}
                    resolve('');
                },
                onerror: function () { resolve(''); },
                ontimeout: function () { resolve(''); },
            });
        });
    }

    async function _obterSenhaSisbajud() {
        var viaBridge = await _obterSenhaBridge();
        if (viaBridge) return { senha: viaBridge, origem: 'bridge/env' };
        var salva = String(
            _gmGet(CHAVE_SENHA, '') ||
            _gmGet('BP_PASS', '') ||
            _gmGet('sisbajud_senha', '') ||
            _gmGet(CHAVE_PROT, '') ||
            ''
        ).trim();
        if (salva) return { senha: salva, origem: 'tampermonkey' };
        return { senha: '', origem: '' };
    }

    async function _obterJuizesEOrgao(token) {
        var jwt = _decodeJwtPayload(token) || {};
        var cpfOp = digitos(jwt.preferred_username || jwt.cpf || jwt.sub || '');
        var urlJuiz = BASE_V1 + '/delegacao-protocolizacao/ativa/juiz' + (cpfOp ? '?cpfAssessor=' + cpfOp : '');
        var rJuiz = await _reqSisb('GET', urlJuiz, token).catch(function () { return { ok: false, data: [] }; });
        var juizes = Array.isArray(rJuiz.data) ? rJuiz.data : (rJuiz.data && Array.isArray(rJuiz.data.content) ? rJuiz.data.content : []);
        var juizOtavio = juizes.find(function (j) { return _normTxt(j && j.nome).includes(JUIZ_PADRAO_TERMO); }) || juizes[0] || null;
        return {
            juizes: juizes,
            juizPadrao: juizOtavio,
            codigoOrgao: CODIGO_ORGAO_PADRAO,
        };
    }

    async function _copiarHtmlTexto(html, textoPlano) {
        try {
            if (navigator.clipboard && window.ClipboardItem) {
                var item = new ClipboardItem({
                    'text/html': new Blob([html], { type: 'text/html' }),
                    'text/plain': new Blob([textoPlano], { type: 'text/plain' }),
                });
                await navigator.clipboard.write([item]);
                return true;
            }
        } catch (_) {}
        try {
            if (typeof GM_setClipboard === 'function') {
                GM_setClipboard(html, 'html');
                return true;
            }
        } catch (_) {}
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(textoPlano);
                return true;
            }
        } catch (_) {}
        return false;
    }

    function _extrairProtocoloDeObj(obj) {
        if (!obj) return '';
        if (Array.isArray(obj)) {
            for (var i = 0; i < obj.length; i++) {
                var p = _extrairProtocoloDeObj(obj[i]);
                if (p) return p;
            }
            return '';
        }
        if (typeof obj === 'object') {
            var campos = ['protocolo', 'numeroProtocolo', 'codigoProtocolo', 'numero_protocolo', 'protocoloOrdem'];
            for (var j = 0; j < campos.length; j++) {
                var v = obj[campos[j]];
                if (v && String(v).trim()) return String(v).trim();
            }
            if (obj.content) {
                var pc = _extrairProtocoloDeObj(obj.content);
                if (pc) return pc;
            }
            if (obj.resultado) {
                var pr = _extrairProtocoloDeObj(obj.resultado);
                if (pr) return pr;
            }
        }
        var m = String(typeof obj === 'string' ? obj : JSON.stringify(obj)).match(/\b(20\d{12,20})\b/);
        return m ? m[1] : '';
    }

    function _montarRelatorioHtml({ numero, protocolo, itensReq, pesquisadas, semRelacionamento }) {
        var titulo = 'Dados da Requisição de Informações (SISBAJUD):';
        var linhas = [
            `<p ${P_STYLE}><strong>${esc(titulo)}</strong></p>`,
            `<p ${P_STYLE}>Número do processo: <strong>${esc(numero)}</strong></p>`,
            `<p ${P_STYLE}>Protocolo: <strong>${esc(protocolo || '')}</strong></p>`,
            `<p ${P_STYLE}>Informações requisitadas: <strong>${esc(itensReq.join(', '))}</strong></p>`,
            `<p ${P_STYLE}><strong>Partes pesquisadas:</strong></p>`,
        ];
        pesquisadas.forEach(function (pp) {
            var df = fmtDoc(pp.cpfCnpjPessoaPesquisada);
            linhas.push(`<p ${P_STYLE}><strong>${esc(pp.nomePessoaPesquisada)}${df ? ' - ' + esc(df) : ''}</strong></p>`);
        });
        linhas.push(`<p ${P_STYLE}>Notas:</p>`);
        linhas.push(`<p ${P_STYLE}>-Por padrão é consultado CNPJ raiz.</p>`);
        if (semRelacionamento && semRelacionamento.length) {
            linhas.push(`<p ${P_STYLE}>-Excluída(s) da ordem por não ter relacionamento bancário: ${esc(semRelacionamento.join(', '))}</p>`);
        }
        var html = linhas.join('');
        var tmp = document.createElement('div');
        tmp.innerHTML = html;
        var textoPlano = Array.from(tmp.querySelectorAll('p')).map(function (p) { return p.textContent.trim(); }).join('\n');
        return { html: html, textoPlano: textoPlano };
    }

    async function executar({
        dadosProc,
        partesSelecionadas,
        solicitaEndereco = true,
        solicitaSaldo = false,
        solicitaSaldoConsolidado = true,
        solicitaRelacao = false,
        solicitaContaEncerrada = false,
        juizCpf,
        juizNome,
        codigoOrgao,
        chaveProtocolo = '',
        onStatus,
    }) {
        var st = function (m) { if (typeof onStatus === 'function') onStatus(m); log(m); };
        var token = _lerTokenSisb();
        var jwt0 = token ? _decodeJwtPayload(token) : null;
        if (!token || (jwt0 && jwt0.exp && jwt0.exp * 1000 < Date.now())) {
            token = await _pedirTokenParaAbaSisbajud(1800) || token;
        }
        if (!token) throw new Error('Token SISBAJUD ausente. Abra o SISBAJUD logado em outra aba e tente novamente.');

        var jwt = _decodeJwtPayload(token) || {};
        if (jwt.exp && jwt.exp * 1000 < Date.now()) {
            throw new Error('Token SISBAJUD expirado. Atualize/reabra a aba do SISBAJUD para renovar o login.');
        }
        var cpfOperador = digitos(jwt.preferred_username || jwt.cpf || jwt.sub || '');
        var nomeOperador = String(jwt.name || jwt.nome || 'Operador').trim();
        if (!cpfOperador) throw new Error('CPF do operador não identificado no token SISBAJUD.');

        if (!partesSelecionadas || !partesSelecionadas.length) {
            throw new Error('Selecione ao menos uma parte do polo passivo.');
        }
        if (!solicitaEndereco && !solicitaSaldo && !solicitaRelacao) {
            throw new Error('Selecione ao menos um tipo de informação (Endereços, Saldo ou Agências/Contas).');
        }

        st('Consultando relacionamentos bancários (' + partesSelecionadas.length + ' parte(s))...');
        var pessoasPesquisadas = [];
        var semRelacionamento = [];
        var errosRelacionamento = [];
        for (var i = 0; i < partesSelecionadas.length; i++) {
            var p = partesSelecionadas[i];
            var doc = digitos(p.cpfcnpj);
            var chaves = doc.length === 14 ? [doc.slice(0, 8), doc] : [doc];
            var contasRaw = [];
            var erroHttpParte = '';
            for (var cIdx = 0; cIdx < chaves.length; cIdx++) {
                var chaveRel = chaves[cIdx];
                var urlRel = BASE_V1 + '/relacionamento/ativo/' + chaveRel + '?cpfUsuarioSolicitante=' + cpfOperador;
                var rRel = await _reqSisb('GET', urlRel, token);
                log('relacionamento', p.nome, chaveRel, 'HTTP', rRel.status, rRel.ok ? ('contas=' + ((rRel.data && Array.isArray(rRel.data.contas)) ? rRel.data.contas.length : '?')) : String(rRel.text || '').slice(0, 160));
                if (rRel.status === 401 || rRel.status === 403) {
                    throw new Error('Sessão SISBAJUD expirada ou sem permissão (HTTP ' + rRel.status + '). Atualize (F5) a aba do SISBAJUD e tente novamente.');
                }
                if (rRel.ok && rRel.data && typeof rRel.data === 'object') {
                    var listaC = Array.isArray(rRel.data.contas) ? rRel.data.contas
                        : (Array.isArray(rRel.data.relacionamentos) ? rRel.data.relacionamentos : []);
                    if (listaC.length) {
                        contasRaw = listaC;
                        erroHttpParte = '';
                        break;
                    }
                } else if (rRel.status >= 400 && rRel.status !== 404) {
                    erroHttpParte = 'HTTP ' + rRel.status + ': ' + String(rRel.text || '').slice(0, 140);
                }
            }
            if (erroHttpParte && !contasRaw.length) {
                errosRelacionamento.push(p.nome + ' (' + erroHttpParte + ')');
                continue;
            }
            if (!contasRaw.length) {
                semRelacionamento.push(p.nome);
                continue;
            }
            var contas = contasRaw.map(function (c) {
                return {
                    agencia: c.agencia,
                    numeroConta: c.numeroConta,
                    cnpjInstituicaoFinanceira: c.cnpjInstituicaoFinanceira,
                    nomeInstituicaoFinanceira: c.nomeInstituicaoFinanceira,
                    relacionamentoCCS: c.relacionamentoCCS,
                    ativo: c.ativo !== false,
                };
            });
            pessoasPesquisadas.push({
                cpfCnpjPessoaPesquisada: doc,
                nomePessoaPesquisada: p.nome,
                tipoPessoaPesquisada: doc.length === 11 ? 1 : 2,
                contas: contas,
            });
        }

        if (!pessoasPesquisadas.length) {
            if (errosRelacionamento.length) {
                throw new Error('Erro ao consultar relacionamentos no SISBAJUD: ' + errosRelacionamento.join('; '));
            }
            throw new Error('Nenhuma parte selecionada possui relacionamento bancário ativo.');
        }

        st('Salvando minuta de Requisição de Informações via API...');
        var cpfAutorEfetivo = digitos(dadosProc.autor && dadosProc.autor.cpfcnpj);
        var nomeAutorEfetivo = String((dadosProc.autor && dadosProc.autor.nome) || '').trim();
        var docsPesquisados = new Set(pessoasPesquisadas.map(function (pp) { return digitos(pp.cpfCnpjPessoaPesquisada); }));
        if (cpfAutorEfetivo && docsPesquisados.has(cpfAutorEfetivo)) {
            var passivosDisp = Array.isArray(dadosProc.passivos) ? dadosProc.passivos : [];
            var recSubst = passivosDisp.find(function (r) { return r && digitos(r.cpfcnpj) && !docsPesquisados.has(digitos(r.cpfcnpj)); })
                || passivosDisp[0];
            if (recSubst && digitos(recSubst.cpfcnpj)) {
                cpfAutorEfetivo = digitos(recSubst.cpfcnpj);
                nomeAutorEfetivo = String(recSubst.nome || '').trim();
                log('Autor selecionado como alvo — invertendo exequente para 1ª reclamada:', nomeAutorEfetivo, cpfAutorEfetivo);
            }
        }
        var payload = {
            ordemSigilosa: false,
            cpfUsuarioOperador: cpfOperador,
            nomeUsuarioOperador: nomeOperador,
            tipoOrdem: 2,
            nomeTribunal: 'Tribunal Regional do Trabalho da 2ª Região',
            codProcesso: dadosProc.numero,
            tipoAcao: 1,
            cpfCnpjAutor: cpfAutorEfetivo,
            nomeAutor: nomeAutorEfetivo,
            codJuiz: digitos(juizCpf),
            nomeJuiz: String(juizNome || '').trim(),
            codAssessor: cpfOperador,
            nomeAssessor: nomeOperador,
            codigoOrgaoCnj: String(codigoOrgao || '').trim(),
            solicitaEndereco: Boolean(solicitaEndereco),
            solicitaSaldo: Boolean(solicitaSaldo),
            solicitaSaldoConsolidado: Boolean(solicitaSaldo && solicitaSaldoConsolidado),
            valorLimiteSaldo: null,
            solicitaRelacao: Boolean(solicitaRelacao),
            solicitaContaEncerrada: Boolean(solicitaContaEncerrada),
            pessoasPesquisadas: pessoasPesquisadas,
        };

        var rSave = await _reqSisb('POST', BASE_V1 + '/ordem/minuta', token, payload);
        if (!rSave.ok || !rSave.data || !rSave.data.codigoMinuta) {
            throw new Error('Falha ao salvar minuta (HTTP ' + rSave.status + '): ' + String(rSave.text || '').slice(0, 220));
        }
        var codigoMinuta = rSave.data.codigoMinuta;
        var hashEntidade = rSave.data.hashControleEntidade;

        var protocolo = '';
        if (chaveProtocolo) {
            st('Protocolando minuta ' + codigoMinuta + ' via API...');
            var rProt = await _reqSisb(
                'PATCH',
                BASE_V2 + '/ordem/protocolo-resposta',
                token,
                [{ idMinuta: codigoMinuta, hashControleEntidade: hashEntidade }],
                { cpf: cpfOperador, chave: chaveProtocolo }
            );
            if (!rProt.ok) {
                throw new Error('Minuta salva (' + codigoMinuta + '), mas falha ao protocolar (HTTP ' + rProt.status + '): ' + String(rProt.text || '').slice(0, 220));
            }
            protocolo = _extrairProtocoloDeObj(rProt.data) || _extrairProtocoloDeObj(rProt.text);
            if (!protocolo) {
                st('Consultando protocolo gerado...');
                var rDet = await _reqSisb('GET', BASE_V1 + '/ordem/minuta/' + codigoMinuta, token).catch(function () { return { ok: false }; });
                if (rDet && rDet.ok) protocolo = _extrairProtocoloDeObj(rDet.data);
            }
            if (!protocolo) {
                var cnjDig = digitos(dadosProc.numero);
                var urlOrd = BASE_V1 + '/ordem?pageIndex=0&colunaAtiva=dataProtocolo&ordenacaoAsc=false&codProcesso=' + encodeURIComponent(cnjDig) + '&tipoOrdemInicial=2';
                var rOrd = await _reqSisb('GET', urlOrd, token).catch(function () { return { ok: false }; });
                if (rOrd && rOrd.ok) protocolo = _extrairProtocoloDeObj(rOrd.data);
            }
        }

        var itensReq = [];
        if (solicitaEndereco) itensReq.push('Endereços');
        if (solicitaSaldo) itensReq.push('Saldo' + (solicitaSaldoConsolidado ? ' (consolidado)' : ''));
        if (solicitaRelacao) itensReq.push('Relação de agências e contas' + (solicitaContaEncerrada ? ' (com encerradas)' : ''));

        var rel = _montarRelatorioHtml({
            numero: dadosProc.numero,
            protocolo: protocolo,
            itensReq: itensReq,
            pesquisadas: pessoasPesquisadas,
            semRelacionamento: semRelacionamento,
        });
        await _copiarHtmlTexto(rel.html, rel.textoPlano);

        var gigsObs = protocolo ? ('xs inff ' + protocolo) : 'xs inff';
        var gigsOk = false;
        try {
            if (window.PjeActionsApi && typeof window.PjeActionsApi.executarAcao === 'function' && dadosProc.idProc) {
                st('Criando GIGS 2,,' + gigsObs + '...');
                await window.PjeActionsApi.executarAcao('autogigs', {
                    tipo: 'prazo',
                    tipo_atividade: 'Prazo',
                    prazo: '2',
                    responsavel: '',
                    observacao: gigsObs,
                    salvar: 'sim',
                }, dadosProc.idProc);
                gigsOk = true;
                if (typeof window.PjeActionsApi.atualizarDomParcial === 'function') {
                    window.PjeActionsApi.atualizarDomParcial(['gigsAtividades'], dadosProc.idProc).catch(function () {});
                }
            }
        } catch (eGigs) {
            log('Aviso ao criar GIGS', gigsObs, eGigs && eGigs.message || eGigs);
        }

        return {
            ok: true,
            codigoMinuta: codigoMinuta,
            protocolo: protocolo,
            gigsObs: gigsObs,
            gigsOk: gigsOk,
            html: rel.html,
            textoPlano: rel.textoPlano,
            pesquisadas: pessoasPesquisadas,
            semRelacionamento: semRelacionamento,
        };
    }

    async function abrirModal() {
        var ID_MOD = 'pjeactions-sisb-dados-modal';
        var prev = document.getElementById(ID_MOD);
        if (prev) prev.remove();

        var token = _lerTokenSisb();
        if (!token) {
            _toast('⚠️ Token SISBAJUD não encontrado. Abra/logue no SISBAJUD em uma aba primeiro.', '#b45309', 5500);
            return;
        }

        var dadosProc;
        try {
            dadosProc = await _carregarDadosProcessoPje();
        } catch (e) {
            _toast('❌ ' + (e && e.message || e), '#dc2626', 5000);
            return;
        }

        var [metaSisb, credSenha] = await Promise.all([
            _obterJuizesEOrgao(token),
            _obterSenhaSisbajud(),
        ]);
        var juizes = metaSisb.juizes || [];
        var juizPadrao = metaSisb.juizPadrao || null;
        var chaveSalva = credSenha.senha || '';
        var origemSenha = credSenha.origem || '';

        var overlay = document.createElement('div');
        overlay.id = ID_MOD;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483645;background:rgba(15,23,42,.64);backdrop-filter:blur(2px);display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';
        overlay.addEventListener('click', function (e) { if (e.target === overlay) overlay.remove(); });

        var box = document.createElement('div');
        box.style.cssText = 'width:540px;max-width:96vw;max-height:90vh;background:#fff;border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.4);display:flex;flex-direction:column;overflow:hidden;border:1px solid #cbd5e1;color:#0f172a;';

        var hdr = document.createElement('div');
        hdr.style.cssText = 'background:#0f172a;color:#fff;padding:12px 16px;display:flex;align-items:center;justify-content:space-between;';
        hdr.innerHTML = '<div style="font-weight:700;font-size:13.5px;">📋 SISBAJUD — DADOS (Requisição de Informações)</div>';
        var btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#94a3b8;font-size:16px;cursor:pointer;';
        btnX.onclick = function () { overlay.remove(); };
        hdr.appendChild(btnX);

        var body = document.createElement('div');
        body.style.cssText = 'padding:14px 16px;overflow-y:auto;display:flex;flex-direction:column;gap:12px;font-size:12.5px;';

        var infoProc = document.createElement('div');
        infoProc.style.cssText = 'background:#f1f5f9;border:1px solid #e2e8f0;border-radius:8px;padding:8px 10px;font-size:12px;';
        infoProc.innerHTML = '<strong>Processo:</strong> ' + esc(dadosProc.numero) + ' &nbsp;|&nbsp; <strong>Autor:</strong> ' + esc(dadosProc.autor.nome || '—');
        body.appendChild(infoProc);

        // 1) Quais dados requisitar
        var secDados = document.createElement('div');
        secDados.style.cssText = 'border:1px solid #e2e8f0;border-radius:8px;padding:10px;display:flex;flex-direction:column;gap:6px;';
        secDados.innerHTML = '<div style="font-weight:700;color:#1e293b;margin-bottom:2px;">1. Informações a requisitar</div>';
        function mkChk(id, label, checked) {
            var l = document.createElement('label');
            l.style.cssText = 'display:flex;align-items:center;gap:7px;cursor:pointer;font-size:12.5px;';
            var cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.id = id;
            cb.checked = !!checked;
            l.append(cb, document.createTextNode(label));
            return { wrap: l, cb: cb };
        }
        var chkEnd = mkChk('sisb-req-end', 'Endereços', true);
        var chkSaldo = mkChk('sisb-req-saldo', 'Saldo (consolidado)', false);
        var chkRel = mkChk('sisb-req-rel', 'Relação de agências e contas', false);
        var chkEnc = mkChk('sisb-req-enc', 'Incluir contas encerradas', false);
        secDados.append(chkEnd.wrap, chkSaldo.wrap, chkRel.wrap, chkEnc.wrap);
        body.appendChild(secDados);

        // 2) Quais partes pesquisar (Reclamadas marcadas por padrão; Autores e Advogados desmarcados)
        var secPartes = document.createElement('div');
        secPartes.style.cssText = 'border:1px solid #e2e8f0;border-radius:8px;padding:10px;display:flex;flex-direction:column;gap:6px;';
        var hdrPartes = document.createElement('div');
        hdrPartes.style.cssText = 'display:flex;align-items:center;justify-content:space-between;';
        hdrPartes.innerHTML = '<span style="font-weight:700;color:#1e293b;">2. Partes e Advogados (' + dadosProc.passivos.length + ' recl. / ' + (dadosProc.ativos || []).length + ' autor)</span>';
        var grpToggle = document.createElement('div');
        grpToggle.style.cssText = 'display:flex;gap:6px;';
        var bAll = document.createElement('button');
        bAll.type = 'button'; bAll.textContent = 'Reclamadas';
        bAll.style.cssText = 'font-size:11px;padding:2px 7px;border:1px solid #cbd5e1;border-radius:4px;background:#fff;cursor:pointer;';
        var bNone = document.createElement('button');
        bNone.type = 'button'; bNone.textContent = 'Nenhuma';
        bNone.style.cssText = 'font-size:11px;padding:2px 7px;border:1px solid #cbd5e1;border-radius:4px;background:#fff;cursor:pointer;';
        grpToggle.append(bAll, bNone);
        hdrPartes.appendChild(grpToggle);
        secPartes.appendChild(hdrPartes);

        var listPartes = document.createElement('div');
        listPartes.style.cssText = 'max-height:210px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;padding-top:4px;';
        var cbsPartes = [];

        function adicionarBlocoParte(p, prefixoId, checkedPadrao, ehPassivo) {
            var bloco = document.createElement('div');
            bloco.style.cssText = 'display:flex;flex-direction:column;gap:3px;';
            var item = mkChk(prefixoId, p.nome + ' — ' + p.docFormatado, checkedPadrao);
            item.parte = p;
            item.ehPassivo = !!ehPassivo;
            cbsPartes.push(item);
            bloco.appendChild(item.wrap);

            if (p.advogados && p.advogados.length) {
                var det = document.createElement('details');
                det.style.cssText = 'margin-left:20px;font-size:11.5px;color:#475569;';
                var sum = document.createElement('summary');
                sum.textContent = 'Advogados (' + p.advogados.length + ')';
                sum.style.cssText = 'cursor:pointer;user-select:none;color:#0369a1;font-weight:600;';
                det.appendChild(sum);
                var advList = document.createElement('div');
                advList.style.cssText = 'display:flex;flex-direction:column;gap:3px;padding:4px 0 2px 10px;';
                p.advogados.forEach(function (adv, aIdx) {
                    var rotAdv = adv.nome + ' — ' + adv.docFormatado + (adv.oab ? ' (OAB ' + adv.oab + ')' : '');
                    var itAdv = mkChk(prefixoId + '-adv-' + aIdx, rotAdv, false);
                    itAdv.wrap.style.fontSize = '11.5px';
                    itAdv.parte = adv;
                    itAdv.ehPassivo = false;
                    cbsPartes.push(itAdv);
                    advList.appendChild(itAdv.wrap);
                });
                det.appendChild(advList);
                bloco.appendChild(det);
            }
            listPartes.appendChild(bloco);
        }

        dadosProc.passivos.forEach(function (p, idx) {
            adicionarBlocoParte(p, 'sisb-pass-' + idx, true, true);
        });

        if (dadosProc.ativos && dadosProc.ativos.length) {
            var sepAtivo = document.createElement('div');
            sepAtivo.textContent = 'Polo Ativo (Autor)';
            sepAtivo.style.cssText = 'margin-top:6px;padding-top:6px;border-top:1px dashed #cbd5e1;font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:.3px;';
            listPartes.appendChild(sepAtivo);
            dadosProc.ativos.forEach(function (p, idx) {
                adicionarBlocoParte(p, 'sisb-ativ-' + idx, false, false);
            });
        }

        bAll.onclick = function () { cbsPartes.forEach(function (x) { x.cb.checked = !!x.ehPassivo; }); };
        bNone.onclick = function () { cbsPartes.forEach(function (x) { x.cb.checked = false; }); };
        secPartes.appendChild(listPartes);
        body.appendChild(secPartes);

        // 3) Juiz + Chave de protocolo
        var secAuth = document.createElement('div');
        secAuth.style.cssText = 'border:1px solid #e2e8f0;border-radius:8px;padding:10px;display:grid;grid-template-columns:1fr 1fr;gap:8px;';
        var wJuiz = document.createElement('label');
        wJuiz.style.cssText = 'display:flex;flex-direction:column;gap:4px;font-size:11.5px;font-weight:600;color:#334155;';
        wJuiz.textContent = 'Juiz Solicitante';
        var selJuiz = document.createElement('select');
        selJuiz.style.cssText = 'padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;background:#fff;';
        juizes.forEach(function (j) {
            var o = document.createElement('option');
            o.value = digitos(j.cpf || '');
            o.textContent = j.nome || j.cpf || 'Juiz';
            if (juizPadrao && digitos(j.cpf || '') === digitos(juizPadrao.cpf || '')) o.selected = true;
            selJuiz.appendChild(o);
        });
        wJuiz.appendChild(selJuiz);

        var wChave = document.createElement('label');
        wChave.style.cssText = 'display:flex;flex-direction:column;gap:4px;font-size:11.5px;font-weight:600;color:#334155;';
        wChave.textContent = origemSenha
            ? 'Senha SISBAJUD (✓ carregada via ' + origemSenha + ')'
            : 'Senha SISBAJUD (protocolar)';
        var inpChave = document.createElement('input');
        inpChave.type = 'password';
        inpChave.value = chaveSalva;
        inpChave.placeholder = origemSenha ? 'Carregada automaticamente' : 'Digite 1x (salva no Tampermonkey)';
        inpChave.style.cssText = 'padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;';
        wChave.appendChild(inpChave);
        secAuth.append(wJuiz, wChave);
        body.appendChild(secAuth);

        var statusBox = document.createElement('div');
        statusBox.style.cssText = 'display:none;padding:8px 10px;border-radius:8px;font-size:12px;white-space:pre-wrap;line-height:1.45;';
        body.appendChild(statusBox);

        var ftr = document.createElement('div');
        ftr.style.cssText = 'padding:10px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;';
        var btnFechar = document.createElement('button');
        btnFechar.type = 'button';
        btnFechar.textContent = 'Fechar';
        btnFechar.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;color:#334155;font-size:12px;font-weight:600;cursor:pointer;';
        btnFechar.onclick = function () { overlay.remove(); };

        var btnExec = document.createElement('button');
        btnExec.type = 'button';
        btnExec.textContent = '🚀 Criar e Protocolar via API';
        btnExec.style.cssText = 'padding:7px 14px;border:none;border-radius:6px;background:#0284c7;color:#fff;font-size:12px;font-weight:700;cursor:pointer;';

        btnExec.onclick = async function () {
            var seenDocs = new Set();
            var selecionadas = [];
            cbsPartes.forEach(function (x) {
                if (!x.cb.checked || !x.parte) return;
                var d = digitos(x.parte.cpfcnpj);
                if (!d || seenDocs.has(d)) return;
                seenDocs.add(d);
                selecionadas.push(x.parte);
            });
            var optJuiz = selJuiz.options[selJuiz.selectedIndex];
            var jCpf = optJuiz ? optJuiz.value : '';
            var jNome = optJuiz ? optJuiz.textContent : '';
            var chave = inpChave.value.trim();
            if (!chave) {
                statusBox.style.display = 'block';
                statusBox.style.background = '#fef2f2';
                statusBox.style.border = '1px solid #fecaca';
                statusBox.style.color = '#991b1b';
                statusBox.textContent = '⚠️ Informe a senha do SISBAJUD (1x) para protocolar automaticamente. Ela ficará salva no Tampermonkey.';
                inpChave.focus();
                return;
            }
            if (jCpf) _gmSet(CHAVE_JUIZ, jCpf);
            if (chave) {
                _gmSet(CHAVE_SENHA, chave);
                _gmSet(CHAVE_PROT, chave);
            }

            btnExec.disabled = true;
            btnExec.style.opacity = '0.6';
            statusBox.style.display = 'block';
            statusBox.style.background = '#eff6ff';
            statusBox.style.border = '1px solid #bfdbfe';
            statusBox.style.color = '#1e3a8a';
            statusBox.textContent = '⏳ Iniciando requisição via API SISBAJUD...';

            try {
                var res = await executar({
                    dadosProc: dadosProc,
                    partesSelecionadas: selecionadas,
                    solicitaEndereco: chkEnd.cb.checked,
                    solicitaSaldo: chkSaldo.cb.checked,
                    solicitaSaldoConsolidado: true,
                    solicitaRelacao: chkRel.cb.checked,
                    solicitaContaEncerrada: chkEnc.cb.checked,
                    juizCpf: jCpf,
                    juizNome: jNome,
                    codigoOrgao: metaSisb.codigoOrgao,
                    chaveProtocolo: chave,
                    onStatus: function (m) { statusBox.textContent = '⏳ ' + m; },
                });
                statusBox.style.background = '#f0fdf4';
                statusBox.style.border = '1px solid #bbf7d0';
                statusBox.style.color = '#14532d';
                statusBox.textContent = (res.protocolo
                    ? '✅ Protocolada! Protocolo: ' + res.protocolo + (res.gigsOk ? ' | GIGS criado: 2,,' + res.gigsObs : '') + ' (relatório copiado)\n\n'
                    : '✅ Minuta salva (código ' + res.codigoMinuta + (res.gigsOk ? ' | GIGS: 2,,' + res.gigsObs : '') + '; relatório copiado)\n\n')
                    + res.textoPlano;
                _toast(res.protocolo ? '✅ SISBAJUD DADOS protocolado: ' + res.protocolo : '✅ SISBAJUD DADOS salvo: ' + res.codigoMinuta, '#16a34a', 5500);
            } catch (err) {
                statusBox.style.background = '#fef2f2';
                statusBox.style.border = '1px solid #fecaca';
                statusBox.style.color = '#991b1b';
                statusBox.textContent = '❌ ' + (err && err.message || err);
            } finally {
                btnExec.disabled = false;
                btnExec.style.opacity = '1';
            }
        };

        ftr.append(btnFechar, btnExec);
        box.append(hdr, body, ftr);
        overlay.appendChild(box);
        document.body.appendChild(overlay);
    }

    window.SisbRequisicaoDados = {
        abrirModal: abrirModal,
        executar: executar,
    };
})();
