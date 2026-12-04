// Módulo Infojud Pro - Integrado ao PJeTools
(function () {
    'use strict';

    // ── APIs de storage: usa GM_setValue/getValue reais (cross-origin no TM)
    // Fallback para localStorage apenas se GM não disponível (contexto fora do TM)
    const _gmSet = (typeof GM_setValue !== 'undefined')
        ? (k, v) => GM_setValue(k, String(v))
        : (k, v) => localStorage.setItem(k, String(v));

    const _gmGet = (typeof GM_getValue !== 'undefined')
        ? (k, d = null) => { const v = GM_getValue(k, d); return v !== null && v !== undefined ? v : d; }
        : (k, d = null) => { const v = localStorage.getItem(k); return v !== null ? v : d; };

    // GM_openInTab abre com foco e mantém referência; fallback para window.open
    const _gmOpenTab = (typeof GM_openInTab !== 'undefined')
        ? (url, opts) => GM_openInTab(url, opts)
        : (url, _opts) => window.open(url, '_blank');
    // ────────────────────────────────────────────────────────────────

    // contexto de execução real da página (unsafeWindow quando disponível)
    const _win = (typeof unsafeWindow !== 'undefined') ? unsafeWindow : window;
    try { _win.__infojudModuleLoaded = true; } catch (e) {}
    console.log('[Infojud] module loaded and registered on window');
    const URL_ATUAL = window.location.href;
    const URL_BASE_CNPJ = 'https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/detalheNICNPJ.asp?NI=';
    const URL_BASE_CPF = 'https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/detalheNICPF.asp?NI=';
    const URL_DECJUIZ_APP = 'https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=5032&origem=pesquisa';

    _win.abrirDecjuizEcac = function () {
        _gmOpenTab(URL_DECJUIZ_APP, { active: true, insert: true });
        return URL_DECJUIZ_APP;
    };

    function _decodificarHtmlHttp(resp) {
        try {
            const hdrs = String(resp.responseHeaders || '');
            const m = hdrs.match(/content-type:[^\r\n]*charset=([^\s;]+)/i);
            const charset = m ? m[1].trim().toLowerCase() : '';
            if (resp.response instanceof ArrayBuffer) {
                if (charset.includes('8859') || charset.includes('1252') || charset.includes('latin')) {
                    return new TextDecoder('iso-8859-1').decode(resp.response);
                }
                if (charset.includes('utf')) {
                    return new TextDecoder('utf-8').decode(resp.response);
                }
                // Classic ASP do Decjuiz retorna "Content-Type: text/html" sem charset em ISO-8859-1.
                // Tenta UTF-8 estrito (fatal: true); se houver byte Latin-1 (ex.: 0xe7 em "Endereço"), usa iso-8859-1.
                try {
                    return new TextDecoder('utf-8', { fatal: true }).decode(resp.response);
                } catch (_) {
                    return new TextDecoder('iso-8859-1').decode(resp.response);
                }
            }
        } catch (e) {}
        return String(resp.responseText || '');
    }

    function _ehPaginaLoginEcac(finalUrl, html) {
        const u = String(finalUrl || '').toLowerCase();
        if (u.includes('/autenticacao/') || u.includes('acesso.gov.br')) return true;
        const h = String(html || '');
        return /autenticacao\/login/i.test(h) || /Formul[aá]rio de login\./i.test(h);
    }

    function _gmGetHtmlDecjuiz(url) {
        if (typeof GM_xmlhttpRequest !== 'function') {
            return Promise.resolve({ ok: false, motivo: 'sem_gm_xhr' });
        }
        return new Promise((resolve) => {
            try {
                GM_xmlhttpRequest({
                    method: 'GET',
                    url: url,
                    responseType: 'arraybuffer',
                    timeout: 20000,
                    onload: (resp) => {
                        const status = resp.status || 0;
                        const finalUrl = resp.finalUrl || url;
                        const html = _decodificarHtmlHttp(resp);
                        if (status === 401 || status === 403 || _ehPaginaLoginEcac(finalUrl, html)) {
                            resolve({ ok: false, motivo: 'nao_autenticado', status, finalUrl });
                            return;
                        }
                        if (status < 200 || status >= 300) {
                            resolve({ ok: false, motivo: 'http_erro', status, finalUrl });
                            return;
                        }
                        resolve({ ok: true, status, finalUrl, html });
                    },
                    onerror: () => resolve({ ok: false, motivo: 'erro_rede' }),
                    ontimeout: () => resolve({ ok: false, motivo: 'timeout' })
                });
            } catch (e) {
                resolve({ ok: false, motivo: 'excecao', erro: String(e && e.message || e) });
            }
        });
    }

    async function _consultarInfojudViaHttp(docNumerico) {
        const doc = apenasNumeros(docNumerico);
        if (doc.length !== 11 && doc.length !== 14) {
            return { ok: false, motivo: 'doc_invalido' };
        }
        const parser = new DOMParser();

        if (doc.length === 11) {
            const rCpf = await _gmGetHtmlDecjuiz(URL_BASE_CPF + encodeURIComponent(doc));
            if (!rCpf.ok) return rCpf;
            const docHtml = parser.parseFromString(rCpf.html, 'text/html');
            const texto = (docHtml.body && docHtml.body.textContent) || '';
            if (texto.includes('Nenhum registro') || texto.includes('Erro')) {
                return { ok: false, motivo: 'nenhum_registro' };
            }
            const cpfDados = extrairDadosCPFPage(docHtml);
            if (cpfDados.cep || cpfDados.rua || cpfDados.endRaw) {
                cpfDados.tipoOrigem = 'CPF_DIRETO';
                return { ok: true, via: 'http', dados: cpfDados };
            }
            return { ok: false, motivo: 'dados_incompletos' };
        }

        // CNPJ (14 dígitos) + busca automática do sócio responsável via HTTP
        const rCnpj = await _gmGetHtmlDecjuiz(URL_BASE_CNPJ + encodeURIComponent(doc));
        if (!rCnpj.ok) return rCnpj;
        const docCnpj = parser.parseFromString(rCnpj.html, 'text/html');
        const textoCnpj = (docCnpj.body && docCnpj.body.textContent) || '';
        if (textoCnpj.includes('Nenhum registro') || textoCnpj.includes('Erro')) {
            return { ok: false, motivo: 'nenhum_registro' };
        }
        const cnpjDados = extrairDadosCNPJPage(docCnpj);
        const cpfResp = cnpjDados.cpfResponsavel || '';

        if (cpfResp && cpfResp.length === 11) {
            await wait(250);
            const rSocio = await _gmGetHtmlDecjuiz(URL_BASE_CPF + encodeURIComponent(cpfResp));
            if (rSocio.ok) {
                const docSocio = parser.parseFromString(rSocio.html, 'text/html');
                const textoSocio = (docSocio.body && docSocio.body.textContent) || '';
                if (!textoSocio.includes('Nenhum registro') && !textoSocio.includes('Erro')) {
                    const cpfDados = extrairDadosCPFPage(docSocio);
                    if (cpfDados.cep || cpfDados.rua || cpfDados.endRaw) {
                        const merged = Object.assign({}, cnpjDados, cpfDados, { tipoOrigem: 'CNPJ_NORMAL' });
                        return { ok: true, via: 'http', dados: merged };
                    }
                }
            }
        }

        if (cnpjDados.empresaNome && (cnpjDados.empresaEnderecoRaw || cnpjDados.empresaCep)) {
            cnpjDados.tipoOrigem = 'CNPJ_NORMAL';
            return { ok: true, via: 'http', dados: cnpjDados };
        }
        return { ok: false, motivo: 'dados_incompletos' };
    }

    _win.consultarInfojudHttp = _consultarInfojudViaHttp;

    // API pública para outros módulos abrirem uma consulta Infojud.
    _win.consultarInfojud = function (numero) {
        const documento = apenasNumeros(numero);
        if (documento.length !== 11 && documento.length !== 14) {
            throw new Error('Informe um CPF com 11 números ou CNPJ com 14 números.');
        }
        const base = documento.length === 11 ? URL_BASE_CPF : URL_BASE_CNPJ;
        const url = base + encodeURIComponent(documento);
        _gmOpenTab(url, { active: true, insert: true });
        return url;
    };

    // Saída em formato de minuta para o painel AUD:
    // NOME, CPF nº XXX.XXX.XXX-XX, residente no endereço: AV X 72 BAIRRO, CEP XXXXXXXX - CIDADE/UF.
    function textoMinutaAud(d, forcarPf = false) {
        if ((d.empresaNome || d.cnpj) && !forcarPf) return montarRelatorio(d);
        const num = (d.numero && d.numero !== 'S/N') ? d.numero : '';
        const endereco = [d.rua, num, d.complemento].filter(Boolean).join(' ').trim();
        const local = [d.municipio, d.uf].filter(Boolean).join('/');
        const partes = [d.nome, d.cpf ? ('CPF nº ' + formatarDocumento(d.cpf)) : '', endereco ? ('residente no endereço: ' + endereco) : ''];
        let texto = partes.filter(Boolean).join(', ');
        if (d.cep) texto += ', CEP ' + apenasNumeros(d.cep);
        if (local) texto += ' - ' + local;
        return texto + '.';
    }

    _win.consultarInfojudComRetorno = async function (numero) {
        const documento = apenasNumeros(numero);
        if (documento.length !== 11 && documento.length !== 14) {
            return Promise.reject(new Error('Informe um CPF com 11 números ou CNPJ com 14 números.'));
        }
        const chave = 'GOD_AUD_' + Date.now();

        // Tentativa 1: HTTP direto pós-login (sem abrir aba)
        const httpRes = await _consultarInfojudViaHttp(documento);
        if (httpRes.ok && httpRes.dados) {
            console.log('[Infojud AUD] Dados obtidos via HTTP direto (sem aba):', httpRes.dados);
            return { texto: textoMinutaAud(httpRes.dados), dados: httpRes.dados, chave: chave, via: 'http' };
        }
        if (httpRes.motivo === 'nenhum_registro') {
            return Promise.reject(new Error('A Receita não retornou dados para o documento.'));
        }
        if (httpRes.motivo === 'nao_autenticado') {
            console.warn('[Infojud AUD] Sessão e-CAC inativa no HTTP direto — usando fallback por aba');
        }

        // Fallback por aba (fluxo legado)
        _gmSet('GOD_STATUS', 'STANDBY');
        _gmSet('GOD_DADOS_CAPTURA', '{}');
        _gmSet('GOD_TIPO_ORIGEM', documento.length === 11 ? 'CPF_DIRETO' : 'CNPJ_NORMAL');
        const url = (documento.length === 11 ? URL_BASE_CPF : URL_BASE_CNPJ) + encodeURIComponent(documento);
        console.log('[Infojud AUD] Abrindo consulta em segundo plano (fallback):', url);
        const aba = _gmOpenTab(url, { active: false, insert: true });
        return new Promise((resolve, reject) => {
            const inicio = Date.now();
            const fecharAba = () => {
                if (aba && typeof aba.close === 'function') {
                    try { aba.close(); } catch (e) {}
                }
            };
            const timer = setInterval(() => {
                const status = _gmGet('GOD_STATUS', '') || '';
                if (status.startsWith('DADOS_PRONTOS_')) {
                    clearInterval(timer);
                    try {
                        const dados = JSON.parse(_gmGet('GOD_DADOS_CAPTURA', '{}') || '{}');
                        console.log('[Infojud AUD] Dados recebidos da Receita:', dados);
                        resolve({ texto: textoMinutaAud(dados), dados: dados, chave: chave });
                    } catch (e) { reject(new Error('Dados Infojud inválidos: ' + e.message)); }
                    fecharAba();
                } else if (status.startsWith('PULAR_')) {
                    clearInterval(timer);
                    console.warn('[Infojud AUD] Receita sinalizou falha:', status);
                    reject(new Error('A Receita não retornou dados para o documento.'));
                    fecharAba();
                } else if (Date.now() - inicio > 60000) {
                    clearInterval(timer);
                    console.warn('[Infojud AUD] Timeout aguardando retorno:', status || 'sem status');
                    reject(new Error('Tempo esgotado aguardando a consulta Infojud.'));
                    fecharAba();
                }
            }, 400);
        });
    };

    const wait = (ms) => new Promise(r => setTimeout(r, ms));
    const normalizar = (txt) => (txt || '').normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase().replace(/\s+/g, ' ').trim();
    const apenasNumeros = (txt) => (txt || '').replace(/\D/g, '');

    function escapeHtml(s) {
        return String(s || '').replace(/[&<>"']/g, c => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;'
        }[c]));
    }

    function mostrarNotificacao(msg, cor = '#28a745', persistente = false) {
        const id = 'pje-tools-notif';
        let container = document.getElementById(id);
        if (!container) {
            container = document.createElement('div');
            container.id = id;
            container.style.cssText = `
                position: fixed; top: 20px; right: 20px; z-index: 2147483647;
                padding: 12px 20px; background: ${cor}; color: white;
                font-weight: bold; border-radius: 8px; box-shadow: 0 4px 15px rgba(0,0,0,0.3);
                font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 14px;
                transition: opacity 0.5s ease;
            `;
            document.body.appendChild(container);
        }
        container.style.opacity = '1';
        container.textContent = msg;

        if (!persistente) {
            setTimeout(() => { 
                container.style.opacity = '0'; 
                setTimeout(() => container.remove(), 500); 
            }, 3000);
        }
    }

    function similaridade(s1, s2) {
        s1 = s1.toUpperCase(); s2 = s2.toUpperCase();
        if (s1 === s2) return 1.0;
        const aliases = { 'JARDIM': 'JD', 'PARQUE': 'PQ', 'VILA': 'VL', 'AVENIDA': 'AV', 'RUA': 'R' };
        for (let [f, s] of Object.entries(aliases)) {
            if ((s1 === f && s2 === s) || (s1 === s && s2 === f)) return 0.95;
        }
        const costs = [];
        for (let i = 0; i <= s1.length; i++) {
            let lastValue = i;
            for (let j = 0; j <= s2.length; j++) {
                if (i === 0) costs[j] = j;
                else if (j > 0) {
                    let newValue = costs[j - 1];
                    if (s1.charAt(i - 1) !== s2.charAt(j - 1)) newValue = Math.min(Math.min(newValue, lastValue), costs[j]) + 1;
                    costs[j - 1] = lastValue; lastValue = newValue;
                }
            }
            if (i > 0) costs[s2.length] = lastValue;
        }
        return (Math.max(s1.length, s2.length) - costs[s2.length]) / parseFloat(Math.max(s1.length, s2.length));
    }

    function limparBairroFuzzy(complemento, bairroPJe) {
        if (!bairroPJe || !complemento) return complemento;
        const palavrasBairro = normalizar(bairroPJe).split(' ');
        const palavrasComp = normalizar(complemento).split(/[\s,\.-]+/);
        for (let i = 0; i <= palavrasComp.length - palavrasBairro.length; i++) {
            let matchCount = 0;
            for (let j = 0; j < palavrasBairro.length; j++) {
                if (similaridade(palavrasComp[i + j], palavrasBairro[j]) > 0.8) matchCount++;
            }
            if (matchCount / palavrasBairro.length > 0.7) {
                const trechoEncontrado = palavrasComp.slice(i, i + palavrasBairro.length).join('.*?');
                const regexRemove = new RegExp(trechoEncontrado + '.*?(\\s|$)', 'i');
                return complemento.replace(regexRemove, '').trim().replace(/^[-, \.\s]+/, '');
            }
        }
        return complemento;
    }

    function parseEndereco(endRaw) {
        const result = { rua: '', numero: 'S/N', complemento: '', raw: endRaw || '' };
        if (!endRaw) return result;
        const tokens = endRaw.replace(/\s+/g, ' ').trim().split(' ');
        const numeroIdx = tokens.findIndex(t => /^\d+$/.test(t));
        if (numeroIdx > -1) {
            result.rua = tokens.slice(0, numeroIdx).join(' ');
            result.numero = tokens[numeroIdx];
            let resto = tokens.slice(numeroIdx + 1).join(' ');
            if (resto.startsWith('-')) resto = resto.substring(1).trim();
            result.complemento = resto;
        } else {
            result.rua = endRaw.trim();
        }
        return result;
    }

    function formatarEnderecoRelatorio(end) {
        if (!end) return '';
        const parts = [];
        if (end.rua) parts.push(end.rua);
        if (end.numero && end.numero !== 'S/N') parts.push(end.numero);
        else if (end.numero === 'S/N') parts.push('S/N');
        if (end.complemento) parts.push(end.complemento);
        if (end.bairro) parts.push(end.bairro);
        let txt = parts.filter(Boolean).join(', ').trim();
        const cidUf = [end.municipio, end.uf].filter(Boolean).join('/');
        if (cidUf) txt += (txt ? ' - ' : '') + cidUf;
        if (end.cep) {
            const numCep = apenasNumeros(end.cep);
            const cepFmt = numCep.length === 8 ? `${numCep.slice(0, 5)}-${numCep.slice(5)}` : end.cep;
            txt += (txt ? ' - CEP: ' : 'CEP: ') + cepFmt;
        }
        return txt || end.raw || '';
    }

    function formatarDocumento(doc) {
        const apenas = apenasNumeros(doc || '');
        if (apenas.length === 14) return `${apenas.slice(0,2)}.${apenas.slice(2,5)}.${apenas.slice(5,8)}/${apenas.slice(8,12)}-${apenas.slice(12)}`;
        if (apenas.length === 11) return `${apenas.slice(0,3)}.${apenas.slice(3,6)}.${apenas.slice(6,9)}-${apenas.slice(9)}`;
        return doc || '';
    }

    const _CACHE_CEP_INFOJUD = new Map();
    const _ALIASES_SEMANTICO = {
        JARDIM: 'JD', PARQUE: 'PQ', VILA: 'VL', AVENIDA: 'AV', RUA: 'R',
        DOUTOR: 'DR', PROFESSOR: 'PROF', ENGENHEIRO: 'ENG', SANTA: 'STA',
        SANTO: 'STO', SAO: 'S', PRESIDENTE: 'PRES', GENERAL: 'GEN',
        CORONEL: 'CEL', CONSELHEIRO: 'CONS', BRIGADEIRO: 'BRIG'
    };
    const _STOPWORDS_SEMANTICO = new Set(['DE', 'DA', 'DO', 'DAS', 'DOS', 'E', 'A', 'O']);

    function formatarEnderecoPadraoAud(d, ehEmpresa = false) {
        let rua = '', num = '', comp = '', bairro = '', cep = '', municipio = '', uf = '', raw = '';
        if (ehEmpresa) {
            const ee = d.empresaEndereco || parseEndereco(d.empresaEnderecoRaw || '');
            rua = ee.rua || d.logradouro || '';
            num = ee.numero || '';
            comp = ee.complemento || d.complemento || '';
            bairro = d.bairro || '';
            cep = apenasNumeros(d.empresaCep || ee.cep || '');
            municipio = d.municipio || '';
            uf = d.uf || '';
            raw = d.empresaEnderecoRaw || '';
        } else {
            rua = d.rua || '';
            num = d.numero || '';
            comp = d.complemento || '';
            bairro = d.bairro || '';
            cep = apenasNumeros(d.cep || '');
            municipio = d.municipio || '';
            uf = d.uf || '';
            raw = d.endRaw || '';
        }
        const partes = [rua, (num && num !== 'S/N') ? num : '', comp].filter(Boolean);
        if (bairro && !partes.join(' ').toUpperCase().includes(bairro.toUpperCase())) partes.push(bairro);
        let txt = partes.join(' ').trim() || String(raw || '').trim();
        const local = [municipio, uf].filter(Boolean).join('/');
        if (cep) txt += (txt ? ', ' : '') + 'CEP ' + cep;
        if (local) txt += (txt ? ' - ' : '') + local;
        return txt || 'Endereço não informado';
    }

    async function buscarEnderecoPorCEPInfojud(cep) {
        let cepNum = apenasNumeros(cep);
        if (cepNum.length === 7) cepNum = '0' + cepNum;
        if (cepNum.length !== 8) return null;
        if (_CACHE_CEP_INFOJUD.has(cepNum)) return _CACHE_CEP_INFOJUD.get(cepNum);

        const fontes = [
            { nome: 'ViaCEP', url: 'https://viacep.com.br/ws/' + cepNum + '/json/' },
            { nome: 'BrasilAPI', url: 'https://brasilapi.com.br/api/cep/v2/' + cepNum },
            { nome: 'BrasilCEP', url: 'https://brasilcep.dev/v1/' + cepNum + '.json' }
        ];
        for (const fonte of fontes) {
            try {
                const resp = await fetch(fonte.url, { headers: { Accept: 'application/json' } });
                if (!resp.ok) continue;
                const d = await resp.json();
                if (!d || d.erro) continue;
                const res = {
                    logradouro: String(d.logradouro || d.street || d.address || '').trim(),
                    bairro: String(d.bairro || d.neighborhood || d.district || '').trim(),
                    municipio: String(d.localidade || d.city || '').trim(),
                    uf: String(d.uf || d.state || '').trim(),
                    cep: apenasNumeros(d.cep || cepNum) || cepNum
                };
                if (res.logradouro || res.municipio) {
                    _CACHE_CEP_INFOJUD.set(cepNum, res);
                    return res;
                }
            } catch (_) {}
        }
        _CACHE_CEP_INFOJUD.set(cepNum, null);
        return null;
    }

    function _tokensLogradouroSemantico(txt) {
        const limpo = normalizar(txt)
            .replace(/^(RUA|R\.?|AVENIDA|AV\.?|ALAMEDA|AL\.?|PRACA|PCA\.?|TRAVESSA|TV\.?|ESTRADA|EST\.?|RODOVIA|ROD\.?)\s+/, '')
            .replace(/[^A-Z0-9\s]/g, ' ')
            .trim();
        return limpo.split(/\s+/).filter(t => t && !_STOPWORDS_SEMANTICO.has(t)).map(t => _ALIASES_SEMANTICO[t] || t);
    }

    function _logradourosSemanticamenteIguais(rua1, rua2) {
        if (!rua1 || !rua2) return false;
        const t1 = _tokensLogradouroSemantico(rua1);
        const t2 = _tokensLogradouroSemantico(rua2);
        if (!t1.length || !t2.length) return false;
        const s1 = t1.join(' '), s2 = t2.join(' ');
        if (s1 === s2 || s1.includes(s2) || s2.includes(s1)) return true;
        if (similaridade(s1, s2) >= 0.75) return true;
        const set2 = new Set(t2);
        const inter = t1.filter(x => set2.has(x)).length;
        if (inter / Math.min(t1.length, t2.length) >= 0.70) return true;
        const hits = t1.filter(a => t2.some(b => similaridade(a, b) >= 0.82)).length;
        return (hits / t1.length) >= 0.75;
    }

    function _extrairCamposEndAutuacao(endObj) {
        if (typeof endObj === 'string') {
            const p = parseEndereco(endObj);
            const mCep = endObj.match(/\b(\d{5}-?\d{3})\b/);
            return {
                rua: p.rua || '',
                numero: p.numero === 'S/N' ? '' : (p.numero || ''),
                cep: mCep ? apenasNumeros(mCep[1]) : ''
            };
        }
        if (!endObj || typeof endObj !== 'object') return { rua: '', numero: '', cep: '' };
        const cepRaw = (endObj.cep && typeof endObj.cep === 'object')
            ? (endObj.cep.numero || endObj.cep.cep || '')
            : (endObj.cep || endObj.numeroCep || '');
        const rua = endObj.nomeLogradouro || endObj.logradouro || (endObj.cep && endObj.cep.nomeLogradouro) || endObj.rua || '';
        const num = String(endObj.numero || endObj.numeroEndereco || '').trim();
        return {
            rua: String(rua).trim(),
            numero: /^(|S\/N|SN|0)$/i.test(num) ? '' : num,
            cep: apenasNumeros(cepRaw)
        };
    }

    async function compararEnderecoSemanticoAsync(endAutObj, endInf) {
        const aut = _extrairCamposEndAutuacao(endAutObj);
        const numInf = String(endInf.numero || '').replace(/\D/g, '').replace(/^0+/, '');
        const numAut = String(aut.numero || '').replace(/\D/g, '').replace(/^0+/, '');
        if (numInf && numAut && numInf !== numAut) return false;
        if (_logradourosSemanticamenteIguais(aut.rua, endInf.rua)) return true;
        const cepInf = apenasNumeros(endInf.cep || '');
        const cepAut = apenasNumeros(aut.cep || '');
        if (cepInf && cepAut && cepInf === cepAut) return true;
        if (cepInf || cepAut) {
            const infoInf = cepInf ? await buscarEnderecoPorCEPInfojud(cepInf) : null;
            const infoAut = cepAut ? await buscarEnderecoPorCEPInfojud(cepAut) : null;
            const ruaCepInf = (infoInf && infoInf.logradouro) || endInf.rua;
            const ruaCepAut = (infoAut && infoAut.logradouro) || aut.rua;
            if (_logradourosSemanticamenteIguais(ruaCepAut, ruaCepInf)) return true;
            if (infoAut && _logradourosSemanticamenteIguais(infoAut.logradouro, endInf.rua)) return true;
            if (infoInf && _logradourosSemanticamenteIguais(aut.rua, infoInf.logradouro)) return true;
        }
        return false;
    }

    async function carregarMapaPartesAutuacao(idProc) {
        const mapa = new Map();
        if (!idProc) return mapa;
        try {
            const raw = await _fetchPartesProcesso(idProc);
            const lista = Array.isArray(raw) ? raw : Object.values(raw || {}).flat().filter(Boolean);
            for (const p of lista) {
                if (!p || typeof p !== 'object') continue;
                const doc = apenasNumeros(p.documento || p.numeroDocumentoPrincipal || p.cpf || p.cnpj || '');
                if (doc.length !== 11 && doc.length !== 14) continue;
                const enderecos = [];
                if (p.endereco) enderecos.push(p.endereco);
                if (Array.isArray(p.enderecos)) enderecos.push(...p.enderecos);
                const idPessoa = p.idPessoa || (p.pessoa && p.pessoa.id) || null;
                if (!enderecos.length && idPessoa) {
                    try {
                        const rEnd = await fetch(`/pje-comum-api/api/pessoas/id/${idPessoa}/enderecos?tamanhoPagina=20`, {
                            credentials: 'include', headers: _headers()
                        });
                        if (rEnd.ok) {
                            const data = await rEnd.json();
                            const arr = Array.isArray(data) ? data : (Array.isArray(data?.resultado) ? data.resultado : []);
                            enderecos.push(...arr);
                        }
                    } catch (_) {}
                }
                if (mapa.has(doc)) {
                    mapa.get(doc).enderecos.push(...enderecos);
                } else {
                    mapa.set(doc, { nome: p.nome || '', documento: doc, idPessoa, enderecos });
                }
            }
        } catch (e) {
            console.warn('[Infojud] Falha ao carregar partes para comparação de autuação:', e);
        }
        return mapa;
    }

    async function classificarEnderecoAutuacaoAsync(doc, endInf, mapaPartes) {
        if (!mapaPartes) return '';
        const dLimpo = apenasNumeros(doc);
        const parte = mapaPartes.get(dLimpo);
        if (!parte) return '[ainda não é parte do processo]';
        for (const endAut of (parte.enderecos || [])) {
            if (await compararEnderecoSemanticoAsync(endAut, endInf)) {
                return '[IGUAL DA AUTUAÇÃO]';
            }
        }
        return '[DIVERSO DA AUTUAÇÃO]';
    }

    function montarRelatorio(d, opts = {}) {
        const tagEmp = opts.tagEmpresa ? (' ' + opts.tagEmpresa) : '';
        const tagResp = opts.tagResponsavel ? (' ' + opts.tagResponsavel) : '';
        const tagPf = opts.tagPf ? (' ' + opts.tagPf) : '';
        const idxEmp = opts.idxEmpresa || 1;
        const idxEmp2d = String(idxEmp).padStart(2, '0');

        if (d.empresaNome || d.cnpj) {
            const linhas = [];
            const nomeEmp = (d.empresaNome || 'Empresa').trim();
            const cnpjFmt = formatarDocumento(d.cnpj || '');
            const endEmp = formatarEnderecoPadraoAud(d, true);
            linhas.push(`Empresa pesquisada ${idxEmp}: ${nomeEmp} (${cnpjFmt})`);
            linhas.push(`Endereço Infojud: ${endEmp}${tagEmp}`);

            const cpfResp = d.cpf || d.cpfResponsavel || '';
            if (cpfResp) {
                linhas.push(`Responsável no infojud: (${formatarDocumento(cpfResp)})`);
                if (d.nome || d.rua || d.endRaw) {
                    const audResp = textoMinutaAud(d, true);
                    linhas.push(`Dados do responsável da empresa ${idxEmp2d} no infojud: ${audResp}${tagResp}`);
                }
            }
            return linhas.join('\n');
        }

        const nomePf = (d.nome || 'Parte').trim();
        const cpfFmt = formatarDocumento(d.cpf || '');
        const endPf = formatarEnderecoPadraoAud(d, false);
        return `${nomePf} - ${cpfFmt}\nEndereço completo infojud: ${endPf}${tagPf}`;
    }

    async function montarRelatorioComAutuacao(d, mapaPartes, idxEmpresa = 1) {
        if (d.empresaNome || d.cnpj) {
            const ee = d.empresaEndereco || parseEndereco(d.empresaEnderecoRaw || '');
            const endEmp = { rua: ee.rua || d.logradouro || '', numero: ee.numero || '', cep: d.empresaCep || ee.cep || '' };
            const tagEmpresa = await classificarEnderecoAutuacaoAsync(d.cnpj, endEmp, mapaPartes);
            let tagResponsavel = '';
            const cpfResp = d.cpf || d.cpfResponsavel || '';
            if (cpfResp && (d.nome || d.rua || d.endRaw)) {
                const endResp = { rua: d.rua || '', numero: d.numero || '', cep: d.cep || '' };
                tagResponsavel = await classificarEnderecoAutuacaoAsync(cpfResp, endResp, mapaPartes);
            }
            return montarRelatorio(d, { idxEmpresa, tagEmpresa, tagResponsavel });
        }
        const endPf = { rua: d.rua || '', numero: d.numero || '', cep: d.cep || '' };
        const tagPf = await classificarEnderecoAutuacaoAsync(d.cpf, endPf, mapaPartes);
        return montarRelatorio(d, { tagPf });
    }

    function extrairDadosCNPJPage(rootDoc) {
        const docRef = rootDoc || document;
        const d = { empresaNome: '', empresaCep: '', empresaEnderecoRaw: '', empresaEndereco: null, cpfResponsavel: '', cnpj: '', logradouro: '', complemento: '', bairro: '', municipio: '', uf: '' };
        docRef.querySelectorAll('td.azulEsquerdaNeg').forEach(td => {
            const rawLabel = (td.textContent || '').replace(/:/g, '').trim();
            const label = normalizar(rawLabel);
            const valor = (td.nextElementSibling?.textContent || '').replace(/\s+/g, ' ').trim();
            if (label.includes('CPF') && label.includes('RESP')) d.cpfResponsavel = apenasNumeros(valor);
            if (label === 'CNPJ' || label.includes('CNPJ')) d.cnpj = apenasNumeros(valor);
            if (label.includes('NOME EMPRESARIAL') || label.includes('NOME FANTASIA') || label.includes('RAZAO SOCIAL')) {
                // preferir Nome Empresarial (razão social)
                if (!d.empresaNome || label.includes('EMPRESARIAL') || label.includes('RAZ')) d.empresaNome = valor;
            }
            if (label === 'CEP' || label.includes('CEP')) d.empresaCep = apenasNumeros(valor);
            if (label === 'ENDERECO' || label.includes('ENDERE') || label.includes('LOGRADOURO') || label.includes('RUA') || label.includes('AVENIDA') || label.includes('AV')) {
                d.empresaEnderecoRaw = valor;
                d.empresaEndereco = parseEndereco(valor);
                d.logradouro = d.empresaEndereco.rua || '';
                d.complemento = d.empresaEndereco.complemento || '';
            }
            if (label.includes('COMPLEMENTO')) d.complemento = valor;
            if (label.includes('BAIRRO')) d.bairro = valor;
            if (label.includes('MUNICIP') || label.includes('MUNICI')) d.municipio = valor;
            if (label === 'UF') d.uf = valor;
        });

        // If endereco pieces available but empresaEndereco empty, try to assemble
        if (!d.empresaEndereco && (d.logradouro || d.complemento || d.bairro)) {
            const assembled = `${d.logradouro || ''} ${d.complemento || ''}`.trim();
            d.empresaEnderecoRaw = assembled;
            d.empresaEndereco = parseEndereco(assembled);
        }

        return d;
    }

    function extrairDadosCPFPage(rootDoc) {
        const docRef = rootDoc || document;
        const d = { nome: '', cpf: '', cepRaw: '', endRaw: '', cep: '', rua: '', numero: '', complemento: '', bairro: '', municipio: '', uf: '' };
        docRef.querySelectorAll('td.azulEsquerdaNeg').forEach(td => {
            const rawLabel = (td.textContent || '').replace(/:/g, '').trim();
            const label = normalizar(rawLabel);
            const valor = (td.nextElementSibling?.textContent || '').replace(/\s+/g, ' ').trim();
            if (label.includes('NOME') && label.includes('COMPLETO')) d.nome = valor;
            if (label === 'CPF' || label.includes('CPF')) d.cpf = apenasNumeros(valor);
            if (label === 'CEP' || label.includes('CEP')) d.cepRaw = valor;
            if (label === 'ENDERECO' || label.includes('ENDERE') || label.includes('LOGRADOURO') || label.includes('RUA') || label.includes('AV')) d.endRaw = valor;
            if (label.includes('COMPLEMENTO')) d.complemento = valor;
            if (label.includes('BAIRRO')) d.bairro = valor;
            if (label.includes('MUNICIP') || label.includes('MUNICI')) d.municipio = valor;
            if (label === 'UF') d.uf = valor;
        });

        if (d.cepRaw) {
            d.cep = apenasNumeros(d.cepRaw);
            if (d.cep.length === 7) d.cep = '0' + d.cep;
        }
        if (d.endRaw) {
            const addr = parseEndereco(d.endRaw);
            d.rua = addr.rua;
            d.numero = addr.numero;
            d.complemento = addr.complemento || d.complemento;
        }
        return d;
    }

    // =================================================================================
    // PARTE 1: EXPOSIÇÃO PARA O PJE TOOLS (O Orquestrador chama esta função)
    // =================================================================================
    // FIX #1: registrar no contexto real da página para que o orquestrador (unsafeWindow) ache
    _win.runInfojudWorker = function() {
        // FIX #2: ler a URL no momento da chamada (SPA pode ter navegado desde o carregamento)
        const URL_ATUAL_LOCAL = window.location.href;
        if (!(URL_ATUAL_LOCAL.includes('pje.trt2.jus.br') || URL_ATUAL_LOCAL.includes('pje1g.trt2.jus.br'))) return;
        if (!URL_ATUAL_LOCAL.includes('/minutas')) return;

        console.log('[Infojud] Worker orquestrado pelo PJeTools com sucesso.');

        let filaDocs = [];
        let atual = 0;
        let rodando = false;
        let MODO_EXECUCAO = '';
        let dadosRelatorio = [];
        let dadosRelatorioKeys = new Set();
        let itensCertidaoMinutas = [];

        function listarLinhasPorDoc() {
            const mapa = new Map();
            const spans = Array.from(document.querySelectorAll('span.pec-formatacao-padrao-dados-parte'));
            for (const s of spans) {
                const doc = apenasNumeros(s.textContent);
                if (doc.length !== 11 && doc.length !== 14) continue;
                const tr = s.closest('tr');
                if (!tr) continue;
                if (!mapa.has(doc)) mapa.set(doc, []);
                const arr = mapa.get(doc);
                if (!arr.includes(tr)) arr.push(tr);
            }
            return mapa;
        }

        function obterEnderecoLinha(tr) {
            if (!tr) return '';
            const icone = tr.querySelector('.pec-icone-verde-endereco-tabela-destinatarios') ||
                          tr.querySelector('pje-pec-coluna-endereco i[aria-label]');
            return (icone && icone.getAttribute('aria-label') || '').trim();
        }

        function _limparLogradouroComparacao(txt) {
            return normalizar(txt)
                .replace(/\b(RUA|R|AVENIDA|AV|ALAMEDA|AL|TRAVESSA|TRAV|PRACA|PCA|ESTRADA|EST|RODOVIA|ROD|DOUTOR|DR|DRA|PROFESSOR|PROF|ENGENHEIRO|ENG|PRESIDENTE|PRES|GENERAL|GEN|CORONEL|CEL|MARECHAL|MAL|SENADOR|SEN|DEPUTADO|DEP|DONA|SAO|SANTO|SANTA|DE|DA|DO|DAS|DOS)\b/g, ' ')
                .replace(/[^A-Z0-9 ]/g, ' ')
                .replace(/\s+/g, ' ')
                .trim();
        }

        function _normalizarNumeroComparacao(n) {
            const s = normalizar(n || '');
            if (!s || s === 'SN' || s === 'S/N' || s === 'SEM NUMERO') return 'SN';
            const dig = apenasNumeros(s).replace(/^0+/, '');
            return dig || s;
        }

        function _compararUnicoEndereco(endPjeTexto, endCand) {
            if (!endPjeTexto || !endCand) return false;
            const mCep = endPjeTexto.match(/CEP\s*:?\s*(\d{5}-?\d{3})/i);
            const cepPje = mCep ? apenasNumeros(mCep[1]) : '';
            const cepNovo = apenasNumeros(endCand.cep || '');

            if (cepPje.length === 8 && cepNovo.length === 8 && cepPje !== cepNovo) {
                return false;
            }

            const partesPje = endPjeTexto.split(',').map(p => p.trim());
            const ruaPjeRaw = partesPje[0] || '';
            const numPjeRaw = partesPje[1] || '';

            const numPje = _normalizarNumeroComparacao(numPjeRaw);
            const numNovo = _normalizarNumeroComparacao(endCand.numero);
            if (numPje && numNovo && numPje !== numNovo) {
                return false;
            }

            const ruaPje = _limparLogradouroComparacao(ruaPjeRaw);
            const ruaNova = _limparLogradouroComparacao(endCand.rua || endCand.raw || '');
            if (!ruaPje || !ruaNova) {
                return cepPje.length === 8 && cepPje === cepNovo && numPje === numNovo;
            }

            const sim = similaridade(ruaPje, ruaNova);
            const matchRua = sim >= 0.68 || ruaPje.includes(ruaNova) || ruaNova.includes(ruaPje);
            if (!matchRua) return false;

            // Se ambos tiverem complemento com número (ex: Apto 201 vs Apto 305), evita falso positivo
            const compPje = partesPje.length >= 4 ? normalizar(partesPje[2] || '') : '';
            const compNovo = normalizar(endCand.complemento || '');
            if (compPje && compNovo) {
                const numsPje = (compPje.match(/\d+/g) || []).join('-');
                const numsNovo = (compNovo.match(/\d+/g) || []).join('-');
                if (numsPje && numsNovo && numsPje !== numsNovo) {
                    return false;
                }
            }

            return (cepPje.length === 8 && cepPje === cepNovo) || sim >= 0.85;
        }

        function enderecosIguaisPjeInfojud(endPjeTexto, d) {
            if (!endPjeTexto || !d) return false;
            const candidatos = [];
            if (d.cep || d.rua || d.endRaw) {
                candidatos.push({
                    cep: d.cep || '',
                    rua: d.rua || d.endRaw || '',
                    numero: d.numero || '',
                    complemento: d.complemento || ''
                });
            }
            if (d.empresaEndereco || d.empresaEnderecoRaw || d.empresaCep) {
                const empEnd = d.empresaEndereco || parseEndereco(d.empresaEnderecoRaw || '');
                candidatos.push({
                    cep: d.empresaCep || empEnd.cep || '',
                    rua: empEnd.rua || d.empresaEnderecoRaw || '',
                    numero: empEnd.numero || '',
                    complemento: empEnd.complemento || ''
                });
            }
            return candidatos.some(c => _compararUnicoEndereco(endPjeTexto, c));
        }

        async function excluirLinhaExpediente(tr) {
            if (!tr || !document.body.contains(tr)) return false;
            const btnExcluir = tr.querySelector('button[aria-label="Excluir expediente."], button[mattooltip="Excluir expediente."]') ||
                               tr.querySelector('.fa-trash-alt')?.closest('button');
            if (!btnExcluir) return false;
            btnExcluir.click();
            await wait(350);
            const dialog = document.querySelector('mat-dialog-container');
            if (dialog) {
                const btnSim = Array.from(dialog.querySelectorAll('button')).find(b =>
                    /^(sim|confirmar|excluir|ok)$/i.test((b.textContent || '').trim())
                );
                if (btnSim) {
                    btnSim.click();
                    await wait(400);
                }
            }
            for (let i = 0; i < 15; i++) {
                if (!document.body.contains(tr)) break;
                await wait(150);
            }
            return true;
        }

        function criarBotoesInfojud() {
            if (document.getElementById('god-btn-wrapper')) return;

            // Tentar inserir próximo ao botão de lixeira (quando disponível na tela)
            const alvo = document.querySelector('div.pec-item-botoes-ato-agrupado');
            const wrapper = document.createElement('div');
            wrapper.id = 'god-btn-wrapper';
            wrapper.style.cssText = 'display:flex;flex-direction:row;gap:8px;align-items:center;';

            const btnStyle = 'padding:8px 14px;color:white;font-weight:700;cursor:pointer;border-radius:6px;border:none;box-shadow:0 2px 6px rgba(0,0,0,0.18);font-size:13px;';

            // Botão inicial (apenas este aparece no carregamento)
            const btnExtrair = document.createElement('button');
            btnExtrair.id = 'god-btn-extrair';
            btnExtrair.textContent = 'Extrair Infojud';
            btnExtrair.style.cssText = btnStyle + 'background:#d32f2f;';
            btnExtrair.onclick = () => iniciarTrabalho('DADOS');
            wrapper.appendChild(btnExtrair);

            if (alvo && alvo.parentElement) {
                // inserir após o container de botões do ato agrupado, com um pequeno espaçamento
                alvo.parentElement.insertBefore(wrapper, alvo.nextSibling);
                wrapper.style.marginLeft = '8px';
            } else {
                // fallback: container fixo no canto superior direito
                wrapper.style.position = 'fixed';
                wrapper.style.top = '100px';
                wrapper.style.right = '20px';
                wrapper.style.zIndex = '9999';
                document.body.appendChild(wrapper);
            }
        }

        async function iniciarTrabalho(modo) {
            if (rodando) {
                mostrarNotificacao('Infojud já está em execução...', '#f57c00');
                return;
            }
            MODO_EXECUCAO = modo;
            const mapaLinhas = listarLinhasPorDoc();
            const todosDocs = Array.from(mapaLinhas.keys());

            if (!todosDocs.length) return alert('Nenhum documento encontrado na página!');

            if (modo === 'DADOS') {
                // No modo DADOS, prioriza consultar todos os documentos únicos presentes na tabela
                filaDocs = todosDocs;
            } else {
                // Em DIRETO / COMPLETO, atua APENAS nos destinatários que têm 2 ou mais linhas
                // (destinatário com apenas 1 linha já está com o endereço correto)
                filaDocs = todosDocs.filter(doc => (mapaLinhas.get(doc) || []).length >= 2);
                if (!filaDocs.length) {
                    mostrarNotificacao('Nenhum destinatário com 2 linhas pendente de ajuste (endereços OK).', '#2e7d32');
                    return;
                }
            }

            if (modo === 'DADOS') {
                const oldR = document.getElementById('god-relatorio-panel');
                if (oldR) oldR.remove();
                dadosRelatorio = [];
                dadosRelatorioKeys = new Set();
                itensCertidaoMinutas = [];
            }

            rodando = true;
            atual = 0;
            _gmSet('GOD_STATUS', 'STANDBY');

            const labelModo = modo === 'DADOS' ? 'Extrair Infojud (API)' : (modo === 'COMPLETO' ? 'Infojud Correção' : 'Infojud Direto');
            mostrarNotificacao(`Iniciando ${labelModo} (${filaDocs.length} destinatário(s))...`, '#0288d1', true);

            if (modo === 'DADOS') {
                await executarExtracaoMinutasApi();
            } else {
                await processarFilaAjuste();
            }
        }

        function _extrairCepObj(end) {
            if (!end) return '';
            const raw = end.cep && typeof end.cep === 'object'
                ? (end.cep.numero || end.cep.codigo || end.cep.cep || '')
                : (end.cep || end.numeroCep || '');
            return apenasNumeros(raw);
        }

        function _compararObjetoEnderecoPje(endObj, d) {
            if (!endObj || !d) return false;
            const cepPje = _extrairCepObj(endObj);
            const ruaPje = _limparLogradouroComparacao(endObj.logradouro || endObj.nomeLogradouro || endObj.rua || '');
            const numPje = _normalizarNumeroComparacao(endObj.numero || endObj.numeroEndereco || '');
            const compPje = normalizar(endObj.complemento || '');

            const candidatos = [];
            if (d.cep || d.rua || d.endRaw) {
                candidatos.push({
                    cep: apenasNumeros(d.cep || ''),
                    rua: _limparLogradouroComparacao(d.rua || d.endRaw || ''),
                    numero: _normalizarNumeroComparacao(d.numero || ''),
                    complemento: normalizar(d.complemento || '')
                });
            }
            if (d.empresaEndereco || d.empresaEnderecoRaw || d.empresaCep) {
                const empEnd = d.empresaEndereco || parseEndereco(d.empresaEnderecoRaw || '');
                candidatos.push({
                    cep: apenasNumeros(d.empresaCep || empEnd.cep || ''),
                    rua: _limparLogradouroComparacao(empEnd.rua || d.empresaEnderecoRaw || ''),
                    numero: _normalizarNumeroComparacao(empEnd.numero || ''),
                    complemento: normalizar(empEnd.complemento || '')
                });
            }

            return candidatos.some(c => {
                if (cepPje.length === 8 && c.cep.length === 8 && cepPje !== c.cep) return false;
                if (numPje && c.numero && numPje !== c.numero) return false;
                if (!ruaPje || !c.rua) {
                    return cepPje.length === 8 && cepPje === c.cep && numPje === c.numero;
                }
                const sim = similaridade(ruaPje, c.rua);
                const matchRua = sim >= 0.68 || ruaPje.includes(c.rua) || c.rua.includes(ruaPje);
                if (!matchRua) return false;
                if (compPje && c.complemento) {
                    const numsPje = (compPje.match(/\d+/g) || []).join('-');
                    const numsNovo = (c.complemento.match(/\d+/g) || []).join('-');
                    if (numsPje && numsNovo && numsPje !== numsNovo) return false;
                }
                return (cepPje.length === 8 && cepPje === c.cep) || sim >= 0.85;
            });
        }

        async function _fetchEnderecosPessoa(idPessoa, tamanhoPagina = 50) {
            if (!idPessoa) return null;
            const url = `${window.location.origin}/pje-comum-api/api/pessoas/${idPessoa}/enderecos?somenteValidos=true&ordenacaoColuna=id&ordenacaoAscendente=false&pagina=1&tamanhoPagina=${tamanhoPagina}`;
            try {
                const resp = await fetch(url, {
                    method: 'GET',
                    credentials: 'include',
                    headers: _headers(),
                });
                if (!resp.ok) return null;
                const data = await resp.json();
                return Array.isArray(data?.resultado) ? data.resultado : (Array.isArray(data) ? data : null);
            } catch (e) {
                console.warn('[Infojud API] Falha ao buscar endereços da pessoa', idPessoa, e);
                return null;
            }
        }

        async function _carregarMapaPartesApi() {
            const mapa = new Map();
            const idProc = _obterIdProcesso();
            if (!idProc) return mapa;
            try {
                const raw = await _fetchPartesProcesso(idProc);
                const todos = [
                    ...(raw && Array.isArray(raw.PASSIVO) ? raw.PASSIVO : []),
                    ...(raw && Array.isArray(raw.ATIVO) ? raw.ATIVO : []),
                    ...(raw && Array.isArray(raw.TERCEIROS) ? raw.TERCEIROS : [])
                ];
                for (const p of todos) {
                    const docBruto = p.documento || p.documentoPrincipal || p.pessoaFisica?.numeroDocumento || p.pessoaJuridica?.numeroDocumento || '';
                    const doc = apenasNumeros(docBruto);
                    if (doc.length !== 11 && doc.length !== 14) continue;
                    const idPessoa = p.idPessoa || p.pessoa?.id || p.id || null;
                    const enderecoPadrao = p.endereco || (Array.isArray(p.enderecos) && p.enderecos.length ? p.enderecos[0] : null);
                    if (!mapa.has(doc)) {
                        mapa.set(doc, { idPessoa, nome: (p.nome || '').trim(), enderecoPadrao });
                    }
                }
            } catch (e) {
                console.warn('[Infojud API] Falha ao carregar partes do processo:', e);
            }
            return mapa;
        }

        async function executarExtracaoMinutasApi() {
            let pendentesAjuste = 0;
            const docsParaCorrecaoAuto = [];
            try {
                // Carrega mapa de partes da API do PJe (idPessoa + endereço padrão registrado)
                const mapaPartesApi = await _carregarMapaPartesApi();

                for (let i = 0; i < filaDocs.length; i++) {
                    atual = i;
                    const doc = filaDocs[i];
                    const mapaAtual = listarLinhasPorDoc();
                    const linhasDoc = mapaAtual.get(doc) || [];
                    const linhaPrincipal = linhasDoc[0] || null;

                    if (linhaPrincipal) {
                        linhaPrincipal.style.backgroundColor = '#fff9c4';
                        linhaPrincipal.scrollIntoView({ block: 'center', behavior: 'smooth' });
                    }

                    mostrarNotificacao(`Infojud API (${i + 1}/${filaDocs.length}): Consultando ${formatarDocumento(doc)}...`, '#0288d1', true);

                    if (i > 0) {
                        const jitter = 400 + Math.floor(Math.random() * 500);
                        await wait(jitter);
                    }

                    // 1. Consulta direta via camada API/HTTP (com fallback automático por aba só se deslogado)
                    const res = await consultarDocInfojud(doc, '');

                    if (!res.sucesso || !res.dados) {
                        console.warn('[Infojud Minutas] Sem retorno para', doc, res.motivo);
                        if (linhaPrincipal) linhaPrincipal.style.backgroundColor = '#ffccbc';
                        continue;
                    }

                    const d = res.dados;
                    try { _gmSet('GOD_DADOS_' + doc, JSON.stringify(d)); } catch (e) {}

                    // 2. Compara endereço padrão da parte via API do PJe (com fallback no aria-label da linha)
                    const parteApi = mapaPartesApi.get(doc) || null;
                    let igualPje = false;
                    if (parteApi && parteApi.enderecoPadrao) {
                        igualPje = _compararObjetoEnderecoPje(parteApi.enderecoPadrao, d);
                    }
                    if (!igualPje) {
                        const endPje = obterEnderecoLinha(linhaPrincipal);
                        igualPje = enderecosIguaisPjeInfojud(endPje, d);
                    }

                    const tipoOrigem = (d && d.tipoOrigem) ? d.tipoOrigem : (doc.length === 11 ? 'CPF_DIRETO' : 'CNPJ_NORMAL');
                    const nomeExib = (tipoOrigem === 'CPF_DIRETO')
                        ? (d.nome || '')
                        : (d.empresaNome || d.nome || '');

                    if (igualPje) {
                        console.log('[Infojud Minutas] Endereço API = INFOJUD para', doc, '| linhas:', linhasDoc.length);
                        // Se houver 2+ linhas para esse destinatário, apaga a linha excedente automaticamente
                        if (linhasDoc.length >= 2) {
                            await excluirLinhaExpediente(linhasDoc[1]);
                        }
                        if (linhaPrincipal) linhaPrincipal.style.backgroundColor = '#c8e6c9';

                        if (!dadosRelatorioKeys.has(doc)) {
                            dadosRelatorioKeys.add(doc);
                            if (tipoOrigem === 'CPF_DIRETO') {
                                dadosRelatorio.push(
                                    `Nome: ${nomeExib || 'Parte'}\nCPF: ${formatarDocumento(d.cpf || doc)}\nEndereço: Endereço API = INFOJUD`
                                );
                                itensCertidaoMinutas.push({
                                    tipo: 'PF', tipoDoc: 'CPF',
                                    nome: (nomeExib || 'Parte').trim(),
                                    documento: formatarDocumento(d.cpf || doc),
                                    cpf: formatarDocumento(d.cpf || doc),
                                    endereco: formatarEnderecoCertidao(d),
                                    socio: null
                                });
                            } else {
                                dadosRelatorio.push(
                                    `Empresa: ${nomeExib || 'Empresa'}\nCNPJ: ${formatarDocumento(d.cnpj || doc)}\nEndereço: Endereço API = INFOJUD`
                                );
                                itensCertidaoMinutas.push({
                                    tipo: 'EMPRESA', tipoDoc: 'CNPJ',
                                    nome: (nomeExib || 'Empresa').trim(),
                                    documento: formatarDocumento(d.cnpj || doc),
                                    cnpj: formatarDocumento(d.cnpj || doc),
                                    endereco: formatarEnderecoCertidaoEmpresa(d),
                                    socio: (d.nome && d.cpf) ? {
                                        nome: d.nome.trim(),
                                        cpf: formatarDocumento(d.cpf),
                                        endereco: formatarEnderecoCertidao(d)
                                    } : null
                                });
                            }
                        }
                    } else {
                        if (linhasDoc.length >= 2) {
                            pendentesAjuste++;
                            if (!docsParaCorrecaoAuto.includes(doc)) docsParaCorrecaoAuto.push(doc);
                        }
                        if (linhaPrincipal) linhaPrincipal.style.backgroundColor = '#ffe082';

                        if (!dadosRelatorioKeys.has(doc)) {
                            dadosRelatorioKeys.add(doc);
                            if (tipoOrigem === 'CPF_DIRETO') {
                                const pf = {
                                    nome: d.nome || '',
                                    cpf: d.cpf || doc,
                                    rua: d.rua || '',
                                    numero: d.numero || '',
                                    complemento: d.complemento || '',
                                    bairro: d.bairro || '',
                                    municipio: d.municipio || '',
                                    uf: d.uf || '',
                                    cep: d.cep || ''
                                };
                                dadosRelatorio.push(montarRelatorio(pf));
                                itensCertidaoMinutas.push({
                                    tipo: 'PF', tipoDoc: 'CPF',
                                    nome: (pf.nome || 'Parte').trim(),
                                    documento: formatarDocumento(pf.cpf),
                                    cpf: formatarDocumento(pf.cpf),
                                    endereco: formatarEnderecoCertidao(pf),
                                    socio: null
                                });
                            } else {
                                const empresaEntry = {
                                    empresaNome: d.empresaNome || '',
                                    cnpj: d.cnpj || doc,
                                    empresaEnderecoRaw: d.empresaEnderecoRaw || '',
                                    empresaEndereco: d.empresaEndereco || null,
                                    empresaCep: d.empresaCep || '',
                                    nome: d.nome || d.cpfResponsavel || '',
                                    cpf: d.cpf || d.cpfResponsavel || '',
                                    rua: d.rua || '',
                                    numero: d.numero || '',
                                    complemento: d.complemento || '',
                                    bairro: d.bairro || '',
                                    municipio: d.municipio || '',
                                    uf: d.uf || '',
                                    cep: d.cep || ''
                                };
                                dadosRelatorio.push(montarRelatorio(empresaEntry));
                                itensCertidaoMinutas.push({
                                    tipo: 'EMPRESA', tipoDoc: 'CNPJ',
                                    nome: (empresaEntry.empresaNome || 'Empresa').trim(),
                                    documento: formatarDocumento(empresaEntry.cnpj),
                                    cnpj: formatarDocumento(empresaEntry.cnpj),
                                    endereco: formatarEnderecoCertidaoEmpresa(empresaEntry),
                                    socio: (d.nome && d.cpf) ? {
                                        nome: d.nome.trim(),
                                        cpf: formatarDocumento(d.cpf),
                                        endereco: formatarEnderecoCertidao(d)
                                    } : null
                                });
                            }
                        }
                    }
                }

                exibirRelatorioFinal();

                if (docsParaCorrecaoAuto.length > 0) {
                    mostrarNotificacao(
                        `Infojud concluído! Aplicando correção automática em ${docsParaCorrecaoAuto.length} destinatário(s) com 2 cópias...`,
                        '#0288d1',
                        true
                    );
                    MODO_EXECUCAO = 'COMPLETO';
                    filaDocs = docsParaCorrecaoAuto.slice();
                    atual = 0;
                    await processarFilaAjuste();
                } else {
                    const msgFinal = pendentesAjuste > 0
                        ? `Infojud concluído! ${pendentesAjuste} destinatário(s) com endereço diferente.`
                        : 'Infojud concluído! Todos os endereços coincidem (API = INFOJUD).';
                    mostrarNotificacao(msgFinal, '#2e7d32', false);
                }
            } finally {
                rodando = false;
            }
        }

        async function processarFilaAjuste() {
            try {
                // Carrega mapa de partes da API para pré-consultar a lista de endereços antes de abrir o modal
                const mapaPartesApi = await _carregarMapaPartesApi();

                for (let i = 0; i < filaDocs.length; i++) {
                    atual = i;
                    const doc = filaDocs[i];
                    const mapaAtual = listarLinhasPorDoc();
                    const linhasDoc = mapaAtual.get(doc) || [];

                    // Confirma novamente que o destinatário ainda tem 2+ linhas
                    if (linhasDoc.length < 2) {
                        console.log('[Infojud] Pulando', doc, '— apenas', linhasDoc.length, 'linha(s) na tabela.');
                        continue;
                    }

                    const cached = _gmGet('GOD_DADOS_' + doc, null);
                    if (!cached) {
                        mostrarNotificacao('Sem dados para ' + formatarDocumento(doc) + '. Execute "Extrair Infojud" primeiro.', '#f57c00');
                        if (linhasDoc[0]) linhasDoc[0].style.backgroundColor = '#ffccbc';
                        continue;
                    }

                    const linha = linhasDoc[0];
                    linha.style.backgroundColor = '#fff9c4';
                    linha.scrollIntoView({ block: 'center', behavior: 'smooth' });
                    mostrarNotificacao(`Ajustando (${i + 1}/${filaDocs.length}): ${formatarDocumento(doc)}...`, '#0288d1', true);

                    const parteApi = mapaPartesApi.get(doc) || null;
                    // Executa 100% da troca de endereço (envelope -> modal -> fechar) e, no COMPLETO,
                    // confecciona e finaliza a minuta desta linha ANTES de passar para a próxima pessoa
                    await aplicarAjusteDestinatario(doc, linha, JSON.parse(cached), parteApi);
                    await wait(600);
                }

                await salvarGeralFinal();
                mostrarNotificacao('Ajuste de endereços finalizado!', '#2e7d32', false);
            } finally {
                rodando = false;
            }
        }

        function encontrarLinhaPorDoc(docNumerico) {
            const mapa = listarLinhasPorDoc();
            const arr = mapa.get(docNumerico);
            return arr && arr.length ? arr[0] : null;
        }

        function _buscarBotaoSelecaoNaPaginaAtual(d) {
            const tabela = document.querySelector('pje-data-table[nametabela="Endereços do destinatário no sistema"] table') ||
                           document.querySelector('table[name="Endereços do destinatário no sistema"]');
            if (!tabela) return null;

            const linhas = Array.from(tabela.querySelectorAll('tbody tr'));
            for (const tr of linhas) {
                const colunas = tr.querySelectorAll('td');
                if (colunas.length < 5) continue;

                const cepTabela = apenasNumeros(colunas[1].textContent);
                const ruaTabela = _limparLogradouroComparacao(colunas[2].textContent);
                const numTabela = _normalizarNumeroComparacao(colunas[3].textContent);

                const cepNovo = apenasNumeros(d.cep || d.empresaCep || '');
                const ruaNova = _limparLogradouroComparacao(d.rua || d.endRaw || d.logradouro || d.empresaEnderecoRaw || '');
                const numNovo = _normalizarNumeroComparacao(d.numero);

                const matchCep = cepTabela && cepNovo && cepTabela === cepNovo;
                const matchNum = numTabela === numNovo;
                const simRua = (ruaTabela && ruaNova) ? similaridade(ruaTabela, ruaNova) : 0;
                const matchRua = simRua >= 0.72 || (ruaTabela && ruaNova && (ruaTabela.includes(ruaNova) || ruaNova.includes(ruaTabela)));

                if (matchCep && matchNum && matchRua) {
                    const btnSel = colunas[0].querySelector('button[mattooltip="Selecionar endereço"], button[aria-label="Selecionar endereço"]') ||
                                   colunas[0].querySelector('.fa-arrow-up')?.closest('button') ||
                                   colunas[0].querySelector('.fa-arrow-up');
                    if (btnSel) return btnSel;
                }
            }
            return null;
        }

        async function _selecionarBotaoEConfirmar(btnSel) {
            btnSel.click();
            await wait(600);
            const modal = document.querySelector('mat-dialog-container');
            const btnSubst = modal && modal.querySelector('button[mattooltip="Substituir o endereço no processo por este endereço"]');
            if (btnSubst && !btnSubst.disabled) {
                btnSubst.click();
                await wait(500);
            }
            return true;
        }

        async function verificarExistenciaNaTabela(d, paginaAlvo = null, idxNaPagina = null) {
            // Se a API já informou a página exata (1-based), salta direto para ela sem varrer as anteriores
            if (paginaAlvo && paginaAlvo > 1) {
                for (let p = 1; p < paginaAlvo; p++) {
                    const modal = document.querySelector('mat-dialog-container');
                    const btnProx = modal && modal.querySelector('button[aria-label="Próximo"]');
                    if (!btnProx || btnProx.disabled || btnProx.getAttribute('aria-disabled') === 'true') break;
                    btnProx.click();
                    await wait(650);
                }
                const btnSel = _buscarBotaoSelecaoNaPaginaAtual(d);
                if (btnSel) return await _selecionarBotaoEConfirmar(btnSel);
                // Fallback: seleciona pelo índice exato na página (já confirmado via API)
                if (idxNaPagina !== null && idxNaPagina >= 0) {
                    const tabela = document.querySelector('pje-data-table[nametabela="Endereços do destinatário no sistema"] table') ||
                                   document.querySelector('table[name="Endereços do destinatário no sistema"]');
                    const tr = tabela && tabela.querySelectorAll('tbody tr')[idxNaPagina];
                    const btnIdx = tr && (tr.querySelector('button[mattooltip="Selecionar endereço"], button[aria-label="Selecionar endereço"]') ||
                                          tr.querySelector('.fa-arrow-up')?.closest('button'));
                    if (btnIdx) return await _selecionarBotaoEConfirmar(btnIdx);
                }
                return false;
            }

            // Se paginaAlvo === 1, checa apenas a página 1 sem paginar
            if (paginaAlvo === 1) {
                const btnSel = _buscarBotaoSelecaoNaPaginaAtual(d);
                if (btnSel) return await _selecionarBotaoEConfirmar(btnSel);
                if (idxNaPagina !== null && idxNaPagina >= 0) {
                    const tabela = document.querySelector('pje-data-table[nametabela="Endereços do destinatário no sistema"] table') ||
                                   document.querySelector('table[name="Endereços do destinatário no sistema"]');
                    const tr = tabela && tabela.querySelectorAll('tbody tr')[idxNaPagina];
                    const btnIdx = tr && (tr.querySelector('button[mattooltip="Selecionar endereço"], button[aria-label="Selecionar endereço"]') ||
                                          tr.querySelector('.fa-arrow-up')?.closest('button'));
                    if (btnIdx) return await _selecionarBotaoEConfirmar(btnIdx);
                }
                return false;
            }

            // Fallback (quando não houve retorno da API): percorre páginas no DOM
            for (let pag = 0; pag < 10; pag++) {
                const btnSel = _buscarBotaoSelecaoNaPaginaAtual(d);
                if (btnSel) return await _selecionarBotaoEConfirmar(btnSel);
                const modal = document.querySelector('mat-dialog-container');
                const btnProx = modal && modal.querySelector('button[aria-label="Próximo"]');
                if (!btnProx || btnProx.disabled || btnProx.getAttribute('aria-disabled') === 'true') {
                    break;
                }
                btnProx.click();
                await wait(700);
            }
            return false;
        }

        async function aplicarAjusteDestinatario(docAtual, linha, d, parteApi = null) {
            try {
                console.log('[Infojud] aplicando ajuste', docAtual, d, 'MODO', MODO_EXECUCAO);
                if (!linha || !document.body.contains(linha)) throw new Error('Linha não encontrada');

                // PASSO 0 (API): pré-consulta os endereços já cadastrados da pessoa ANTES de abrir o modal
                let apiConsultada = false;
                let idxApi = -1;
                if (parteApi && parteApi.idPessoa) {
                    const listaEndApi = await _fetchEnderecosPessoa(parteApi.idPessoa, 50);
                    if (Array.isArray(listaEndApi)) {
                        apiConsultada = true;
                        idxApi = listaEndApi.findIndex(endObj => _compararObjetoEnderecoPje(endObj, d));
                        console.log('[Infojud API] Endereços da pessoa', parteApi.idPessoa, '| total:', listaEndApi.length, '| match idx:', idxApi);
                    }
                }

                // PASSO 1: Clicar no envelope (Alterar endereço) desta linha e abrir o modal
                const btnEnvelope = linha.querySelector('button[aria-label="Alterar endereço"], button[mattooltip="Alterar endereço"]') ||
                                    linha.querySelector('.fa-envelope')?.closest('button') ||
                                    linha.querySelector('.fa-envelope');
                if (!btnEnvelope) throw new Error('Botão Alterar endereço não encontrado');

                btnEnvelope.click();
                await esperarModal('mat-dialog-container');
                await wait(1000);

                // PASSO 2: Selecionar endereço existente (direto na página certa via API) OU cadastrar novo (sem varrer páginas!)
                let jaExiste = false;
                if (apiConsultada) {
                    if (idxApi >= 0) {
                        const paginaAlvo = Math.floor(idxApi / 5) + 1;
                        const idxNaPagina = idxApi % 5;
                        console.log('[Infojud API] Pulando direto para página', paginaAlvo, 'índice', idxNaPagina);
                        jaExiste = await verificarExistenciaNaTabela(d, paginaAlvo, idxNaPagina);
                    } else {
                        console.log('[Infojud API] Endereço não existe na lista — cadastrando direto sem paginar.');
                        jaExiste = false;
                    }
                } else {
                    jaExiste = await verificarExistenciaNaTabela(d);
                }

                if (jaExiste) {
                    await wait(600);
                    const btnSalvar = document.querySelector('.botao-salvar') || document.querySelector('button[mattooltip="Salva as alterações"]');
                    if (btnSalvar && !btnSalvar.disabled && document.body.contains(btnSalvar)) btnSalvar.click();
                } else {
                    const cepAlvo = apenasNumeros(d.cep || d.empresaCep || '');
                    let cep = document.querySelector('#inputCep');
                    if (cep && cepAlvo) {
                        cep.value = ''; cep.click(); cep.focus();
                        for (let i = 0; i < cepAlvo.length; i++) {
                            await wait(50);
                            cep.value += cepAlvo[i];
                            cep.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true }));
                            cep.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: cepAlvo[i] }));
                            cep.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
                        }
                    }

                    await wait(1500);
                    if (cepAlvo.length === 8) {
                        let cepFmt = cepAlvo.substring(0, 5) + '-' + cepAlvo.substring(5);
                        let opt = Array.from(document.querySelectorAll('mat-option')).find(o => o.textContent.includes(cepFmt));
                        if (opt) opt.click();
                    }

                    await wait(1800);
                    let complFinal = d.complemento || '';
                    const inputBairro = document.querySelector('#inputBairro');
                    if (inputBairro && inputBairro.value) complFinal = limparBairroFuzzy(complFinal, inputBairro.value);

                    // quando é endereço de sócio (CNPJ com nome do responsável), anexar "N/P {nome}" ao complemento
                    if (d.empresaNome && d.nome) {
                        const sufixo = 'N/P ' + d.nome;
                        complFinal = complFinal ? complFinal + ' ' + sufixo : sufixo;
                    }

                    let n = document.querySelector('#inputNumero');
                    let c = document.querySelector('#inputComplemento');
                    if (n) { n.value = d.numero || ''; n.dispatchEvent(new Event('input', { bubbles: true })); }
                    if (c) { c.value = complFinal; c.dispatchEvent(new Event('input', { bubbles: true })); }

                    await wait(500);
                    const btnSalvar = document.querySelector('.botao-salvar') || document.querySelector('button[mattooltip="Salva as alterações"]');
                    if (btnSalvar && !btnSalvar.disabled) btnSalvar.click();

                    await wait(900);
                    const modalPos = document.querySelector('mat-dialog-container');
                    const btnSubstPos = modalPos && modalPos.querySelector('button[mattooltip="Substituir o endereço no processo por este endereço"]');
                    if (btnSubstPos && !btnSubstPos.disabled) {
                        btnSubstPos.click();
                        await wait(500);
                    }
                }

                // PASSO 3: Fechar o modal de endereços e aguardar sumir completamente do DOM
                await wait(800);
                const btnFechar = document.querySelector('mat-dialog-container a[mattooltip="Fechar"]') ||
                                  document.querySelector('mat-dialog-container .fa-window-close') ||
                                  document.querySelector('mat-dialog-container .btn-fechar');
                if (btnFechar && document.querySelector('mat-dialog-container')) btnFechar.click();

                for (let i = 0; i < 30; i++) {
                    if (!document.querySelector('mat-dialog-container')) break;
                    await wait(300);
                }
                await wait(500);

                // PASSO 4 (somente em COMPLETO / Infojud Correção): com o modal fechado,
                // clicar no "Confeccionar ato" DESTA linha, aplicar a variável de endereço,
                // finalizar a minuta e aguardar fechar antes de prosseguir para a próxima pessoa.
                if (MODO_EXECUCAO === 'COMPLETO') {
                    const btnConfec = linha.querySelector('button[aria-label="Confeccionar ato"], button[mattooltip="Confeccionar ato"]') ||
                                      linha.querySelector('.fa-edit')?.closest('button');
                    if (btnConfec) {
                        console.log('[Infojud] Abrindo minuta (Confeccionar ato) da linha de', docAtual);
                        btnConfec.click();

                        let editor = null;
                        let ckInstance = null;
                        let html = '';

                        // Polling defensivo aguardando editor estar presente E com o template/conteúdo carregado
                        for (let i = 0; i < 50; i++) {
                            await wait(200);
                            editor = document.querySelector('.ck-editor__editable[contenteditable="true"], .ck-editor__editable, [contenteditable="true"]');
                            if (editor) {
                                ckInstance = editor.ckeditorInstance
                                    || editor.closest('.ck-editor')?.ckeditorInstance
                                    || Array.from(document.querySelectorAll('.ck-editor__editable, [contenteditable="true"]')).find(x => x.ckeditorInstance)?.ckeditorInstance
                                    || (window.CKEDITOR?.instances ? Object.values(window.CKEDITOR.instances)[0] : null);

                                html = ckInstance && typeof ckInstance.getData === 'function' ? ckInstance.getData() : (editor.innerHTML || '');
                                if (html && (/DESTINAT[ÁA]RIO/i.test(html) || /endere[çc]o/i.test(html) || /\bcep\s*:?/i.test(html) || html.trim().length > 80)) {
                                    break;
                                }
                            }
                        }

                        if (editor) {
                            await wait(300);
                            if (!html) {
                                html = ckInstance && typeof ckInstance.getData === 'function' ? ckInstance.getData() : (editor.innerHTML || '');
                            }

                            const variavelPJe = '#{processo.comunicacaoProcessual.enderecoDestinatario}';
                            let novoHtml = null;

                            // 1. Estratégia Principal: Parágrafo imediatamente abaixo de DESTINATÁRIO
                            const patDestNext = /((?:<p[^>]*>|<div[^>]*>)[\s\S]*?DESTINAT[ÁA]RIO[\s\S]*?(?:<\/p>|<\/div>)\s*(?:<p[^>]*>|<div[^>]*>))([\s\S]*?)(<\/p>|<\/div>)/i;

                            if (patDestNext.test(html)) {
                                console.log('[Infojud] Localizado parágrafo abaixo de DESTINATÁRIO. Substituindo pela variável...');
                                novoHtml = html.replace(patDestNext, (match, prefix, pContent, closing) => {
                                    const hasStrong = /<strong\b/i.test(pContent);
                                    const hasB = /<b\b(?!r)/i.test(pContent);

                                    let val = '';
                                    if (/ENDERE[ÇC]O/i.test(pContent)) {
                                        val = `ENDEREÇO: ${variavelPJe}`;
                                    } else {
                                        val = variavelPJe;
                                    }

                                    let finalContent = val;
                                    if (hasStrong) {
                                        finalContent = `<strong>${val}</strong>`;
                                    } else if (hasB) {
                                        finalContent = `<b>${val}</b>`;
                                    }
                                    return `${prefix}${finalContent}${closing}`;
                                });
                            } else {
                                // 2. Fallbacks caso não esteja em parágrafo isolado logo após DESTINATÁRIO
                                const regexEndereco = /((?:<(?:strong|b)[^>]*>)?\s*ENDERE[ÇC]O(?:\s+DO\s+DESTINAT[ÁA]RIO)?(?:\s*<\/(?:strong|b)>)?\s*:\s*(?:<\/(?:strong|b)>)?)(?:\s|&nbsp;|<br\s*\/?>)*(?:(?!<\/(?:p|div|td|li)>|<br\s*\/?>)[\s\S])*?(?=(?:<\/(?:strong|b)>)?\s*(?:<\/(?:p|div|td|li)>|<br\s*\/?>|$))/gi;
                                const regexCepInicio = /((?:<p[^>]*>|<div[^>]*>|<br\s*\/?>|^)(?:\s|&nbsp;)*(?:<(?:strong|b)[^>]*>)?\s*CEP(?:\s*<\/(?:strong|b)>)?\s*:?\s*(?:<\/(?:strong|b)>)?)(?:\s|&nbsp;|<br\s*\/?>)*(?:(?!<\/(?:p|div|td|li)>|<br\s*\/?>)[\s\S])*?(?=(?:<\/(?:strong|b)>)?\s*(?:<\/(?:p|div|td|li)>|<br\s*\/?>|$))/gi;

                                if (regexEndereco.test(html)) {
                                    console.log('[Infojud] Fallback: Rótulo ENDEREÇO: encontrado. Substituindo no editor...');
                                    novoHtml = html.replace(regexEndereco, (match, p1) => {
                                        let prefixo = p1.trim();
                                        if (/<strong\b/i.test(prefixo) && !/<\/strong\b/i.test(prefixo)) prefixo += '</strong>';
                                        else if (/<b\b(?!r)/i.test(prefixo) && !/<\/b\b/i.test(prefixo)) prefixo += '</b>';
                                        return `${prefixo} ${variavelPJe}`;
                                    });
                                } else if (regexCepInicio.test(html)) {
                                    console.log('[Infojud] Fallback: Linha com CEP: no início encontrada. Substituindo...');
                                    novoHtml = html.replace(regexCepInicio, (match, p1) => {
                                        let prefixo = p1.trim();
                                        if (/<strong\b/i.test(prefixo) && !/<\/strong\b/i.test(prefixo)) prefixo += '</strong>';
                                        else if (/<b\b(?!r)/i.test(prefixo) && !/<\/b\b/i.test(prefixo)) prefixo += '</b>';
                                        return `${prefixo} ${variavelPJe}`;
                                    });
                                } else {
                                    console.warn('[Infojud] Nem parágrafo de destinatário nem rótulos de endereço/CEP localizados. Trecho:', html.substring(0, 300));
                                }
                            }

                            if (novoHtml) {
                                console.log('[Infojud] Inserindo variável de endereço no editor...');
                                if (ckInstance && typeof ckInstance.setData === 'function') {
                                    ckInstance.setData(novoHtml);
                                } else {
                                    editor.focus();
                                    editor.innerHTML = novoHtml;
                                    editor.dispatchEvent(new Event('input', { bubbles: true }));
                                    editor.dispatchEvent(new Event('change', { bubbles: true }));
                                }
                                await wait(600);
                            }

                            // Finalizar minuta (pena) e aguardar fechar completamente antes da próxima pessoa
                            const btnPena = document.querySelector('button[aria-label="Finalizar minuta"]') || document.querySelector('.fa-pen-nib')?.closest('button');
                            if (btnPena) {
                                console.log('[Infojud] Finalizando minuta...');
                                btnPena.click();
                                for (let j = 0; j < 40; j++) {
                                    await wait(200);
                                    if (!document.querySelector('.ck-editor__editable') && !document.querySelector('button[aria-label="Finalizar minuta"]')) {
                                        break;
                                    }
                                }
                            }
                            await wait(600);
                        } else {
                            console.warn('[Infojud] Editor não foi detectado após clicar em Confeccionar ato.');
                        }
                    }
                }

                linha.style.backgroundColor = '#c8e6c9';
            } catch (e) {
                console.error('[Infojud Error]', e);
                if (linha && document.body.contains(linha)) linha.style.backgroundColor = '#ef5350';
            }
        }

        async function salvarGeralFinal() {
            const btn = document.querySelector('button[aria-label="Salva os expedientes"]');
            if (btn && !btn.disabled) btn.click();
        }

        function exibirRelatorioFinal() {
            renderizarPainelRelatorio(dadosRelatorio, {
                isMinutas: true,
                itensCertidao: itensCertidaoMinutas,
                onDireto: () => iniciarTrabalho('DIRETO'),
                onCorrecao: () => iniciarTrabalho('COMPLETO')
            });
        }

        function esperarModal(classe) {
            return new Promise((resolve, reject) => {
                let k = 0;
                const i = setInterval(() => {
                    if (document.querySelector(classe)) { clearInterval(i); resolve(); }
                    k++; if(k > 50) { clearInterval(i); reject('Timeout Modal'); }
                }, 200);
            });
        }

        // Desenha os botões na tela quando o orquestrador mandar rodar
        criarBotoesInfojud();
    };

    // =================================================================================
    // COMPONENTE COMPARTILHADO: RELATÓRIO FINAL DE ENDEREÇOS
    // ── Formatação de Certidão de Juntada INFOJUD ─────────────────────────────
    function formatarEnderecoCertidao(d) {
        const partesLogr = [];
        if (d.rua) partesLogr.push(normalizar(d.rua));
        if (d.numero && d.numero !== 'S/N') partesLogr.push(normalizar(d.numero));
        else if (d.numero === 'S/N') partesLogr.push('S/N');
        if (d.complemento) partesLogr.push(normalizar(d.complemento));
        if (d.bairro) partesLogr.push(normalizar(d.bairro));

        let endereco = partesLogr.filter(Boolean).join(', ');
        const cidadeUf = [normalizar(d.municipio), normalizar(d.uf)].filter(Boolean).join('/');
        if (cidadeUf) endereco += (endereco ? ' - ' : '') + cidadeUf;
        if (d.cep) {
            const numCep = apenasNumeros(d.cep);
            const cepFmt = numCep.length === 8 ? `${numCep.slice(0, 5)}-${numCep.slice(5)}` : d.cep;
            endereco += (endereco ? ' - CEP: ' : 'CEP: ') + cepFmt;
        }
        return endereco.trim() || 'Endereço não informado';
    }

    function formatarEnderecoCertidaoEmpresa(d) {
        if (d.empresaEnderecoRaw) {
            let end = d.empresaEnderecoRaw.trim();
            if (d.empresaCep) {
                const numCep = apenasNumeros(d.empresaCep);
                const cepFmt = numCep.length === 8 ? `${numCep.slice(0, 5)}-${numCep.slice(5)}` : d.empresaCep;
                if (!end.includes(cepFmt) && !end.includes(numCep)) {
                    end += ' - CEP: ' + cepFmt;
                }
            }
            return end;
        }
        return formatarEnderecoCertidao(d);
    }

    function extrairItensDeBlocoTexto(b) {
        const lines = String(b).split('\n').map(l => l.trim()).filter(Boolean);

        if (lines.some(l => l.startsWith('Empresa:'))) {
            const empNome = (lines.find(l => l.startsWith('Empresa:')) || '').replace(/^Empresa:\s*/, '').trim();
            const allEnd = lines.filter(l => l.startsWith('Endereço:'));
            const empEnd = allEnd.length > 0 ? allEnd[0].replace(/^Endereço:\s*/, '').trim() : '';
            const cnpjLine = lines.find(l => l.startsWith('CNPJ:'));
            const cnpj = cnpjLine ? cnpjLine.replace(/^CNPJ:\s*/, '').trim() : '';

            const socioLine = lines.find(l => l.startsWith('Sócio desta empresa:'));
            let socio = null;
            if (socioLine) {
                const socioRaw = socioLine.replace(/^Sócio desta empresa:\s*/, '').trim();
                const socioEnd = allEnd.length > 1 ? allEnd[1].replace(/^Endereço:\s*/, '').trim() : '';
                const idxSocio = lines.indexOf(socioLine);
                const cpfSocioLine = lines.find((l, idx) => l.startsWith('CPF:') && idx > idxSocio);
                const socioCpf = cpfSocioLine ? cpfSocioLine.replace(/^CPF:\s*/, '').trim() : '';
                socio = {
                    nome: socioRaw,
                    cpf: socioCpf,
                    endereco: socioEnd
                };
            }

            return [{
                tipo: 'EMPRESA',
                tipoDoc: 'CNPJ',
                nome: empNome,
                documento: cnpj,
                cnpj: cnpj,
                endereco: empEnd,
                socio: socio
            }];
        } else {
            const nome = (lines.find(l => l.startsWith('Nome:')) || lines.find(l => l.startsWith('PESSOA FÍSICA:')) || '').replace(/^(Nome|PESSOA FÍSICA):\s*/, '').trim();
            const cpf = (lines.find(l => l.startsWith('CPF:')) || '').replace(/^CPF:\s*/, '').trim();
            const end = (lines.find(l => l.startsWith('Endereço:')) || '').replace(/^Endereço:\s*/, '').trim();

            return [{
                tipo: 'PF',
                tipoDoc: 'CPF',
                nome: nome,
                documento: cpf,
                cpf: cpf,
                endereco: end,
                socio: null
            }];
        }
    }

    function construirMioloHtmlCertidao(itens, opts = {}) {
        const incluirCabecalho = opts.incluirCabecalho !== false;
        const styleTitulo = 'font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:center;text-indent:4.5cm;';
        const styleCorpo  = 'font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify;text-indent:4.5cm;';
        const styleSocio  = 'font-size:12pt;line-height:1.5;margin-left:1cm;text-align:justify;text-indent:4.5cm;';

        let inner = '';
        if (incluirCabecalho) {
            inner += `<p style="${styleTitulo}" class="corpo"><strong>JUNTADA - pesquisa INFOJUD</strong></p>`;
            inner += `<p class="corpo" style="${styleCorpo}">Nessa data, procedo à juntada de pesquisa INFOJUD de endereços:</p>`;
        }

        const blocos = itens || [];
        for (let i = 0; i < blocos.length; i++) {
            const bloco = blocos[i];
            const num = `${i + 1}. `;

            if (bloco.tipo === 'EMPRESA' || bloco.tipoDoc === 'CNPJ') {
                const nomeEmpresa = escapeHtml((bloco.nome || 'Empresa').trim());
                const cnpj = escapeHtml(bloco.documento || bloco.cnpj || '');
                const endEmpresa = escapeHtml(bloco.endereco || 'Endereço não informado');

                inner += `<p class="corpo" style="${styleCorpo}"><strong>${num}${nomeEmpresa} - CNPJ ${cnpj}</strong></p>`;

                const socios = Array.isArray(bloco.socio) ? bloco.socio : (bloco.socio ? [bloco.socio] : []);
                if (socios.length > 0) {
                    inner += `<p class="corpo" style="${styleCorpo}">${endEmpresa}</p>`;
                    for (let s = 0; s < socios.length; s++) {
                        const sc = socios[s];
                        const socioNome = escapeHtml((sc.nome || '').trim());
                        const socioCpf = escapeHtml(sc.cpf || sc.documento || '');
                        const socioEnd = escapeHtml(sc.endereco || 'Endereço não informado');
                        const isLastSocio = (s === socios.length - 1);
                        const filler = isLastSocio ? '<br><br><br><br data-cke-filler="true">' : '';

                        inner += `<p class="corpo" style="${styleSocio}"><u>${socioNome} (sócio desta empresa) - CPF ${socioCpf}</u></p>`;
                        inner += `<p class="corpo" style="${styleSocio}">${socioEnd}${filler}</p>`;
                    }
                } else {
                    inner += `<p class="corpo" style="${styleCorpo}">${endEmpresa}<br><br><br><br data-cke-filler="true"></p>`;
                }
            } else {
                const nomePf = escapeHtml((bloco.nome || 'Parte').trim());
                const cpf = escapeHtml(bloco.documento || bloco.cpf || '');
                const endPf = escapeHtml(bloco.endereco || 'Endereço não informado');

                inner += `<p class="corpo" style="${styleCorpo}"><strong>${num}${nomePf} - CPF ${cpf}</strong></p>`;
                inner += `<p class="corpo" style="${styleCorpo}">${endPf}<br><br><br><br data-cke-filler="true"></p>`;
            }
        }

        inner += `<p class="corpo" style="${styleCorpo}"><br data-cke-filler="true"></p>`;
        return inner;
    }

    function construirHtmlCertidao(itens) {
        const inner = construirMioloHtmlCertidao(itens);
        return `<div _ngcontent-epf-c262="" aria-label="Conteúdo principal. Alt+F10 para acessar a barra de tarefas" class="area-conteudo ck ck-content ck-editor__editable ck-rounded-corners ck-editor__editable_inline ck-blurred" lang="pt-br" dir="ltr" role="textbox" contenteditable="true">${inner}</div>`;
    }

    function _construirDescricaoCertidaoInfojud(itens) {
        const vistos = new Set();
        const nomes = [];
        for (const it of (itens || [])) {
            const nm = String((it && it.nome) || '').trim();
            if (!nm) continue;
            const k = nm.toLowerCase();
            if (vistos.has(k)) continue;
            vistos.add(k);
            nomes.push(nm);
        }
        return nomes.length ? `Infojud - ${nomes.join(', ')}` : 'Infojud';
    }

    function _obterConfigBotaoJuntadaInfojud() {
        try {
            const cfgAll = window.PjeActionsConfig && typeof window.PjeActionsConfig.load === 'function'
                ? window.PjeActionsConfig.load()
                : null;
            const grupos = (cfgAll && Array.isArray(cfgAll.grupos)) ? cfgAll.grupos : [];
            const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
            let candidato = null;
            for (const g of grupos) {
                for (const it of (g.itens || [])) {
                    if (!it) continue;
                    const txt = norm(`${it.nm_botao || ''} ${it.descricao || ''} ${it.modelo || ''}`);
                    if (!txt.includes('infojud')) continue;
                    const ehAnexar = norm(it.acaoTipo || '') === 'anexar' || norm(g.id || '').includes('anex') || norm(g.nome || '').includes('junt');
                    if (ehAnexar) return Object.assign({}, it);
                    if (!candidato) candidato = Object.assign({}, it);
                }
            }
            if (candidato) return candidato;
        } catch (_) {}
        return { acaoTipo: 'anexar', tipo: 'Certidão', sigilo: 'não' };
    }

    async function juntarCertidaoInfojudAutomatico(itens) {
        const api = window.PjeActionsApi;
        if (!api || typeof api.executarAnexar !== 'function') {
            return { ok: false, erro: 'PjeActionsApi.executarAnexar indisponível' };
        }
        const mUrl = window.location.pathname.match(/\/processo\/(\d+)\b/);
        const idProc = (typeof api.getIdProcesso === 'function' ? api.getIdProcesso() : null) || (mUrl ? mUrl[1] : null);
        if (!idProc) return { ok: false, erro: 'ID do processo não identificado' };
        if (!itens || !itens.length) return { ok: false, erro: 'Sem itens para certidão' };

        const cfgBase = _obterConfigBotaoJuntadaInfojud();
        const temModelo = Boolean(cfgBase && cfgBase.modelo && String(cfgBase.modelo).trim());
        const htmlMiolo = construirMioloHtmlCertidao(itens, { incluirCabecalho: !temModelo });
        const descricao = _construirDescricaoCertidaoInfojud(itens);
        const cfg = Object.assign({}, cfgBase, {
            acaoTipo: 'anexar',
            tipo: cfgBase.tipo || 'Certidão',
            descricao,
            htmlConteudo: htmlMiolo,
            abrirAba: false,
        });

        const res = await api.executarAnexar(cfg, idProc);
        if (res && res.ok) {
            // Dispara assinatura automática da certidão em aba em segundo plano (/documento/anexar)
            try {
                localStorage.setItem(
                    'pjeactions_auto_assinar_anexar_' + idProc,
                    JSON.stringify({ idDoc: res.idDoc, ts: Date.now() })
                );
                const urlAnexar = `${window.location.origin}/pjekz/processo/${idProc}/documento/anexar`;
                if (typeof GM_openInTab === 'function') {
                    GM_openInTab(urlAnexar, { active: false, insert: true });
                } else {
                    window.open(urlAnexar, '_blank');
                }
            } catch (eAss) {
                console.warn('[Infojud] Não foi possível abrir aba de assinatura automática:', eAss);
            }
            if (typeof api.atualizarDomParcial === 'function') {
                api.atualizarDomParcial(['timeline'], idProc).catch(() => {});
                setTimeout(() => api.atualizarDomParcial(['timeline'], idProc).catch(() => {}), 5500);
            }
        }
        return { ok: Boolean(res && res.ok), idDoc: res && res.idDoc, descricao };
    }

    // Watcher automático na rota /pjekz/processo/{id}/documento/anexar para assinar e fechar
    (function _iniciarAutoAssinarAnexarInfojud() {
        const mAnex = window.location.pathname.match(/\/processo\/(\d+)\/documento\/anexar\b/);
        if (!mAnex) return;
        const idProc = mAnex[1];
        const key = 'pjeactions_auto_assinar_anexar_' + idProc;
        let payload = null;
        try {
            const raw = localStorage.getItem(key);
            if (!raw) return;
            payload = JSON.parse(raw);
            localStorage.removeItem(key);
        } catch (_) {
            return;
        }
        if (!payload || !payload.ts || (Date.now() - Number(payload.ts)) > 60000) return;

        (async () => {
            const seletorBtn = 'button[aria-label="Assinar documento e juntar ao processo"], button[aria-label*="Assinar documento"]';
            let btn = null;
            for (let i = 0; i < 60; i++) {
                btn = document.querySelector(seletorBtn);
                if (btn && !btn.disabled && btn.offsetParent !== null) break;
                btn = null;
                await new Promise(r => setTimeout(r, 250));
            }
            if (!btn) {
                console.warn('[Infojud][AutoAssinar] Botão de assinar não localizado em /documento/anexar.');
                return;
            }
            console.log('[Infojud][AutoAssinar] Clicando em Assinar documento e juntar ao processo...');
            btn.click();
            // Aguarda concluir a assinatura (botão sumir ou desabilitar e depois limpar) antes de fechar
            await new Promise(r => setTimeout(r, 3500));
            try { window.close(); } catch (_) {}
        })();
    })();

    function construirTextoCertidao(itens) {
        let txt = 'JUNTADA - pesquisa INFOJUD\n\n';
        txt += 'Nessa data, procedo à juntada de pesquisa INFOJUD de endereços:\n\n';

        const blocos = itens || [];
        for (let i = 0; i < blocos.length; i++) {
            const bloco = blocos[i];
            const num = `${i + 1}. `;

            if (bloco.tipo === 'EMPRESA' || bloco.tipoDoc === 'CNPJ') {
                const nomeEmpresa = (bloco.nome || 'Empresa').trim();
                const cnpj = bloco.documento || bloco.cnpj || '';
                const endEmpresa = bloco.endereco || 'Endereço não informado';

                txt += `${num}${nomeEmpresa} - CNPJ ${cnpj}\n${endEmpresa}\n`;

                const socios = Array.isArray(bloco.socio) ? bloco.socio : (bloco.socio ? [bloco.socio] : []);
                if (socios.length > 0) {
                    for (const sc of socios) {
                        const socioNome = (sc.nome || '').trim();
                        const socioCpf = sc.cpf || sc.documento || '';
                        const socioEnd = sc.endereco || 'Endereço não informado';
                        txt += `    ${socioNome} (sócio desta empresa) - CPF ${socioCpf}\n`;
                        txt += `    ${socioEnd}\n`;
                    }
                }
                txt += '\n';
            } else {
                const nomePf = (bloco.nome || 'Parte').trim();
                const cpf = bloco.documento || bloco.cpf || '';
                const endPf = bloco.endereco || 'Endereço não informado';

                txt += `${num}${nomePf} - CPF ${cpf}\n${endPf}\n\n`;
            }
        }
        return txt.trim();
    }

    async function copiarCertidaoParaClipboard(html, plainText) {
        let copiado = false;
        if (navigator.clipboard && window.ClipboardItem) {
            try {
                const blobHtml = new Blob([html], { type: 'text/html' });
                const blobText = new Blob([plainText], { type: 'text/plain' });
                await navigator.clipboard.write([
                    new ClipboardItem({
                        'text/html': blobHtml,
                        'text/plain': blobText
                    })
                ]);
                copiado = true;
            } catch (e) {
                console.warn('[Infojud] Falha ClipboardItem write:', e);
            }
        }
        if (!copiado) {
            try {
                const listener = (evt) => {
                    evt.clipboardData.setData('text/html', html);
                    evt.clipboardData.setData('text/plain', plainText);
                    evt.preventDefault();
                };
                document.addEventListener('copy', listener);
                document.execCommand('copy');
                document.removeEventListener('copy', listener);
                copiado = true;
            } catch (e2) {
                console.warn('[Infojud] Falha execCommand copy:', e2);
            }
        }
        if (!copiado && typeof GM_setClipboard === 'function') {
            try {
                GM_setClipboard(html, 'html');
                copiado = true;
            } catch (e3) {
                GM_setClipboard(plainText, 'text');
                copiado = true;
            }
        }
        return copiado;
    }

    function tentarInserirNoCKEditor(html) {
        try {
            const editorEl = document.querySelector('.ck-editor__editable[contenteditable="true"], .ck-editor__editable, [contenteditable="true"]');
            if (!editorEl) return false;

            const ck = editorEl.ckeditorInstance
                || editorEl.closest('.ck-editor')?.ckeditorInstance
                || Array.from(document.querySelectorAll('.ck-editor__editable, [contenteditable="true"]')).find(x => x.ckeditorInstance)?.ckeditorInstance;

            if (ck) {
                let htmlParaInserir = html;
                if (html.includes('<div') && html.includes('</div>')) {
                    const match = html.match(/<div[^>]*>([\s\S]*?)<\/div>/i);
                    if (match && match[1]) {
                        htmlParaInserir = match[1];
                    }
                }

                if (typeof ck.setData === 'function') {
                    const atual = (ck.getData() || '').trim();
                    if (!atual || atual === '<p>&nbsp;</p>' || atual === '<p></p>') {
                        ck.setData(htmlParaInserir);
                        return true;
                    }
                }
                if (ck.model && typeof ck.model.change === 'function') {
                    const viewFragment = ck.data.processor.toView(htmlParaInserir);
                    const modelFragment = ck.data.toModel(viewFragment);
                    ck.model.insertContent(modelFragment);
                    return true;
                }
            }
        } catch (e) {
            console.warn('[Infojud] Não foi possível inserir direto no editor:', e);
        }
        return false;
    }

    // =================================================================================
    function renderizarPainelRelatorio(dadosRelatorio, opts = {}) {
        document.getElementById('god-relatorio-panel')?.remove();
        window.__infojudMapaPartesTemp = null;
        window.__infojudIdxEmpresaTemp = 0;

        const painel = document.createElement('div');
        painel.id = 'god-relatorio-panel';
        painel.style.cssText = 'position:fixed;right:20px;top:150px;width:500px;max-width:92vw;background:#fff;border:2px solid #004d40;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,0.4);font-family:"Segoe UI",sans-serif;z-index:10000;';

        // ── Cabeçalho (drag + collapse + copiar + fechar)
        const cab = document.createElement('div');
        cab.style.cssText = 'display:flex;justify-content:space-between;align-items:center;background:#004d40;color:#fff;padding:9px 14px;border-radius:8px 8px 0 0;cursor:grab;user-select:none;';

        const titulo = document.createElement('span');
        titulo.textContent = 'RELATÓRIO DE ENDEREÇOS';
        titulo.style.cssText = 'font-size:14px;font-weight:800;letter-spacing:.5px;cursor:pointer;';

        const ctrls = document.createElement('span');
        ctrls.style.cssText = 'display:flex;gap:8px;align-items:center;font-size:13px;font-weight:700;';

        const btnCopiar = document.createElement('span');
        btnCopiar.textContent = '📋';
        btnCopiar.title = 'Copiar todos os endereços';
        btnCopiar.style.cursor = 'pointer';
        btnCopiar.onclick = () => {
            const textoCompleto = (dadosRelatorio || []).join('\n\n---\n\n');
            if (typeof GM_setClipboard === 'function') {
                GM_setClipboard(textoCompleto);
            } else if (navigator.clipboard) {
                navigator.clipboard.writeText(textoCompleto);
            }
            mostrarNotificacao('Endereços copiados!', '#28a745');
        };

        const btnToggle = document.createElement('span');
        btnToggle.textContent = '▲';
        btnToggle.title = 'Minimizar / Expandir';
        btnToggle.style.cursor = 'pointer';

        const btnX = document.createElement('span');
        btnX.textContent = '✕';
        btnX.title = 'Fechar';
        btnX.style.cursor = 'pointer';
        btnX.onclick = () => painel.remove();

        ctrls.appendChild(btnCopiar);
        ctrls.appendChild(btnToggle);
        ctrls.appendChild(btnX);
        cab.appendChild(titulo);
        cab.appendChild(ctrls);
        painel.appendChild(cab);

        // ── Corpo
        const corpo = document.createElement('div');
        corpo.style.cssText = 'padding:12px 14px;max-height:440px;overflow-y:auto;user-select:text;';

        const blocks = (dadosRelatorio || []).slice();
        if (blocks.length === 0) {
            corpo.innerHTML = '<div style="padding:15px;text-align:center;color:#666;font-size:13px;">Nenhum endereço encontrado para os documentos pesquisados.</div>';
        } else {
            const S = { // estilos inline reutilizados
                empresa:  'font-size:15px;font-weight:800;color:#01579b;margin-bottom:3px;',
                endEmp:   'font-size:14px;color:#1a237e;margin-bottom:4px;padding-left:2px;',
                socio:    'font-size:14px;font-weight:700;color:#1a237e;margin-top:6px;margin-bottom:2px;padding:3px 8px;background:#e8eaf6;border-left:4px solid #3949ab;border-radius:0 4px 4px 0;',
                endSocio: 'font-size:14px;color:#283593;margin-bottom:2px;padding-left:12px;',
                cpfSocio: 'font-size:13px;color:#444;padding-left:12px;margin-bottom:2px;',
                pf:       'font-size:15px;font-weight:800;color:#4a148c;margin-bottom:3px;',
                cpfPf:    'font-size:14px;color:#444;margin-bottom:3px;',
                endPf:    'font-size:14px;color:#333;margin-bottom:2px;',
            };

            const htmlBlocks = blocks.map(b => {
                const lines = String(b).split('\n');
                let ctx = '';
                const parts = lines.map(l => {
                    if (l.startsWith('Empresa:')) {
                        ctx = 'empresa';
                        return `<div style="${S.empresa}">${escapeHtml(l)}</div>`;
                    }
                    if (l.startsWith('Sócio desta empresa:')) {
                        ctx = 'socio';
                        const val = l.replace(/^Sócio desta empresa:\s*/, '');
                        return `<div style="${S.socio}">Sócio: ${escapeHtml(val)}</div>`;
                    }
                    if (l.startsWith('Nome:')) {
                        ctx = 'pf';
                        const val = l.replace(/^Nome:\s*/, '');
                        return `<div style="${S.pf}">PESSOA FÍSICA: ${escapeHtml(val)}</div>`;
                    }
                    if (l.startsWith('CPF:')) {
                        return `<div style="${ctx === 'socio' ? S.cpfSocio : S.cpfPf}">${escapeHtml(l)}</div>`;
                    }
                    if (l.startsWith('Endereço:')) {
                        const val = l.replace(/^Endereço:\s*/, '');
                        if (val.trim() === 'Endereço API = INFOJUD') {
                            return `<div style="margin-top:4px;display:inline-block;padding:3px 8px;border-radius:4px;background:#e8f5e9;border:1px solid #66bb6a;color:#1b5e20;font-size:13px;font-weight:700;">✅ Endereço API = INFOJUD</div>`;
                        }
                        if (ctx === 'socio') return `<div style="${S.endSocio}">Endereço: ${escapeHtml(val)}</div>`;
                        if (ctx === 'empresa') return `<div style="${S.endEmp}">Endereço: ${escapeHtml(val)}</div>`;
                        return `<div style="${S.endPf}">Endereço: ${escapeHtml(val)}</div>`;
                    }
                    return `<div style="font-size:14px;color:#333;">${escapeHtml(l)}</div>`;
                });
                return `<div style="padding:10px 10px 8px;border-radius:6px;background:#f5f5f5;border:1px solid #ddd;margin-bottom:10px;">${parts.join('')}</div>`;
            });
            corpo.innerHTML = htmlBlocks.join('');
        }

        painel.appendChild(corpo);

        // ── Rodapé com status de juntada automática + botões
        const rodape = document.createElement('div');
        rodape.style.cssText = 'padding:10px 14px;background:#f1f8e9;border-top:1px solid #c8e6c9;border-radius:0 0 8px 8px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;';

        const statusJuntada = document.createElement('span');
        statusJuntada.style.cssText = 'font-size:12px;font-weight:600;color:#1b5e20;flex:1;min-width:160px;';

        const btnsRodape = document.createElement('div');
        btnsRodape.style.cssText = 'display:flex;gap:8px;align-items:center;';

        const btnJuntarCertRodape = document.createElement('button');
        btnJuntarCertRodape.textContent = '📎 Juntar Certidão';
        btnJuntarCertRodape.title = 'Junta a certidão INFOJUD como minuta de Certidão no processo';
        btnJuntarCertRodape.style.cssText = `
            background: #1565c0; color: #fff; border: none; border-radius: 4px;
            padding: 8px 12px; font-size: 12.5px; font-weight: 700; cursor: pointer;
            box-shadow: 0 2px 4px rgba(0,0,0,0.15);
        `;

        const btnGerarCertRodape = document.createElement('button');
        btnGerarCertRodape.textContent = '📜 Copiar Certidão';
        btnGerarCertRodape.title = 'Gera e copia a certidão padronizada de pesquisa INFOJUD para colar no modelo';
        btnGerarCertRodape.style.cssText = `
            background: #2e7d32; color: #fff; border: none; border-radius: 4px;
            padding: 8px 12px; font-size: 12.5px; font-weight: 700; cursor: pointer;
            box-shadow: 0 2px 4px rgba(0,0,0,0.15); transition: background 0.15s, transform 0.05s;
        `;
        btnGerarCertRodape.onmouseenter = () => {
            if (!btnGerarCertRodape.dataset.copiado) btnGerarCertRodape.style.background = '#1b5e20';
        };
        btnGerarCertRodape.onmouseleave = () => {
            if (!btnGerarCertRodape.dataset.copiado) btnGerarCertRodape.style.background = '#2e7d32';
        };

        const obterItensCertidao = () => {
            if (opts.itensCertidao && opts.itensCertidao.length) return opts.itensCertidao;
            const out = [];
            for (const b of blocks) out.push(...extrairItensDeBlocoTexto(b));
            return out;
        };

        let juntandoAgora = false;
        const executarJuntadaCertidao = async ({ silenciosoSeSemApi = false } = {}) => {
            if (juntandoAgora) return;
            const itens = obterItensCertidao();
            if (!itens.length) {
                if (!silenciosoSeSemApi) mostrarNotificacao('Nenhum dado de endereço para juntar certidão.', '#ff9800');
                return;
            }
            if (!window.PjeActionsApi || typeof window.PjeActionsApi.executarAnexar !== 'function') {
                if (!silenciosoSeSemApi) mostrarNotificacao('⚠️ PJeActions API indisponível para juntada automática.', '#b45309');
                return;
            }
            juntandoAgora = true;
            btnJuntarCertRodape.disabled = true;
            statusJuntada.style.color = '#1565c0';
            statusJuntada.textContent = '⏳ Juntando certidão...';
            try {
                const rJ = await juntarCertidaoInfojudAutomatico(itens);
                if (rJ.ok) {
                    statusJuntada.style.color = '#1b5e20';
                    statusJuntada.textContent = `✅ Juntada: ${rJ.descricao}`;
                    btnJuntarCertRodape.textContent = '📎 Rejuntar';
                    mostrarNotificacao(`✅ Certidão juntada: ${rJ.descricao}`, '#2e7d32');
                } else {
                    statusJuntada.style.color = '#b45309';
                    statusJuntada.textContent = `⚠️ ${rJ.erro || 'Não foi possível juntar'}`;
                }
            } catch (err) {
                console.error('[Infojud] Falha ao juntar certidão:', err);
                statusJuntada.style.color = '#b91c1c';
                statusJuntada.textContent = `❌ Erro ao juntar: ${err && err.message ? err.message : err}`;
                mostrarNotificacao(`❌ Erro ao juntar certidão: ${err && err.message ? err.message : err}`, '#c62828');
            } finally {
                juntandoAgora = false;
                btnJuntarCertRodape.disabled = false;
            }
        };

        let timerFeedbackBtn = null;
        const acaoGerarCertidao = async () => {
            const itens = obterItensCertidao();

            if (!itens.length) {
                mostrarNotificacao('Nenhum dado de endereço para gerar certidão.', '#ff9800');
                return;
            }

            const htmlCertidao = construirHtmlCertidao(itens);
            const textoCertidao = construirTextoCertidao(itens);

            await copiarCertidaoParaClipboard(htmlCertidao, textoCertidao);
            tentarInserirNoCKEditor(htmlCertidao);

            btnGerarCertRodape.dataset.copiado = 'true';
            btnGerarCertRodape.textContent = '✅ Copiada!';
            btnGerarCertRodape.style.background = '#1b5e20';

            mostrarNotificacao('✅ Certidão copiada, basta colar no modelo', '#2e7d32');

            if (timerFeedbackBtn) clearTimeout(timerFeedbackBtn);
            timerFeedbackBtn = setTimeout(() => {
                delete btnGerarCertRodape.dataset.copiado;
                btnGerarCertRodape.textContent = '📜 Copiar Certidão';
                btnGerarCertRodape.style.background = '#2e7d32';
            }, 6000);
        };

        btnJuntarCertRodape.onclick = () => executarJuntadaCertidao({ silenciosoSeSemApi: false });
        btnGerarCertRodape.onclick = acaoGerarCertidao;
        btnsRodape.append(btnJuntarCertRodape, btnGerarCertRodape);
        rodape.append(statusJuntada, btnsRodape);
        painel.appendChild(rodape);

        document.body.appendChild(painel);

        // Dispara juntada automática da certidão após a pesquisa (Minutas e Detalhe)
        if (opts.autoJuntar !== false && obterItensCertidao().length > 0) {
            executarJuntadaCertidao({ silenciosoSeSemApi: true });
        }

        // ── Collapse
        let recolhido = false;
        const toggleCorpo = () => {
            recolhido = !recolhido;
            corpo.style.display = recolhido ? 'none' : '';
            rodape.style.display = recolhido ? 'none' : 'flex';
            btnToggle.textContent = recolhido ? '▼' : '▲';
        };
        btnToggle.onclick = toggleCorpo;
        titulo.onclick = toggleCorpo;

        // ── Drag
        let dragging = false, ox = 0, oy = 0;
        cab.addEventListener('mousedown', e => {
            if (e.target === btnToggle || e.target === btnX || e.target === btnCopiar) return;
            dragging = true;
            const r = painel.getBoundingClientRect();
            ox = e.clientX - r.left; oy = e.clientY - r.top;
            cab.style.cursor = 'grabbing';
            e.preventDefault();
        });
        document.addEventListener('mousemove', e => {
            if (!dragging) return;
            painel.style.left = (e.clientX - ox) + 'px';
            painel.style.top  = (e.clientY - oy) + 'px';
            painel.style.right = 'auto';
        });
        document.addEventListener('mouseup', () => { dragging = false; cab.style.cursor = 'grab'; });

        // ── Botões no wrapper (apenas no ambiente de minutas)
        if (opts.isMinutas && (opts.onDireto || opts.onCorrecao)) {
            const wrapper = document.getElementById('god-btn-wrapper');
            const btnStyle = 'padding:8px 14px;color:white;font-weight:700;cursor:pointer;border-radius:6px;border:none;box-shadow:0 2px 6px rgba(0,0,0,0.18);font-size:13px;';
            const mkBtn = (txt, bg, cb) => { const b = document.createElement('button'); b.textContent = txt; b.style.cssText = btnStyle + 'background:' + bg + ';'; b.onclick = cb; return b; };
            if (wrapper) {
                wrapper.innerHTML = '';
                if (opts.onCorrecao) wrapper.appendChild(mkBtn('Infojud Correção', '#2e7d32', opts.onCorrecao));
                if (opts.onDireto) wrapper.appendChild(mkBtn('Infojud Direto', '#0288d1', opts.onDireto));
            } else {
                const fallback = document.createElement('div');
                fallback.id = 'god-btn-wrapper';
                fallback.style.cssText = 'position:fixed;top:100px;right:20px;display:flex;gap:8px;z-index:9999;';
                if (opts.onCorrecao) fallback.appendChild(mkBtn('Infojud Correção', '#2e7d32', opts.onCorrecao));
                if (opts.onDireto) fallback.appendChild(mkBtn('Infojud Direto', '#0288d1', opts.onDireto));
                document.body.appendChild(fallback);
            }
        }
    }

    // =================================================================================
    // PARTE 1.5: EXECUÇÃO NA ROTA /DETALHE (Via API de Partes + Dialog de Seleção)
    // =================================================================================

    function _xsrf() {
        const c = document.cookie.split(';').map(s => s.trim())
            .find(s => s.toLowerCase().startsWith('xsrf-token='));
        return c ? decodeURIComponent(c.split('=').slice(1).join('=')) : '';
    }

    function _headers() {
        const h = {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-Grau-Instancia': '1',
        };
        const x = _xsrf();
        if (x) h['X-XSRF-TOKEN'] = x;
        return h;
    }

    function _obterIdProcesso() {
        const m = window.location.pathname.match(/\/processo\/(\d+)/) ||
                  window.location.search.match(/processo=(\d+)/i);
        return m ? m[1] : null;
    }

    async function _fetchPartesProcesso(idProc) {
        const url = `${window.location.origin}/pje-comum-api/api/processos/id/${idProc}/partes`;
        const resp = await fetch(url, {
            method: 'GET',
            credentials: 'include',
            headers: _headers(),
        });
        if (!resp.ok) {
            throw new Error(`HTTP ${resp.status}: Falha ao buscar partes do processo`);
        }
        return await resp.json();
    }

    function _extrairPartesParaDialog(raw) {
        const parseItem = (p, polo) => {
            const nome = (p.nome || '').trim();
            const docBruto = (p.documento || p.documentoPrincipal || p.pessoaFisica?.numeroDocumento || p.pessoaJuridica?.numeroDocumento || '').trim();
            const docLimpo = apenasNumeros(docBruto);
            const valido = (docLimpo.length === 11 || docLimpo.length === 14);
            const tipo = docLimpo.length === 14 ? 'CNPJ' : (docLimpo.length === 11 ? 'CPF' : 'OUTRO');
            return {
                id: p.id || p.idPessoa || Math.random().toString(36).slice(2),
                nome: nome,
                documento: docLimpo,
                documentoFormatado: formatarDocumento(docLimpo) || docBruto || '(sem documento)',
                valido: valido,
                polo: polo,
                tipoPessoa: tipo
            };
        };

        const passivo = (raw && raw.PASSIVO ? raw.PASSIVO : []).map(p => parseItem(p, 'PASSIVO'));
        const ativo = (raw && raw.ATIVO ? raw.ATIVO : []).map(p => parseItem(p, 'ATIVO'));
        const outros = (raw && raw.TERCEIROS ? raw.TERCEIROS : []).map(p => parseItem(p, 'TERCEIROS'));

        return { passivo, ativo, outros };
    }

    function _removerDuplicados(lista) {
        const vistos = new Set();
        return (lista || []).filter(item => {
            const key = item.documento ? item.documento : (item.nome || '').toUpperCase();
            if (vistos.has(key)) return false;
            vistos.add(key);
            return true;
        });
    }

    function abrirDialogSelecaoPartes(grupos, onConfirm) {
        document.getElementById('pjetools-infojud-modal-backdrop')?.remove();

        const backdrop = document.createElement('div');
        backdrop.id = 'pjetools-infojud-modal-backdrop';
        backdrop.style.cssText = `
            position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
            background: rgba(0, 0, 0, 0.55); z-index: 100000;
            display: flex; align-items: center; justify-content: center;
            backdrop-filter: blur(2px); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        `;

        const modal = document.createElement('div');
        modal.id = 'pjetools-infojud-modal';
        modal.style.cssText = `
            width: 580px; max-width: 95vw; max-height: 85vh;
            background: #ffffff; border-radius: 10px;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.35);
            display: flex; flex-direction: column; overflow: hidden;
        `;

        // ── Cabeçalho
        const header = document.createElement('div');
        header.style.cssText = `
            background: linear-gradient(135deg, #004d40, #00695c);
            color: #ffffff; padding: 14px 18px;
            display: flex; align-items: center; justify-content: space-between;
            user-select: none;
        `;
        const headerTitle = document.createElement('div');
        headerTitle.innerHTML = '<span style="font-size:16px;font-weight:700;">🏛️ Infojud — Selecionar Partes</span>';

        const btnFechar = document.createElement('button');
        btnFechar.innerHTML = '✕';
        btnFechar.title = 'Fechar';
        btnFechar.style.cssText = `
            background: transparent; border: none; color: #fff;
            font-size: 18px; cursor: pointer; padding: 0 6px; line-height: 1;
            opacity: 0.85; transition: opacity 0.15s;
        `;
        btnFechar.onmouseenter = () => btnFechar.style.opacity = '1';
        btnFechar.onmouseleave = () => btnFechar.style.opacity = '0.85';
        btnFechar.onclick = () => backdrop.remove();

        header.appendChild(headerTitle);
        header.appendChild(btnFechar);
        modal.appendChild(header);

        // ── Barra de Ações Rápidas
        const actionBar = document.createElement('div');
        actionBar.style.cssText = `
            background: #f8f9fa; border-bottom: 1px solid #e9ecef;
            padding: 8px 16px; display: flex; align-items: center;
            justify-content: space-between; flex-wrap: wrap; gap: 8px; font-size: 12px;
        `;
        const subTitle = document.createElement('span');
        subTitle.textContent = 'Marque quem deseja pesquisar:';
        subTitle.style.cssText = 'color: #495057; font-weight: 600;';

        const pillContainer = document.createElement('div');
        pillContainer.style.cssText = 'display: flex; gap: 6px;';

        const criarPill = (txt, onClick) => {
            const b = document.createElement('button');
            b.type = 'button';
            b.textContent = txt;
            b.style.cssText = `
                background: #ffffff; border: 1px solid #ced4da;
                border-radius: 12px; padding: 3px 10px; font-size: 11px;
                cursor: pointer; font-weight: 600; color: #495057;
                transition: all 0.15s;
            `;
            b.onmouseenter = () => { b.style.background = '#e9ecef'; b.style.borderColor = '#adb5bd'; };
            b.onmouseleave = () => { b.style.background = '#ffffff'; b.style.borderColor = '#ced4da'; };
            b.onclick = onClick;
            return b;
        };

        const pillPassivo = criarPill('Apenas Polo Passivo', () => setSelecao('PASSIVO'));
        const pillTodos = criarPill('Todos', () => setSelecao('TODOS'));
        const pillNenhum = criarPill('Nenhum', () => setSelecao('NENHUM'));
        pillContainer.appendChild(pillPassivo);
        pillContainer.appendChild(pillTodos);
        pillContainer.appendChild(pillNenhum);

        actionBar.appendChild(subTitle);
        actionBar.appendChild(pillContainer);
        modal.appendChild(actionBar);

        // ── Corpo da Lista (Scrollable)
        const body = document.createElement('div');
        body.style.cssText = `
            padding: 14px 18px; overflow-y: auto; flex: 1;
            display: flex; flex-direction: column; gap: 12px;
            max-height: 55vh;
        `;

        const checkboxes = [];

        function renderizarSecao(titulo, partes, corPolo) {
            if (!partes || !partes.length) return;

            const secao = document.createElement('div');
            secao.style.cssText = 'display: flex; flex-direction: column; gap: 6px;';

            const secHeader = document.createElement('div');
            secHeader.style.cssText = `
                font-size: 11px; font-weight: 700; color: ${corPolo};
                text-transform: uppercase; letter-spacing: 0.5px;
                padding-bottom: 2px; border-bottom: 1px solid #e0e0e0;
                display: flex; justify-content: space-between;
            `;
            secHeader.innerHTML = `<span>${titulo}</span><span style="color:#888;">${partes.length} parte(s)</span>`;
            secao.appendChild(secHeader);

            partes.forEach(p => {
                const row = document.createElement('label');
                row.style.cssText = `
                    display: flex; align-items: center; gap: 10px;
                    padding: 8px 10px; border: 1px solid #dee2e6;
                    border-radius: 6px; background: #fff;
                    cursor: ${p.valido ? 'pointer' : 'not-allowed'};
                    opacity: ${p.valido ? '1' : '0.6'};
                    transition: background 0.15s, border-color 0.15s;
                    user-select: none; margin: 0;
                `;

                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.value = p.documento;
                cb.disabled = !p.valido;
                cb.dataset.polo = p.polo;
                cb.style.cssText = 'width: 16px; height: 16px; cursor: inherit; margin: 0;';

                // Pré-seleciona quem tem documento válido no polo passivo
                if (p.valido && p.polo === 'PASSIVO') {
                    cb.checked = true;
                    row.style.background = '#e0f2f1';
                    row.style.borderColor = '#80cbc4';
                }

                cb.onchange = () => {
                    atualizarEstiloRow(row, cb.checked);
                    atualizarContador();
                };

                const infoBox = document.createElement('div');
                infoBox.style.cssText = 'flex: 1; display: flex; flex-direction: column; gap: 2px;';

                const nomeRow = document.createElement('div');
                nomeRow.style.cssText = 'font-size: 13px; font-weight: 600; color: #212529; line-height: 1.3;';
                nomeRow.textContent = p.nome || '(sem nome cadastrado)';

                const metaRow = document.createElement('div');
                metaRow.style.cssText = 'display: flex; align-items: center; gap: 6px; font-size: 11px;';

                let badgeTipo = '';
                if (p.tipoPessoa === 'CNPJ') {
                    badgeTipo = '<span style="background:#fff3e0;color:#e65100;font-weight:700;padding:1px 5px;border-radius:3px;">CNPJ</span>';
                } else if (p.tipoPessoa === 'CPF') {
                    badgeTipo = '<span style="background:#e3f2fd;color:#0d47a1;font-weight:700;padding:1px 5px;border-radius:3px;">CPF</span>';
                } else {
                    badgeTipo = '<span style="background:#f5f5f5;color:#616161;font-weight:700;padding:1px 5px;border-radius:3px;">SEM DOC</span>';
                }

                const docSpan = document.createElement('span');
                docSpan.style.cssText = 'font-family: monospace; color: #495057; font-weight: 500;';
                docSpan.textContent = p.documentoFormatado;

                metaRow.innerHTML = badgeTipo;
                metaRow.appendChild(docSpan);

                infoBox.appendChild(nomeRow);
                infoBox.appendChild(metaRow);

                row.appendChild(cb);
                row.appendChild(infoBox);
                secao.appendChild(row);

                checkboxes.push({ cb, row, parte: p });
            });

            body.appendChild(secao);
        }

        renderizarSecao('Polo Passivo (Réus / Executados)', grupos.passivo, '#c62828');
        renderizarSecao('Polo Ativo (Autores / Exequentes)', grupos.ativo, '#1565c0');
        renderizarSecao('Outros / Terceiros', grupos.outros, '#6a1b9a');

        modal.appendChild(body);

        function atualizarEstiloRow(row, checked) {
            if (checked) {
                row.style.background = '#e0f2f1';
                row.style.borderColor = '#80cbc4';
            } else {
                row.style.background = '#ffffff';
                row.style.borderColor = '#dee2e6';
            }
        }

        function setSelecao(modo) {
            checkboxes.forEach(({ cb, row, parte }) => {
                if (!parte.valido) return;
                if (modo === 'TODOS') cb.checked = true;
                else if (modo === 'NENHUM') cb.checked = false;
                else if (modo === 'PASSIVO') cb.checked = (parte.polo === 'PASSIVO');
                atualizarEstiloRow(row, cb.checked);
            });
            atualizarContador();
        }

        // ── Rodapé
        const footer = document.createElement('div');
        footer.style.cssText = `
            background: #fafafa; border-top: 1px solid #e9ecef;
            padding: 12px 18px; display: flex; align-items: center;
            justify-content: space-between; user-select: none;
        `;

        const contador = document.createElement('span');
        contador.id = 'infojud-dialog-contador';
        contador.style.cssText = 'font-size: 13px; color: #495057; font-weight: 600;';

        const btnContainer = document.createElement('div');
        btnContainer.style.cssText = 'display: flex; gap: 8px;';

        const btnCancelar = document.createElement('button');
        btnCancelar.type = 'button';
        btnCancelar.textContent = 'Cancelar';
        btnCancelar.style.cssText = `
            padding: 8px 14px; background: #e9ecef; color: #495057;
            border: none; border-radius: 5px; font-weight: 600;
            font-size: 13px; cursor: pointer; transition: background 0.15s;
        `;
        btnCancelar.onmouseenter = () => btnCancelar.style.background = '#dee2e6';
        btnCancelar.onmouseleave = () => btnCancelar.style.background = '#e9ecef';
        btnCancelar.onclick = () => backdrop.remove();

        const btnOk = document.createElement('button');
        btnOk.type = 'button';
        btnOk.id = 'infojud-dialog-btn-ok';
        btnOk.textContent = '🔍 Pesquisar';
        btnOk.style.cssText = `
            padding: 8px 18px; background: #004d40; color: #ffffff;
            border: none; border-radius: 5px; font-weight: 700;
            font-size: 13px; cursor: pointer; transition: background 0.15s, opacity 0.15s;
            box-shadow: 0 2px 6px rgba(0,77,64,0.3);
        `;
        btnOk.onmouseenter = () => { if (!btnOk.disabled) btnOk.style.background = '#00695c'; };
        btnOk.onmouseleave = () => { if (!btnOk.disabled) btnOk.style.background = '#004d40'; };

        btnOk.onclick = () => {
            const selecionados = checkboxes
                .filter(({ cb }) => cb.checked)
                .map(({ parte }) => parte);

            if (!selecionados.length) {
                alert('Selecione pelo menos uma parte com CPF ou CNPJ para pesquisar.');
                return;
            }

            backdrop.remove();
            if (typeof onConfirm === 'function') {
                onConfirm(selecionados);
            }
        };

        btnContainer.appendChild(btnCancelar);
        btnContainer.appendChild(btnOk);
        footer.appendChild(contador);
        footer.appendChild(btnContainer);
        modal.appendChild(footer);

        backdrop.appendChild(modal);
        document.body.appendChild(backdrop);

        function atualizarContador() {
            const count = checkboxes.filter(({ cb }) => cb.checked).length;
            contador.textContent = `${count} parte(s) selecionada(s)`;
            btnOk.disabled = (count === 0);
            btnOk.style.opacity = (count === 0) ? '0.5' : '1';
            btnOk.style.cursor = (count === 0) ? 'not-allowed' : 'pointer';
        }

        atualizarContador();

        // Fechar com Esc ou clique no backdrop
        const onKeyDown = (e) => {
            if (e.key === 'Escape') {
                backdrop.remove();
                document.removeEventListener('keydown', onKeyDown);
            }
        };
        document.addEventListener('keydown', onKeyDown);
        backdrop.onclick = (e) => {
            if (e.target === backdrop) {
                backdrop.remove();
                document.removeEventListener('keydown', onKeyDown);
            }
        };
    }

    async function consultarDocInfojud(doc, nome) {
        const docNumerico = apenasNumeros(doc);
        if (docNumerico.length !== 11 && docNumerico.length !== 14) {
            return { sucesso: false, erro: 'Documento inválido' };
        }

        // Tentativa 1: HTTP direto pós-login (sem abrir aba)
        const httpRes = await _consultarInfojudViaHttp(docNumerico);
        if (httpRes.ok && httpRes.dados) {
            console.log('[Infojud Detalhe] Dados obtidos via HTTP direto (sem aba):', docNumerico);
            try { _gmSet('GOD_DADOS_' + docNumerico, JSON.stringify(httpRes.dados)); } catch (e) {}
            return { sucesso: true, dados: httpRes.dados, via: 'http' };
        }
        if (httpRes.motivo === 'nenhum_registro') {
            return { sucesso: false, erro: 'Nenhum registro localizado na Receita Federal' };
        }
        if (httpRes.motivo === 'nao_autenticado') {
            mostrarNotificacao('Sessão e-CAC inativa — tentando abrir aba de consulta...', '#f57c00');
        }

        // Fallback por aba (fluxo legado)
        return new Promise((resolve) => {
            const tipoOrigem = docNumerico.length === 11 ? 'CPF_DIRETO' : 'CNPJ_NORMAL';
            const url = (docNumerico.length === 11 ? URL_BASE_CPF : URL_BASE_CNPJ) + encodeURIComponent(docNumerico);

            const agora = Date.now();
            _gmSet('GOD_STATUS', 'STANDBY_' + agora);
            _gmSet('GOD_DADOS_CAPTURA', '{}');
            _gmSet('GOD_TIPO_ORIGEM', tipoOrigem);

            console.log('[Infojud Detalhe] Abrindo consulta em segundo plano (fallback):', url, 'para:', nome || docNumerico);
            const tabAba = _gmOpenTab(url, { active: false, insert: true });

            const fecharAba = () => {
                if (tabAba && typeof tabAba.close === 'function') {
                    try { tabAba.close(); } catch (e) {}
                }
            };

            const timer = setInterval(() => {
                const status = _gmGet('GOD_STATUS', '') || '';
                const decorrido = Date.now() - agora;

                if (status.startsWith('DADOS_PRONTOS_')) {
                    const ts = parseInt(status.split('_')[2] || '0', 10);
                    if (ts >= (agora - 1000)) {
                        clearInterval(timer);
                        fecharAba();
                        try {
                            const raw = _gmGet('GOD_DADOS_CAPTURA', '{}') || '{}';
                            const dados = JSON.parse(raw);
                            try { _gmSet('GOD_DADOS_' + docNumerico, JSON.stringify(dados)); } catch (e) {}
                            resolve({ sucesso: true, dados: dados });
                        } catch (e) {
                            resolve({ sucesso: false, erro: 'Erro ao interpretar resposta da Receita' });
                        }
                    }
                } else if (status.startsWith('PULAR_')) {
                    const ts = parseInt(status.split('_')[1] || '0', 10);
                    if (ts >= (agora - 1000)) {
                        clearInterval(timer);
                        fecharAba();
                        resolve({ sucesso: false, erro: 'Receita sinalizou sem dados ou erro' });
                    }
                } else if (decorrido > 35000) {
                    clearInterval(timer);
                    fecharAba();
                    console.warn('[Infojud Detalhe] Watchdog: timeout aguardando Receita para doc:', docNumerico);
                    resolve({ sucesso: false, erro: 'Tempo limite esgotado' });
                }
            }, 400);
        });
    }

    async function executarPesquisaInfojudPartes(partesSelecionadas) {
        if (!partesSelecionadas || !partesSelecionadas.length) {
            mostrarNotificacao('Nenhuma parte selecionada para consulta.', '#dc3545');
            return;
        }

        document.getElementById('god-relatorio-panel')?.remove();
        window.__infojudMapaPartesTemp = null;
        window.__infojudIdxEmpresaTemp = 0;

        const dadosRelatorio = [];
        const itensCertidao = [];
        const dadosRelatorioKeys = new Set();
        const total = partesSelecionadas.length;

        mostrarNotificacao(`Iniciando pesquisa Infojud para ${total} parte(s)...`, '#0288d1');

        for (let i = 0; i < total; i++) {
            const parte = partesSelecionadas[i];
            const doc = apenasNumeros(parte.documento);
            const nome = parte.nome || '';

            mostrarNotificacao(`Infojud (${i + 1}/${total}): Consultando ${nome || formatarDocumento(doc)}...`, '#0288d1', true);

            if (i > 0) {
                const jitter = 1000 + Math.floor(Math.random() * 1200);
                await wait(jitter);
            }

            const res = await consultarDocInfojud(doc, nome);
            const docKey = doc;

            if (res.sucesso && res.dados) {
                const d = res.dados;
                if (!dadosRelatorioKeys.has(docKey)) {
                    dadosRelatorioKeys.add(docKey);
                    if (!window.__infojudMapaPartesTemp) {
                        window.__infojudMapaPartesTemp = await carregarMapaPartesAutuacao(_obterIdProcesso());
                    }
                    const mapaPartes = window.__infojudMapaPartesTemp;
                    if (doc.length === 11) {
                        const pf = {
                            nome: d.nome || nome || '',
                            cpf: d.cpf || doc,
                            rua: d.rua || '',
                            numero: d.numero || '',
                            complemento: d.complemento || '',
                            bairro: d.bairro || '',
                            municipio: d.municipio || '',
                            uf: d.uf || '',
                            cep: d.cep || ''
                        };
                        dadosRelatorio.push(await montarRelatorioComAutuacao(pf, mapaPartes));
                        itensCertidao.push({
                            tipo: 'PF',
                            tipoDoc: 'CPF',
                            nome: (pf.nome || 'Parte').trim(),
                            documento: formatarDocumento(pf.cpf),
                            cpf: formatarDocumento(pf.cpf),
                            endereco: formatarEnderecoCertidao(pf),
                            socio: null
                        });
                    } else {
                        window.__infojudIdxEmpresaTemp = (window.__infojudIdxEmpresaTemp || 0) + 1;
                        const empresaEntry = {
                            empresaNome: d.empresaNome || nome || '',
                            cnpj: d.cnpj || doc,
                            empresaEnderecoRaw: d.empresaEnderecoRaw || '',
                            empresaEndereco: d.empresaEndereco || null,
                            empresaCep: d.empresaCep || '',
                            nome: d.nome || d.cpfResponsavel || '',
                            cpf: d.cpf || d.cpfResponsavel || '',
                            rua: d.rua || '',
                            numero: d.numero || '',
                            complemento: d.complemento || '',
                            bairro: d.bairro || '',
                            municipio: d.municipio || '',
                            uf: d.uf || '',
                            cep: d.cep || ''
                        };
                        dadosRelatorio.push(await montarRelatorioComAutuacao(empresaEntry, mapaPartes, window.__infojudIdxEmpresaTemp));

                        let socioObj = null;
                        if (d.nome && d.cpf) {
                            socioObj = {
                                nome: d.nome.trim(),
                                cpf: formatarDocumento(d.cpf),
                                endereco: formatarEnderecoCertidao(d)
                            };
                        }

                        itensCertidao.push({
                            tipo: 'EMPRESA',
                            tipoDoc: 'CNPJ',
                            nome: (empresaEntry.empresaNome || 'Empresa').trim(),
                            documento: formatarDocumento(empresaEntry.cnpj),
                            cnpj: formatarDocumento(empresaEntry.cnpj),
                            endereco: formatarEnderecoCertidaoEmpresa(empresaEntry),
                            socio: socioObj
                        });
                    }
                }
            } else {
                if (!dadosRelatorioKeys.has(docKey)) {
                    dadosRelatorioKeys.add(docKey);
                    if (doc.length === 11) {
                        const pfNome = (nome || 'Pessoa Física').trim();
                        dadosRelatorio.push(`Nome: ${pfNome}\nCPF: ${formatarDocumento(doc)}\nEndereço: (Não localizado ou sem retorno na Receita Federal)`);
                        itensCertidao.push({
                            tipo: 'PF',
                            tipoDoc: 'CPF',
                            nome: pfNome,
                            documento: formatarDocumento(doc),
                            cpf: formatarDocumento(doc),
                            endereco: 'Endereço não localizado na pesquisa INFOJUD',
                            socio: null
                        });
                    } else {
                        const pjNome = (nome || 'Pessoa Jurídica').trim();
                        dadosRelatorio.push(`Empresa: ${pjNome}\nCNPJ: ${formatarDocumento(doc)}\nEndereço: (Não localizado ou sem retorno na Receita Federal)`);
                        itensCertidao.push({
                            tipo: 'EMPRESA',
                            tipoDoc: 'CNPJ',
                            nome: pjNome,
                            documento: formatarDocumento(doc),
                            cnpj: formatarDocumento(doc),
                            endereco: 'Endereço não localizado na pesquisa INFOJUD',
                            socio: null
                        });
                    }
                }
            }
        }

        mostrarNotificacao(`Pesquisa Infojud finalizada! (${total} partes processadas)`, '#28a745', false);
        renderizarPainelRelatorio(dadosRelatorio, { isMinutas: false, itensCertidao: itensCertidao });
    }

    async function executarInfojudDetalhe() {
        const idProc = _obterIdProcesso();
        if (!idProc) {
            mostrarNotificacao('Abra os detalhes de um processo para consultar o Infojud.', '#dc3545');
            return;
        }

        mostrarNotificacao('Buscando partes do processo...', '#0288d1', true);

        let raw;
        try {
            raw = await _fetchPartesProcesso(idProc);
        } catch (e) {
            console.error('[Infojud Detalhe] Falha ao consultar partes:', e);
            mostrarNotificacao('Erro ao buscar partes: ' + e.message, '#dc3545');
            return;
        }

        const grupos = _extrairPartesParaDialog(raw);
        grupos.passivo = _removerDuplicados(grupos.passivo);
        grupos.ativo = _removerDuplicados(grupos.ativo);
        grupos.outros = _removerDuplicados(grupos.outros);

        const totalPartes = grupos.passivo.length + grupos.ativo.length + grupos.outros.length;
        if (totalPartes === 0) {
            mostrarNotificacao('Nenhuma parte encontrada no processo.', '#ff9800');
            return;
        }

        abrirDialogSelecaoPartes(grupos, async (selecionados) => {
            await executarPesquisaInfojudPartes(selecionados);
        });
    }

    // Exportação para o contexto global / PJeTools
    _win.executarInfojudDetalhe = window.executarInfojudDetalhe = executarInfojudDetalhe;
    _win.consultarDocInfojud = window.consultarDocInfojud = consultarDocInfojud;
    _win.renderizarPainelRelatorio = window.renderizarPainelRelatorio = renderizarPainelRelatorio;
    _win.abrirDialogSelecaoPartes = window.abrirDialogSelecaoPartes = abrirDialogSelecaoPartes;

    // =================================================================================
    // PARTE 2: AUTO-EXECUÇÃO RECEITA FEDERAL (e-CAC)
    // O orquestrador não monitora essas rotas ativamente para comandos,
    // então a lógica roda automaticamente aqui.
    // =================================================================================
    if (URL_ATUAL.includes('detalheNICNPJ.asp') || URL_ATUAL.includes('detalheNICPF.asp')) {
        console.log('[Infojud] Módulo ativo na aba e-CAC:', URL_ATUAL);
    }

    if (URL_ATUAL.includes('detalheNICNPJ.asp')) {
        if (document.body.innerText.includes('Nenhum registro') || document.body.innerText.includes('Erro')) {
            _gmSet('GOD_STATUS', 'PULAR_' + Date.now());
            mostrarNotificacao('Falha: Nenhum registro. Fechando aba...', '#dc3545', false);
            try { if (window.opener && !window.opener.closed) window.opener.focus(); } catch (e) {}
            setTimeout(() => { try { window.close(); } catch (e) {} }, 400);
            return;
        }
        setTimeout(() => {
            const cnpjDados = extrairDadosCNPJPage();
            const cpf = cnpjDados.cpfResponsavel || '';
            if (cnpjDados.empresaNome) {
                _gmSet('GOD_DADOS_CAPTURA', JSON.stringify(cnpjDados));
            }
            if (cpf && cpf.length === 11) {
                mostrarNotificacao('CNPJ Direcionando para CPF...', '#0288d1', false);
                _gmOpenTab(URL_BASE_CPF + cpf, { active: false, insert: true });
                setTimeout(() => { try { window.close(); } catch (e) {} }, 500);
            } else if (cnpjDados.empresaNome && (cnpjDados.empresaEnderecoRaw || cnpjDados.empresaCep)) {
                _gmSet('GOD_STATUS', 'DADOS_PRONTOS_' + Date.now());
                mostrarNotificacao('DADOS CNPJ OK! Retornando ao PJe...', '#28a745', false);
                _devolverFocoPJe();
                setTimeout(() => { try { window.close(); } catch (e) {} }, 400);
            } else {
                _gmSet('GOD_STATUS', 'PULAR_' + Date.now());
                mostrarNotificacao('Nenhum dado ou CPF elegível encontrado. Fechando...', '#ffc107', false);
                try { if (window.opener && !window.opener.closed) window.opener.focus(); } catch (e) {}
                setTimeout(() => { try { window.close(); } catch (e) {} }, 400);
            }
        }, 800);
    } 
    else if (URL_ATUAL.includes('detalheNICPF.asp')) {
        setTimeout(() => {
            try {
                const rawCaptura = _gmGet('GOD_DADOS_CAPTURA', '{}') || '{}';
                const base = JSON.parse(rawCaptura.trim() || '{}') || {};
                const cpfDados = extrairDadosCPFPage();
                const merged = Object.assign({}, base, cpfDados, {
                    tipoOrigem: _gmGet('GOD_TIPO_ORIGEM', 'CNPJ_NORMAL')
                });

                if (merged.cep || merged.rua || merged.endRaw) {
                    _gmSet('GOD_DADOS_CAPTURA', JSON.stringify(merged));
                    _gmSet('GOD_STATUS', 'DADOS_PRONTOS_' + Date.now());
                    console.log('[Infojud Receita] Dados extraídos e enviados ao AUD:', merged);
                    mostrarNotificacao('DADOS OK! Retornando ao PJe...', '#28a745', false);
                    _devolverFocoPJe();
                    setTimeout(() => { try { window.close(); } catch (e) {} }, 400);
                } else {
                    throw new Error('Dados incompletos');
                }
            } catch (e) {
                console.error(e);
                _gmSet('GOD_STATUS', 'PULAR_' + Date.now());
                mostrarNotificacao('Erro na Leitura da Receita. Fechando...', '#dc3545', false);
                _devolverFocoPJe();
                setTimeout(() => { try { window.close(); } catch (e) {} }, 400);
            }
        }, 1000);
    }

    // ── Auxiliar: percorre cadeia de openers até encontrar a aba PJe e foca nela
    function _devolverFocoPJe() {
        try {
            if (window.opener && !window.opener.closed) {
                const op = window.opener;
                try {
                    if (op.location && op.location.href && (op.location.href.includes('pje.trt2.jus.br') || op.location.href.includes('pje1g.trt2.jus.br'))) {
                        op.focus(); return;
                    }
                } catch (e) { /* cross-origin may block reading location */ }

                if (op.opener && !op.opener.closed) {
                    try {
                        const pje = op.opener;
                        if (pje.location && pje.location.href && (pje.location.href.includes('pje.trt2.jus.br') || pje.location.href.includes('pje1g.trt2.jus.br'))) {
                            pje.focus(); return;
                        }
                    } catch (e) { /* ignore */ }
                }

                // fallback: focus opener
                try { op.focus(); } catch (e) {}
            }
        } catch (e) { /* ignore */ }
    }

})();