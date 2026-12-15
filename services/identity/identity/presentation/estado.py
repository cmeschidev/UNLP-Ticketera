"""El estado de identity con el contrato de `ticketera-estadisticas`.

Lo calculan la ruta `GET /api/v1/estadisticas` y la página `/admin/estado`, con el mismo contenedor. Con
la base caída la salud es `caido` y no hay indicadores; con Redis caído, `degradado` con indicadores.
"""

import asyncio
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version

from identity.application.estadisticas import ConsultarEstadisticas, EstadisticasView
from identity.container import Container
from identity.presentation.api.dependencias import chequear
from ticketera_estadisticas import (
    Dependencia,
    EstadoDependencia,
    EstadoServicio,
    Indicador,
    Numero,
    Salud,
    Tabla,
    TipoDependencia,
)
from ticketera_logging import get_logger

SERVICIO = "identity"
log = get_logger("identity.estadisticas")


def _version() -> str:
    try:
        return version(SERVICIO)
    except PackageNotFoundError:  # pragma: no cover - sin instalar (no pasa en el workspace)
        return "desconocida"


def _estado(ok: bool) -> EstadoDependencia:
    return EstadoDependencia.OK if ok else EstadoDependencia.CAIDO


def _indicadores(e: EstadisticasView) -> list[Indicador]:
    return [
        Numero(clave="usuarios_activos", etiqueta="Usuarios activos", valor=e.usuarios_activos),
        Numero(clave="usuarios_inactivos", etiqueta="Usuarios desactivados", valor=e.usuarios_inactivos),
        Tabla(
            clave="usuarios_por_rol",
            etiqueta="Usuarios activos por rol",
            columnas=["rol", "activos"],
            filas=[[rol, n] for rol, n in e.activos_por_rol],
        ),
        Numero(
            clave="solicitudes_pendientes", etiqueta="Solicitudes de roles pendientes", valor=e.solicitudes_pendientes
        ),
        Numero(clave="eventos_sin_publicar", etiqueta="Eventos del outbox sin publicar", valor=e.eventos_sin_publicar),
    ]


async def estado_de_identity(container: Container) -> EstadoServicio:
    base, redis_ = await chequear(container)
    indicadores: list[Indicador] = []
    if base:
        try:
            vista = await asyncio.to_thread(container.caso(ConsultarEstadisticas))
            indicadores = _indicadores(vista)
        except Exception:  # noqa: BLE001 - la base se cayó entre el chequeo y los conteos
            log.warning("estadisticas_sin_base", exc_info=True)
            base = False
    salud = Salud.CAIDO if not base else (Salud.OK if redis_ else Salud.DEGRADADO)
    return EstadoServicio(
        servicio=SERVICIO,
        version=_version(),
        salud=salud,
        calculado_en=datetime.now(UTC),
        dependencias=[
            Dependencia(nombre="postgres", tipo=TipoDependencia.BASE, estado=_estado(base)),
            Dependencia(nombre="redis", tipo=TipoDependencia.REDIS, estado=_estado(redis_)),
        ],
        indicadores=indicadores,
    )
