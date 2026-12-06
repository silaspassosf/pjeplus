"""Testes unitários do fluxo Prazo 100% API (4 etapas sequenciais)."""
import fluxos.prazo.loop_orquestrador as lo


class _FakeDriver:
    def __init__(self):
        self.current_url = ""


def test_loop_prazo_4_etapas_100_porcento_api(monkeypatch):
    """Fluxo Prazo completo via API: Vencidos→Análise, Análise não-livres→Cumprimento, Análise livres→Ag.Prazo/xs1, Cumprimento livres→xs1."""
    import Fix.variaveis as fv
    import pje_api.filtro_analise as fa

    eventos = []

    class _ClientFake:
        def listar_agrupamento_processos(self, id_agrup, *, fases=None, id_tarefa=None, **kw):
            eventos.append(("listar", id_agrup, list(fases) if fases else None, id_tarefa))
            if id_agrup == fa.ID_AGRUPAMENTO_PRAZOS_VENCIDOS:
                return [{"id": 10, "numeroProcesso": "0000010", "idTarefa": 511, "faseProcessual": "Execução"}]
            if id_agrup == fa.ID_AGRUPAMENTO_ANALISE:
                return [
                    {"id": 20, "numeroProcesso": "0000020", "idTarefa": 500, "faseProcessual": "Execução", "temComentario": True, "idOrgaoJulgador": 187},
                    {"id": 21, "numeroProcesso": "0000021", "idTarefa": 500, "faseProcessual": "Liquidação", "idOrgaoJulgador": 187},
                    {"id": 22, "numeroProcesso": "0000022", "idTarefa": 500, "faseProcessual": "Execução", "idOrgaoJulgador": 187},
                    {"id": 23, "numeroProcesso": "0000023", "idTarefa": 500, "faseProcessual": "Execução", "isPeticaoNaoApreciada": True, "idOrgaoJulgador": 187},
                    {"id": 24, "numeroProcesso": "0000024", "idTarefa": 500, "faseProcessual": "Execução", "dataPrazoFinal": "2026-11-27", "idOrgaoJulgador": 187},
                ]
            if id_agrup == fa.ID_AGRUPAMENTO_CUMPRIMENTO:
                return [
                    {"id": 30, "numeroProcesso": "0000030", "idTarefa": 491, "faseProcessual": "Execução", "idOrgaoJulgador": 187},
                    {"id": 31, "numeroProcesso": "0000031", "idTarefa": 491, "faseProcessual": "Conhecimento", "dataPrazoFinal": "2026-12-01", "idOrgaoJulgador": 187},
                ]
            return []

        def tipos_atividades_gigs_lote(self, ids, **kw):
            return {24: ["Prazo"]} if 24 in ids else {}

        def atividades_gigs(self, pid):
            if str(pid) == "24":
                return [{"id": 999, "observacao": "xs1"}]
            return []

        def transicoes_tarefa(self, pid, tid, **kw):
            return [{"nomeTransicaoDestino": "Aguardando prazo", "transicaoDisponivel": pid == 21}]

        def movimentar_tarefa_lote_api(self, pid, tid, destino, **kw):
            eventos.append(("movimentar", pid, tid, destino))
            return {"ok": True, "id_tarefa_destino": 500, "nome_tarefa_destino": destino}

        def criar_atividade_gigs_api(self, pid, obs, *, dias=-1, id_oj=None, **kw):
            eventos.append(("gigs", pid, dias, obs, id_oj))
            return {"ok": True, "id": 9000 + pid, "dataPrazo": "2026-11-27"}

    monkeypatch.setattr(fv, "cliente_para", lambda drv, grau=1: _ClientFake())
    monkeypatch.setattr(fa, "_buscar_ids_escaninho_nao_apreciados", lambda client, **kw: set())

    res = lo.loop_prazo(_FakeDriver())
    assert res.sucesso is True
    assert res.status == "OK"
    assert res.detalhes["prazos_vencidos"]["movidos"] == ["0000010"]
    assert res.detalhes["analise_nao_livres"]["movidos"] == ["0000020"]
    assert res.detalhes["analise_livres"]["movidos_aguardando_prazo"] == ["0000021"]
    assert res.detalhes["analise_livres"]["gigs_xs1_criadas"] == ["0000022"]
    assert res.detalhes["cumprimento_providencias"]["gigs_xs1_criadas"] == ["0000030"]
    assert all(ev[1] not in (23, 24) for ev in eventos if ev[0] in ("movimentar", "gigs"))
    assert ("movimentar", 10, 511, "Análise") in eventos
    assert ("movimentar", 20, 500, "Cumprimento de providências") in eventos
    assert ("movimentar", 21, 500, "Aguardando prazo") in eventos
    assert ("gigs", 22, -1, "xs1", 187) in eventos
    assert ("gigs", 30, -1, "xs1", 187) in eventos


def test_loop_prazo_retorna_erro_quando_cliente_falha(monkeypatch):
    """Falha ao obter cliente/API retorna ResultadoExecucao com sucesso=False."""
    import Fix.variaveis as fv

    monkeypatch.setattr(fv, "cliente_para", lambda drv, grau=1: (_ for _ in ()).throw(RuntimeError("sessao expirada")))

    res = lo.loop_prazo(_FakeDriver())
    assert res.sucesso is False
    assert res.status == "ERRO"
    assert "sessao expirada" in (res.erro or "")


def test_movimentar_processos_api_fallback_transicao_direta(monkeypatch):
    """Se movimentar_tarefa_lote_api falhar (não bloqueado), cai para transitar_tarefa_processo."""
    import pje_api.paralelo as ap

    monkeypatch.setattr(ap, "executar_lote_api", lambda client, procs, fn, max_workers=4: [fn(client, p) for p in procs])

    chamadas = []

    class _ClientFallback:
        def movimentar_tarefa_lote_api(self, pid, tid, destino):
            return {"ok": False, "status": 500, "error": "erro lote"}

        def transitar_tarefa_processo(self, pid, tid, destino, verificar_bloqueio=True):
            chamadas.append((pid, tid, destino, verificar_bloqueio))
            return {"ok": True, "id_tarefa_destino": 500, "nome_tarefa_destino": destino}

    res = lo._movimentar_processos_api(
        _ClientFallback(),
        [{"id": 55, "idTarefa": 511, "numeroProcesso": "0000055"}],
        "Análise",
    )
    assert res["movidos"] == ["0000055"]
    assert res["falhas"] == []
    assert chamadas == [(55, 511, "Análise", True)]
