"""Caso de uso `ArmarPanel`: consulta a todos los servicios en paralelo y arma el panel."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from dashboard.domain.panel import ConsultaEstadisticas, ConsultaMail, ConsultaSalud, EstadoDeServicio, Panel
from dashboard.settings import ServicioConfigurado


class FuenteDeServicios(Protocol):
    """Consultas a los servicios. Nunca lanzan: una falla vuelve como resultado con su motivo."""

    async def salud(self, servicio: ServicioConfigurado, *, refrescar: bool = False) -> ConsultaSalud: ...

    async def estadisticas(self, servicio: ServicioConfigurado, *, refrescar: bool = False) -> ConsultaEstadisticas: ...

    async def mail(self, *, refrescar: bool = False) -> ConsultaMail: ...


def ahora() -> datetime:
    return datetime.now(UTC)


class ArmarPanel:
    def __init__(
        self,
        fuente: FuenteDeServicios,
        servicios: tuple[ServicioConfigurado, ...],
        reloj: Callable[[], datetime] = ahora,
    ) -> None:
        self.fuente = fuente
        self.servicios = servicios
        self.reloj = reloj

    async def _servicio(self, servicio: ServicioConfigurado, refrescar: bool) -> EstadoDeServicio:
        salud, estadisticas = await asyncio.gather(
            self.fuente.salud(servicio, refrescar=refrescar),
            self.fuente.estadisticas(servicio, refrescar=refrescar),
        )
        return EstadoDeServicio(servicio.nombre, servicio.url, salud, estadisticas)

    async def __call__(self, *, refrescar: bool = False) -> Panel:
        mail, *servicios = await asyncio.gather(
            self.fuente.mail(refrescar=refrescar),
            *(self._servicio(s, refrescar) for s in self.servicios),
        )
        return Panel(generado_en=self.reloj(), mail=mail, servicios=tuple(servicios))
