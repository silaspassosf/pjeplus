"""Testes unitários do motor geral parametrizável Fix/motor_fluxo.py."""

from unittest.mock import MagicMock, patch

from Fix.motor_fluxo import (
    FluxoSpec,
    eh_erro_critico_driver,
    executar_fluxo_lote,
    extrair_id_numero,
)
from utilitarios_processamento import resultado_falha, resultado_ok


def test_extrair_id_numero_formatos_heterogeneos():
    assert extrair_id_numero({"processo": {"id": 10, "numero": "0001"}}) == (10, "0001")
    assert extrair_id_numero({"idProcesso": 22, "numeroProcesso": "0002"}) == (22, "0002")
    assert extrair_id_numero({"id": 33, "numero": "0003"}) == (33, "0003")


def test_eh_erro_critico_driver():
    assert eh_erro_critico_driver(RuntimeError("Target closed: page has been closed")) is True
    assert eh_erro_critico_driver(RuntimeError("RESTART_PEC: sessao"), extras=("RESTART_PEC",)) is True
    assert eh_erro_critico_driver(ValueError("campo vazio")) is False


def test_executar_fluxo_lote_skip_sucesso_falha_e_persistencia():
    driver = MagicMock()
    executados = []
    persistidos = []

    itens = [
        {"id": 1, "numero": "P1", "chave": "P1"},
        {"id": 2, "numero": "P2", "chave": "P2"},
        {"id": 3, "numero": "P3", "chave": "P3"},
    ]

    def _exec(_drv, item):
        executados.append(item["numero"])
        return item["numero"] != "P3"

    spec = FluxoSpec(
        nome="teste",
        executar=_exec,
        should_skip=lambda it: it["numero"] == "P1",
        open_item_fn=lambda _d, _it: resultado_ok(),
        persist_result=lambda it, res: persistidos.append((it["numero"], res["ok"])),
        fechar_abas_ao_final=False,
    )

    out = executar_fluxo_lote(driver, itens, spec)
    assert out["total"] == 3
    assert out["pulados"] == 1
    assert out["processados"] == 1
    assert out["erro"] == 1
    assert out["sucesso"] is False
    assert executados == ["P2", "P3"]
    assert persistidos == [("P2", True), ("P3", False)]


def test_executar_fluxo_lote_para_em_erro_critico():
    driver = MagicMock()
    vistos = []

    class _SessaoExpirada(Exception):
        pass

    def _exec(_drv, item):
        vistos.append(item["numero"])
        if item["numero"] == "P1":
            raise _SessaoExpirada("401")
        return True

    spec = FluxoSpec(
        nome="teste_crit",
        executar=_exec,
        should_skip=lambda _it: False,
        open_item_fn=lambda _d, _it: resultado_ok(),
        persist_result=lambda _it, _res: None,
        on_critical_exception=lambda exc: isinstance(exc, _SessaoExpirada),
        fechar_abas_ao_final=False,
    )

    itens = [{"id": 1, "numero": "P1"}, {"id": 2, "numero": "P2"}]
    out = executar_fluxo_lote(driver, itens, spec)
    assert out["critical_stop"] is True
    assert vistos == ["P1"]


def test_executar_fluxo_lote_usa_abrir_detalhe_padrao():
    driver = MagicMock()
    abertos = []

    def _fake_abrir(_drv, url, **_kw):
        abertos.append(url)
        return resultado_ok()

    spec = FluxoSpec(
        nome="p2b_sim",
        executar=lambda _d, _it: True,
        should_skip=lambda _it: False,
        persist_result=lambda _it, _res: None,
        fechar_abas_ao_final=False,
    )

    with patch("Fix.motor_fluxo.abrir_detalhe_processo", side_effect=_fake_abrir):
        out = executar_fluxo_lote(driver, [{"id": 999, "numero": "CNJ-999"}], spec)

    assert out["sucesso"] is True
    assert out["processados"] == 1
    assert abertos == ["https://pje.trt2.jus.br/pjekz/processo/999/detalhe"]


def test_abrir_detalhe_acesso_negado_retorna_critical():
    from Fix.motor_fluxo import abrir_detalhe_processo

    driver = MagicMock()
    driver.current_url = "https://pje.trt2.jus.br/pjekz/acesso-negado"

    with patch("Fix.abas.validar_conexao_driver", return_value=True), \
         patch("Fix.core.aguardar_renderizacao_nativa", return_value=False), \
         patch("Fix.motor_fluxo._fechar_abas_seguro"):
        res = abrir_detalhe_processo(
            driver,
            "https://pje.trt2.jus.br/pjekz/processo/123/detalhe",
            usar_garantir_carregamento=False,
            validar_url_invalida=lambda d: "acesso-negado" in (d.current_url or ""),
        )

    assert res["ok"] is False
    assert res["erro"] == "acesso_negado_sessao"
    assert (res.get("dados") or {}).get("critical") is True


