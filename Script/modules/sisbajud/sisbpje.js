(function () {
    'use strict';

    // Estado global para acumular ordens e valores
    window._sisbajudState = window._sisbajudState || {
        qtdExtraida: 0,
        protocolos: new Set(),
        documentosExtraidos: new Set(),
        bloqueios: {} // formato: { "Nome da Parte": 123.45 }
    };

    function detectarDocIdAtivoSisbajud() {
        // 1. Título do cabeçalho do documento ativo no viewer do PJe
        var titulosCabecalho = document.querySelectorAll(
            'pje-cabecalho-documento mat-card-title, .cabecalho-conteudo .mat-card-title, mat-card-title, .mat-card-title'
        );
        for (var i = 0; i < titulosCabecalho.length; i++) {
            var txt = (titulosCabecalho[i].textContent || '').trim();
            var m = txt.match(/Id\s+([A-Za-z0-9]+)\s*[-–—]/i);
            if (m) return { id: m[1].trim(), origem: 'mat-card-title' };
        }

        // 2. Item selecionado/destacado na timeline
        var highlighted = document.querySelector('li.tl-item-container[style*="rgb(255, 247, 214)"]')
            || document.querySelector('li.tl-item-container.pjetools-destaque')
            || document.querySelector('li.tl-item-container.active')
            || document.querySelector('li.tl-item-container[class*="selecionado"]');
        if (highlighted) {
            var link = highlighted.querySelector('a.tl-documento:not([target="_blank"])');
            if (link) {
                var ml = link.textContent.trim().match(/\s-\s([A-Za-z0-9]+)$/);
                if (ml) return { id: ml[1].trim(), origem: 'timeline-highlighted' };
            }
        }

        // 3. Parâmetro na URL (ex: ?documentoId=...)
        var params = new URLSearchParams(window.location.search);
        var porUrl = params.get('documentoId') || params.get('docId');
        if (porUrl) return { id: porUrl.trim(), origem: 'url' };

        // 4. Span com 'Número do documento:'
        var spans = document.querySelectorAll('span');
        for (var j = 0; j < spans.length; j++) {
            if (spans[j].innerText && spans[j].innerText.includes('Número do documento:')) {
                var ms = spans[j].innerText.match(/Número do documento:\s*(\d+)/i);
                if (ms) return { id: ms[1].trim(), origem: 'span-numero' };
            }
        }
        return null;
    }

    function detectarIdDocumentoTituloSisbajud() {
        var det = detectarDocIdAtivoSisbajud();
        return det ? det.id : null;
    }

    // Usa carregarPlanilhaPorUidBotao (hcalc-overlay.js) por importação:
    // extrai a planilha via API sem digitação — o Id curto é lido automaticamente
    // do mat-card-title "Id xxxxx - ..." do documento ativo.
    window.extrairPlanilhaPorSpanSisbajud = async function () {
        if (typeof window.carregarPlanilhaPorUidBotao !== 'function') {
            console.error('[sisbpje] window.carregarPlanilhaPorUidBotao indisponível — verifique se hcalc-overlay.js (hcalc.user.js) está carregado antes deste módulo.');
            return false;
        }
        try {
            var idDoc = (typeof window.hcalcDetectarIdDocumento === 'function')
                ? window.hcalcDetectarIdDocumento()
                : detectarIdDocumentoTituloSisbajud();
            console.log('[sisbpje] Id do documento detectado no título:', idDoc);
            if (!idDoc) {
                console.error('[sisbpje] Nenhum mat-card-title "Id xxxxx - ..." encontrado na página.');
                return false;
            }
            const dados = await window.carregarPlanilhaPorUidBotao(idDoc);
            console.log('[sisbpje] Planilha extraída via API:', dados);
            return dados;
        } catch (e) {
            console.error('[sisbpje] Falha ao extrair planilha via API:', e.message);
            return false;
        }
    };

    function _processarTextoSisbajud(textoDocumento, docId) {
        const textoFlat = String(textoDocumento || '')
            .replace(/\r\n|\r|\n/g, ' ')
            .replace(/\s{2,}/g, ' ')
            .trim();
        if (!textoFlat) {
            return { ok: false, motivo: 'sem_texto' };
        }
        console.log('[extrairResumoSisbajud] Texto planificado:', textoFlat);

        // Um PDF compilado pode trazer varias ordens, cada uma com seu cabecalho
        // "Número do protocolo:". Segmentamos por protocolo e, dentro de cada
        // protocolo, por réu, somando APENAS valores de "Transferência de Valor(es)".
        // Valores apenas bloqueados ou com "Desbloqueio de Valores" nunca entram.
        const protoMatches = Array.from(textoFlat.matchAll(/N[uú]mero do protocolo\s*:\s*(\d+)/gi));
        const segmentos = [];
        if (protoMatches.length > 0) {
            for (let i = 0; i < protoMatches.length; i++) {
                const start = protoMatches[i].index;
                const end = (i + 1 < protoMatches.length) ? protoMatches[i + 1].index : textoFlat.length;
                segmentos.push({
                    protocolo: protoMatches[i][1],
                    trecho: textoFlat.slice(start, end)
                });
            }
        } else {
            const avulso = textoFlat.match(/protocolo\s*[:#]?\s*(\d{10,20})/i);
            segmentos.push({
                protocolo: avulso ? (avulso[1] || avulso[0]) : '',
                trecho: textoFlat
            });
        }

        const protocolosEncontrados = [];
        const protocolosComTransferencia = [];
        // Tolera espaços ou pontuação inseridos pelo OCR/pdf.js no meio do CPF/CNPJ (ex: "39097 135800:")
        const blockRegex = /(\d[\d\s\.\-\/]{9,20}\d)\s*:\s*(.{3,100}?)\s*\|?\s*R\$\s*([\d\.,]+)/gmi;
        // Captura somente ordens de Transferência de Valor(es) dentro da seção de cada réu,
        // sem atravessar para outra ordem (Bloqueio/Desbloqueio/Transferência).
        const transfRegex = /Transfer[eê]ncia\s+de\s+Valor(?:es)?\b(?:(?!(?:Desbloqueio|Bloqueio|Transfer[eê]ncia)\s+de\s+Valor)[\s\S]){0,350}?R\$\s*([\d\.,]+)/gi;

        const temAssinaturaSisbajud = protoMatches.length > 0
            || /sisbajud|ordem\s+judicial\s+de\s+bloqueio|detalhamento\s+de\s+ordem|transfer[eê]ncia\s+de\s+valor(?:es)?/i.test(textoFlat);

        let encontrouBloco = false;
        let encontrouTransferencia = false;
        const novosBloqueios = {};
        const novosProtocolos = new Set();

        for (const seg of segmentos) {
            if (seg.protocolo && !protocolosEncontrados.includes(seg.protocolo)) {
                protocolosEncontrados.push(seg.protocolo);
            }

            const reus = [];
            let match;
            blockRegex.lastIndex = 0;
            while ((match = blockRegex.exec(seg.trecho)) !== null) {
                const docDigitos = match[1].replace(/\D/g, '');
                if (docDigitos.length !== 11 && docDigitos.length !== 14) {
                    continue;
                }
                encontrouBloco = true;
                reus.push({
                    nome: match[2].trim().replace(/\s+/g, ' '),
                    start: match.index,
                    contentStart: match.index + match[0].length
                });
            }

            let segTeveTransferencia = false;
            for (let i = 0; i < reus.length; i++) {
                const reu = reus[i];
                const endIdx = (i + 1 < reus.length) ? reus[i + 1].start : seg.trecho.length;
                const secaoReu = seg.trecho.slice(reu.contentStart, endIdx);

                let somaReu = 0;
                let tMatch;
                transfRegex.lastIndex = 0;
                while ((tMatch = transfRegex.exec(secaoReu)) !== null) {
                    const valorStr = tMatch[1].trim();
                    if (valorStr === '0' || valorStr === '0,00' || valorStr === '0.00') {
                        continue;
                    }
                    const valorNum = parseFloat(valorStr.replace(/\./g, '').replace(',', '.'));
                    if (!Number.isNaN(valorNum) && valorNum > 0) {
                        somaReu = Math.round((somaReu + valorNum) * 100) / 100;
                    }
                }

                if (somaReu > 0) {
                    encontrouTransferencia = true;
                    segTeveTransferencia = true;
                    const atual = novosBloqueios[reu.nome] || 0;
                    novosBloqueios[reu.nome] = Math.round((atual + somaReu) * 100) / 100;
                    console.log('[extrairResumoSisbajud] Transferência registrada:', reu.nome, 'R$', somaReu.toFixed(2));
                } else {
                    console.log('[extrairResumoSisbajud] Réu sem transferência (ignorado):', reu.nome);
                }
            }

            if (segTeveTransferencia && seg.protocolo) {
                novosProtocolos.add(seg.protocolo);
                if (!protocolosComTransferencia.includes(seg.protocolo)) {
                    protocolosComTransferencia.push(seg.protocolo);
                }
            }
        }

        if (!temAssinaturaSisbajud && !encontrouBloco) {
            console.warn('[extrairResumoSisbajud] Documento não parece ser relatório SISBAJUD.');
            return { ok: false, motivo: 'nao_sisbajud' };
        }

        for (const nomeReu in novosBloqueios) {
            const atual = window._sisbajudState.bloqueios[nomeReu] || 0;
            window._sisbajudState.bloqueios[nomeReu] = Math.round((atual + novosBloqueios[nomeReu]) * 100) / 100;
        }
        novosProtocolos.forEach(function (p) { window._sisbajudState.protocolos.add(p); });

        const protocolo = protocolosComTransferencia.join(', ');
        console.log('[extrairResumoSisbajud] Ordens encontradas:', protocolosEncontrados.length, protocolosEncontrados, '| Com transferência:', protocolosComTransferencia);
        if (!encontrouBloco) {
            console.warn('[extrairResumoSisbajud] Nenhum bloco de valor reconhecido.');
        } else if (!encontrouTransferencia) {
            console.warn('[extrairResumoSisbajud] Réus encontrados, mas nenhum valor transferido (apenas bloqueios sem transferência ou desbloqueios).');
        }
        window._sisbajudState.qtdExtraida++;
        window._sisbajudState.documentosExtraidos = window._sisbajudState.documentosExtraidos || new Set();
        if (docId) window._sisbajudState.documentosExtraidos.add(docId);
        console.log('[extrairResumoSisbajud] Ordem processada:', protocolo, window._sisbajudState);
        return { ok: true, protocolo, protocolosEncontrados, protocolosComTransferencia };
    }

    async function _extrairTextoPdfBytes(uint8) {
        const pdfLib = (typeof pdfjsLib !== 'undefined' && pdfjsLib) || window.pdfjsLib;
        if (!pdfLib || typeof pdfLib.getDocument !== 'function') {
            throw new Error('pdf.js indisponível para leitura de PDF local');
        }
        const pdf = await pdfLib.getDocument({ data: uint8, disableWorker: true }).promise;
        const paginas = [];
        for (let p = 1; p <= pdf.numPages; p++) {
            const page = await pdf.getPage(p);
            const tc = await page.getTextContent();
            const txt = (tc.items || []).map(function (it) { return it && it.str ? it.str : ''; }).join(' ');
            paginas.push(txt);
        }
        return paginas.join('\n');
    }

    async function _extrairTextoPdfLocal(file) {
        const buf = await file.arrayBuffer();
        return _extrairTextoPdfBytes(new Uint8Array(buf));
    }

    function _base64ParaUint8(b64) {
        const bin = atob(b64);
        const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        return arr;
    }

    async function _detectarNumeroProcessoCnj() {
        const reCnj = /\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b/;
        const fontes = [
            document.title || '',
            (document.querySelector('pje-cabecalho-processo, .cabecalho-processo, .numero-processo, h1, h2') || {}).textContent || '',
            (document.body && document.body.innerText ? document.body.innerText.slice(0, 4000) : ''),
        ];
        for (let i = 0; i < fontes.length; i++) {
            const m = String(fontes[i] || '').match(reCnj);
            if (m) return m[0];
        }
        try {
            if (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function' && typeof window.PjeActionsApi.pjeFetch === 'function') {
                const idProc = window.PjeActionsApi.getIdProcesso();
                if (idProc) {
                    const r = await window.PjeActionsApi.pjeFetch('/pje-comum-api/api/processos/id/' + idProc);
                    const num = r && r.data && (r.data.numero || r.data.numeroProcesso);
                    if (num) {
                        const m = String(num).match(reCnj);
                        if (m) return m[0];
                    }
                }
            }
        } catch (_) {}
        return '';
    }

    function _buscarPdfDownloadsBridge(numeroProcesso) {
        const url = 'http://127.0.0.1:8765/downloads/pdf?processo=' + encodeURIComponent(numeroProcesso);
        return new Promise(function (resolve) {
            if (typeof GM_xmlhttpRequest === 'function') {
                GM_xmlhttpRequest({
                    method: 'GET',
                    url: url,
                    timeout: 3500,
                    onload: function (resp) {
                        try {
                            resolve(JSON.parse(resp.responseText || '{}'));
                        } catch (_) {
                            resolve({ ok: false, erro: 'json_invalido' });
                        }
                    },
                    onerror: function () { resolve({ ok: false, erro: 'bridge_offline' }); },
                    ontimeout: function () { resolve({ ok: false, erro: 'bridge_timeout' }); },
                });
                return;
            }
            const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
            const tmr = ctrl ? setTimeout(function () { ctrl.abort(); }, 3500) : null;
            fetch(url, ctrl ? { signal: ctrl.signal } : undefined)
                .then(function (r) { return r.json(); })
                .then(function (j) { if (tmr) clearTimeout(tmr); resolve(j); })
                .catch(function () { if (tmr) clearTimeout(tmr); resolve({ ok: false, erro: 'bridge_offline' }); });
        });
    }

    function _criarCardProgressoSisbajud() {
        const prev = document.getElementById('sisbajud-progresso-card');
        if (prev) prev.remove();

        const card = document.createElement('div');
        card.id = 'sisbajud-progresso-card';
        card.style.cssText = 'position:fixed;right:20px;bottom:24px;width:360px;max-width:92vw;background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:12px;box-shadow:0 16px 40px rgba(0,0,0,.4);z-index:2147483647;font-family:system-ui,-apple-system,sans-serif;overflow:hidden;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:10px 14px;background:#1e293b;display:flex;align-items:center;justify-content:space-between;gap:8px;border-bottom:1px solid #334155;';
        const tit = document.createElement('div');
        tit.textContent = '💸 Extrair SISBAJUD (PDF)';
        tit.style.cssText = 'font:700 13px system-ui;color:#f8fafc;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#94a3b8;font-size:14px;cursor:pointer;padding:0 4px;';
        btnX.onclick = function () { card.remove(); };
        hdr.append(tit, btnX);

        const body = document.createElement('div');
        body.style.cssText = 'padding:12px 14px;display:flex;flex-direction:column;gap:8px;';

        const statusEl = document.createElement('div');
        statusEl.style.cssText = 'font:600 12.5px system-ui;color:#e2e8f0;line-height:1.35;';

        const detalheEl = document.createElement('div');
        detalheEl.style.cssText = 'font:500 11.5px system-ui;color:#94a3b8;word-break:break-word;';

        const track = document.createElement('div');
        track.style.cssText = 'width:100%;height:7px;background:#1e293b;border-radius:999px;overflow:hidden;border:1px solid #334155;';
        const bar = document.createElement('div');
        bar.style.cssText = 'width:10%;height:100%;background:#38bdf8;border-radius:999px;transition:width .25s ease,background .2s ease;';
        track.appendChild(bar);

        body.append(statusEl, detalheEl, track);
        card.append(hdr, body);
        document.body.appendChild(card);

        return {
            atualizar: function (statusTxt, detalheTxt, pct, corBarra) {
                if (statusTxt !== undefined) statusEl.textContent = statusTxt;
                if (detalheTxt !== undefined) detalheEl.textContent = detalheTxt;
                if (typeof pct === 'number') bar.style.width = Math.max(0, Math.min(100, pct)) + '%';
                if (corBarra) bar.style.background = corBarra;
            },
            fecharEm: function (ms) {
                setTimeout(function () { if (card.parentNode) card.remove(); }, ms || 3500);
            },
            remover: function () {
                if (card.parentNode) card.remove();
            },
        };
    }

    function _selecionarPdfsLocaisSisbajud() {
        return new Promise(function (resolve) {
            const input = document.createElement('input');
            input.type = 'file';
            input.accept = '.pdf,application/pdf';
            input.multiple = true;
            input.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0;';
            let resolvido = false;
            const finalizar = function (arquivos) {
                if (resolvido) return;
                resolvido = true;
                window.removeEventListener('focus', onFocusRetorno, true);
                if (input.parentNode) input.parentNode.removeChild(input);
                resolve(arquivos);
            };
            const onFocusRetorno = function () {
                setTimeout(function () {
                    if (!resolvido) finalizar(Array.from(input.files || []));
                }, 400);
            };
            input.addEventListener('change', function () {
                finalizar(Array.from(input.files || []));
            });
            input.addEventListener('cancel', function () {
                finalizar([]);
            });
            window.addEventListener('focus', onFocusRetorno, true);
            document.body.appendChild(input);
            input.click();
        });
    }

    function _gerarHtmlResumoSisbajud() {
        var _st = window._sisbajudState;
        var protocolosStr = Array.from(_st.protocolos).join(', ');
        var pJustifyImp = 'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify !important;text-indent:4.5cm;"';

        var saida = "";
        saida += "<p " + pJustifyImp + ">Ordens com bloqueio: <strong>" + (protocolosStr || "Nenhuma") + "</strong></p>";
        saida += "<p " + pJustifyImp + ">Discriminação de partes e respectivos valores totais<u> já transferidos à conta do juízo</u>:</p>";

        var somaTotal = 0;
        for (var nome in _st.bloqueios) {
            var num = _st.bloqueios[nome];
            somaTotal += num;
            var valFormatado = num.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            saida += "<p " + pJustifyImp + ">-" + nome + " - R$ " + valFormatado + "</p>";
        }

        var totalFormatado = somaTotal.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        saida += "<p " + pJustifyImp + ">(total de bloqueios esperado na conta judicial, sem considerar atualizações = R$ <strong>" + totalFormatado + "</strong>)</p>";

        return saida
            .replace(/^(\s|<br\s*\/?>|&nbsp;|<p[^>]*>\s*<\/p>)+/i, '')
            .replace(/(\s|<br\s*\/?>|&nbsp;|<p[^>]*>\s*<\/p>)+$/i, '');
    }

    function _limparEstadoSisbajud() {
        window._sisbajudState.qtdExtraida = 0;
        window._sisbajudState.protocolos = new Set();
        window._sisbajudState.bloqueios = {};
        if (window._sisbajudState.documentosExtraidos) {
            window._sisbajudState.documentosExtraidos.clear();
        }
    }

    function _notificarSisbajud(msg, cor) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor || '#15803d', 4500);
        } else if (typeof window.showToast === 'function') {
            window.showToast(msg, cor || '#15803d', 4500);
        } else {
            console.log('[Sisbajud]', msg);
        }
    }

    function _finalizarResumoSisbajud(btnFinalizar, containerEx) {
        var saida = _gerarHtmlResumoSisbajud();
        var okCopy = copyToClipboardHtml(saida);
        if (okCopy) {
            if (btnFinalizar) btnFinalizar.innerText = 'Copiado!';
            _limparEstadoSisbajud();
            _notificarSisbajud('✅ Resumo SISBAJUD extraído e copiado para a área de transferência!', '#15803d');
            if (containerEx) {
                setTimeout(function () { containerEx.remove(); }, 2000);
            }
            return true;
        }
        alert('Falha ao copiar html. Verifique o console.');
        console.log(saida);
        return false;
    }

    window.extrairResumoSisbajud = async function (opts) {
        console.log('[extrairResumoSisbajud] Iniciando extração...');
        opts = opts || {};

        const det = detectarDocIdAtivoSisbajud();
        if (!det || !det.id) {
            console.warn('[extrairResumoSisbajud] Id do documento não detectado (mat-card-title, timeline ou span).');
            return opts.retornarDetalhe ? { ok: false, motivo: 'sem_doc' } : false;
        }
        const docId = det.id;
        console.log('[extrairResumoSisbajud] Id do documento detectado:', docId, '(' + det.origem + ')');

        // Proteção contra extração consecutiva acidental do mesmo documento
        if (window._sisbajudState.documentosExtraidos && window._sisbajudState.documentosExtraidos.has(docId)) {
            console.warn('[extrairResumoSisbajud] Documento ' + docId + ' já foi extraído anteriormente nesta sessão.');
            if (typeof window.alert === 'function') {
                alert('Atenção: O documento Id ' + docId + ' já foi extraído nesta sessão.\nSelecione outro documento na timeline antes de clicar em "Extrair próxima".');
            }
            return opts.retornarDetalhe ? { ok: false, motivo: 'ja_extraido' } : false;
        }

        let res;
        try {
            if (typeof window.pjeExtrairApi !== 'function') {
                throw new Error('window.pjeExtrairApi não está disponível');
            }
            res = await window.pjeExtrairApi(docId, opts);
            console.log('[extrairResumoSisbajud] Resultado bruto da API:', res);
        } catch (e) {
            console.error('[extrairResumoSisbajud] Erro na chamada da API:', e);
            return opts.retornarDetalhe ? { ok: false, motivo: 'erro_api' } : false;
        }
        if (!res || !res.sucesso) {
            console.error('[extrairResumoSisbajud] API retornou falha:', res);
            return opts.retornarDetalhe ? { ok: false, motivo: 'erro_api' } : false;
        }
        const textoDocumento = String(res.conteudo_bruto || res.conteudo || '').trim();
        if (!textoDocumento) {
            console.error('[extrairResumoSisbajud] API retornou sucesso, mas sem texto.', res);
            return opts.retornarDetalhe ? { ok: false, motivo: 'nao_sisbajud' } : false;
        }
        console.log('[extrairResumoSisbajud] Texto bruto recebido:', textoDocumento);
        const proc = _processarTextoSisbajud(textoDocumento, docId);
        return opts.retornarDetalhe ? proc : Boolean(proc && proc.ok);
    };

    function copyToClipboardHtml(content) {
        var container = document.createElement('div');
        container.innerHTML = content;
        container.style.position = 'absolute';
        container.style.left = '-9999px';
        document.body.appendChild(container);
        
        var range = document.createRange();
        range.selectNodeContents(container);
        var selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        
        try {
            var success = document.execCommand('copy');
            document.body.removeChild(container);
            selection.removeAllRanges();
            return success;
        } catch (err) {
            if (document.body.contains(container)) document.body.removeChild(container);
            return false;
        }
    }

    // Restaura o botao do painel ao estado "menu aberto" (Extrair / Minuta).
    // Guarda os NODES dos sub-botoes (nao o innerHTML): serializar em HTML
    // perderia os handlers, que sao atribuidos via .onclick. Sem isso, uma
    // falha deixava o botao sem nada clicavel ate recarregar a pagina.
    function _capturarMenuSisbajud(btn) {
        if (!btn) return null;
        var filhos = Array.prototype.slice.call(btn.children);
        return filhos.length ? filhos : null;
    }

    function _restaurarBotaoSisbajud(btn, filhosOriginais) {
        if (!btn) return;
        btn.style.backgroundColor = '#1e88e5';
        btn.style.display = 'flex';
        btn.style.gap = '3px';
        btn.style.padding = '2px';
        btn.innerHTML = '';
        if (filhosOriginais && filhosOriginais.length) {
            filhosOriginais.forEach(function (filho) { btn.appendChild(filho); });
            btn.dataset.expanded = 'true';
        } else {
            btn.style.display = '';
            btn.style.gap = '';
            btn.style.padding = '';
            btn.innerText = '💸 Sisbajud';
            delete btn.dataset.expanded;
        }
    }

    window.executarSisbajudPJe = async function () {
        // Indicador de loading na UI oficial por uns instantes
        var btnAcaoOficial = document.getElementById('btnSisbajud');
        var filhosOriginais = _capturarMenuSisbajud(btnAcaoOficial);
        if (btnAcaoOficial) {
            btnAcaoOficial.innerText = 'Extraindo...';
            btnAcaoOficial.style.backgroundColor = '#f39c12';
        }
        
        try {
            var resExt = await window.extrairResumoSisbajud({ retornarDetalhe: true });
            var ok = Boolean(resExt && resExt.ok);

            if (!ok && resExt && (resExt.motivo === 'nao_sisbajud' || resExt.motivo === 'sem_doc')) {
                var cardProg = _criarCardProgressoSisbajud();
                cardProg.atualizar('🔍 Identificando número do processo...', 'Documento atual não é SISBAJUD; buscando PDF mais recente em /Downloads.', 15, '#38bdf8');
                if (btnAcaoOficial) btnAcaoOficial.innerText = 'Buscando PDF...';

                var numProc = await _detectarNumeroProcessoCnj();
                var sucessoDownloads = false;

                if (numProc) {
                    cardProg.atualizar('📂 Buscando em /Downloads...', 'Processo: ' + numProc, 35, '#38bdf8');
                    var resDl = await _buscarPdfDownloadsBridge(numProc);
                    if (resDl && resDl.ok && resDl.encontrado && resDl.arquivo && resDl.arquivo.base64) {
                        var arqDl = resDl.arquivo;
                        cardProg.atualizar('📄 Extraindo PDF de /Downloads...', arqDl.nome, 68, '#f59e0b');
                        if (btnAcaoOficial) btnAcaoOficial.innerText = 'Lendo PDF...';
                        try {
                            var textoDl = await _extrairTextoPdfBytes(_base64ParaUint8(arqDl.base64));
                            var rDlProc = _processarTextoSisbajud(textoDl, 'downloads:' + arqDl.nome + ':' + (arqDl.mtime || ''));
                            if (rDlProc && rDlProc.ok) {
                                sucessoDownloads = true;
                                _restaurarBotaoSisbajud(btnAcaoOficial, filhosOriginais);
                                var copiouDl = _finalizarResumoSisbajud(null, document.getElementById('sisbajud-botoes-extras'));
                                if (copiouDl) {
                                    cardProg.atualizar('✅ Extraído e copiado!', 'Origem: /Downloads/' + arqDl.nome, 100, '#22c55e');
                                    cardProg.fecharEm(4200);
                                } else {
                                    cardProg.atualizar('⚠️ Extraído, mas falha ao copiar', arqDl.nome, 100, '#f59e0b');
                                    cardProg.fecharEm(5000);
                                }
                                return;
                            }
                            cardProg.atualizar('⚠️ PDF em /Downloads não é SISBAJUD', arqDl.nome + ' — abrindo seletor do PC...', 45, '#f59e0b');
                        } catch (errDl) {
                            console.error('[Sisbajud] Erro ao ler PDF de /Downloads:', errDl);
                            cardProg.atualizar('⚠️ Erro ao ler PDF em /Downloads', 'Abrindo seletor de arquivos do PC...', 45, '#f59e0b');
                        }
                    } else {
                        var motivoDl = (resDl && resDl.erro === 'bridge_offline')
                            ? 'Bridge local indisponível — abrindo seletor do PC...'
                            : ('Nenhum PDF de ' + numProc + ' em /Downloads — selecione no PC...');
                        cardProg.atualizar('📁 Selecione o PDF do SISBAJUD', motivoDl, 45, '#38bdf8');
                    }
                } else {
                    cardProg.atualizar('📁 Selecione o PDF do SISBAJUD', 'Número do processo não detectado — abrindo seletor do PC...', 45, '#38bdf8');
                }

                if (!sucessoDownloads) {
                    if (btnAcaoOficial) btnAcaoOficial.innerText = 'Selecionar PDF...';
                    var arquivos = await _selecionarPdfsLocaisSisbajud();
                    if (!arquivos || !arquivos.length) {
                        cardProg.atualizar('Operação cancelada', 'Nenhum arquivo selecionado.', 100, '#64748b');
                        cardProg.fecharEm(1800);
                        _restaurarBotaoSisbajud(btnAcaoOficial, filhosOriginais);
                        return;
                    }
                    if (btnAcaoOficial) btnAcaoOficial.innerText = 'Lendo PDF...';
                    var extraidosPdf = 0;
                    var nomesLidos = [];
                    for (var fIdx = 0; fIdx < arquivos.length; fIdx++) {
                        var arq = arquivos[fIdx];
                        var pctArq = 50 + Math.round(((fIdx + 1) / arquivos.length) * 40);
                        cardProg.atualizar('📄 Lendo PDF (' + (fIdx + 1) + '/' + arquivos.length + ')...', arq.name, pctArq, '#f59e0b');
                        try {
                            var textoPdf = await _extrairTextoPdfLocal(arq);
                            var rPdf = _processarTextoSisbajud(textoPdf, 'pdf_local:' + arq.name + ':' + arq.lastModified);
                            if (rPdf && rPdf.ok) {
                                extraidosPdf++;
                                nomesLidos.push(arq.name);
                            }
                        } catch (errPdf) {
                            console.error('[Sisbajud] Erro ao ler PDF local:', arq && arq.name, errPdf);
                        }
                    }
                    _restaurarBotaoSisbajud(btnAcaoOficial, filhosOriginais);
                    if (extraidosPdf > 0) {
                        var copiouPc = _finalizarResumoSisbajud(null, document.getElementById('sisbajud-botoes-extras'));
                        if (copiouPc) {
                            cardProg.atualizar('✅ Extraído e copiado!', nomesLidos.join(', '), 100, '#22c55e');
                            cardProg.fecharEm(4200);
                        } else {
                            cardProg.atualizar('⚠️ Extraído, mas falha ao copiar', nomesLidos.join(', '), 100, '#f59e0b');
                            cardProg.fecharEm(5000);
                        }
                    } else {
                        cardProg.atualizar('⚠️ Nenhum dado SISBAJUD reconhecido', 'Verifique se o PDF escolhido é relatório do SISBAJUD.', 100, '#ef4444');
                        cardProg.fecharEm(4500);
                    }
                }
                return;
            }

            if (ok) {
                var st = window._sisbajudState;
                _restaurarBotaoSisbajud(btnAcaoOficial, filhosOriginais);
                var containerEx = document.getElementById('sisbajud-botoes-extras');
                if (!containerEx) {
                    containerEx = document.createElement('div');
                    containerEx.id = 'sisbajud-botoes-extras';
                    containerEx.style.cssText = 'position:fixed;bottom:170px;right:230px;z-index:99999;display:flex;flex-direction:column;gap:5px;';
                    document.body.appendChild(containerEx);
                    
                    var btnExtrairProx = document.createElement('button');
                    btnExtrairProx.id = 'btnSisbajudExtrairProx';
                    btnExtrairProx.innerText = 'Extrair próxima';
                    btnExtrairProx.title = 'Extrai o documento desta tela e acumula na memória';
                    btnExtrairProx.style.cssText = 'padding:10px 15px;background:#f39c12;color:#fff;border:2px solid #333;border-radius:6px;cursor:pointer;font-weight:bold;font-size:12px;box-shadow:0 8px 32px rgba(0,0,0,.25);transition:opacity .2s;';
                    
                    var btnFinalizar = document.createElement('button');
                    btnFinalizar.id = 'btnSisbajudFinalizar';
                    btnFinalizar.innerText = '✅ Finalizar (' + st.qtdExtraida + ')';
                    btnFinalizar.title = 'Copiar resumo consolidado para área de transferência';
                    btnFinalizar.style.cssText = 'padding:10px 15px;background:#27ae60;color:#fff;border:2px solid #333;border-radius:6px;cursor:pointer;font-weight:bold;font-size:12px;box-shadow:0 8px 32px rgba(0,0,0,.25);transition:opacity .2s;';
                    
                    btnExtrairProx.addEventListener('click', async function() {
                        btnExtrairProx.disabled = true;
                        btnExtrairProx.innerText = 'Extraindo...';
                        try {
                            var ok = await window.extrairResumoSisbajud();
                            var _s = window._sisbajudState;
                            if (ok) {
                                btnExtrairProx.innerText = 'Extrair próxima';
                                btnFinalizar.innerText = '✅ Finalizar (' + _s.qtdExtraida + ')';
                            } else {
                                btnExtrairProx.innerText = 'Falhou (tente novamente)';
                                setTimeout(function() {
                                    btnExtrairProx.innerText = 'Extrair próxima';
                                }, 2500);
                            }
                        } catch (err) {
                            console.error('[Sisbajud] Erro no clique de Extrair próxima:', err);
                            btnExtrairProx.innerText = 'Erro';
                            setTimeout(function() {
                                btnExtrairProx.innerText = 'Extrair próxima';
                            }, 2000);
                        } finally {
                            btnExtrairProx.disabled = false;
                        }
                    });
                    
                    btnFinalizar.addEventListener('click', function() {
                        _finalizarResumoSisbajud(btnFinalizar, containerEx);
                    });
                    
                    containerEx.appendChild(btnExtrairProx);
                    containerEx.appendChild(btnFinalizar);
                } else {
                    // Já existe
                    var btnFin = document.getElementById('btnSisbajudFinalizar');
                    if (btnFin) btnFin.innerText = '✅ Finalizar (' + window._sisbajudState.qtdExtraida + ')';
                }
            } else {
                // Falha: mostra o aviso e devolve o menu clicavel, para o
                // usuario abrir a pagina certa e tentar de novo sem recarregar.
                if (btnAcaoOficial) {
                    btnAcaoOficial.innerText = 'Falhou';
                    setTimeout(function () {
                        _restaurarBotaoSisbajud(btnAcaoOficial, filhosOriginais);
                    }, 1500);
                }
            }
        } catch (e) {
            console.error('[Sisbajud] Erro no executarSisbajudPJe:', e);
            if (btnAcaoOficial) {
                btnAcaoOficial.innerText = 'Erro';
                setTimeout(function () {
                    _restaurarBotaoSisbajud(btnAcaoOficial, filhosOriginais);
                }, 1500);
            }
        }
    };

})();
