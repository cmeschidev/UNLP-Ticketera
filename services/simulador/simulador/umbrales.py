"""Umbrales de aceptación de una corrida: p95 de latencia y tasa de errores."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Umbrales:
    p95_ms: float
    max_errores: float  # proporción entre 0 y 1


@dataclass(frozen=True)
class Resultado:
    paso: bool
    motivos: tuple[str, ...]

    def informe(self) -> str:
        if self.paso:
            return "la corrida cumple los umbrales"
        return "la corrida no cumple los umbrales: " + "; ".join(self.motivos)


def evaluar(total: int, fallas: int, p95_ms: float | None, umbrales: Umbrales) -> Resultado:
    """Compara lo medido con los umbrales. Una corrida sin requests no pasa."""
    if total <= 0:
        return Resultado(False, ("no se envió ningún request",))
    motivos = []
    tasa = fallas / total
    if tasa > umbrales.max_errores:
        motivos.append(f"errores {tasa:.2%} ({fallas} de {total}) por encima del máximo de {umbrales.max_errores:.2%}")
    if p95_ms is not None and p95_ms > umbrales.p95_ms:
        motivos.append(f"p95 de {p95_ms:.0f} ms por encima de {umbrales.p95_ms:.0f} ms")
    return Resultado(not motivos, tuple(motivos))
