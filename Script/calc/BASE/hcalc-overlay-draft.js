(function () {
    'use strict';

    function getOverlayDraftKey() {
        const match = window.location.pathname.match(/processo\/([^/]+)/i);
        const processoId = match ? match[1] : window.location.pathname;
        return `hcalc-overlay-draft:${processoId}`;
    }

    function loadRaw(warnFn = console.warn) {
        try {
            const raw = window.localStorage.getItem(getOverlayDraftKey());
            return raw ? JSON.parse(raw) : null;
        } catch (e) {
            warnFn('[hcalc]', 'Falha ao carregar rascunho do overlay:', e);
            return null;
        }
    }

    function saveRaw(draft, warnFn = console.warn) {
        try {
            // Evitar crescimento ilimitado: manter no máximo 2 rascunhos por diferentes processos.
            const prefix = 'hcalc-overlay-draft:';
            const currentKey = getOverlayDraftKey();

            try {
                // Coletar chaves existentes com o prefixo
                const existing = [];
                for (let i = 0; i < localStorage.length; i++) {
                    const key = localStorage.key(i);
                    if (key && key.indexOf(prefix) === 0) {
                        try {
                            const val = JSON.parse(localStorage.getItem(key));
                            existing.push({ key, savedAt: val && val.savedAt ? new Date(val.savedAt).getTime() : 0 });
                        } catch (e) {
                            // parse error: treat as oldest
                            existing.push({ key, savedAt: 0 });
                        }
                    }
                }

                // If currentKey is new and we already have 2 or more different process drafts,
                // remove the oldest until only 1 remains (so after adding current there will be at most 2).
                const hasCurrent = existing.some(e => e.key === currentKey);
                if (!hasCurrent && existing.length >= 2) {
                    existing.sort((a, b) => a.savedAt - b.savedAt);
                    const toRemove = existing.length - 1; // remove enough to keep room for current
                    for (let j = 0; j < toRemove; j++) {
                        try { localStorage.removeItem(existing[j].key); } catch (e) { /* ignore */ }
                    }
                }
            } catch (e) {
                // If anything fails during eviction, continue to attempt save
                warnFn('[hcalc]', 'Eviction check failed:', e);
            }

            window.localStorage.setItem(currentKey, JSON.stringify(draft));
            try {
                window.dispatchEvent(new CustomEvent('hcalc:draft:changed', { detail: { key: currentKey, action: 'save' } }));
            } catch (e) { /* ignore */ }
        } catch (e) {
            warnFn('[hcalc]', 'Falha ao salvar rascunho do overlay:', e);
        }
    }

    function clearRaw(warnFn = console.warn) {
        try {
            const key = getOverlayDraftKey();
            window.localStorage.removeItem(key);
            try {
                window.dispatchEvent(new CustomEvent('hcalc:draft:changed', { detail: { key, action: 'clear' } }));
            } catch (e) { /* ignore */ }
        } catch (e) {
            warnFn('[hcalc]', 'Falha ao limpar rascunho do overlay:', e);
        }
    }

    function restoreStateOnly(warnFn = console.warn) {
        const draft = loadRaw(warnFn);
        if (!draft?.state || !window.hcalcState) return false;

        window.hcalcState.planilhaExtracaoData = draft.state.planilhaExtracaoData || null;
        window.hcalcState.planilhaCarregada = !!draft.state.planilhaCarregada;
        window.hcalcState.planilhasDisponiveis = draft.state.planilhasDisponiveis || [];
        try {
            console.log('[hcalc][draft] restoreStateOnly: planilhaCarregada=', !!window.hcalcState.planilhaCarregada, 'planilhaExtracaoData=', window.hcalcState.planilhaExtracaoData);
            if (window.hcalcAtualizarResumoPlanilha && window.hcalcState.planilhaExtracaoData) {
                try { window.hcalcAtualizarResumoPlanilha(window.hcalcState.planilhaExtracaoData); } catch (e) { console.warn('[hcalc][draft] atualizarResumoPlanilha falhou', e); }
            }
        } catch (e) {}
        return !!window.hcalcState.planilhaCarregada;
    }

    function createController(deps) {
        const {
            $, modalEl, warn, atualizarResumoPlanilha, adicionarLinhaPeridoDiverso,
            adicionarDepositoRecursal, adicionarPagamentoAntecipado,
            aplicarEstiloRecuperacaoJudicial, atualizarDropdownsPlanilhas,
            updateHighlight, adicionarDepositoCumprimento
        } = deps;

        let saveDraftTimer = null;
        let restoringDraft = false;
        let respApi = null;

        function setResponsabilidadesApi(api) {
            respApi = api;
        }

        function queueSave() {
            if (restoringDraft) return;
            clearTimeout(saveDraftTimer);
            saveDraftTimer = setTimeout(save, 150);
        }

        function save() {
            console.log('[hcalc][draft] save() started');
            const modal = $('homologacao-modal');
            if (!modal) return;

            const staticFields = {};
            modal.querySelectorAll('input[id], select[id], textarea[id]').forEach((el) => {
                if (!el.id || el.type === 'file' || /^dep-|^pag-|^lib-rem-|^lib-dev-/.test(el.id)) return;
                if (el.type === 'checkbox') {
                    staticFields[el.id] = { type: 'checkbox', checked: el.checked };
                } else if (el.type !== 'radio') {
                    staticFields[el.id] = { type: el.type || el.tagName.toLowerCase(), value: el.value };
                }
            });

            const namedRadios = {};
            modal.querySelectorAll('input[type="radio"][name]:checked').forEach((radio) => {
                namedRadios[radio.name] = radio.value;
            });

            const extractPeriodos = (containerId, tipoVal) => {
                return Array.from(document.querySelectorAll(`${containerId} .periodo-linha`)).map((linha) => {
                    const itensLista = linha.querySelectorAll('.periodo-reclamadas-list .reclamada-item');
                    const reclamadas = Array.from(itensLista).map(item => item.dataset.nome).filter(Boolean);
                    return {
                        reclamadas: reclamadas,
                        tipo: tipoVal,
                        periodo: linha.querySelector(`.periodo-periodo`)?.value || '',
                        idCalculo: linha.querySelector(`.periodo-id`)?.value || '',
                        planilha: 'nova'
                    };
                });
            };

            const periodos = [
                ...extractPeriodos('#resp-sol-diversos-container', 'sol'),
                ...extractPeriodos('#resp-sub-diversos-container', 'sub')
            ];

            // Capture new dynamic lists
            const principais = Array.from(document.querySelectorAll('#resp-principais-dinamico-container .principal-item')).map(item => ({
                nome: item.dataset.nome || '',
                recJud: !!item.querySelector('.chk-principal-rec')?.checked
            }));

            const subsInt = Array.from(document.querySelectorAll('#resp-subsidiarias-integral-dinamico-container .subs-item')).map(item => ({
                nome: item.dataset.nome || '',
                recJud: !!item.querySelector('.chk-subs-int-rec')?.checked
            }));

            const solInt = Array.from(document.querySelectorAll('#resp-solidarias-integral-dinamico-container .sol-item')).map(item => ({
                nome: item.dataset.nome || '',
                recJud: !!item.querySelector('.chk-sol-int-rec')?.checked
            }));

            const depositos = window.hcalcState.depositosRecursais
                .filter((dep) => !dep.removed && $(`deposito-item-${dep.idx}`))
                .map((dep) => ({
                    tipo: $(`dep-tipo-${dep.idx}`)?.value || 'bb',
                    depositante: $(`dep-depositante-${dep.idx}`)?.value || '',
                    idGuia: $(`dep-id-${dep.idx}`)?.value || '',
                    principal: !!$(`dep-principal-${dep.idx}`)?.checked,
                    liberacao: document.querySelector(`input[name="rad-dep-lib-${dep.idx}"]:checked`)?.value || 'reclamante'
                }));

            const pagamentos = window.hcalcState.pagamentosAntecipados
                .filter((pag) => !pag.removed && $(`pagamento-item-${pag.idx}`))
                .map((pag) => ({
                    idDeposito: $(`pag-id-${pag.idx}`)?.value || '',
                    tipoLib: document.querySelector(`input[name="lib-tipo-${pag.idx}"]:checked`)?.value || 'nenhum',
                    remValor: $(`lib-rem-valor-${pag.idx}`)?.value || '',
                    remTitulo: $(`lib-rem-titulo-${pag.idx}`)?.value || '',
                    devValor: $(`lib-dev-valor-${pag.idx}`)?.value || ''
                }));

            const cumprimentoDepositos = Array.from(document.querySelectorAll('.cumprimento-deposito-item')).map((item) => {
                const idx = item.id.replace('cumprimento-deposito-', '');
                return {
                    tipo: $(`cumprimento-deposito-tipo-${idx}`)?.value || 'bb',
                    parte: $(`cumprimento-deposito-parte-${idx}`)?.value || '',
                    transferido: !!$(`chk-cumprimento-depositos-transferidos-${idx}`)?.checked,
                    idTransferencia: $(`cumprimento-id-transferencia-${idx}`)?.value || '',
                    liberacao: document.querySelector(`input[name="cumprimento-tipo-liberacao-${idx}"]:checked`)?.value || 'direta'
                };
            });

            const intimacoes = Array.from(document.querySelectorAll('.intimacao-row')).map((row) => ({
                nome: row.querySelector('.chk-parte-principal')?.dataset?.nome || '',
                principal: !!row.querySelector('.chk-parte-principal')?.checked,
                modo: row.querySelector('.sel-modo-intimacao')?.value || 'diario'
            }));

            saveRaw({
                version: 2,
                savedAt: new Date().toISOString(),
                state: {
                    planilhaExtracaoData: window.hcalcState.planilhaExtracaoData,
                    planilhaCarregada: window.hcalcState.planilhaCarregada,
                    planilhasDisponiveis: window.hcalcState.planilhasDisponiveis || []
                },
                staticFields,
                namedRadios,
                periodosEnabled: !!$('resp-diversos')?.checked,
                principais,
                subsInt,
                solInt,
                periodos,
                planilhasDisponiveis: window.hcalcState.planilhasDisponiveis || [],
                depositosEnabled: !!$('chk-deposito')?.checked,
                depositos,
                pagamentosEnabled: !!$('chk-pag-antecipado')?.checked,
                pagamentos,
                intimacoes
                ,cumprimentoEnabled: !!$('chk-cumprimento')?.checked
                ,cumprimentoDepositosEnabled: !!$('chk-cumprimento-depositos')?.checked
                ,cumprimentoDepositos
            }, warn);
        }

        function restore() {
            console.log('[hcalc][draft] restore() started');
            const draft = loadRaw(warn);
            if (!draft) return false;

            restoringDraft = true;
            try {
                if (draft.planilhasDisponiveis) {
                    window.hcalcState.planilhasDisponiveis = draft.planilhasDisponiveis;
                }
                if (draft.state?.planilhaExtracaoData) {
                    window.hcalcState.planilhaExtracaoData = draft.state.planilhaExtracaoData;
                    window.hcalcState.planilhaCarregada = !!draft.state.planilhaCarregada;
                    window.hcalcState.planilhasDisponiveis = draft.state.planilhasDisponiveis || [];
                    atualizarResumoPlanilha(draft.state.planilhaExtracaoData);
                }

                Object.entries(draft.staticFields || {}).forEach(([id, cfg]) => {
                    const el = $(id);
                    if (!el) return;
                    if (cfg.type === 'checkbox') el.checked = !!cfg.checked;
                    else {
                        const val = cfg.value ?? '';
                        // Não apagar campo já preenchido (ex.: dados recém-extraídos da planilha) com valor vazio de rascunho
                        if (val === '' && el.value && String(el.value).trim() !== '') return;
                        el.value = val;
                    }
                });

                [
                 // Dispara os eventos dos Filhos primeiro
                 'resp-sub-integral', 'resp-sub-diversos', 'resp-sol-integral', 'resp-sol-diversos',
                 // Dispara os Pais por último para garantir que a ocultação global seja respeitada
                 'resp-subsidiarias', 'resp-solidarias', 
                 'chk-nao-ha-subs-int', 'chk-nao-ha-sol-int', 'resp-rec-judicial-unica',
                 'calc-fgts', 'ignorar-inss', 'irpf-tipo', 'chk-hon-reu', 'chk-perito-conh', 'custas-origem',
                 'chk-cumprimento'
                ].forEach((id) => {
                    const el = $(id);
                    if (el) el.dispatchEvent(new Event('change', { bubbles: true }));
                });

                if ($('resp-diversos')) {
                    $('resp-diversos').checked = !!draft.periodosEnabled;
                    $('resp-diversos').dispatchEvent(new Event('change', { bubbles: true }));
                }

                if ($('chk-cumprimento')) {
                    $('chk-cumprimento').checked = !!draft.cumprimentoEnabled;
                    $('chk-cumprimento').dispatchEvent(new Event('change', { bubbles: true }));
                }
                if ($('chk-cumprimento-depositos')) {
                    $('chk-cumprimento-depositos').checked = draft.cumprimentoDepositosEnabled !== false;
                }
                if (draft.cumprimentoEnabled && Array.isArray(draft.cumprimentoDepositos) && adicionarDepositoCumprimento) {
                    const containerCumprimento = $('cumprimento-depositos-container');
                    if (containerCumprimento) containerCumprimento.innerHTML = '';
                    draft.cumprimentoDepositos.forEach((dep) => {
                        adicionarDepositoCumprimento();
                        const ultimoDeposito = containerCumprimento?.lastElementChild;
                        const idx = ultimoDeposito?.id.replace('cumprimento-deposito-', '');
                        if (idx === undefined) return;
                        if ($(`cumprimento-deposito-tipo-${idx}`)) $(`cumprimento-deposito-tipo-${idx}`).value = dep.tipo || 'bb';
                        if ($(`cumprimento-deposito-parte-${idx}`)) $(`cumprimento-deposito-parte-${idx}`).value = dep.parte || '';
                        const chk = $(`chk-cumprimento-depositos-transferidos-${idx}`);
                        if (chk) {
                            chk.checked = !!dep.transferido;
                            chk.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                        if ($(`cumprimento-id-transferencia-${idx}`)) $(`cumprimento-id-transferencia-${idx}`).value = dep.idTransferencia || '';
                        const radio = document.querySelector(`input[name="cumprimento-tipo-liberacao-${idx}"][value="${dep.liberacao || 'direta'}"]`);
                        if (radio) radio.checked = true;
                    });
                }

                if (draft.principais && draft.principais.length > 0 && respApi && respApi.addPrincipal) {
                    const containerPrincipais = $('resp-principais-dinamico-container');
                    if (containerPrincipais) containerPrincipais.innerHTML = '';
                    draft.principais.forEach(p => {
                        respApi.addPrincipal(p.nome);
                        setTimeout(() => {
                            const chk = document.querySelector(`.principal-item[data-nome="${CSS.escape(p.nome)}"] .chk-principal-rec`);
                            if (chk) chk.checked = !!p.recJud;
                        }, 50);
                    });
                }

                if (draft.subsInt && draft.subsInt.length > 0 && respApi && respApi.addSubsInt) {
                    const containerSubsInt = $('resp-subsidiarias-integral-dinamico-container');
                    if (containerSubsInt) containerSubsInt.innerHTML = '';
                    draft.subsInt.forEach(s => {
                        respApi.addSubsInt(s.nome);
                        setTimeout(() => {
                            const chk = document.querySelector(`.subs-item[data-nome="${CSS.escape(s.nome)}"] .chk-subs-int-rec`);
                            if (chk) chk.checked = !!s.recJud;
                        }, 50);
                    });
                }

                if (draft.solInt && draft.solInt.length > 0 && respApi && respApi.addSolInt) {
                    const containerSolInt = $('resp-solidarias-integral-dinamico-container');
                    if (containerSolInt) containerSolInt.innerHTML = '';
                    draft.solInt.forEach(s => {
                        respApi.addSolInt(s.nome);
                        setTimeout(() => {
                            const chk = document.querySelector(`.sol-item[data-nome="${CSS.escape(s.nome)}"] .chk-sol-int-rec`);
                            if (chk) chk.checked = !!s.recJud;
                        }, 50);
                    });
                }

                if (draft.periodos && window.adicionarLinhaPeridoDiverso) {
                    const cSol = $('resp-sol-diversos-container');
                    const cSub = $('resp-sub-diversos-container');
                    if (cSol) cSol.innerHTML = '';
                    if (cSub) cSub.innerHTML = '';

                    draft.periodos.forEach((periodo) => window.adicionarLinhaPeridoDiverso(periodo.tipo || 'sub'));

                    // Because adicionarLinhaPeridoDiverso generates IDs using Date.now(), we just read them sequentially per tipo.
                    const updatePeriods = (tipoVal) => {
                        const origPeriodos = draft.periodos.filter(p => (tipoVal === 'sol' ? p.tipo === 'sol' : p.tipo !== 'sol'));
                        const containerId = `#resp-${tipoVal}-diversos-container`;
                        const btnAddId = tipoVal === 'sol' ? 'btn-adicionar-periodo-sol' : 'btn-adicionar-periodo-sub';
                        const btnAdd = $(btnAddId);
                        
                        // O segredo: Clicar no botão invisivelmente para recriar o HTML vazio antes de preenchê-lo
                        if (btnAdd) {
                            const container = $(containerId.replace('#', ''));
                            if (container) container.innerHTML = ''; // Limpa antes de recriar
                            for (let j = 0; j < origPeriodos.length; j++) {
                                btnAdd.click();
                            }
                        }

                        const linhas = Array.from(document.querySelectorAll(`${containerId} .periodo-linha`));
                        
                        linhas.forEach((linha, i) => {
                            const periodo = origPeriodos[i];
                            if (!periodo) return;
                            const listRec = linha.querySelector(`.periodo-reclamadas-list`);
                            const inpPeriodo = linha.querySelector(`.periodo-periodo`);
                            const inpId = linha.querySelector(`.periodo-id`);
                            const infoBox = linha.querySelector(`.periodo-planilha-info`);

                            if (listRec && periodo.reclamadas) {
                                periodo.reclamadas.forEach(nome => {
                                    if (!nome) return;
                                    const item = document.createElement('div');
                                    item.className = 'reclamada-item';
                                    item.dataset.nome = nome;
                                    item.style.cssText = 'display:flex; justify-content:space-between; align-items:center; background:#e0f2fe; padding:4px 8px; border:1px solid #bae6fd; border-radius:4px; font-size:11px; font-weight:bold; color:#0369a1;';
                                    item.innerHTML = `<span>${nome}</span> <button type="button" class="btn-action" style="background:#ef4444; padding:2px 6px; font-size:10px;">X</button>`;
                                    item.querySelector('button').onclick = () => {
                                        item.remove();
                                        if (window.hcalcAtualizarDropdownsPlanilhas) window.hcalcAtualizarDropdownsPlanilhas();
                                        queueSave();
                                    };
                                    listRec.appendChild(item);
                                });
                            }

                            if (inpPeriodo) inpPeriodo.value = periodo.periodo || '';
                            if (inpId) {
                                inpId.value = periodo.idCalculo || '';
                                // Exibe a caixa caso existam dados salvos no rascunho
                                const infoDiv = linha.querySelector('[id^="info-planilha-"]');
                                if (infoDiv && (periodo.idCalculo || periodo.periodo)) {
                                    infoDiv.style.display = 'flex';
                                }
                            }
                        });
                    };

                    updatePeriods('sub');
                    updatePeriods('sol');
                }

                if ($('chk-deposito')) {
                    $('chk-deposito').checked = !!draft.depositosEnabled;
                    $('deposito-campos')?.classList.toggle('hidden', !draft.depositosEnabled);
                }
                if (draft.depositosEnabled) {
                    $('depositos-container').innerHTML = '';
                    window.hcalcState.depositosRecursais = [];
                    window.hcalcState.nextDepositoIdx = 0;
                    (draft.depositos || []).forEach((dep) => {
                        adicionarDepositoRecursal();
                        const idx = window.hcalcState.nextDepositoIdx - 1;
                        if ($(`dep-tipo-${idx}`)) $(`dep-tipo-${idx}`).value = dep.tipo || 'bb';
                        if ($(`dep-depositante-${idx}`)) $(`dep-depositante-${idx}`).value = dep.depositante || '';
                        if ($(`dep-id-${idx}`)) $(`dep-id-${idx}`).value = dep.idGuia || '';
                        if ($(`dep-principal-${idx}`)) $(`dep-principal-${idx}`).checked = dep.principal !== false;
                        const radio = document.querySelector(`input[name="rad-dep-lib-${idx}"][value="${dep.liberacao || 'reclamante'}"]`);
                        if (radio) radio.checked = true;
                        
                        // INVERSÃO: Dispara o evento de 'principal' primeiro para definir a visibilidade base,
                        // e depois o de 'tipo' para que o Seguro Garantia possa ocultar a linha corretamente se necessário.
                        if ($(`dep-principal-${idx}`)) $(`dep-principal-${idx}`).dispatchEvent(new Event('change', { bubbles: true }));
                        if ($(`dep-tipo-${idx}`)) $(`dep-tipo-${idx}`).dispatchEvent(new Event('change', { bubbles: true }));
                    });
                }

                if ($('chk-pag-antecipado')) {
                    $('chk-pag-antecipado').checked = !!draft.pagamentosEnabled;
                    $('pag-antecipado-campos')?.classList.toggle('hidden', !draft.pagamentosEnabled);
                }
                if (draft.pagamentosEnabled) {
                    $('pagamentos-container').innerHTML = '';
                    window.hcalcState.pagamentosAntecipados = [];
                    window.hcalcState.nextPagamentoIdx = 0;
                    (draft.pagamentos || []).forEach((pag) => {
                        adicionarPagamentoAntecipado();
                        const idx = window.hcalcState.nextPagamentoIdx - 1;
                        if ($(`pag-id-${idx}`)) $(`pag-id-${idx}`).value = pag.idDeposito || '';
                        const radio = document.querySelector(`input[name="lib-tipo-${idx}"][value="${pag.tipoLib || 'nenhum'}"]`);
                        if (radio) {
                            radio.checked = true;
                            radio.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                        if ($(`lib-rem-valor-${idx}`)) $(`lib-rem-valor-${idx}`).value = pag.remValor || '';
                        if ($(`lib-rem-titulo-${idx}`)) $(`lib-rem-titulo-${idx}`).value = pag.remTitulo || '';
                        if ($(`lib-dev-valor-${idx}`)) $(`lib-dev-valor-${idx}`).value = pag.devValor || '';
                    });
                }

                Object.entries(draft.namedRadios || {}).forEach(([name, value]) => {
                    const radio = document.querySelector(`input[type="radio"][name="${name}"][value="${value}"]`);
                    if (radio) radio.checked = true;
                });

                (draft.intimacoes || []).forEach((item) => {
                    const chk = document.querySelector(`.chk-parte-principal[data-nome="${item.nome}"]`);
                    const sel = document.querySelector(`.sel-modo-intimacao[data-nome="${item.nome}"]`);
                    if (chk) chk.checked = !!item.principal;
                    if (sel) sel.value = item.modo || 'diario';
                });

                aplicarEstiloRecuperacaoJudicial();
                atualizarDropdownsPlanilhas();
                updateHighlight();
                return true;
            } finally {
                restoringDraft = false;
            }
        }

        if (modalEl && !modalEl.dataset.draftBound) {
            modalEl.dataset.draftBound = 'true';
            modalEl.addEventListener('change', () => queueSave(), true);
            modalEl.addEventListener('input', () => queueSave(), true);
        }

        return {
            queueSave,
            save,
            restore,
            clear: () => clearRaw(warn),
            isRestoring: () => restoringDraft,
            setResponsabilidadesApi
        };
    }

    window.hcalcOverlayDraft = {
        loadRaw,
        saveRaw,
        clearRaw,
        restoreStateOnly,
        createController
    };

    window.hcalcClearOverlayDraft = () => clearRaw(console.warn);
})();