def test_session_from_cookies_file_carrega_xsrf_e_host(tmp_path):
    import json
    from pje_api.session import session_from_cookies_file

    arq = tmp_path / "cookies_sessao_teste.json"
    arq.write_text(
        json.dumps(
            {
                "url_base": "https://pje.trt2.jus.br/pjekz/gigs/meu-painel",
                "cookies": [
                    {"name": "Xsrf-Token", "value": "abc%2B123%3D%3D", "domain": "pje.trt2.jus.br"},
                    {"name": "access_token", "value": "jwt-fake", "domain": "pje.trt2.jus.br"},
                ],
            }
        ),
        encoding="utf-8",
    )

    sess, host = session_from_cookies_file(pasta=str(tmp_path), grau=2, max_idade_horas=24.0)
    assert host == "pje.trt2.jus.br"
    assert sess.headers["X-XSRF-TOKEN"] == "abc+123=="
    assert sess.headers["X-Grau-Instancia"] == "2"
    assert sess.cookies.get("access_token") == "jwt-fake"


def test_cliente_para_reutiliza_pje_api_client_sem_driver():
    import requests
    from Fix.variaveis import PjeApiClient, cliente_para

    client = PjeApiClient(requests.Session(), "pje.trt2.jus.br")
    assert cliente_para(client) is client


def test_api_fluxos_criar_client_aceita_pje_api_client_sem_session_from_driver():
    import requests
    from Fix.variaveis import PjeApiClient
    from atos.api_fluxos import _criar_client

    client = PjeApiClient(requests.Session(), "pje.trt2.jus.br")
    with patch("Fix.variaveis.session_from_driver", side_effect=AssertionError("nao deveria chamar session_from_driver")):
        cli_out, host_out = _criar_client(client)

    assert cli_out is client
    assert host_out == "pje.trt2.jus.br"


def test_fluxo_spec_modo_api_only_nao_abre_browser():
    from Fix.motor_fluxo import FluxoSpec, executar_fluxo_lote
    from core.context import ExecutionContext

    ctx = ExecutionContext(api=object())
    processados = []
    spec = FluxoSpec(
        nome="TesteApiOnly",
        modo="api_only",
        executar=lambda c, item: (processados.append(item["id"]), True)[1],
    )

    with patch("Fix.motor_fluxo.abrir_detalhe_processo", side_effect=AssertionError("nao deveria abrir browser")), \
         patch("Fix.motor_fluxo._fechar_abas_seguro", side_effect=AssertionError("nao deveria mexer em abas")):
        out = executar_fluxo_lote(ctx, [{"id": 10, "numero": "CNJ-10"}], spec)

    assert out["sucesso"] is True
    assert processados == [10]


def test_fluxo_spec_modo_api_lazy_dom_abre_driver_apenas_em_precisa_browser():
    from Fix.motor_fluxo import FluxoSpec, executar_fluxo_lote
    from core.context import ExecutionContext, PrecisaBrowserError

    fake_driver = MagicMock()
    chamadas_factory = []
    ctx = ExecutionContext(
        api=object(),
        driver_factory=lambda: (chamadas_factory.append(1), fake_driver)[1],
    )

    def _exec(alvo, item):
        if item["id"] == 1:
            return True
        if isinstance(alvo, ExecutionContext):
            raise PrecisaBrowserError("fallback dom")
        return alvo is fake_driver

    spec = FluxoSpec(nome="TesteLazy", modo="api_lazy_dom", executar=_exec)

    with patch("Fix.motor_fluxo.abrir_detalhe_processo", return_value={"ok": True}) as mock_abrir, \
         patch("Fix.motor_fluxo._fechar_abas_seguro"):
        out = executar_fluxo_lote(ctx, [{"id": 1, "numero": "A"}, {"id": 2, "numero": "B"}], spec)

    assert out["sucesso"] is True
    assert out["processados"] == 2
    assert chamadas_factory == [1]
    mock_abrir.assert_called_once()


def test_fluxos_registry_resolve_chave_e_slug():
    from fluxos.registry import listar_fluxos, resolver_fluxo

    assert len(listar_fluxos()) >= 12
    assert resolver_fluxo("D").slug == "p2b"
    assert resolver_fluxo("p2b").chave == "D"
    assert resolver_fluxo("prazo").modo == "api_only"
    assert resolver_fluxo("domicilio").chave == "H"
    assert resolver_fluxo("triagem").chave == "F"
