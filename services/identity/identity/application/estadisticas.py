"""Estadísticas de identity: conteos de cuentas, roles, solicitudes y eventos pendientes.

La presentación los arma con el contrato de `ticketera-estadisticas`; esta capa no depende de él.
"""

from dataclasses import dataclass

from identity.application.use_cases import _CasoDeUso


@dataclass(frozen=True)
class EstadisticasView:
    usuarios_activos: int
    usuarios_inactivos: int
    activos_por_rol: tuple[tuple[str, int], ...]
    solicitudes_pendientes: int
    eventos_sin_publicar: int


class ConsultarEstadisticas(_CasoDeUso):
    """Solo lee, en una unidad de trabajo sin `commit`: pedidos simultáneos no se bloquean."""

    def __call__(self) -> EstadisticasView:
        with self.deps.uow() as uow:
            activos, inactivos = uow.usuarios.contar_por_estado()
            return EstadisticasView(
                usuarios_activos=activos,
                usuarios_inactivos=inactivos,
                activos_por_rol=tuple(uow.usuarios.contar_activos_por_rol()),
                solicitudes_pendientes=uow.solicitudes.contar_pendientes(),
                eventos_sin_publicar=uow.outbox.contar_sin_publicar(),
            )
