"""Datos del motor: eventos candidatos (de catalog) y compras (de sales), ya normalizados.

El dominio no conoce los contratos HTTP: la infraestructura traduce el JSON de catalog/sales
a estos dataclasses. `inicio` e `inicio_venta` vienen en UTC (catalog los publica así en el
listado tras convertir desde hora de Argentina).
"""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class EventoCandidato:
    id: str
    nombre: str
    inicio: datetime
    inicio_venta: datetime
    lugar: str | None = None
    ciudad: str | None = None
    provincia: str | None = None
    tipo: str | None = None
    owner_id: str | None = None
    precio_desde: str | None = None
    imagen_tile: str | None = None


@dataclass(frozen=True)
class ResultadoCandidatos:
    """Lo traído de catalog en una pasada. `parcial=True` si faltó alguna página (el motor
    avisa `catalogo_parcial`); `desde_cache` si viene del fallback de últimos conocidos."""

    eventos: list[EventoCandidato]
    parcial: bool = False
    desde_cache: bool = False


@dataclass(frozen=True)
class CompraHistorial:
    """Una fila del historial de sales: entradas vendidas al usuario en un evento."""

    evento_id: str
    tickets: int
    ultima_compra: datetime
