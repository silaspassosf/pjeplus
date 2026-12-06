"""fluxos — Catálogo declarativo e entrypoints de fluxos de negócio do PJePlus."""

from .registry import FLUXOS, FluxoDef, listar_fluxos, resolver_fluxo

__all__ = ["FLUXOS", "FluxoDef", "listar_fluxos", "resolver_fluxo"]
