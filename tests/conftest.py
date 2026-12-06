"""tests/conftest.py — Markers de execução (live_api / live_dom) e fixture HTTP pura sem browser."""

import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "live_api: testes contra a API real do PJe usando sessão HTTP pura (cookies/BiDi :9222, sem browser)",
    )
    config.addinivalue_line(
        "markers",
        "live_dom: testes contra a Quarentena DOM em Firefox headless Playwright",
    )


@pytest.fixture(scope="session")
def pje_client_live():
    """Fornece `PjeApiClient` autenticado sem subir browser; pula o teste se sessão expirada/ausente."""
    from pje_api.session import obter_cliente_http_puro

    try:
        return obter_cliente_http_puro(permitir_renovar_headless=False, validar=True)
    except Exception as exc:
        pytest.skip(f"Sessão HTTP do PJe indisponível para live_api: {exc}")
