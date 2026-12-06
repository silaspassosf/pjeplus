"""pje_api — Camada HTTP pura e helpers de API REST do PJe."""

import importlib

_EXPORTS = {
    "PjeApiClient": ("Fix.variaveis", "PjeApiClient"),
    "session_from_driver": ("Fix.variaveis", "session_from_driver"),
    "cliente_para": ("Fix.variaveis", "cliente_para"),
    "buscar_todas_paginas": ("Fix.variaveis", "buscar_todas_paginas"),
    "ProcessoAnaliseFiltrado": ("pje_api.filtro_analise", "ProcessoAnaliseFiltrado"),
    "filtrar_processos_analise_livres": ("pje_api.filtro_analise", "filtrar_processos_analise_livres"),
    "session_from_cookies_file": ("pje_api.session", "session_from_cookies_file"),
    "session_from_bidi": ("pje_api.session", "session_from_bidi"),
    "validar_sessao_http": ("pje_api.session", "validar_sessao_http"),
    "obter_cliente_http_puro": ("pje_api.session", "obter_cliente_http_puro"),
}


def __getattr__(name: str):
    if name in _EXPORTS:
        mod_name, attr = _EXPORTS[name]
        mod = importlib.import_module(mod_name)
        val = getattr(mod, attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = list(_EXPORTS.keys())
