"""core/context.py — Contexto de execução API-First com browser lazy e fila de assinatura."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


class PrecisaBrowserError(RuntimeError):
    """Sinaliza que um item específico em fluxo `api_lazy_dom` requer abertura de browser."""


@dataclass
class ExecutionContext:
    """Agrupa cliente HTTP puro, driver Playwright sob demanda e fila de assinatura."""

    api: Any = None
    _driver: Any = None
    driver_factory: Optional[Callable[[], Any]] = None
    fila_assinatura: List[Dict[str, Any]] = field(default_factory=list)
    grau: int = 1

    @property
    def tem_driver(self) -> bool:
        return self._driver is not None

    @property
    def driver(self) -> Any:
        return self._driver

    def ensure_driver(self) -> Any:
        if self._driver is None:
            if not self.driver_factory:
                raise RuntimeError("ExecutionContext sem driver_factory")
            self._driver = self.driver_factory()
        return self._driver

    def enfileirar_assinatura(self, id_processo: Any, numero: str = "", motivo: str = "") -> None:
        chave = str(id_processo or "").strip()
        if not chave:
            return
        if any(str(item.get("id_processo")) == chave for item in self.fila_assinatura):
            return
        self.fila_assinatura.append(
            {
                "id_processo": id_processo,
                "numero": numero,
                "motivo": motivo,
            }
        )

    def renovar_sessao(self, permitir_headless: bool = True) -> Any:
        from pje_api.session import obter_cliente_http_puro

        self.api = obter_cliente_http_puro(
            grau=self.grau,
            permitir_renovar_headless=permitir_headless,
            validar=True,
        )
        return self.api

    def close(self) -> None:
        if self._driver is not None:
            try:
                from Fix.core import finalizar_driver

                finalizar_driver(self._driver)
            except Exception:
                pass
            self._driver = None

    def __enter__(self) -> "ExecutionContext":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
