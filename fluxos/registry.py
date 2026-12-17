"""fluxos/registry.py — Catálogo declarativo dos fluxos de negócio do PJePlus."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class FluxoDef:
    chave: str
    slug: str
    nome: str
    modo: str  # "api_only" | "api_lazy_dom" | "dom"
    handler_name: str


FLUXOS: Tuple[FluxoDef, ...] = (
    FluxoDef("A", "bloco", "Bloco Completo", "api_lazy_dom", "executar_bloco_completo"),
    FluxoDef("B", "mandado", "Mandado", "api_lazy_dom", "executar_mandado"),
    FluxoDef("C", "prazo", "Prazo + P2B", "api_only", "executar_prazo"),
    FluxoDef("D", "p2b", "P2B", "api_lazy_dom", "executar_p2b"),
    FluxoDef("E", "pec", "PEC", "api_lazy_dom", "executar_pec"),
    FluxoDef("F", "triagem", "Triagem", "api_lazy_dom", "executar_triagem"),
    FluxoDef("G", "peticao", "Petição", "api_lazy_dom", "executar_pet"),
    FluxoDef("P", "peticao-dry", "Petição DRY RUN (escaninho)", "api_only", "executar_pet_dry_run"),
    FluxoDef("H", "domicilio", "Domicílio Eletrônico", "api_lazy_dom", "executar_domicilio_eletronico"),
    FluxoDef("I", "citacao", "Citação", "api_lazy_dom", "executar_citacao"),
    FluxoDef("J", "chipadv", "Chip Advogado impedido (CHIPADV)", "api_lazy_dom", "executar_chipadv"),
    FluxoDef("K", "atualizacao-rapida", "Atualização Rápida (PJe-Calc)", "dom", "executar_atualizacao_rapida_fluxo"),
    FluxoDef("L", "assinar-pec-pendente", "Assinar PEC Pendente (corretor)", "api_lazy_dom", "executar_assinar_pec_pendente"),
    FluxoDef("M", "conferir-esclarecimentos", "Conferir Esclarecimentos (comentário GIGS)", "api_only", "executar_conferir_esclarecimentos"),
    FluxoDef("N", "conferir-habilitacao", "Conferir Habilitação (chips DOM + lembrete)", "api_lazy_dom", "executar_conferir_habilitacao"),
    FluxoDef("O", "limpar-gigs-peticao", "Limpar GIGS Petição (pet - apagar / Análise sem filtro)", "api_only", "executar_limpar_gigs_peticao"),
)

_POR_CHAVE = {f.chave.upper(): f for f in FLUXOS}
_POR_SLUG = {f.slug.lower(): f for f in FLUXOS}


def listar_fluxos() -> Tuple[FluxoDef, ...]:
    return FLUXOS


def resolver_fluxo(chave_ou_slug: str) -> Optional[FluxoDef]:
    termo = str(chave_ou_slug or "").strip()
    if not termo:
        return None
    if termo.upper() in _POR_CHAVE:
        return _POR_CHAVE[termo.upper()]
    norm = termo.lower().replace("_", "-")
    return _POR_SLUG.get(norm)
