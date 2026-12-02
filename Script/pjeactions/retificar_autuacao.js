'use strict';
// Script/pjeactions/retificar_autuacao.js — Retificação de Autuação 100% via API REST do PJe-KZ
// Funções (aba Outros do PJeActions):
//   1) Excluir Partes (modal com seleção por polo — DELETE com fallback PUT /partes/situacao 'I')
//   2) Incluir Pessoa Física (modal de CPFs sequenciais — busca/Receita Federal + POST /partes/)
//   3) Incluir Pessoa Jurídica (modal de CNPJs sequenciais — busca/Receita Federal + POST /partes/)
//   4) Incluir União (INSS) — Terceiro Interessado (UNIÃO FEDERAL (PGF))
//   5) Incluir MPT (Terceiro) — Terceiro Interessado (MINISTÉRIO PÚBLICO DO TRABALHO)

(function () {
    const MODAL_ID = 'pjeactions-retificar-modal';
    let _cacheTiposTerceiro = null;

    function _norm(s) {
        return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase();
    }

    function _toast(msg, cor = '#0f172a', ms = 4200) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor, ms);
        } else if (typeof window.showToast === 'function') {
            window.showToast(msg, cor, ms);
        } else {
            console.log('[RetificarAutuacao]', msg);
        }
    }

    function _idProc(idProcArg) {
        const id = idProcArg || (window.PjeActionsApi && typeof window.PjeActionsApi.getIdProcesso === 'function'
            ? window.PjeActionsApi.getIdProcesso()
            : null);
        if (!id) throw new Error('Abra um processo (/detalhe) para retificar a autuação.');
        return Number(id);
    }

    async function _api(path, opts) {
        if (!window.PjeActionsApi || typeof window.PjeActionsApi.pjeFetch !== 'function') {
            throw new Error('PjeActionsApi.pjeFetch indisponível');
        }
        return window.PjeActionsApi.pjeFetch(path, opts);
    }

    async function _obterIdTipoParteTerceiro(alvo = 'terceiro interessado', fallback = 10) {
        try {
            if (!_cacheTiposTerceiro) {
                const r = await _api('/pje-comum-api/api/dominio/tiposparte', { params: { apenasTerceiros: 'true' } });
                _cacheTiposTerceiro = Array.isArray(r && r.data) ? r.data : [];
            }
            const alvoN = _norm(alvo);
            const found = _cacheTiposTerceiro.find(t => _norm(t && (t.descricao || t.nome || '')).includes(alvoN));
            if (found && found.id) return Number(found.id);
        } catch (_) {}
        return fallback;
    }

    async function _obterPrimeiroIdEndereco(idPessoa) {
        if (!idPessoa) return null;
        try {
            const r = await _api(`/pje-comum-api/api/pessoas/${idPessoa}/enderecos`);
            const arr = Array.isArray(r && r.data) ? r.data
                : (r && r.data && Array.isArray(r.data.resultado) ? r.data.resultado : []);
            const ativo = arr.find(e => e && e.id && e.situacao !== 'I') || arr[0];
            return ativo && ativo.id ? Number(ativo.id) : null;
        } catch (_) {
            return null;
        }
    }

    function _extrairListaPessoas(data) {
        if (!data) return [];
        if (Array.isArray(data)) return data;
        if (Array.isArray(data.resultado)) return data.resultado;
        if (Array.isArray(data.content)) return data.content;
        if (data.id) return [data];
        return [];
    }

    async function _buscarOuCriarPF(cpfRaw) {
        const cpf = String(cpfRaw || '').replace(/\D/g, '');
        if (cpf.length !== 11) throw new Error(`CPF inválido: "${cpfRaw}" (esperados 11 dígitos)`);

        const rBusca = await _api('/pje-comum-api/api/pessoas/fisicas', { params: { cpf } }).catch(() => null);
        let lista = _extrairListaPessoas(rBusca && rBusca.data);
        if (lista.length) return lista[0];

        // Se não existe na base local, consulta/insere via Receita Federal (mesmo endpoint do PJe-KZ)
        const rIns = await _api('/pje-comum-api/api/pessoas/fisicas', {
            method: 'POST',
            body: { cpf, consulente: {} },
        });
        const criada = _extrairListaPessoas(rIns && rIns.data)[0];
        if (!criada || !criada.id) {
            throw new Error(`Não foi possível localizar/cadastrar o CPF ${cpf} no PJe.`);
        }
        return criada;
    }

    async function _buscarOuCriarPJ(cnpjRaw) {
        const cnpj = String(cnpjRaw || '').replace(/\D/g, '');
        if (cnpj.length !== 14) throw new Error(`CNPJ inválido: "${cnpjRaw}" (esperados 14 dígitos)`);

        const rBusca = await _api('/pje-comum-api/api/pessoas/juridicas', { params: { cnpj } }).catch(() => null);
        let lista = _extrairListaPessoas(rBusca && rBusca.data);
        if (lista.length) return lista[0];

        // Se não existe na base local, consulta/insere via Receita Federal
        const rIns = await _api('/pje-comum-api/api/pessoas/juridicas', {
            method: 'POST',
            body: { cnpj, consulente: {} },
        });
        const criada = _extrairListaPessoas(rIns && rIns.data)[0];
        if (!criada || !criada.id) {
            throw new Error(`Não foi possível localizar/cadastrar o CNPJ ${cnpj} no PJe.`);
        }
        return criada;
    }

    async function incluirParteApi(idProc, { idPessoa, polo = 'passivo', idTipoParte = null, principal = true, usarEndereco = true }) {
        const pid = _idProc(idProc);
        let tipoId = idTipoParte;
        if (!tipoId) {
            if (polo === 'ativo') tipoId = 65; // RECLAMANTE
            else if (polo === 'passivo') tipoId = 66; // RECLAMADO
            else tipoId = await _obterIdTipoParteTerceiro('terceiro interessado', 10);
        }

        const idEndereco = usarEndereco ? await _obterPrimeiroIdEndereco(idPessoa) : null;
        const payload = {
            representados: [],
            polo,
            principal: Boolean(principal),
            idProcesso: pid,
            idTipoParte: Number(tipoId),
            idPessoa: Number(idPessoa),
            idEndereco: idEndereco || null,
            enderecoDesconhecido: !idEndereco,
        };

        const r = await _api(`/pje-comum-api/api/processos/id/${pid}/partes/`, {
            method: 'POST',
            body: payload,
        });
        return { ok: true, idEndereco, payload, data: r && r.data };
    }

    async function excluirOuInativarParteApi(idProc, parte, { forcarInativar = false } = {}) {
        const pid = _idProc(idProc);
        const idParte = Number(parte && parte.id);
        if (!idParte) throw new Error('idParte inválido');

        if (!forcarInativar) {
            try {
                await _api(`/pje-comum-api/api/processos/id/${pid}/partes/${idParte}`, { method: 'DELETE' });
                return { ok: true, modo: 'excluida', idParte };
            } catch (errDel) {
                // Se o PJe impedir DELETE (ex.: parte já tem expediente/ato), faz fallback automático para Inativar
                console.warn('[RetificarAutuacao] DELETE falhou, tentando inativar:', errDel && errDel.message);
            }
        }

        const payloadSit = {
            idProcesso: pid,
            idParte,
            situacao: 'I',
        };
        await _api(`/pje-comum-api/api/processos/id/${pid}/partes/situacao`, {
            method: 'PUT',
            body: payloadSit,
        });
        return { ok: true, modo: 'inativada', idParte };
    }

    async function listarPartesProcesso(idProc) {
        const pid = _idProc(idProc);
        const r = await _api(`/pje-comum-api/api/processos/id/${pid}/partes`);
        const d = (r && r.data && typeof r.data === 'object') ? r.data : {};
        return {
            ativo: Array.isArray(d.ATIVO) ? d.ATIVO : [],
            passivo: Array.isArray(d.PASSIVO) ? d.PASSIVO : [],
            outros: Array.isArray(d.OUTROS) ? d.OUTROS : (Array.isArray(d.TERCEIROS) ? d.TERCEIROS : []),
        };
    }

    // ── 4) Incluir União (INSS) como Terceiro Interessado ────────────────────
    async function incluirUniaoInss(idProcArg) {
        const pid = _idProc(idProcArg);
        const partes = await listarPartesProcesso(pid);
        const jaTem = [...partes.outros, ...partes.passivo, ...partes.ativo].some(p =>
            /uniao.*pgf|inss|procuradoria geral federal/i.test(_norm(p && p.nome))
        );
        if (jaTem) {
            _toast('ℹ️ União (PGF/INSS) já consta na autuação deste processo.', '#0284c7', 3500);
            return { ok: true, jaExistia: true };
        }

        let pessoa = null;
        try {
            const r1 = await _api('/pje-comum-api/api/pessoas/juridicas', { params: { nome: 'UNIÃO FEDERAL (PGF)' } });
            const l1 = _extrairListaPessoas(r1 && r1.data);
            pessoa = l1.find(x => /uniao federal \(pgf\)/i.test(_norm(x.nome))) || l1[0] || null;
        } catch (_) {}
        if (!pessoa) {
            try {
                const r2 = await _api('/pje-comum-api/api/pessoas/juridicas', { params: { cnpj: '05489410000161' } });
                pessoa = _extrairListaPessoas(r2 && r2.data)[0] || null;
            } catch (_) {}
        }
        const idPessoa = (pessoa && pessoa.id) ? Number(pessoa.id) : 2047368;
        const nomePessoa = (pessoa && pessoa.nome) || 'UNIÃO FEDERAL (PGF)';
        const idTipoTerc = await _obterIdTipoParteTerceiro('terceiro interessado', 10);

        const res = await incluirParteApi(pid, {
            idPessoa,
            polo: 'outros',
            idTipoParte: idTipoTerc,
            principal: true,
            usarEndereco: true,
        });
        _toast(`✅ ${nomePessoa} incluída como Terceiro Interessado!`, '#15803d', 4000);
        return { ok: true, idPessoa, nome: nomePessoa, ...res };
    }

    // ── 5) Incluir MPT como Terceiro Interessado ─────────────────────────────
    async function incluirMptTerceiro(idProcArg) {
        const pid = _idProc(idProcArg);
        const partes = await listarPartesProcesso(pid);
        const jaTem = [...partes.outros, ...partes.passivo, ...partes.ativo].some(p =>
            /ministerio publico do trabalho|\bmpt\b/i.test(_norm(p && p.nome))
        );
        if (jaTem) {
            _toast('ℹ️ MPT já consta na autuação deste processo.', '#0284c7', 3500);
            return { ok: true, jaExistia: true };
        }

        let pessoa = null;
        try {
            const r = await _api('/pje-comum-api/api/pessoas/juridicas', { params: { apenasMPT: 'true' } });
            pessoa = _extrairListaPessoas(r && r.data)[0] || null;
        } catch (_) {}
        const idPessoa = (pessoa && pessoa.id) ? Number(pessoa.id) : 2047369;
        const nomePessoa = (pessoa && pessoa.nome) || 'MINISTÉRIO PÚBLICO DO TRABALHO';
        const idTipoTerc = await _obterIdTipoParteTerceiro('terceiro interessado', 10);

        const res = await incluirParteApi(pid, {
            idPessoa,
            polo: 'outros',
            idTipoParte: idTipoTerc,
            principal: true,
            usarEndereco: true,
        });
        _toast(`✅ ${nomePessoa} incluído como Terceiro Interessado!`, '#15803d', 4000);
        return { ok: true, idPessoa, nome: nomePessoa, ...res };
    }

    // ── Helper de Modal Base ─────────────────────────────────────────────────
    function _criarModalBase(titulo) {
        const prev = document.getElementById(MODAL_ID);
        if (prev) prev.remove();

        const overlay = document.createElement('div');
        overlay.id = MODAL_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.58);' +
            'display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;';

        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:560px;max-width:95vw;max-height:88vh;background:#fff;border-radius:12px;' +
            'box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';

        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:12px 16px;background:#0f172a;color:#fff;display:flex;align-items:center;justify-content:space-between;';
        const tit = document.createElement('div');
        tit.textContent = titulo;
        tit.style.cssText = 'font:700 13.5px system-ui;';
        const btnX = document.createElement('button');
        btnX.type = 'button';
        btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;padding:2px 6px;';
        hdr.append(tit, btnX);

        const body = document.createElement('div');
        body.style.cssText = 'padding:14px 16px;overflow-y:auto;display:flex;flex-direction:column;gap:10px;';

        const ftr = document.createElement('div');
        ftr.style.cssText = 'padding:10px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;';

        function fechar() {
            document.removeEventListener('keydown', onEsc);
            overlay.remove();
        }
        function onEsc(e) { if (e.key === 'Escape') fechar(); }
        document.addEventListener('keydown', onEsc);
        btnX.onclick = fechar;
        overlay.addEventListener('click', e => { if (e.target === overlay) fechar(); });

        dlg.append(hdr, body, ftr);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
        return { overlay, dlg, body, ftr, fechar };
    }

    // ── 1) Modal Excluir Partes ──────────────────────────────────────────────
    async function abrirModalExcluirPartes(idProcArg) {
        const pid = _idProc(idProcArg);
        const partes = await listarPartesProcesso(pid);
        const { body, ftr, fechar } = _criarModalBase('🗑️ Retificar Autuação — Excluir / Inativar Partes');

        const grupos = [
            { titulo: 'Polo Ativo', cor: '#0284c7', itens: partes.ativo },
            { titulo: 'Polo Passivo', cor: '#b45309', itens: partes.passivo },
            { titulo: 'Terceiros / Outros', cor: '#7c3aed', itens: partes.outros },
        ];

        const selecionadas = new Map();
        const totalItens = grupos.reduce((acc, g) => acc + g.itens.length, 0);
        if (!totalItens) {
            body.innerHTML = '<div style="font:12.5px system-ui;color:#64748b;">Nenhuma parte encontrada neste processo.</div>';
        } else {
            for (const g of grupos) {
                if (!g.itens.length) continue;
                const secTit = document.createElement('div');
                secTit.textContent = `${g.titulo} (${g.itens.length})`;
                secTit.style.cssText = `font:700 11px system-ui;color:${g.cor};text-transform:uppercase;letter-spacing:.3px;margin-top:4px;`;
                body.appendChild(secTit);

                for (const p of g.itens) {
                    const row = document.createElement('label');
                    row.style.cssText = 'display:flex;align-items:center;gap:8px;padding:7px 9px;border:1px solid #e2e8f0;border-radius:7px;background:#f8fafc;cursor:pointer;';
                    const cb = document.createElement('input');
                    cb.type = 'checkbox';
                    cb.onchange = () => {
                        if (cb.checked) selecionadas.set(p.id, p);
                        else selecionadas.delete(p.id);
                    };
                    const info = document.createElement('div');
                    info.style.cssText = 'flex:1;min-width:0;';
                    const nm = document.createElement('div');
                    nm.textContent = p.nome || `Parte #${p.id}`;
                    nm.style.cssText = 'font:700 12px system-ui;color:#0f172a;';
                    const sub = document.createElement('div');
                    sub.textContent = `${p.tipo || g.titulo}${p.documento ? ' • ' + p.documento : ''} (id=${p.id})`;
                    sub.style.cssText = 'font:11px system-ui;color:#64748b;';
                    info.append(nm, sub);
                    row.append(cb, info);
                    body.appendChild(row);
                }
            }
        }

        const lblInat = document.createElement('label');
        lblInat.style.cssText = 'display:flex;align-items:center;gap:6px;font:600 11.5px system-ui;color:#334155;margin-top:4px;cursor:pointer;';
        const cbSoInativar = document.createElement('input');
        cbSoInativar.type = 'checkbox';
        lblInat.append(cbSoInativar, document.createTextNode('Apenas inativar (se desmarcado, tenta excluir e faz fallback para inativar)'));
        body.appendChild(lblInat);

        const logEl = document.createElement('div');
        logEl.style.cssText = 'font:11.5px ui-monospace,Consolas,monospace;color:#334155;display:none;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:6px;padding:7px 9px;max-height:130px;overflow-y:auto;';
        body.appendChild(logEl);

        const btnCanc = document.createElement('button');
        btnCanc.type = 'button';
        btnCanc.textContent = 'Fechar';
        btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
        btnCanc.onclick = fechar;

        const btnExec = document.createElement('button');
        btnExec.type = 'button';
        btnExec.textContent = '🗑️ Excluir selecionadas';
        btnExec.style.cssText = 'padding:7px 15px;border:none;border-radius:7px;background:#dc2626;color:#fff;font:700 12px system-ui;cursor:pointer;';
        btnExec.onclick = async () => {
            const lista = Array.from(selecionadas.values());
            if (!lista.length) {
                _toast('⚠️ Selecione pelo menos uma parte.', '#b45309', 2600);
                return;
            }
            btnExec.disabled = true;
            logEl.style.display = 'block';
            logEl.innerHTML = '';
            let okCount = 0;
            for (const p of lista) {
                try {
                    const r = await excluirOuInativarParteApi(pid, p, { forcarInativar: cbSoInativar.checked });
                    okCount++;
                    logEl.innerHTML += `<div style="color:#15803d;">✅ ${p.nome} — ${r.modo}</div>`;
                } catch (err) {
                    logEl.innerHTML += `<div style="color:#b91c1c;">❌ ${p.nome} — ${err && err.message ? err.message : String(err)}</div>`;
                }
            }
            btnExec.disabled = false;
            _toast(`🗑️ Concluído: ${okCount}/${lista.length} parte(s) removida(s)/inativada(s).`, okCount ? '#15803d' : '#b45309', 4200);
        };

        ftr.append(btnCanc, btnExec);
        return { ok: true, modal: MODAL_ID };
    }

    // ── 2 & 3) Modal Incluir PF ou PJ (documentos sequenciais) ───────────────
    function _abrirModalIncluirSequencial(idProcArg, tipoPessoa) {
        const pid = _idProc(idProcArg);
        const ehPF = tipoPessoa === 'PF';
        const docLabel = ehPF ? 'CPF' : 'CNPJ';
        const titulo = ehPF
            ? '👤 Retificar Autuação — Incluir Pessoa Física (CPFs sequenciais)'
            : '🏢 Retificar Autuação — Incluir Pessoa Jurídica (CNPJs sequenciais)';

        const { body, ftr, fechar } = _criarModalBase(titulo);

        const rowPolo = document.createElement('div');
        rowPolo.style.cssText = 'display:flex;align-items:center;gap:8px;';
        const lblPolo = document.createElement('label');
        lblPolo.textContent = 'Polo:';
        lblPolo.style.cssText = 'font:700 12px system-ui;color:#334155;';
        const selPolo = document.createElement('select');
        selPolo.style.cssText = 'flex:1;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;background:#fff;';
        [
            { v: 'passivo', l: 'Polo Passivo (Reclamado)' },
            { v: 'ativo', l: 'Polo Ativo (Reclamante)' },
            { v: 'outros', l: 'Terceiro Interessado' },
        ].forEach(op => {
            const o = document.createElement('option');
            o.value = op.v;
            o.textContent = op.l;
            selPolo.appendChild(o);
        });
        rowPolo.append(lblPolo, selPolo);

        const lblDocs = document.createElement('div');
        lblDocs.textContent = `Digite ou cole 1 ou vários ${docLabel}s (um por linha, ou separados por vírgula / ponto-e-vírgula):`;
        lblDocs.style.cssText = 'font:600 11.5px system-ui;color:#334155;';

        const ta = document.createElement('textarea');
        ta.id = 'pjeactions-retif-docs';
        ta.rows = 5;
        ta.placeholder = ehPF
            ? 'Ex.:\n123.456.789-00\n987.654.321-11'
            : 'Ex.:\n00.000.000/0001-91\n11.222.333/0001-81';
        ta.style.cssText = 'width:100%;box-sizing:border-box;padding:8px 10px;border:1.5px solid #cbd5e1;border-radius:7px;font:12.5px ui-monospace,Consolas,monospace;resize:vertical;';

        const lblEnd = document.createElement('label');
        lblEnd.style.cssText = 'display:flex;align-items:center;gap:6px;font:600 11.5px system-ui;color:#334155;cursor:pointer;';
        const cbEnd = document.createElement('input');
        cbEnd.type = 'checkbox';
        cbEnd.checked = true;
        lblEnd.append(cbEnd, document.createTextNode('Usar 1º endereço cadastrado (se não houver, marca Endereço Desconhecido)'));

        const logEl = document.createElement('div');
        logEl.style.cssText = 'font:11.5px ui-monospace,Consolas,monospace;color:#334155;display:none;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:6px;padding:7px 9px;max-height:150px;overflow-y:auto;';

        body.append(rowPolo, lblDocs, ta, lblEnd, logEl);

        const btnCanc = document.createElement('button');
        btnCanc.type = 'button';
        btnCanc.textContent = 'Fechar';
        btnCanc.style.cssText = 'padding:7px 14px;border:1px solid #cbd5e1;border-radius:7px;background:#fff;color:#334155;font:600 12px system-ui;cursor:pointer;';
        btnCanc.onclick = fechar;

        const btnExec = document.createElement('button');
        btnExec.type = 'button';
        btnExec.textContent = `➕ Incluir ${docLabel}(s) em sequência`;
        btnExec.style.cssText = 'padding:7px 15px;border:none;border-radius:7px;background:#1d4ed8;color:#fff;font:700 12px system-ui;cursor:pointer;';
        btnExec.onclick = async () => {
            const docs = ta.value.split(/[\n;,]+/).map(s => s.trim()).filter(Boolean);
            if (!docs.length) {
                _toast(`⚠️ Informe pelo menos um ${docLabel}.`, '#b45309', 2600);
                ta.focus();
                return;
            }
            btnExec.disabled = true;
            logEl.style.display = 'block';
            logEl.innerHTML = '';
            const polo = selPolo.value;
            let okCount = 0;

            for (const doc of docs) {
                try {
                    const pessoa = ehPF ? await _buscarOuCriarPF(doc) : await _buscarOuCriarPJ(doc);
                    await incluirParteApi(pid, {
                        idPessoa: pessoa.id,
                        polo,
                        principal: true,
                        usarEndereco: cbEnd.checked,
                    });
                    okCount++;
                    logEl.innerHTML += `<div style="color:#15803d;">✅ ${doc} — ${pessoa.nome || 'ID ' + pessoa.id} incluído (${polo})</div>`;
                } catch (err) {
                    logEl.innerHTML += `<div style="color:#b91c1c;">❌ ${doc} — ${err && err.message ? err.message : String(err)}</div>`;
                }
            }
            btnExec.disabled = false;
            _toast(`✅ Retificação concluída: ${okCount}/${docs.length} ${docLabel}(s) incluído(s).`, okCount ? '#15803d' : '#b45309', 4200);
        };

        ftr.append(btnCanc, btnExec);
        setTimeout(() => ta.focus(), 30);
        return { ok: true, modal: MODAL_ID };
    }

    function abrirModalIncluirPF(idProc) {
        return _abrirModalIncluirSequencial(idProc, 'PF');
    }

    function abrirModalIncluirPJ(idProc) {
        return _abrirModalIncluirSequencial(idProc, 'PJ');
    }

    window.PjeRetificarAutuacao = {
        abrirModalExcluirPartes,
        abrirModalIncluirPF,
        abrirModalIncluirPJ,
        incluirUniaoInss,
        incluirMptTerceiro,
        // APIs diretas para testes e uso programático
        listarPartesProcesso,
        incluirParteApi,
        excluirOuInativarParteApi,
    };
})();
