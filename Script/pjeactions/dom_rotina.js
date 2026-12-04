'use strict';
// Script/pjeactions/dom_rotina.js — Rotina própria "Domicílio Eletrônico (DOM)" no Robô PJe (PJeActions).
// Migração de bianca/dom_engine.py (pw.py/x.py fluxo "Domicilio_Eletronico") para 100% API REST.
//
// Camadas:
//   • Regras puras .......... Script/pjeactions/dom_regras.js  (window.PjeDomRegras.decidir)
//   • Camada API ............ Script/pjeactions/api_engine.js  (PjeActionsApi.listarExpedientesProcesso, listarPostits,
//                             criarPostit, removerEtiquetasPorNome, buscarProcessosConhecimentoComChips, ...)
//   • Execução/lote/UI ...... este arquivo (window.PjeDom) + card "Domicílio Eletrônico" no dock/Robô
//
// Modos:
//   executar(idProc)          — coleta fatos via API, decide (PjeDomRegras.decidir) e executa os passos.
//   executar(idProc,{simular})— só devolve o plano (nada é gravado).
//   executarLote()            — varre Conhecimento + chips DOM (274/275/302) e processa cada um, com cache do dia.

(function () {
    const CFG_KEY = 'pjeactions_dom_cfg_v1';
    const PROG_KEY = 'pjeactions_dom_progresso_v1';
    const MODAL_CONFIG_ID = 'pjeactions-dom-config-modal';

    const REG = () => window.PjeDomRegras;

    // Chaves de PEC AR → configuração nativa de PjeActionsApi.executarAcao('comunicacao', …).
    // Modelos idênticos aos botões ord-AR / sum-AR / ord-ARV / sum-ARV (config_default.js) e aos wrappers
    // pec_arord / pec_arsum / pec_arordv / pec_arsumv (atos/wrappers_pec.py). Nome com "-AR"/modelo "ar…" força Correios.
    const CFG_PEC_AR = {
        pec_arord: { acaoTipo: 'comunicacao', nm_botao: 'ord-AR', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'Ar-ord', salvar: 'nao' },
        pec_arsum: { acaoTipo: 'comunicacao', nm_botao: 'sum-AR', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'Ar-Sum', salvar: 'nao' },
        pec_arordv: { acaoTipo: 'comunicacao', nm_botao: 'ord-ARV', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'arvord', salvar: 'nao' },
        pec_arsumv: { acaoTipo: 'comunicacao', nm_botao: 'sum-ARV', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'arvsum', salvar: 'nao' },
    };

    function _norm(s) {
        return REG().norm(s);
    }

    function _toast(msg, cor = '#0f172a', ms = 4800) {
        if (window.PjeActionsUI && typeof window.PjeActionsUI.mostrarToast === 'function') {
            window.PjeActionsUI.mostrarToast(msg, cor, ms);
        } else {
            console.log('[PjeDom]', msg);
        }
    }

    const _sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── Configuração persistida (regras editáveis) ──────────────────────────
    function carregarCfg() {
        let extra = null;
        try {
            const raw = localStorage.getItem(CFG_KEY);
            extra = raw ? JSON.parse(raw) : null;
        } catch (_) {}
        return REG().mesclarCfg(REG().CFG_PADRAO, extra);
    }

    function salvarCfg(cfg) {
        try { localStorage.setItem(CFG_KEY, JSON.stringify(cfg || {})); } catch (e) {
            console.warn('[PjeDom] falha ao salvar cfg:', e);
        }
    }

    function resetarCfg() {
        try { localStorage.removeItem(CFG_KEY); } catch (_) {}
        return carregarCfg();
    }

    // ── Coleta de fatos (somente leitura, via API) ──────────────────────────
    async function coletarFatos(idProc, cfg) {
        const api = window.PjeActionsApi;
        const R = REG();

        const [timeline, expedientes, partes, procRes, dataAud, postits] = await Promise.all([
            api.getTimelineCacheada(idProc, { forcar: true }).catch(() => []),
            api.listarExpedientesProcesso(idProc).catch(() => []),
            api.listarPartesProcesso(idProc).catch(() => ({})),
            api.pjeFetch(`/pje-comum-api/api/processos/id/${idProc}`).catch(() => ({ data: {} })),
            api.proximaAudienciaIso(idProc).catch(() => null),
            api.listarPostits(idProc).catch(() => []),
        ]);

        const proc = (procRes && procRes.data) || {};
        const tipoProcesso = String((proc.classeJudicial && (proc.classeJudicial.sigla || proc.classeJudicial.descricao)) || proc.siglaClasse || 'ATOrd');

        const temAta = R.temAtaAudiencia(timeline);
        const { pjdp, comAdvogado } = R.classificarPassivo(partes);
        const porParte = R.candidatosPorParte(expedientes, { pjdp, comAdvogado });

        // Documentos dos expedientes candidatos (para pontuar e obter idUnicoDocumento)
        const docs = new Map();
        const idsDoc = new Set();
        for (const lista of porParte.values()) for (const e of lista) if (e.idDocumento) idsDoc.add(e.idDocumento);
        await Promise.all([...idsDoc].map(async id => docs.set(id, await api.documentoPorId(idProc, id))));
        const alvos = R.montarAlvos(porParte, docs);

        return {
            idProc,
            temAta,
            alvos,
            pjdp,
            comAdvogado,
            lembreteExiste: Boolean(R.acharLembreteDom(postits, cfg)),
            tipoProcesso,
            diaSemana: R.diaSemanaPython(dataAud),
            dataAudiencia: dataAud,
        };
    }

    // ── Execução dos passos decididos pelas regras ──────────────────────────
    async function _executarPec(idProc, passo, fatos, cfg) {
        const base = CFG_PEC_AR[passo.chave];
        if (!base) throw new Error(`PEC AR desconhecida: ${passo.chave}`);
        const cfgPec = Object.assign({}, base);
        if (cfg.pecDestinatarios === 'alvos') {
            const nomes = new Set((fatos.alvos || []).map(a => _norm(a.empresa)));
            const dests = await window.PjeActionsApi.listarDestinatariosProcesso(idProc);
            const sel = dests.filter(d => nomes.has(_norm(d.nome)));
            if (!sel.length) throw new Error('Nenhum destinatário do polo passivo casa com as partes-alvo DOM');
            cfgPec._destinatariosPreSelecionados = sel.map(dest => ({ dest, qtd: 1, meio: 'C' }));
        } else {
            cfgPec.comandosEspeciais = '[ativo:não;passivo:sim;terceiros:não;assinar:não;]';
        }
        return window.PjeActionsApi.executarAcao('comunicacao', cfgPec, idProc);
    }

    async function _executarPasso(idProc, passo, fatos, cfg) {
        const api = window.PjeActionsApi;
        if (passo.tipo === 'chips') {
            const r = await api.removerEtiquetasPorNome(idProc, passo.nomes);
            return { tipo: 'chips', removidas: r.removidas, falhas: r.falhas };
        }
        if (passo.tipo === 'comentario') {
            await api.criarComentarioGigs(idProc, passo.texto, 0);
            return { tipo: 'comentario', texto: passo.texto };
        }
        if (passo.tipo === 'lembrete') {
            await api.criarPostit(idProc, passo.titulo, passo.texto);
            return { tipo: 'lembrete', titulo: passo.titulo, texto: passo.texto };
        }
        if (passo.tipo === 'pec') {
            await _executarPec(idProc, passo, fatos, cfg);
            return { tipo: 'pec', chave: passo.chave, dia: passo.diaDesc };
        }
        throw new Error(`Passo DOM desconhecido: ${passo.tipo}`);
    }

    // exigirChip: só age se o processo tem algum chip DOM (uso automático ao abrir processo).
    async function executar(idProc, { simular = false, exigirChip = false } = {}) {
        const api = window.PjeActionsApi;
        const pid = idProc || (api && api.getIdProcesso && api.getIdProcesso());
        if (!pid) return { ok: false, erro: 'Processo não detectado' };
        const cfg = carregarCfg();

        if (exigirChip) {
            const ets = await api.listarEtiquetasProcesso(pid).catch(() => []);
            const ids = new Set(cfg.chipsLote.map(Number));
            const temChip = ets.some(e => ids.has(Number(e && (e.id || e.idEtiqueta || (e.etiqueta && e.etiqueta.id)))));
            if (!temChip) return { ok: true, executada: false, motivo: 'sem_chip_dom' };
            const fase = await api.getFaseProcesso(pid);
            if (fase !== 'conhecimento' && fase !== 'todas') return { ok: true, executada: false, motivo: `fase_${fase}` };
        }

        const fatos = await coletarFatos(pid, cfg);
        const plano = REG().decidir(fatos, cfg);
        const resultado = { ok: true, executada: false, simulado: Boolean(simular), idProc: pid, fluxo: plano.fluxo, motivo: plano.motivo, plano: plano.passos, fatos, acoes: [] };
        if (simular || !plano.passos.length) {
            resultado.resumo = `[DOM ${plano.fluxo}] ${plano.motivo}${simular ? ' (simulação)' : ''}`;
            return resultado;
        }

        for (const passo of plano.passos) {
            try {
                resultado.acoes.push(await _executarPasso(pid, passo, fatos, cfg));
            } catch (err) {
                resultado.ok = false;
                resultado.erro = `${passo.tipo}: ${err && err.message ? err.message : err}`;
                resultado.acoes.push({ tipo: passo.tipo, erro: resultado.erro });
                break;
            }
        }
        resultado.executada = resultado.acoes.some(a => !a.erro);
        try { api.invalidarCacheTimeline(pid); } catch (_) {}
        try { await api.atualizarDomParcial(['gigsComentarios', 'cabecalho'], pid); } catch (_) {}
        resultado.resumo = `[DOM ${plano.fluxo}] ${plano.motivo} → ${resultado.acoes.map(a => a.tipo + (a.erro ? '✗' : '✓')).join(' → ')}`;
        return resultado;
    }

    // ── Lote (equivale a run_dom_api) com cache do dia ──────────────────────
    function _hoje() {
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }

    function _lerProg() {
        try {
            const p = JSON.parse(localStorage.getItem(PROG_KEY) || 'null');
            return p && p.data === _hoje() ? p : null;
        } catch (_) { return null; }
    }

    function _gravarProg(p) {
        try { localStorage.setItem(PROG_KEY, JSON.stringify(p)); } catch (_) {}
    }

    function limparProgresso() {
        try { localStorage.removeItem(PROG_KEY); } catch (_) {}
    }

    async function executarLote({ simular = false, limite = 0, reusarCache = true, onProgresso = null } = {}) {
        const api = window.PjeActionsApi;
        const cfg = carregarCfg();
        let prog = reusarCache ? _lerProg() : null;
        if (!prog) {
            _toast('⏳ [DOM] Buscando processos (Conhecimento + chips DOM)...', '#1d4ed8', 3000);
            const lista = await api.buscarProcessosConhecimentoComChips(cfg.chipsLote);
            prog = {
                data: _hoje(),
                pendentes: lista.map(p => ({ id: String(p.id), numero: p.numeroProcesso || p.numero || String(p.id) })),
                ok: [], erro: [],
            };
            _gravarProg(prog);
        }
        const feitos = new Set([...prog.ok, ...prog.erro]);
        let fila = prog.pendentes.filter(p => !feitos.has(p.id) && !feitos.has(p.numero));
        if (limite > 0) fila = fila.slice(0, limite);

        const saida = { ok: true, total: fila.length, processados: 0, erros: 0, ignorados: 0, itens: [] };
        for (let i = 0; i < fila.length; i++) {
            const p = fila[i];
            if (typeof onProgresso === 'function') onProgresso({ i: i + 1, total: fila.length, proc: p });
            let r;
            try {
                r = await executar(p.id, { simular });
            } catch (err) {
                r = { ok: false, erro: String(err && err.message ? err.message : err) };
            }
            saida.itens.push({ id: p.id, numero: p.numero, fluxo: r.fluxo, ok: r.ok, resumo: r.resumo || r.erro });
            if (r.ok === false) saida.erros++;
            else if (!r.executada) saida.ignorados++;
            else saida.processados++;
            if (!simular) {
                (r.ok === false ? prog.erro : prog.ok).push(p.id);
                _gravarProg(prog);
            }
            await _sleep(1250);
        }
        saida.ok = saida.erros === 0;
        saida.resumo = `DOM lote: ${saida.processados} processado(s), ${saida.ignorados} sem ação, ${saida.erros} erro(s) de ${saida.total}${simular ? ' (simulação)' : ''}`;
        _toast(`📮 ${saida.resumo}`, saida.ok ? '#15803d' : '#b45309', 7000);
        return saida;
    }

    // ── Modal de configuração das regras ────────────────────────────────────
    function abrirModalConfig(onChanged) {
        const prev = document.getElementById(MODAL_CONFIG_ID);
        if (prev) prev.remove();
        const cfg = carregarCfg();

        const overlay = document.createElement('div');
        overlay.id = MODAL_CONFIG_ID;
        overlay.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:rgba(15,23,42,.58);display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,sans-serif;';
        const dlg = document.createElement('div');
        dlg.style.cssText = 'width:640px;max-width:96vw;max-height:92vh;background:#fff;border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.42);display:flex;flex-direction:column;overflow:hidden;color:#0f172a;';
        const hdr = document.createElement('div');
        hdr.style.cssText = 'padding:12px 16px;background:#0f172a;color:#fff;font:700 13.5px system-ui;display:flex;justify-content:space-between;';
        hdr.innerHTML = '<span>📮 Rotina Domicílio Eletrônico — Regras</span>';
        const btnX = document.createElement('button');
        btnX.type = 'button'; btnX.textContent = '✕';
        btnX.style.cssText = 'background:transparent;border:none;color:#cbd5e1;font-size:16px;cursor:pointer;';
        hdr.appendChild(btnX);

        const corpo = document.createElement('div');
        corpo.style.cssText = 'padding:12px 16px;overflow-y:auto;display:flex;flex-direction:column;gap:9px;font:12px system-ui;';

        const campos = {};
        const mk = (rotulo, el, dica) => {
            const w = document.createElement('label');
            w.style.cssText = 'display:flex;flex-direction:column;gap:3px;';
            const t = document.createElement('span');
            t.textContent = rotulo; t.style.cssText = 'font:700 11px system-ui;color:#334155;';
            w.append(t, el);
            if (dica) { const d = document.createElement('span'); d.textContent = dica; d.style.cssText = 'font:10.5px system-ui;color:#64748b;'; w.appendChild(d); }
            corpo.appendChild(w);
            return el;
        };
        const inp = (v) => { const e = document.createElement('input'); e.type = 'text'; e.value = v; e.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font:12px system-ui;'; return e; };
        const area = (v) => { const e = document.createElement('textarea'); e.rows = 3; e.value = v; e.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font:12px system-ui;'; return e; };
        const sel = (v, opts) => { const e = document.createElement('select'); opts.forEach(([val, lbl]) => { const o = document.createElement('option'); o.value = val; o.textContent = lbl; e.appendChild(o); }); e.value = v; e.style.cssText = 'padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font:12px system-ui;'; return e; };
        const chk = (rotulo, v) => {
            const w = document.createElement('label');
            w.style.cssText = 'display:flex;align-items:center;gap:6px;font:12px system-ui;';
            const c = document.createElement('input'); c.type = 'checkbox'; c.checked = Boolean(v);
            w.append(c, document.createTextNode(rotulo)); corpo.appendChild(w); return c;
        };
        const sec = (txt) => { const s = document.createElement('div'); s.textContent = txt; s.style.cssText = 'font:700 10.5px system-ui;color:#64748b;text-transform:uppercase;letter-spacing:.4px;margin-top:6px;'; corpo.appendChild(s); };

        sec('d0 — Ata de audiência na timeline');
        campos.acaoAta = mk('Ação', sel(cfg.acaoAta, [['ignorar', 'Ignorar processo (padrão)'], ['remover_chips', 'Remover chips DOM (bucket1)']]));
        sec('Chips DOM');
        campos.chipsLote = mk('IDs de chip do lote (vírgula)', inp(cfg.chipsLote.join(', ')));
        campos.chipsB2 = mk('Chips removidos antes de comentário/lembrete (um por linha)', area(cfg.chipsRemoverB2.join('\n')));
        campos.chipsB1 = mk('Chips removidos no bucket1 (um por linha)', area(cfg.chipsRemoverB1.join('\n')));
        sec('d3 — Citar (sem lembrete): etapas');
        campos.d3chips = chk('Remover chips', cfg.fluxos.d3_citar.chips);
        campos.d3com = chk('Comentário GIGS', cfg.fluxos.d3_citar.comentario);
        campos.d3lem = chk('Lembrete DomElet', cfg.fluxos.d3_citar.lembrete);
        campos.d3pec = chk('PEC AR (correios)', cfg.fluxos.d3_citar.pec);
        campos.pecDest = mk('Destinatários da PEC AR', sel(cfg.pecDestinatarios, [['passivo', 'Todo o polo passivo (paridade pec_arord)'], ['alvos', 'Apenas partes-alvo DOM']]));
        sec('d2 — Lembrete já existente: etapas');
        campos.d2chips = chk('Remover chips', cfg.fluxos.d2_lembrete.chips);
        campos.d2com = chk('Comentário GIGS', cfg.fluxos.d2_lembrete.comentario);
        sec('Textos');
        campos.comPadrao = mk('Comentário GIGS', inp(cfg.comentario.padrao));
        campos.comPjdp = mk('Comentário GIGS (com PJDP detectado)', inp(cfg.comentario.comPjdp));
        campos.lemTitulo = mk('Título do lembrete', inp(cfg.lembrete.titulo));
        campos.lemCab = mk('Cabeçalho do conteúdo do lembrete', inp(cfg.lembrete.cabecalho));
        campos.diasV = mk('Dias com modelo “V” (0=seg … 6=dom, vírgula)', inp(cfg.diasModeloV.join(', ')));

        const rodape = document.createElement('div');
        rodape.style.cssText = 'padding:10px 16px;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;background:#f8fafc;';
        const mkBtn = (txt, bg, fg, fn) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = txt; b.style.cssText = `padding:6px 12px;border:1px solid #cbd5e1;border-radius:6px;background:${bg};color:${fg};font:600 12px system-ui;cursor:pointer;`; b.onclick = fn; return b; };
        const fechar = () => overlay.remove();
        const linhas = v => v.split('\n').map(s => s.trim()).filter(Boolean);
        const nums = v => v.split(/[;,\s]+/).map(Number).filter(n => Number.isFinite(n));
        const bSalvar = mkBtn('Salvar', '#15803d', '#fff', () => {
            const nova = {
                acaoAta: campos.acaoAta.value,
                chipsLote: nums(campos.chipsLote.value),
                chipsRemoverB2: linhas(campos.chipsB2.value),
                chipsRemoverB1: linhas(campos.chipsB1.value),
                pecDestinatarios: campos.pecDest.value,
                comentario: { padrao: campos.comPadrao.value.trim(), comPjdp: campos.comPjdp.value.trim() },
                lembrete: { titulo: campos.lemTitulo.value.trim(), cabecalho: campos.lemCab.value },
                diasModeloV: nums(campos.diasV.value),
                fluxos: {
                    d3_citar: { chips: campos.d3chips.checked, comentario: campos.d3com.checked, lembrete: campos.d3lem.checked, pec: campos.d3pec.checked },
                    d2_lembrete: { chips: campos.d2chips.checked, comentario: campos.d2com.checked },
                },
            };
            salvarCfg(nova);
            _toast('✅ Regras do DOM salvas.', '#15803d', 2500);
            fechar();
            if (typeof onChanged === 'function') onChanged();
        });
        const bReset = mkBtn('↺ Restaurar padrão', '#fff', '#334155', () => { resetarCfg(); fechar(); if (typeof onChanged === 'function') onChanged(); });
        const bCancel = mkBtn('Cancelar', '#fff', '#334155', fechar);
        rodape.append(bReset, bCancel, bSalvar);
        btnX.onclick = fechar;
        overlay.addEventListener('click', ev => { if (ev.target === overlay) fechar(); });
        dlg.append(hdr, corpo, rodape);
        overlay.appendChild(dlg);
        document.body.appendChild(overlay);
    }

    // ── Registro no Robô PJe ────────────────────────────────────────────────
    function _registrarNoRobo() {
        if (!window.PjeRobo || typeof window.PjeRobo.registrarRotina !== 'function') return;
        window.PjeRobo.registrarRotina('dom_domicilio', {
            nome: 'Domicílio Eletrônico (DOM — API)',
            descricao: 'Parâmetro vazio/"auto": coleta expedientes/partes/lembretes via API, decide pelas regras (d0_ata, d1_sem_alvo, d2_lembrete, d3_citar) e executa chips + comentário + lembrete DomElet + PEC AR. "simular": só mostra o plano. Nome de fluxo (ex.: d3_citar): apenas testa se o processo cai naquele fluxo.',
            fn: async (ctx) => {
                const param = _norm(ctx.parametro || '');
                if (!param || param === 'auto') {
                    const r = await executar(ctx.idProc);
                    return { casou: Boolean(r.executada), resumo: r.resumo || r.erro || '', dados: r };
                }
                const r = await executar(ctx.idProc, { simular: true });
                if (param === 'simular') return { casou: true, resumo: r.resumo, dados: r };
                const alvos = param.split(/[;|,]/).map(_norm).filter(Boolean);
                const casou = alvos.includes(_norm(r.fluxo));
                return { casou, resumo: `${r.resumo} [filtro=${param} → ${casou ? 'CASOU' : 'não'}]`, dados: r };
            },
        });
    }

    _registrarNoRobo();

    window.PjeDom = {
        executar,
        executarLote,
        coletarFatos,
        carregarCfg,
        salvarCfg,
        resetarCfg,
        abrirModalConfig,
        limparProgresso,
        CFG_PEC_AR,
        Regras: window.PjeDomRegras,
    };
})();
