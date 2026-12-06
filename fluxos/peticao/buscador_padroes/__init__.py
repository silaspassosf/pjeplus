# -*- coding: utf-8 -*-
"""Buscador Automatico de Padroes de Peticoes -> Modelos PJe."""

from __future__ import annotations

from .orquestrador import executar_busca_padroes
from .priorizador import (
    mapear_cobertura_peticao,
    priorizar_padroes,
    renderizar_relatorio_markdown,
    salvar_relatorios,
    verificar_cobertura,
)
from .tipos import (
    AtoJudicialEncontrado,
    MatchModelo,
    ModeloPJe,
    NucleoTematico,
    OcorrenciaAnalisada,
    PadraoPriorizado,
    PeticaoAnterior,
    RelatorioPadroes,
)

__all__ = [
    "executar_busca_padroes",
    "priorizar_padroes",
    "renderizar_relatorio_markdown",
    "salvar_relatorios",
    "mapear_cobertura_peticao",
    "verificar_cobertura",
    "ModeloPJe",
    "AtoJudicialEncontrado",
    "MatchModelo",
    "PeticaoAnterior",
    "NucleoTematico",
    "OcorrenciaAnalisada",
    "PadraoPriorizado",
    "RelatorioPadroes",
]
