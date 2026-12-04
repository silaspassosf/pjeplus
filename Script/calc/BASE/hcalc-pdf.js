(function () {
    'use strict';
    const HCALC_DEBUG = false;
    const dbg = (...args) => { if (HCALC_DEBUG) console.log('[hcalc]', ...args); };
    const warn = (...args) => console.warn('[hcalc]', ...args);
    const err = (...args) => console.error('[hcalc]', ...args);

    // PDF.js carregado via @require no userscript header
    function carregarPDFJSSeNecessario() {
        if (!window.pdfjsLib) {
            console.error('[HCalc] pdfjsLib não encontrado. Verifique o @require.');
            return false;
        }

        // Sempre re-afirma o worker: outro código (ex.: hcalc-prep.js) pode ter
        // sobrescrito workerSrc para o worker do PJe (2.9.359), causando
        // "API version does not match Worker version" na 2ª planilha.
        window.pdfjsLib.GlobalWorkerOptions.workerSrc =
            'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/2.16.105/pdf.worker.min.js';

        window.hcalcState.pdfjsLoaded = true;
        return true;
    }

    // ==========================================
    // VALIDAÇÃO DE DADOS EXTRAÍDOS (FASE 2)
    // ==========================================

    // Função utilitária para normalizar nomes (comparação de peritos/advogados)
    function normalizarNomeParaComparacao(nome) {
        if (!nome) return '';
        // Remove acentos, pontos, transforma em maiúsculas para comparação
        return nome.normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/[.]/g, '')
            .toUpperCase()
            .trim();
    }

    function validarValor(valor) {
        if (!valor || valor === '0,00') return false;
        // Formato válido: 1.234,56 ou 123,45 ou 1,23
        const regex = /^\d{1,3}(\.\d{3})*,\d{2}$/;
        return regex.test(valor);
    }

    function validarData(data) {
        if (!data) return false;
        const match = data.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
        if (!match) return false;

        const dia = parseInt(match[1]);
        const mes = parseInt(match[2]);
        const ano = parseInt(match[3]);

        // Validações básicas
        if (mes < 1 || mes > 12) return false;
        if (dia < 1 || dia > 31) return false;
        if (ano < 2020 || ano > 2030) return false; // Range razoável para planilhas

        return true;
    }

    function calcularQualidadeExtracao(dados) {
        const campos = [
            { nome: 'idPlanilha', label: 'ID', validar: (v) => v && v.length > 3 },
            { nome: 'verbas', label: 'Crédito', validar: validarValor },
            { nome: 'fgts', label: 'FGTS', validar: (v) => !v || v === '0,00' || validarValor(v) }, // Opcional
            { nome: 'inssTotal', label: 'INSS Total', validar: validarValor },
            { nome: 'inssAutor', label: 'INSS Rec', validar: (v) => !v || v === '0,00' || validarValor(v) }, // Opcional
            { nome: 'custas', label: 'Custas', validar: (v) => !v || v === '0,00' || validarValor(v) }, // Opcional
            { nome: 'dataAtualizacao', label: 'Data', validar: validarData }
        ];

        let extraidos = 0;
        let validos = 0;
        const faltando = [];
        const invalidos = [];

        campos.forEach(campo => {
            const valor = dados[campo.nome];
            const temValor = valor && valor !== '' && valor !== '0,00';

            if (temValor) {
                extraidos++;
                if (campo.validar(valor)) {
                    validos++;
                } else {
                    invalidos.push({ campo: campo.label, valor });
                }
            } else if (campo.nome === 'verbas' || campo.nome === 'idPlanilha' || campo.nome === 'dataAtualizacao') {
                // Campos obrigatórios
                faltando.push(campo.label);
            }
        });

        return {
            percentual: Math.round((validos / campos.length) * 100),
            extraidos,
            validos,
            total: campos.length,
            faltando,
            invalidos
        };
    }

    function validarDadosExtraidos(dados) {
        // Validar formatos
        if (dados.verbas && !validarValor(dados.verbas)) {
            warn('Valor de crédito com formato suspeito:', dados.verbas);
            dados._avisoCredito = true;
        }

        if (dados.fgts && dados.fgts !== '0,00' && !validarValor(dados.fgts)) {
            warn('Valor de FGTS com formato suspeito:', dados.fgts);
            dados._avisoFgts = true;
        }

        if (dados.dataAtualizacao && !validarData(dados.dataAtualizacao)) {
            warn('Data extraída inválida:', dados.dataAtualizacao);
            dados._avisoData = true;
        }

        return dados;
    }

    // ==========================================
    // EXTRAÇÃO DE PLANILHA - CORE
    // ==========================================

    async function extrairDadosPlanilha(arrayBuffer, idNomeArquivo = '') {
        let loadingTask = null;
        let pdf = null;
        let page = null;

        try {
            if (!window.pdfjsLib) {
                throw new Error('PDF.js não está carregado');
            }

            loadingTask = window.pdfjsLib.getDocument({ data: arrayBuffer });
            pdf = await loadingTask.promise;

            // Extrair texto iterando páginas até encontrar o marcador padrão
            const LIMITE_MARCADOR = /Crit[ée]rio de C[aá]lculo e Fundamenta[çc][aã]o Legal/i;
            let textoCompleto = '';
            let textosBrutos = [];

            // Varre todas as páginas (ou até encontrar o marcador) - alguns PDFs têm a seção padrão em páginas posteriores
            const paginasTextos = [];
            let marcadorEncontrado = false;
            let paginaMarcador = 0;
            for (let p = 1; p <= pdf.numPages; p++) {
                try {
                    page = await pdf.getPage(p);
                    const textContent = await page.getTextContent();
                    const textosPagina = textContent.items.map(item => item.str.trim());
                    const textoPagina = textosPagina.filter(str => str !== "").join(' ');

                    paginasTextos.push(textoPagina);
                    textosBrutos = textosBrutos.concat(textosPagina);

                    // Verificar marcador nesta página
                    if (textoPagina.search(LIMITE_MARCADOR) !== -1) {
                        // Concatena tudo até o ponto do marcador na página atual
                        const pos = textoPagina.search(LIMITE_MARCADOR);
                        const prefixo = textoPagina.substring(0, pos);
                        textoCompleto = paginasTextos.slice(0, -1).join(' ') + ' ' + prefixo;
                        marcadorEncontrado = true;
                        paginaMarcador = p;
                        dbg('[HCalc] Marcador encontrado na página', p);
                        break;
                    }
                } catch (err) {
                    console.warn('[HCalc] Erro ao ler página', p, err && err.message);
                }
            }

            if (!marcadorEncontrado) {
                // Se não encontrou o marcador, usa o texto concatenado das primeiras 2 páginas (fallback)
                textoCompleto = paginasTextos.slice(0, Math.min(2, paginasTextos.length)).join(' ');
                textosBrutos = textosBrutos.slice(0, Math.min(textosBrutos.length, paginasTextos.length * 200));
                dbg('[HCalc] Marcador não encontrado; usando concat das primeiras 2 páginas como fallback');
            }

            // Regex otimizadas (copiadas de ext.js v4.2)
            const regexVerbas = /VERBAS\s+([\d.,]+)/i;
            const regexFGTS = /VERBAS\s+[\d.,]+\s+FGTS\s+([\d.,]+)/i;
            const regexDepositoFGTS = /DEP[OÓ]SITO FGTS\s*[\.,]?\s*([\d\.,]+)/i;
            const regexINSSTotal = /SAL[AÁ]RIOS\s+DEVIDOS[\s|]*([\d.,]+)/i;
            const regexINSSAutor = /DEDU[ÇC][ÃA]O[\s\S]{0,50}?[\s|]*(?:\(\s*)?([\d.,]+)(?:\s*\))?/i;
            const regexCustas = /CUSTAS[\s\S]{0,40}?[\s|]*([\d.,]+)/i;
            // Data: aceitar em dash (—), en dash (–) e hifem entre o label e o valor
            const regexData = /Data\s+Liquida[\u00e7c][\u00e3a]o\s*[:\-\u2014\u2013]?\s*[\u2014\u2013\-]?\s*(\d{2}\/\d{2}\/\d{4})/i;
            // Fallback: data no rodapé "Cálculo liquidado ... em DD/MM/YYYY"
            const regexDataEm = /\bem\s+(\d{2}\/\d{2}\/\d{4})/i;
            const regexDataFallback = /([0-3][0-9]\/[0-1][0-9]\/20[2-9][0-9])\s+[A-ZÀ-Ÿ\s]+Data\s+Liquida[\u00e7c][\u00e3a]o/i;
            const regexIdAssinatura = /Documento assinado eletronicamente[\s\S]*?-\s*([a-zA-Z0-9]+)(?:\s|$)/i;
            // Honorários: tentar extrair preferencialmente da seção entre os marcadores
            const markerStarts = [
                /Descri[cç][aã]o de D[eé]bitos do Reclamado por Credor/i,
                /Descri[cç][aã]o de D[eé]bitos do Reclamante/i,
                /Descri[cç][aã]o de D[eé]bitos do Reclamad[oa]/i
            ];
            const markerEnds = [
                /Total Devido pelo Reclamado/i,
                /Total Devido pelo Reclamante/i,
                /Total Devido pelo Reclamad[oa]/i
            ];

            const regexHonAutor_variants = [
                /HONOR[AÁ]RIOS\s+L[IÍ]QUIDOS\s+PARA\s+PATRONO\s+D[OA]\s+RECLAMANTE(?:\s*[-–]\s*[^\d\n]+?)?\s+([\d.,]+)/i,
                /HONOR[AÁ]RIOS\s+ADVOCAT[IÁ]CIOS.*?RECLAMANTE[\s\S]*?R\$\s*([\d.,]+)/i,
                /HONOR[AÁ]RIOS.*?RECLAMANTE[\s\S]*?R\$\s*([\d.,]+)/i
            ];

            const regexHonReu_variants = [
                /HONOR[AÁ]RIOS\s+L[IÍ]QUIDOS\s+PARA\s+PATRONO\s+D[OA]\s+RECLAMAD[AO](?:\s*[-–]\s*[\s\S]{0,60}?)?\s+([\d.,]+)/i,
                /HONOR[AÁ]RIOS\s+ADVOCAT[IÁ]CIOS.*?RECLAMAD[AO][\s\S]*?R\$\s*([\d.,]+)/i,
                /HONOR[AÁ]RIOS.*?RECLAMAD[AO][\s\S]*?R\$\s*([\d.,]+)/i,
                /HONOR[AÁ]RIOS.*?PEL[OA]\s+RECLAMAD[AO][\s\S]*?R\$\s*([\d.,]+)/i
            ];

            const regexHonPerito = /HONOR[AÁ]RIOS\s+L[IÍ]QUIDOS\s+PARA\s+(?!PATRONO\s+D[OA]\s+RECLAMANT|PATRONO\s+D[OA]\s+RECLAMAD)(.+?)\s+([\d.,]{3,})/i;

            // Extrair trecho entre os marcadores para cada tipo separadamente
            function extractSectionFor(text, starts, ends) {
                try {
                    let best = { s: -1, e: -1, span: Infinity };
                    starts.forEach((sx) => {
                        ends.forEach((ex) => {
                            const sIdx = text.search(sx);
                            const eIdx = text.search(ex);
                            if (sIdx !== -1 && eIdx !== -1 && eIdx > sIdx) {
                                const span = eIdx - sIdx;
                                if (span < best.span) best = { s: sIdx, e: eIdx, span };
                            }
                        });
                    });
                    if (best.s !== -1 && best.e !== -1) return text.substring(best.s, best.e);
                } catch (e) { dbg('[hcalc] extractSectionFor failed', e); }
                return null;
            }

            // Section for HONORÁRIOS do AUTOR: especificamente between Reclamado markers
            const markerStartAutor = /Descri[cç][aã]o de D[eé]bitos do Reclamado por Credor/i;
            const markerEndAutor = /Total Devido pelo Reclamado/i;
            const honraSectionAutor = extractSectionFor(textoCompleto, [markerStartAutor], [markerEndAutor]) || textoCompleto;

            // Section for HONORÁRIOS da RECLAMADA: specifically below 'Descrição de Débitos do Reclamante'
            const markerStartReclamada = /Descri[cç][aã]o de D[eé]bitos do Reclamante/i;
            const markerEndReclamada = /Total Devido pelo Reclamante/i;
            const honraSectionReu = extractSectionFor(textoCompleto, [markerStartReclamada], [markerEndReclamada]) || textoCompleto;

            dbg('[hcalc] honraSectionAutor length=', honraSectionAutor.length, 'honraSectionReu length=', honraSectionReu.length);

            function findFirstMatch(text, variants) {
                for (const rx of variants) {
                    const m = text.match(rx);
                    if (m && m[1]) return m[1];
                }
                return '';
            }
            const regexPeriodo = /(\d{2}[\/]?\d{2}[\/]?\d{4})\s+a\s+(\d{2}[\/]?\d{2}[\/]?\d{4})/;
            const regexIRPF = /IRPF[\s\S]{0,60}?[\s|]*([\d.,]+)/i;

            // Extração
            const verbas = (textoCompleto.match(regexVerbas) || [])[1] || "";
            const fgts = (textoCompleto.match(regexFGTS) || [])[1] || "";
            const inssTotal = (textoCompleto.match(regexINSSTotal) || [])[1] || "";
            const inssAutor = (textoCompleto.match(regexINSSAutor) || [])[1] || "";
            const custas = (textoCompleto.match(regexCustas) || [])[1] || "";
            // Tentar extrair honorários do autor e da reclamada primeiro dentro de suas seções dedicadas,
            // depois no texto completo como fallback.
            let honAutor = findFirstMatch(honraSectionAutor, regexHonAutor_variants) || findFirstMatch(textoCompleto, regexHonAutor_variants) || "";
            let honReu = findFirstMatch(honraSectionReu, regexHonReu_variants) || findFirstMatch(textoCompleto, regexHonReu_variants) || "";

            dbg('[hcalc] extracted honAutor=', honAutor, 'honReu=', honReu);

            // Perito explícito na planilha: "HONORÁRIOS PERICIAIS [PARA <NOME>] <valor>"
            // (independe de o perito constar no processo)
            const regexHonPeritoExplicito = /HONOR[AÁ]RIOS\s+PERICIAIS(?:\s+PARA\s+([A-ZÀ-Ÿ][A-ZÀ-Ÿ\s.]{2,60}?))?\s*([\d.,]{3,})/i;
            const matchPeritoExplicito = textoCompleto.match(regexHonPeritoExplicito);
            let peritoNome = matchPeritoExplicito
                ? (matchPeritoExplicito[1] ? matchPeritoExplicito[1].trim() : "Perito")
                : "";
            let peritoValor = matchPeritoExplicito ? matchPeritoExplicito[2] : "";

            if (!peritoNome && !peritoValor) {
                // Fallback legado: "HONORÁRIOS LÍQUIDOS PARA <NOME> <valor>" + disambiguação
                const matchPerito = textoCompleto.match(regexHonPerito);
                peritoNome = matchPerito ? matchPerito[1].trim() : "";
                peritoValor = matchPerito ? matchPerito[2] : "";

                if (peritoNome && peritoValor) {
                    const peritosConhecidos = window.hcalcPeritosDetectados || [];

                    const ehPerito = peritosConhecidos.some(p =>
                        normalizarNomeParaComparacao(p).includes(normalizarNomeParaComparacao(peritoNome)) ||
                        normalizarNomeParaComparacao(peritoNome).includes(normalizarNomeParaComparacao(p))
                    );

                    if (ehPerito) {
                        console.log(`hcalc: "${peritoNome}" confirmado como PERITO (match detectado)`);
                    } else if (honAutor && !/\b(PATRONO|ADVOGAD|RECLAMANT|RECLAMAD)/i.test(peritoNome)) {
                        console.log(`hcalc: "${peritoNome}" tratado como PERITO (honAutor já extraído: ${honAutor})`);
                    } else {
                        console.log(`hcalc: "${peritoNome}" → DEFAULT: honorário advogado autor (legado)`);
                        if (!honAutor) {
                            honAutor = peritoValor;
                        } else {
                            console.log('hcalc: honAutor já definido; não sobrescrevendo com peritoValor (legado)');
                        }
                        peritoNome = "";
                        peritoValor = "";
                    }
                }
            }

            let dataAtualizacao = (textoCompleto.match(regexData) || [])[1] ||
                (textoCompleto.match(regexData) || [])[2];
            if (!dataAtualizacao) {
                const fallback = textoCompleto.match(regexDataFallback);
                if (fallback) dataAtualizacao = fallback[1];
            }
            // Fallback 2: "em DD/MM/YYYY" no rodapé ("Cálculo liquidado por offline na versão X em DD/MM/YYYY")
            if (!dataAtualizacao) {
                const fallbackEm = textoCompleto.match(regexDataEm);
                if (fallbackEm) dataAtualizacao = fallbackEm[1];
            }

            const idPlanilha = idNomeArquivo || (textoCompleto.match(regexIdAssinatura) || [])[1] || "";

            // Extrair período do cálculo
            const periodoMatch = textoCompleto.match(regexPeriodo);
            let periodoCalculo = null;
            if (periodoMatch) {
                const fmt = s => s.includes('/') ? s : `${s.substr(0, 2)}/${s.substr(2, 2)}/${s.substr(4, 4)}`;
                periodoCalculo = `${fmt(periodoMatch[1])} a ${fmt(periodoMatch[2])}`;
            }

            // Extrair IRPF e determinar se é tributável
            const irpfMatch = textoCompleto.match(regexIRPF);
            const irpfIsento = !irpfMatch || parseFloat(
                irpfMatch[1].replace(/\./g, '').replace(',', '.')
            ) === 0;

            // FGTS depositado não será mais testado nem verificado. É sempre devido.
            let fgtsDepositado = false;

            const dadosBrutos = {
                verbas,
                fgts,
                fgtsDepositado,
                inssTotal,
                inssAutor,
                custas,
                dataAtualizacao,
                idPlanilha,
                honAutor,
                honReu,
                peritoNome,
                peritoValor,
                periodoCalculo,
                irpfIsento,
                sucesso: true
            };

            // Aplicar validação (Fase 2)
            const dadosValidados = validarDadosExtraidos(dadosBrutos);
            let qualidade = calcularQualidadeExtracao(dadosValidados);

            // Se campos obrigatórios faltando, tentar fallback OCR (renderizar páginas + Tesseract.js)
            if (qualidade.faltando && qualidade.faltando.length > 0) {
                console.log('[HCalc] Qualidade insuficiente (' + qualidade.percentual + '%) — iniciando fallback OCR. Faltando:', qualidade.faltando.join(', '));
                try {
                    // ---- helpers OCR (portados do test_ocr.html) ----
                    function calcularOtsu(data) {
                        const histogram = new Array(256).fill(0);
                        for (let i = 0; i < data.length; i += 4) {
                            const luma = Math.round((data[i] + data[i+1] + data[i+2]) / 3);
                            histogram[luma]++;
                        }
                        const total = data.length / 4;
                        let sum = 0;
                        for (let t = 0; t < 256; t++) sum += t * histogram[t];
                        let sumB = 0, wB = 0, wF = 0, varMax = 0, threshold = 0;
                        for (let t = 0; t < 256; t++) {
                            wB += histogram[t];
                            if (wB === 0) continue;
                            wF = total - wB;
                            if (wF === 0) break;
                            sumB += t * histogram[t];
                            const mB = sumB / wB;
                            const mF = (sum - sumB) / wF;
                            const varBetween = wB * wF * (mB - mF) * (mB - mF);
                            if (varBetween > varMax) { varMax = varBetween; threshold = t; }
                        }
                        return threshold;
                    }

                    function processarImagemOtsu(canvas) {
                        const ctx = canvas.getContext('2d');
                        const width = canvas.width, height = canvas.height;
                        const imgData = ctx.getImageData(0, 0, width, height);
                        const data = imgData.data;
                        let min = 255, max = 0;
                        for (let i = 0; i < data.length; i += 4) {
                            const v = (data[i] + data[i+1] + data[i+2]) / 3;
                            if (v < 255) { if (v < min) min = v; if (v > max) max = v; }
                        }
                        for (let i = 0; i < data.length; i += 4) {
                            const v = (data[i] + data[i+1] + data[i+2]) / 3;
                            if (v < 255) {
                                const stretched = (v - min) * 255 / (max - min);
                                data[i] = stretched; data[i+1] = stretched; data[i+2] = stretched;
                            }
                        }
                        const otsuThresh = calcularOtsu(data);
                        for (let i = 0; i < data.length; i += 4) {
                            const luma = (data[i] + data[i+1] + data[i+2]) / 3;
                            if (luma > otsuThresh) { data[i] = 255; data[i+1] = 255; data[i+2] = 255; }
                            else { data[i] = 0; data[i+1] = 0; data[i+2] = 0; }
                        }
                        const minLineX = Math.floor(width * 0.25);
                        for (let y = 0; y < height; y++) {
                            let runStart = -1;
                            for (let x = 0; x < width; x++) {
                                const i = (y * width + x) * 4;
                                if (data[i] === 0) { if (runStart === -1) runStart = x; }
                                else if (runStart !== -1) {
                                    if (x - runStart > minLineX) {
                                        for (let k = runStart; k < x; k++) {
                                            const idx = (y * width + k) * 4;
                                            data[idx] = 255; data[idx+1] = 255; data[idx+2] = 255;
                                        }
                                    }
                                    runStart = -1;
                                }
                            }
                            if (runStart !== -1 && width - runStart > minLineX) {
                                for (let k = runStart; k < width; k++) {
                                    const idx = (y * width + k) * 4;
                                    data[idx] = 255; data[idx+1] = 255; data[idx+2] = 255;
                                }
                            }
                        }
                        ctx.putImageData(imgData, 0, 0);
                    }

                    function parseBRL(raw) {
                        if (!raw) return null;
                        let s = String(raw).trim();
                        s = s.replace(/[R$§\s]/g, '');
                        s = s.replace(/[Oo]/g, '0');
                        s = s.replace(/[Il|]/g, '1');
                        s = s.replace(/[,.;:](?=\d{3}\b)/g, '');
                        if (/^\d+[.,]\d{2}$/.test(s)) {
                            s = s.replace('.', '').replace(',', '.');
                            return Number(s);
                        }
                        if (/^\d+$/.test(s)) {
                            if (s.length >= 3) return Number(s.slice(0, -2) + '.' + s.slice(-2));
                            return Number('0.' + s.padStart(2, '0'));
                        }
                        s = s.replace(/\./g, '').replace(',', '.');
                        const n = Number(s);
                        return Number.isFinite(n) ? n : null;
                    }

                    function formatBRL(value) {
                        if (value == null || Number.isNaN(value)) return '';
                        return value.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                    }

                    if (window.Tesseract) {
                        // Só as páginas pertinentes: até a página do marcador (já localizada) ou cap 4
                        const MAX_OCR_PAGES = paginaMarcador > 0 ? Math.min(paginaMarcador, 4) : Math.min(pdf.numPages, 3);
                        console.log('[HCalc] OCR iniciando. PDF tem', pdf.numPages, 'pág. | Varrer até:', MAX_OCR_PAGES);

                        let ocrWorker;
                        try {
                            ocrWorker = await window.Tesseract.createWorker('por', 1, {
                                logger: function (m) {
                                    if (m.status === 'recognizing text') {
                                        console.log('[Tesseract] reconhecendo', Math.round((m.progress || 0) * 100) + '%');
                                    } else if (m.status && m.status !== 'initialized api') {
                                        console.log('[Tesseract]', m.status);
                                    }
                                }
                            });
                            await ocrWorker.setParameters({
                                tessedit_pageseg_mode: 6,
                                preserve_interword_spaces: '0',
                                tessedit_char_whitelist: ' 0123456789.,()|-/%ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzÃÁÀÂÇÉÊÍÓÔÕÚÜãáàâçéêíóôõúü'
                            });
                            console.log('[HCalc] Worker OCR criado com sucesso!');
                        } catch (workerErr) {
                            throw new Error('Falha ao criar worker OCR: ' + (workerErr && workerErr.message));
                        }

                        const ocrPages = [];
                        try {
                            for (let p2 = 1; p2 <= MAX_OCR_PAGES; p2++) {
                                try {
                                    console.log('[HCalc] OCR página', p2, 'de', MAX_OCR_PAGES);
                                    const page2 = await pdf.getPage(p2);
                                    const viewport = page2.getViewport({ scale: 4.0 });
                                    const canvas = document.createElement('canvas');
                                    canvas.width = Math.floor(viewport.width);
                                    canvas.height = Math.floor(viewport.height);
                                    const ctx = canvas.getContext('2d');
                                    ctx.fillStyle = "white";
                                    ctx.fillRect(0, 0, canvas.width, canvas.height);
                                    await page2.render({ canvasContext: ctx, viewport: viewport }).promise;

                                    processarImagemOtsu(canvas);
                                    console.log('[HCalc] OCR pág', p2, '— Otsu aplicado, imagem', canvas.width, 'x', canvas.height);

                                    const dataUrl = canvas.toDataURL('image/png');
                                    // Guarda de timeout: nunca travar o fluxo se o worker do Tesseract demorar demais
                                    let res;
                                    try {
                                        res = await Promise.race([
                                            ocrWorker.recognize(dataUrl),
                                            new Promise((_, rej) => setTimeout(() => rej(new Error('OCR timeout (60s)')), 60000))
                                        ]);
                                    } catch (e) {
                                        console.warn('[HCalc] OCR página', p2, 'falhou/timeout:', e && e.message);
                                        try { await ocrWorker.terminate(); } catch (e2) { }
                                        throw e; // encerra o fallback OCR com degradação limpa
                                    }
                                    const txt = (res && res.data && res.data.text) ? String(res.data.text).trim() : '';
                                    if (txt) ocrPages.push(txt);
                                    console.log('[HCalc] OCR pág', p2, 'concluído:', txt.length, 'chars');

                                    // Parar assim que encontrar o marcador de fim (igual à extração direta)
                                    // Com OCR o texto pode ter barras verticais e espaços extras
                                    if (txt && /Crit[ée]rio\s*de\s*C[aá]lculo/i.test(txt.replace(/\s+/g, ' '))) {
                                        console.log('[HCalc] OCR: marcador encontrado na pág', p2, '— parando scan');
                                        break;
                                    }
                                } catch (e) {
                                    console.warn('[HCalc] OCR página ' + p2 + ' falhou:', e && (e.message || String(e)));
                                }
                            }
                        } finally {
                            try { await ocrWorker.terminate(); } catch (e) { }
                        }
                        const ocrTexto = ocrPages.join(' ');
                        if (ocrTexto && ocrTexto.length > 50) {
                            // Re-executar extrações a partir do texto OCR
                            const textoCompletoOCR = ocrTexto;

                            const rxOcrVerbas = /VERBAS\s*\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            const rxOcrFgts = /FGTS\s*\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            const rxOcrInssTotal = /SAL[AÁ]RIOS\s*DEVIDOS\s*\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            const rxOcrInssAutor = /DEDU[CÇ][AÃ]O[\s\S]{1,50}?\|\s*[\(\[]?\s*([\d.,]+|[a-z\d.,]+)[\s\)\]]*\s*\|/i;
                            const rxOcrCustas = /CUSTAS[\s\S]{1,40}?\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            // Honorários: mesma regra do caminho direto (não misturar advogado com perito)
                            const rxOcrHonPerito = /HONOR[AÁ]RIOS\s+L[IÍ]QUIDOS\s+PARA\s+(?!PATRONO)([^|]{2,60}?)\s*\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            const rxOcrHonAutor = /HONOR[AÁ]RIOS[\s\S]{1,60}?PATRONO[\s\S]{1,40}?\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            
                            function limpaOcrNum(str) {
                                if(!str) return "";
                                // correções de letra OCR mantidas + parseBRL robusto (portado do test_ocr.html)
                                let val = String(str).trim()
                                    .replace(/enag/gi, '1,47').replace(/ena/gi, '1,47')
                                    .replace(/g/gi, '9').replace(/s/gi, '5').replace(/o/gi, '0')
                                    .replace(/[^0-9.,]/g, '');
                                const n = parseBRL(val);
                                return n !== null ? formatBRL(n) : '';
                            }

                            const verbas2 = limpaOcrNum((textoCompletoOCR.match(rxOcrVerbas) || [])[1]);
                            const fgts2 = limpaOcrNum((textoCompletoOCR.match(rxOcrFgts) || [])[1]);
                            const inssTotal2 = limpaOcrNum((textoCompletoOCR.match(rxOcrInssTotal) || [])[1]);
                            const inssAutor2 = limpaOcrNum((textoCompletoOCR.match(rxOcrInssAutor) || [])[1]);
                            const custas2 = limpaOcrNum((textoCompletoOCR.match(rxOcrCustas) || [])[1]);
                            let honAutor2 = limpaOcrNum((textoCompletoOCR.match(rxOcrHonAutor) || [])[1]);
                            let honReu2 = "";

                            // Extrai nome + valor e replica a disambiguação do caminho direto:
                            // default = advogado autor; perito somente se o nome bater com perito detectado.
                            // Perito explícito na planilha (independe do processo)
                            const rxOcrHonPeritoExplicito = /HONOR[AÁ]RIOS\s+PERICIAIS[^|]{0,40}?\|\s*([\d.,]+|[a-z\d.,]+)\s*\|/i;
                            const matchPeritoExp2 = textoCompletoOCR.match(rxOcrHonPeritoExplicito);
                            let peritoNome2 = matchPeritoExp2 ? "Perito" : "";
                            let peritoValor2 = matchPeritoExp2 ? limpaOcrNum(matchPeritoExp2[1]) : "";

                            if (!peritoNome2 && !peritoValor2) {
                                const matchPerito2 = textoCompletoOCR.match(rxOcrHonPerito);
                                peritoNome2 = matchPerito2 ? matchPerito2[1].trim() : "";
                                peritoValor2 = matchPerito2 ? limpaOcrNum(matchPerito2[2]) : "";
                                if (peritoNome2 && peritoValor2) {
                                    const peritosConhecidos = window.hcalcPeritosDetectados || [];
                                    const ehPerito = peritosConhecidos.some(p =>
                                        normalizarNomeParaComparacao(p).includes(normalizarNomeParaComparacao(peritoNome2)) ||
                                        normalizarNomeParaComparacao(peritoNome2).includes(normalizarNomeParaComparacao(p))
                                    );
                                    if (!ehPerito) {
                                        console.log(`hcalc(OCR): "${peritoNome2}" → DEFAULT: honorário advogado autor (legado)`);
                                        if (!honAutor2) honAutor2 = peritoValor2;
                                        peritoNome2 = "";
                                        peritoValor2 = "";
                                    }
                                }
                            }

                            let dataAtualizacao2 = (textoCompletoOCR.match(regexData) || [])[1] || (textoCompletoOCR.match(regexData) || [])[2] || '';
                            if (!dataAtualizacao2) {
                                const fallbackEm = textoCompletoOCR.match(regexDataEm);
                                if (fallbackEm) dataAtualizacao2 = fallbackEm[1];
                            }
                            if (!dataAtualizacao2) {
                                const fallback2 = textoCompletoOCR.match(regexDataFallback);
                                if (fallback2) dataAtualizacao2 = fallback2[1];
                            }
                            const idPlanilha2 = idNomeArquivo || (textoCompletoOCR.match(regexIdAssinatura) || [])[1] || "";

                            const dadosBrutosOCR = {
                                verbas: verbas2,
                                fgts: fgts2,
                                fgtsDepositado,
                                inssTotal: inssTotal2,
                                inssAutor: inssAutor2,
                                custas: custas2,
                                dataAtualizacao: dataAtualizacao2,
                                idPlanilha: idPlanilha2,
                                honAutor: honAutor2,
                                honReu: honReu2,
                                peritoNome: peritoNome2,
                                peritoValor: peritoValor2,
                                periodoCalculo,
                                irpfIsento,
                                sucesso: true
                            };

                            // Regra de domínio PJe-Calc: FGTS (crédito) == DEPÓSITO FGTS (débito).
                            // OCR costuma perder dígito na célula de crédito (68617 → 686,17); o débito vem íntegro.
                            const mDepFgts = textoCompletoOCR.match(/DEP[OÓ]SITO\s+FGTS\s*\|\s*[\(\[]?\s*([\d.,]+|[a-z\d.,]+)/i);
                            if (mDepFgts && mDepFgts[1]) {
                                const depFgts = limpaOcrNum(mDepFgts[1]);
                                const numDe = (v) => parseFloat(String(v).replace(/\./g, '').replace(',', '.'));
                                if (validarValor(depFgts) &&
                                    (!validarValor(dadosBrutosOCR.fgts) || Math.abs(numDe(dadosBrutosOCR.fgts) - numDe(depFgts)) > 0.005)) {
                                    console.log('[HCalc] FGTS ajustado via DEPÓSITO FGTS:', depFgts);
                                    dadosBrutosOCR.fgts = depFgts;
                                }
                            }

                            const dadosValidadosOCR = validarDadosExtraidos(dadosBrutosOCR);
                            const qualidadeOCR = calcularQualidadeExtracao(dadosValidadosOCR);
                            dbg('[HCalc] Qualidade OCR:', qualidadeOCR.percentual, 'faltando=', qualidadeOCR.faltando);
                            if (!qualidadeOCR.faltando || qualidadeOCR.faltando.length === 0) {
                                return dadosValidadosOCR;
                            }
                        }
                    }
                } catch (e) {
                    warn('[HCalc] Fallback OCR falhou:', e && e.message);
                }
            }

            console.log(`[HCalc] Extração concluída - Qualidade: ${qualidade.percentual}% (${qualidade.validos}/${qualidade.total} válidos)`);
            if (qualidade.faltando.length > 0) {
                warn('Campos não extraídos:', qualidade.faltando.join(', '));
            }
            if (qualidade.invalidos.length > 0) {
                warn('Campos com formato suspeito:', qualidade.invalidos.map(i => `${i.campo}: ${i.valor}`).join(', '));
            }

            return dadosValidados;

        } catch (error) {
            console.error('[HCalc] Erro na extração:', error.message);
            return { sucesso: false, erro: error.message };
        } finally {
            // Limpeza de memória (previne leak)
            if (page) {
                try { page.cleanup(); } catch (e) { }
            }
            if (pdf) {
                try { await pdf.destroy(); } catch (e) { }
            }
            if (loadingTask && typeof loadingTask.destroy === 'function') {
                try { await loadingTask.destroy(); } catch (e) { }
            }
        }
    }

    async function processarPlanilhaPDF(file) {
        // Extrai ID do nome do arquivo se possível
        let idNomeArquivo = "";
        const matchNome = file.name.match(/Documento_([a-zA-Z0-9]+)\.pdf/i);
        if (matchNome) idNomeArquivo = matchNome[1];

        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = async (e) => {
                const arrayBuffer = e.target.result;
                // setTimeout libera UI (evita travamento)
                setTimeout(async () => {
                    try {
                        const dados = await extrairDadosPlanilha(arrayBuffer, idNomeArquivo);
                        resolve(dados);
                    } catch (error) {
                        reject(error);
                    }
                }, 50);
            };
            reader.onerror = reject;
            reader.readAsArrayBuffer(file);
        });
    }


    window.normalizarNomeParaComparacao = normalizarNomeParaComparacao;
    window.carregarPDFJSSeNecessario = carregarPDFJSSeNecessario;
    window.processarPlanilhaPDF = processarPlanilhaPDF;
})();
