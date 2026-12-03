// Script/alvara/preenchimento_sif.js — Motor de Preenchimento no SIF (CEF) — Fase 2.
//
// Baseado na automação de SIF do +PJe (monitor_janela_sif / preencherAlvaraSIF)
// e integrado ao contrato de verbas do módulo Alvará (mesmo estado e lógica
// de dados bancários do SISCONDJ, mudando apenas o alvo e os controles Angular Material).

(function () {
    'use strict';

    const Alv = (window.Alv = window.Alv || {});

    function _sleep(ms) {
        return new Promise(resolve => setTimeout(resolve, ms));
    }

    function _status(msg, tipo) {
        if (Alv.dockSiscondj?.atualizarStatus) {
            Alv.dockSiscondj.atualizarStatus(msg, tipo);
        } else {
            console.log('[PjeAlvara][sif]', msg);
        }
    }

    function _normalizar(str) {
        return String(str || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/\s+/g, ' ')
            .trim()
            .toLowerCase();
    }

    function _limparValorMonetario(valor) {
        return String(valor || '').replace(/[^\d,]/g, '').trim();
    }

    function _hojeDDMMYYYY() {
        const d = new Date();
        return String(d.getDate()).padStart(2, '0') + '/' +
            String(d.getMonth() + 1).padStart(2, '0') + '/' +
            d.getFullYear();
    }

    function _hojeMMYYYY() {
        const d = new Date();
        return String(d.getMonth() + 1).padStart(2, '0') + String(d.getFullYear());
    }

    function _vencimentoDiasDDMMYYYY(dias) {
        const d = new Date();
        d.setDate(d.getDate() + dias);
        return String(d.getDate()).padStart(2, '0') + '/' +
            String(d.getMonth() + 1).padStart(2, '0') + '/' +
            d.getFullYear();
    }

    function _ultimoDiaMesDDMMYYYY() {
        const agora = new Date();
        const ultimoDia = new Date(agora.getFullYear(), agora.getMonth() + 1, 0);
        return String(ultimoDia.getDate()).padStart(2, '0') + '/' +
            String(ultimoDia.getMonth() + 1).padStart(2, '0') + '/' +
            ultimoDia.getFullYear();
    }

    function _esperarElemento(seletor, timeoutMs = 4000) {
        return new Promise(resolve => {
            const imediato = document.querySelector(seletor);
            if (imediato) return resolve(imediato);
            const inicio = Date.now();
            const iv = setInterval(() => {
                const el = document.querySelector(seletor);
                if (el) {
                    clearInterval(iv);
                    resolve(el);
                } else if (Date.now() - inicio >= timeoutMs) {
                    clearInterval(iv);
                    resolve(null);
                }
            }, 120);
        });
    }

    // ─────────────────────────────────────────────────────────────────
    // PRIMITIVAS ANGULAR MATERIAL (SIF)
    // ─────────────────────────────────────────────────────────────────

    function _setInputAngular(seletorOuEl, valor) {
        const el = typeof seletorOuEl === 'string'
            ? document.querySelector(seletorOuEl)
            : seletorOuEl;
        if (!el || valor === undefined || valor === null || valor === '') return false;

        try {
            el.focus();
            const proto = el instanceof HTMLTextAreaElement
                ? HTMLTextAreaElement.prototype
                : HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) {
                setter.call(el, String(valor));
            } else {
                el.value = String(valor);
            }
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.dispatchEvent(new Event('blur', { bubbles: true }));
            return true;
        } catch (e) {
            console.warn('[PjeAlvara][sif] erro ao preencher input:', e);
            return false;
        }
    }

    async function _clicar(seletorOuEl) {
        const el = typeof seletorOuEl === 'string'
            ? document.querySelector(seletorOuEl)
            : seletorOuEl;
        if (!el) return false;
        try {
            el.click();
            await _sleep(120);
            return true;
        } catch (e) {
            return false;
        }
    }

    async function _selecionarMatSelect(seletorOuEl, textoOuRegex) {
        const el = typeof seletorOuEl === 'string'
            ? document.querySelector(seletorOuEl)
            : seletorOuEl;
        if (!el || !textoOuRegex) return false;

        el.click();
        await _sleep(250);

        const opcoes = await new Promise(resolve => {
            const inicio = Date.now();
            const iv = setInterval(() => {
                const list = document.querySelectorAll('.cdk-overlay-pane mat-option, mat-option');
                if (list.length > 0 || Date.now() - inicio >= 2500) {
                    clearInterval(iv);
                    resolve(Array.from(list));
                }
            }, 100);
        });

        if (!opcoes.length) return false;

        const alvoNorm = textoOuRegex instanceof RegExp ? null : _normalizar(textoOuRegex);
        let escolhida = null;

        // 1. Match exato ou regex
        for (const opt of opcoes) {
            const txt = (opt.textContent || '').trim();
            if (textoOuRegex instanceof RegExp) {
                if (textoOuRegex.test(txt)) {
                    escolhida = opt;
                    break;
                }
            } else if (_normalizar(txt) === alvoNorm) {
                escolhida = opt;
                break;
            }
        }

        // 2. Match parcial (contém)
        if (!escolhida && alvoNorm) {
            for (const opt of opcoes) {
                const txtNorm = _normalizar(opt.textContent || '');
                if (txtNorm.includes(alvoNorm) || alvoNorm.includes(txtNorm)) {
                    escolhida = opt;
                    break;
                }
            }
        }

        // 3. Match por primeiro + último nome (útil quando PJe inclui sufixo "(Reclamante)")
        if (!escolhida && alvoNorm) {
            const partes = alvoNorm.split(' ').filter(p => p.length > 2);
            if (partes.length >= 2) {
                const primeiro = partes[0];
                const ultimo = partes[partes.length - 1];
                escolhida = opcoes.find(opt => {
                    const t = _normalizar(opt.textContent || '');
                    return t.includes(primeiro) && t.includes(ultimo);
                }) || null;
            }
        }

        if (escolhida) {
            escolhida.click();
            await _sleep(250);
            return true;
        }

        // Fecha overlay caso não tenha encontrado
        const backdrop = document.querySelector('.cdk-overlay-backdrop');
        if (backdrop) backdrop.click();
        return false;
    }

    async function _selecionarAutocomplete(seletorOuEl, textoOuCodigo) {
        const el = typeof seletorOuEl === 'string'
            ? document.querySelector(seletorOuEl)
            : seletorOuEl;
        if (!el || !textoOuCodigo) return false;

        _setInputAngular(el, String(textoOuCodigo));
        await _sleep(350);

        const opcoes = Array.from(document.querySelectorAll('.cdk-overlay-pane mat-option, mat-option'));
        if (!opcoes.length) return true;

        const alvoNorm = _normalizar(textoOuCodigo);
        const escolhida = opcoes.find(o => _normalizar(o.textContent).includes(alvoNorm)) || opcoes[0];
        if (escolhida) {
            escolhida.click();
            await _sleep(250);
            return true;
        }
        return false;
    }

    function _encontrarCampoPorRotulo(palavrasChave, tipo = 'input') {
        const root = document.querySelector('pje-form-alvara') || document;
        const termos = palavrasChave.map(_normalizar);

        // 1. Tenta por formcontrolname / placeholder / data-placeholder / aria-label
        const seletores = tipo === 'select'
            ? 'mat-select, select'
            : 'input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"])';
        const candidatos = Array.from(root.querySelectorAll(seletores));

        for (const el of candidatos) {
            const meta = _normalizar([
                el.getAttribute('formcontrolname'),
                el.getAttribute('data-placeholder'),
                el.getAttribute('placeholder'),
                el.getAttribute('aria-label'),
                el.getAttribute('name'),
                el.id
            ].filter(Boolean).join(' '));

            if (termos.some(t => meta.includes(t))) {
                return el;
            }
        }

        // 2. Tenta pelo texto de <mat-label> dentro de <mat-form-field>
        const fields = Array.from(root.querySelectorAll('mat-form-field'));
        for (const field of fields) {
            const label = _normalizar(field.querySelector('mat-label, label')?.textContent || '');
            if (!label) continue;
            if (termos.some(t => label.includes(t))) {
                const ctrl = field.querySelector(seletores);
                if (ctrl) return ctrl;
            }
        }

        return null;
    }

    // ─────────────────────────────────────────────────────────────────
    // API AUXILIAR DO SIF (mesmos endpoints do +PJe)
    // ─────────────────────────────────────────────────────────────────

    function _extrairNumeroProcessoDaTela() {
        const card = document.querySelector('pje-dado-processo mat-card-title');
        const mCard = card?.innerText?.match(/\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}/);
        if (mCard) return mCard[0];

        const mUrl = window.location.href.match(/\/(\d{20})\//);
        if (mUrl) return mUrl[1];
        return '';
    }

    function _extrairContaJudicialDaTela() {
        const mUrl = window.location.href.match(/\/104\/(\d+)/);
        if (mUrl) return mUrl[1];

        const card = document.querySelector('pje-dado-conta mat-card-title[class*="dados-conta"]');
        if (card) {
            const digitos = (card.innerText || '').replace(/\D/g, '');
            if (digitos.length >= 10) return digitos;
        }
        return '';
    }

    async function buscarContasSif(numeroProcesso) {
        const num20 = String(numeroProcesso || '').replace(/\D/g, '');
        if (num20.length !== 20) return [];
        try {
            const resp = await fetch(`${window.location.origin}/sif-financeiro-api/api/listas/contas/${num20}`, {
                credentials: 'include'
            });
            if (!resp.ok) return [];
            const data = await resp.json();
            return Array.isArray(data) ? data : (Array.isArray(data?.resultado) ? data.resultado : []);
        } catch (e) {
            console.warn('[PjeAlvara][sif] erro ao consultar contas SIF:', e);
            return [];
        }
    }

    async function _obterDataAtualizacaoSif(item) {
        if (item?.dataApuracao) return item.dataApuracao;

        // Tenta obter a data do depósito via API do SIF (igual ao +PJe), com fallback para hoje
        try {
            const num20 = _extrairNumeroProcessoDaTela().replace(/\D/g, '');
            const conta = _extrairContaJudicialDaTela();
            if (num20.length === 20 && conta) {
                const resp = await fetch(
                    `${window.location.origin}/sif-financeiro-api/api/contas/${num20}/104/${conta}/detalhes`,
                    { credentials: 'include' }
                );
                if (resp.ok) {
                    const dados = await resp.json();
                    if (dados?.dtDeposito) {
                        const dt = new Date(dados.dtDeposito);
                        if (!Number.isNaN(dt.getTime())) {
                            return dt.toLocaleDateString('pt-BR');
                        }
                    }
                }
            }
        } catch (e) {}

        return _hojeDDMMYYYY();
    }

    // ─────────────────────────────────────────────────────────────────
    // PREENCHIMENTO DOS BLOCOS DO FORMULÁRIO SIF (pje-form-alvara)
    // ─────────────────────────────────────────────────────────────────

    async function _selecionarTipoAlvaraSif(textoTipo) {
        const sel = await _esperarElemento('pje-form-alvara mat-select[placeholder="Confeccionar Alvará"]', 3000)
            || _encontrarCampoPorRotulo(['confeccionar alvara', 'tipo de alvara', 'tipo alvara'], 'select');
        if (!sel) {
            _status('Campo "Confeccionar Alvará" não encontrado na tela SIF.', 'warn');
            return false;
        }
        if (_normalizar(sel.textContent).includes(_normalizar(textoTipo))) {
            return true;
        }
        const ok = await _selecionarMatSelect(sel, textoTipo);
        await _sleep(400);
        return ok;
    }

    async function _configurarBeneficiarioSif(item, opcoes = {}) {
        const nomeAlvo = (item.destinatarioNome || item.perito || item.dados?.advogadoNome || '').trim();
        const docAlvo = String(
            (item.dados?.contaJuridica && item.dados?.cnpj)
                ? item.dados.cnpj
                : (item.destinatarioDocumento || item.dados?.cnpj || '')
        ).replace(/\D/g, '');

        // 1. Beneficiário (mat-select[formcontrolname="beneficiario"])
        const selBenef = document.querySelector('pje-form-alvara mat-select[formcontrolname="beneficiario"]');
        if (selBenef && nomeAlvo) {
            await _selecionarMatSelect(selBenef, nomeAlvo);
            await _sleep(300);
        }

        // 2. Representação Processual (padrão +PJe: Jus Postulandi quando próprio beneficiário, ou advogado)
        const selRep = document.querySelector('pje-form-alvara mat-select[formcontrolname="representacaoForm"]');
        if (selRep) {
            if (opcoes.usarAdvogado && item.dados?.advogadoNome) {
                const okAdv = await _selecionarMatSelect(selRep, item.dados.advogadoNome);
                if (!okAdv) await _selecionarMatSelect(selRep, 'Jus Postulandi');
            } else {
                await _selecionarMatSelect(selRep, 'Jus Postulandi');
            }
            await _sleep(300);
        }

        // 3. Tipo de Pessoa (PF / PJ) + CPF/CNPJ + Pesquisar (igual ao listenerRepresentacao do +PJe)
        if (docAlvo) {
            const ehPj = docAlvo.length >= 12 || Boolean(item.dados?.contaJuridica);
            const radio = document.querySelector(
                ehPj ? 'pje-form-alvara input[value="juridica"]' : 'pje-form-alvara input[value="fisica"]'
            );
            if (radio) {
                radio.click();
                await _sleep(200);
            }

            const inputDoc = document.querySelector('pje-form-alvara input[formcontrolname="numeroDocumento"]')
                || _encontrarCampoPorRotulo(['cpf', 'cnpj', 'documento'], 'input');
            if (inputDoc) {
                _setInputAngular(inputDoc, docAlvo);
                await _sleep(200);
            }

            const btnPesquisar = document.querySelector(
                ehPj
                    ? 'pje-form-alvara button[aria-label="Pesquisar CNPJ"], pje-form-alvara button[aria-label="Pesquisar"]'
                    : 'pje-form-alvara button[aria-label="Pesquisar CPF"], pje-form-alvara button[aria-label="Pesquisar"]'
            );
            if (btnPesquisar) {
                btnPesquisar.click();
                await _sleep(450);
            }
        }

        // 4. Titular (se o campo estiver presente e ainda vazio)
        const inputTitular = document.querySelector('pje-form-alvara input[formcontrolname="titular"]')
            || _encontrarCampoPorRotulo(['nome do titular', 'titular'], 'input');
        if (inputTitular && !inputTitular.value?.trim()) {
            const titularNome = item.dados?.contaJuridica
                ? (item.dados?.razaoSocial || nomeAlvo)
                : nomeAlvo;
            if (titularNome) _setInputAngular(inputTitular, titularNome);
        }
    }

    function _separarNumeroEDv(str) {
        const limpo = String(str || '').trim();
        if (!limpo) return { numero: '', dv: '' };
        const m = limpo.match(/^(.+?)[-/\s]+([0-9Xx])$/);
        if (m) {
            return { numero: m[1].replace(/\D/g, ''), dv: m[2].toUpperCase() };
        }
        return { numero: limpo.replace(/\D/g, ''), dv: '' };
    }

    async function _configurarContaBancariaSif(item) {
        const bancoStr = String(item.dados?.banco || item.banco || '').trim();
        const codBanco = (item.dados?.codigoBanco || bancoStr.match(/\b(\d{3})\b/)?.[1] || '').trim();
        const nomeBanco = bancoStr.replace(/^\d+\s*[-—–]\s*/, '').trim();
        const agRaw = String(item.dados?.agencia || '').trim();
        const ccRaw = String(item.dados?.conta || '').trim();
        const tipoConta = String(item.dados?.tipoConta || '').trim();
        const ehPoupanca = /poup/i.test(tipoConta);

        // 1. Banco (pode ser mat-select ou input autocomplete)
        if (codBanco || nomeBanco) {
            const termoBanco = codBanco || nomeBanco;
            const selBanco = document.querySelector('pje-form-alvara mat-select[formcontrolname*="banco" i]')
                || _encontrarCampoPorRotulo(['banco', 'instituicao financeira'], 'select');
            if (selBanco) {
                const okCod = codBanco ? await _selecionarMatSelect(selBanco, new RegExp('\\b' + codBanco + '\\b')) : false;
                if (!okCod && nomeBanco) {
                    await _selecionarMatSelect(selBanco, nomeBanco);
                }
            } else {
                const inpBanco = document.querySelector('pje-form-alvara input[formcontrolname*="banco" i]')
                    || _encontrarCampoPorRotulo(['banco', 'instituicao financeira'], 'input');
                if (inpBanco) {
                    await _selecionarAutocomplete(inpBanco, termoBanco);
                }
            }
            await _sleep(250);
        }

        // 2. Tipo de Conta (Corrente / Poupança)
        const selTipoConta = document.querySelector('pje-form-alvara mat-select[formcontrolname*="tipoConta" i], pje-form-alvara mat-select[formcontrolname*="tipo_conta" i]')
            || _encontrarCampoPorRotulo(['tipo de conta', 'tipo conta'], 'select');
        if (selTipoConta) {
            await _selecionarMatSelect(selTipoConta, ehPoupanca ? 'Poupança' : 'Corrente');
            await _sleep(200);
        }

        // 3. Agência (+ DV se houver campo dedicado)
        if (agRaw) {
            const agSep = _separarNumeroEDv(agRaw);
            const inpAgDv = _encontrarCampoPorRotulo(['digito agencia', 'dv agencia', 'digito verificador agencia'], 'input');
            const inpAg = document.querySelector('pje-form-alvara input[formcontrolname*="agencia" i]')
                || _encontrarCampoPorRotulo(['agencia'], 'input');
            if (inpAg) {
                _setInputAngular(inpAg, inpAgDv ? agSep.numero : agRaw.replace(/[^0-9Xx-]/g, ''));
            }
            if (inpAgDv && agSep.dv) {
                _setInputAngular(inpAgDv, agSep.dv);
            }
        }

        // 4. Número da Conta (+ DV se houver campo dedicado)
        if (ccRaw) {
            const ccSep = _separarNumeroEDv(ccRaw);
            const inpCcDv = document.querySelector('pje-form-alvara input[formcontrolname*="digito" i]')
                || _encontrarCampoPorRotulo(['digito conta', 'dv conta', 'digito verificador', 'digito'], 'input');
            const inpCc = document.querySelector('pje-form-alvara input[data-placeholder="Número da Conta"]')
                || document.querySelector('pje-form-alvara input[formcontrolname*="conta" i]')
                || _encontrarCampoPorRotulo(['numero da conta', 'conta'], 'input');
            if (inpCc) {
                _setInputAngular(inpCc, inpCcDv ? ccSep.numero : ccRaw.replace(/[^0-9Xx-]/g, ''));
            }
            if (inpCcDv && ccSep.dv) {
                _setInputAngular(inpCcDv, ccSep.dv);
            }
        }
    }

    async function _configurarValorEDataSif(item) {
        const valLimpo = _limparValorMonetario(item.valor);
        if (valLimpo) {
            const inpValor = document.querySelector('pje-form-alvara input[formcontrolname="valor"]')
                || _encontrarCampoPorRotulo(['valor'], 'input');
            if (inpValor) {
                _setInputAngular(inpValor, valLimpo);
            }
        }

        const dtAtualizacao = await _obterDataAtualizacaoSif(item);
        const inpData = document.querySelector('pje-form-alvara input[formcontrolname="dataAtualizacao"]');
        if (inpData && dtAtualizacao) {
            _setInputAngular(inpData, dtAtualizacao);
        }
    }

    async function _configurarDarfSif(item, codigoPadrao) {
        const codigo = item.codigoReceita || codigoPadrao || '1889';
        await _selecionarAutocomplete('pje-form-alvara input[formcontrolname="recolhimento"]', codigo);

        // Referência: CPF do autor (IRPF 1889) ou número do processo (padrão +PJe para 6092)
        const cpfRef = String(item.destinatarioDocumento || '').replace(/\D/g, '');
        const numProc = _extrairNumeroProcessoDaTela().replace(/\D/g, '');
        const referencia = (codigo === '1889' && cpfRef)
            ? cpfRef
            : (numProc.length === 20 ? numProc.slice(0, 13) : (cpfRef || numProc));

        if (referencia) {
            _setInputAngular('pje-form-alvara input[formcontrolname="numeroReferencia"]', referencia);
        }

        const dtVenc = codigo === '1889' ? _ultimoDiaMesDDMMYYYY() : _vencimentoDiasDDMMYYYY(60);
        _setInputAngular('pje-form-alvara input[formcontrolname="dataVencimento"]', dtVenc);
        _setInputAngular('pje-form-alvara input[formcontrolname="dataApuracao"]', item.dataApuracao || _hojeMMYYYY());

        const nomeContrib = (item.destinatarioNome || '').trim();
        if (nomeContrib) {
            await _selecionarMatSelect('pje-form-alvara mat-select[formcontrolname="contribuinte"]', nomeContrib);
        }

        await _configurarValorEDataSif(item);
    }

    async function _configurarGruSif(item) {
        await _selecionarAutocomplete('pje-form-alvara input[formcontrolname="recolhimento"]', item.codigoReceita || '18740-2');
        _setInputAngular('pje-form-alvara input[formcontrolname="competencia"]', _hojeMMYYYY());
        _setInputAngular('pje-form-alvara input[formcontrolname="dataVencimento"]', _vencimentoDiasDDMMYYYY(60));

        const nomeContrib = (item.destinatarioNome || '').trim();
        if (nomeContrib) {
            await _selecionarMatSelect('pje-form-alvara mat-select[formcontrolname="contribuinte"]', nomeContrib);
        }

        await _configurarValorEDataSif(item);
    }

    // ─────────────────────────────────────────────────────────────────
    // ROTINAS DE PREENCHIMENTO POR TIPO DE VERBA (SIF)
    // ─────────────────────────────────────────────────────────────────

    async function _preencherTransferenciaSif(item, rotulo, opcoesBenef = {}) {
        _status(`SIF: Preenchendo ${rotulo}...`);
        await _selecionarTipoAlvaraSif('Transferência ao Beneficiário');
        await _configurarBeneficiarioSif(item, opcoesBenef);
        await _configurarContaBancariaSif(item);
        await _configurarValorEDataSif(item);
        _status(`SIF: ${rotulo} preenchido!`, 'ok');
    }

    async function preencherCreditoExequente(item) {
        await _preencherTransferenciaSif(item, 'Crédito do Exequente');
    }

    async function preencherHonorariosAutor(item) {
        await _preencherTransferenciaSif(item, 'Honorários Advocatícios (Autor)', { usarAdvogado: true });
    }

    async function preencherHonorariosReclamada(item) {
        await _preencherTransferenciaSif(item, 'Honorários Advocatícios (Ré)', { usarAdvogado: true });
    }

    async function preencherHonorariosPericiais(item) {
        await _preencherTransferenciaSif(item, `Honorários Periciais (${item.perito || ''})`);
    }

    async function preencherDevolucaoReclamada(item) {
        await _preencherTransferenciaSif(item, 'Devolução à Reclamada');
    }

    async function preencherCustas(item) {
        _status('SIF: Preenchendo Custas (GRU Judicial)...');
        await _selecionarTipoAlvaraSif('Guia de Recolhimento da União - GRU JUDICIAL');
        await _configurarGruSif(item);
        _status('SIF: Custas (GRU) preenchidas!', 'ok');
    }

    async function preencherInss(item) {
        _status('SIF: Preenchendo INSS (DARF 6092)...');
        await _selecionarTipoAlvaraSif('Documento de Arrecadação de Receitas Federais DARF');
        await _configurarDarfSif(item, '6092');
        _status('SIF: INSS (DARF) preenchido!', 'ok');
    }

    async function preencherImpostoRenda(item) {
        _status('SIF: Preenchendo Imposto de Renda (DARF 1889)...');
        await _selecionarTipoAlvaraSif('Documento de Arrecadação de Receitas Federais DARF');
        await _configurarDarfSif(item, '1889');
        _status('SIF: Imposto de Renda (DARF 1889) preenchido!', 'ok');
    }

    async function preencherFgts() {
        _status('FGTS: em regra expedido via ofício CEF.');
        alert('FGTS: O pagamento é expedido via ofício bancário à CEF. Utilize o botão "Gerar Ofício".');
    }

    async function preencherVerbaGenerica(tipo, item) {
        await _preencherTransferenciaSif(item, tipo || 'Verba');
    }

    async function executarPreenchimento(tipo, dados) {
        if (!document.querySelector('pje-form-alvara')) {
            _status('Abra o formulário de Novo Alvará no SIF antes de clicar em Preencher.', 'warn');
            return false;
        }

        switch (tipo) {
            case 'Crédito do exequente':
                await preencherCreditoExequente(dados);
                break;
            case 'FGTS':
                await preencherFgts(dados);
                break;
            case 'Contribuições previdenciárias — INSS':
            case 'INSS':
                await preencherInss(dados);
                break;
            case 'Custas':
                await preencherCustas(dados);
                break;
            case 'Imposto de Renda':
            case 'IRPF':
            case 'DARF':
                await preencherImpostoRenda(dados);
                break;
            case 'Honorários advocatícios (autor)':
            case 'Honorários advocatícios':
                await preencherHonorariosAutor(dados);
                break;
            case 'Honorários advocatícios (reclamada)':
                await preencherHonorariosReclamada(dados);
                break;
            case 'Honorários periciais':
                await preencherHonorariosPericiais(dados);
                break;
            case 'Devolução à reclamada':
                await preencherDevolucaoReclamada(dados);
                break;
            default:
                await preencherVerbaGenerica(tipo, dados);
        }
        return true;
    }

    Alv.preenchimentoSif = {
        buscarContasSif,
        preencherCreditoExequente,
        preencherHonorariosAutor,
        preencherHonorariosReclamada,
        preencherHonorariosPericiais,
        preencherCustas,
        preencherInss,
        preencherImpostoRenda,
        preencherDevolucaoReclamada,
        preencherFgts,
        preencherVerbaGenerica,
        executarPreenchimento
    };

    Alv.sif = Object.assign(Alv.sif || {}, Alv.preenchimentoSif);
})();
