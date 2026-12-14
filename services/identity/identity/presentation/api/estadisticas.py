"""`GET /api/v1/estadisticas`: el estado de identity con el contrato de `ticketera-estadisticas`.

Lo leen el token de servicio con `identity:stats_reader` (el dashboard) y los usuarios con `admin` o
`identity:admin`. Con la base caída responde 200 con salud `caido` y sin indicadores.
"""

import asyncio
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter, Depends, HTTPException, Request, status

from identity.application.estadisticas import ConsultarEstadisticas, EstadisticasView
from identity.container import Container
from identity.presentation.api.dependencias import chequear
from ticketera_auth import AUTH_RESPONSES, Principal, current_principal
from ticketera_estadisticas import (
    RUTA,
    Dependencia,
    EstadoDependencia,
    EstadoServicio,
    Indicador,
    Numero,
    Salud,
    Tabla,
    TipoDependencia,
    rol_lector,
    roles_de_lectura,
)
from ticketera_logging import get_logger

SERVICIO = "identity"
log = get_logger("identity.estadisticas")
router = APIRouter(tags=["estadisticas"])


def _version() -> str:
    try:
        return version(SERVICIO)
    except PackageNotFoundError:  # pragma: no cover - sin instalar (no pasa en el workspace)
        return "desconocida"


async def lector_de_estadisticas(principal: Principal = Depends(current_principal)) -> Principal:
    """Servicio con `identity:stats_reader`, o usuario con `admin` o `identity:admin`.

    El rol de servicio no vale en un token de usuario: una persona con `identity:stats_reader` recibe 403.
    """
    permitidos = {rol_lector(SERVICIO)} if principal.is_service else set(roles_de_lectura(SERVICIO))
    if not principal.has_any_role(permitidos):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso para leer las estadísticas de identity")
    return principal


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


@router.get(
    RUTA,
    summary="Estado y estadísticas de identity (dashboard)",
    response_model=EstadoServicio,
    responses=AUTH_RESPONSES,
)
async def estadisticas(request: Request, _: Principal = Depends(lector_de_estadisticas)) -> EstadoServicio:
    container: Container = request.app.state.container
    base, redis_ = await chequear(request)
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
