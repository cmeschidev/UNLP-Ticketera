"""`GET /api/v1/estadisticas`: el estado de notifications con el contrato de `ticketera-estadisticas`.

Lo leen el token de servicio con `notifications:stats_reader` (el dashboard) y los usuarios con `admin` o
`notifications:admin`. Informa la base y Redis (el chequeo de `/health/ready`) y los circuitos hacia el
SMTP, el SMS e identity. Con la base caída responde 200 con salud `caido` y sin indicadores.
"""

import asyncio
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version

import pybreaker
from fastapi import APIRouter, Depends, HTTPException, Request, status

from notifications.application.estadisticas import ConsultarEstadisticas, EstadisticasView
from notifications.container import Container
from notifications.domain.canales import Canal
from notifications.presentation.api.dependencias import chequear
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

SERVICIO = "notifications"
CIRCUITO_ABIERTO = "circuito abierto"
CIRCUITO_EN_PRUEBA = "circuito en prueba"
SIN_DATOS_DEL_CIRCUITO = "sin datos del circuito"
SIN_PENDIENTES = "sin pendientes"

log = get_logger("notifications.estadisticas")
router = APIRouter(tags=["estadisticas"])


def _version() -> str:
    try:
        return version(SERVICIO)
    except PackageNotFoundError:  # pragma: no cover - sin instalar (no pasa en el workspace)
        return "desconocida"


async def lector_de_estadisticas(principal: Principal = Depends(current_principal)) -> Principal:
    """Servicio con `notifications:stats_reader`, o usuario con `admin` o `notifications:admin`.

    El rol de servicio no vale en un token de usuario: una persona con `notifications:stats_reader` recibe 403.
    """
    permitidos = {rol_lector(SERVICIO)} if principal.is_service else set(roles_de_lectura(SERVICIO))
    if not principal.has_any_role(permitidos):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso para leer las estadísticas de notifications")
    return principal


def _estado(ok: bool) -> EstadoDependencia:
    return EstadoDependencia.OK if ok else EstadoDependencia.CAIDO


def breakers(container: Container) -> list[tuple[str, TipoDependencia, pybreaker.CircuitBreaker | None]]:
    """Los circuitos que se informan, en orden: SMTP, SMS e identity (el directorio de contactos)."""
    return [
        ("smtp", TipoDependencia.SMTP, getattr(container.canales.get(Canal.EMAIL), "breaker", None)),
        ("sms", TipoDependencia.OTRO, getattr(container.canales.get(Canal.SMS), "breaker", None)),
        ("identity", TipoDependencia.OTRO, getattr(container.directorio, "breaker", None)),
    ]


def circuitos(container: Container, *, redis_disponible: bool) -> list[Dependencia]:
    """El estado de cada circuito. Se guarda en Redis: sin Redis no se lee (sería otra espera y pybreaker
    devolvería `closed` como si lo supiera) y se informa "sin datos del circuito"."""
    dependencias = []
    for nombre, tipo, breaker in breakers(container):
        if not redis_disponible:
            dependencias.append(
                Dependencia(nombre=nombre, tipo=tipo, estado=EstadoDependencia.OK, detalle=SIN_DATOS_DEL_CIRCUITO)
            )
            continue
        estado = breaker.current_state if breaker is not None else pybreaker.STATE_CLOSED
        if estado == pybreaker.STATE_OPEN:
            dependencias.append(
                Dependencia(nombre=nombre, tipo=tipo, estado=EstadoDependencia.CAIDO, detalle=CIRCUITO_ABIERTO)
            )
        elif estado == pybreaker.STATE_HALF_OPEN:
            dependencias.append(
                Dependencia(nombre=nombre, tipo=tipo, estado=EstadoDependencia.OK, detalle=CIRCUITO_EN_PRUEBA)
            )
        else:
            dependencias.append(Dependencia(nombre=nombre, tipo=tipo, estado=EstadoDependencia.OK))
    return dependencias


def _indicadores(e: EstadisticasView) -> list[Indicador]:
    return [
        Numero(clave="envios_pendientes", etiqueta="Envíos pendientes", valor=e.pendientes),
        Numero(
            clave="pendiente_mas_antiguo",
            etiqueta="Pendiente más antiguo",
            valor=e.pendiente_mas_antiguo_min,
            unidad="min",
            nota=SIN_PENDIENTES if e.pendiente_mas_antiguo_min is None else None,
        ),
        Numero(clave="enviadas_24h", etiqueta="Enviadas (24 h)", valor=e.enviadas),
        Numero(clave="fallidas_24h", etiqueta="Fallidas (24 h)", valor=e.fallidas),
        Tabla(
            clave="envios_por_canal",
            etiqueta="Envíos por canal",
            columnas=["canal", "pendientes", "enviadas_24h", "fallidas_24h"],
            filas=[[canal.value, c.pendientes, c.enviadas, c.fallidas] for canal, c in e.por_canal],
        ),
    ]


@router.get(
    RUTA,
    summary="Estado y estadísticas de notifications (dashboard)",
    response_model=EstadoServicio,
    responses=AUTH_RESPONSES,
)
async def estadisticas(request: Request, _: Principal = Depends(lector_de_estadisticas)) -> EstadoServicio:
    container: Container = request.app.state.container
    base, redis_ = await chequear(request)
    indicadores: list[Indicador] = []
    extra: list[Dependencia] = []
    if base:
        try:
            vista, extra = await asyncio.gather(
                asyncio.to_thread(container.caso(ConsultarEstadisticas)),
                asyncio.to_thread(circuitos, container, redis_disponible=redis_),
            )
            indicadores = _indicadores(vista)
        except Exception:  # noqa: BLE001 - la base se cayó entre el chequeo y los conteos
            log.warning("estadisticas_sin_base", exc_info=True)
            base, extra = False, []
    if base:
        abierto = any(d.estado is EstadoDependencia.CAIDO for d in extra)
        salud = Salud.OK if redis_ and not abierto else Salud.DEGRADADO
    else:
        salud = Salud.CAIDO
    return EstadoServicio(
        servicio=SERVICIO,
        version=_version(),
        salud=salud,
        calculado_en=datetime.now(UTC),
        dependencias=[
            Dependencia(nombre="postgres", tipo=TipoDependencia.BASE, estado=_estado(base)),
            Dependencia(nombre="redis", tipo=TipoDependencia.REDIS, estado=_estado(redis_)),
            *extra,
        ],
        indicadores=indicadores,
    )
