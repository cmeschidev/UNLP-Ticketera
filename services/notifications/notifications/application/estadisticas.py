"""Estadísticas de notifications: la cola y los envíos recientes, por canal.

La presentación las arma con el contrato de `ticketera-estadisticas`; esta capa no depende de él.
"""

from dataclasses import dataclass
from datetime import timedelta

from notifications.application.casos import Dependencias
from notifications.domain.canales import Canal
from notifications.domain.puertos import ConteoCanal

VENTANA = timedelta(hours=24)


@dataclass(frozen=True)
class EstadisticasView:
    por_canal: tuple[tuple[Canal, ConteoCanal], ...]
    pendiente_mas_antiguo_min: int | None  # minutos desde que se creó; None sin pendientes

    @property
    def pendientes(self) -> int:
        return sum(c.pendientes for _, c in self.por_canal)

    @property
    def enviadas(self) -> int:
        return sum(c.enviadas for _, c in self.por_canal)

    @property
    def fallidas(self) -> int:
        return sum(c.fallidas for _, c in self.por_canal)


class ConsultarEstadisticas:
    """Solo lee, en una unidad de trabajo sin cambios: no toma envíos ni bloquea filas."""

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(self) -> EstadisticasView:
        ahora = self.deps.reloj.ahora()
        with self.deps.uow() as uow:
            conteos = uow.notificaciones.contar_por_canal(ahora - VENTANA)
            antiguo = uow.notificaciones.pendiente_mas_antiguo()
        minutos = None if antiguo is None else max(int((ahora - antiguo).total_seconds() // 60), 0)
        return EstadisticasView(
            por_canal=tuple((canal, conteos.get(canal, ConteoCanal())) for canal in Canal),
            pendiente_mas_antiguo_min=minutos,
        )
