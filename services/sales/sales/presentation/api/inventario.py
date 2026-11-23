"""Inventario de eventos:

- `PUT /api/v1/events/{event_id}/inventory`: notificación de catalog (solo servicios con el rol
  `sales:inventario`). Sales vuelve a consultar la configuración vigente y la aplica.
- `GET /api/v1/events/{event_id}/availability`: disponibilidad pública, sin caché.

Etapa I: la notificación es un push HTTP (desvío deliberado del patrón de eventos, ver design D1).
"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response
from fastapi.responses import JSONResponse

from sales.application.inventario import ConsultarDisponibilidad, Disponibilidad, SincronizarInventario
from sales.domain.errores import (
    CatalogoNoDisponible,
    CatalogoRechazo,
    ConfiguracionInmutable,
    ConfiguracionInvalida,
    ErrorDeSales,
    EventoNoEncontrado,
)
from sales.domain.valores import PATRON_ID_CATALOGO, TipoSector
from sales.presentation.api.schemas import AsientoOut, DisponibilidadOut, ErrorOut, SectorOut, SincronizacionOut
from ticketera_auth import AUTH_RESPONSES, AuthConfigError, Principal, ServiceTokenUnavailable, require_service
from ticketera_logging import get_logger

log = get_logger("sales.api.inventario")

router = APIRouter(prefix="/api/v1/events")

ROL_NOTIFICACION = "sales:inventario"
RETRY_AFTER_SEGUNDOS = 10
NO_STORE = {"Cache-Control": "no-store"}

EventId = Annotated[
    str, Path(pattern=PATRON_ID_CATALOGO, description="Id del evento en catalog (texto)", examples=["900001"])
]

_ESTADOS = {
    EventoNoEncontrado: 404,
    ConfiguracionInmutable: 409,
    ConfiguracionInvalida: 502,
    CatalogoRechazo: 502,
    CatalogoNoDisponible: 503,
}


def _error(exc: ErrorDeSales, headers: dict | None = None) -> JSONResponse:
    status = next(s for tipo, s in _ESTADOS.items() if isinstance(exc, tipo))
    if status == 503:
        headers = {**(headers or {}), "Retry-After": str(RETRY_AFTER_SEGUNDOS)}
    return JSONResponse(ErrorOut(detail=str(exc), code=exc.code).model_dump(), status_code=status, headers=headers)


def _respuesta(codigo: str, descripcion: str) -> dict:
    return {"model": ErrorOut, "description": f"`{codigo}`: {descripcion}"}


@router.put(
    "/{event_id}/inventory",
    tags=["inventario"],
    summary="Notificación de sincronización de inventario",
    description="Catalog avisa que cambió algo relevante del evento. Sales consulta la configuración "
    "de venta vigente en catalog y la aplica en una sola transacción, serializada por evento. "
    "Idempotente: repetir la notificación da el mismo resultado. Requiere un token de servicio con el "
    f"rol `{ROL_NOTIFICACION}`.",
    response_model=SincronizacionOut,
    responses={
        **AUTH_RESPONSES,
        404: _respuesta("EVENT_NOT_FOUND", "catalog no conoce el evento"),
        409: _respuesta("IMMUTABLE_CONFIGURATION", "catalog cambió sectores, capacidades, precios o asientos"),
        502: _respuesta("CATALOG_INVALID_CONFIGURATION | CATALOG_REJECTED", "error de contrato con catalog"),
        503: _respuesta("CATALOG_UNAVAILABLE", "catalog o identity no responden; reintentar (`Retry-After`)"),
    },
)
async def sincronizar_inventario(
    event_id: EventId,
    request: Request,
    principal: Principal = Depends(require_service(ROL_NOTIFICACION)),
):
    c = request.app.state.container
    try:
        catalogo = await c.catalogo()
    except (ServiceTokenUnavailable, AuthConfigError) as exc:
        log.warning("token_de_servicio_no_disponible", evento_id=event_id, error_type=type(exc).__name__)
        return _error(CatalogoNoDisponible("no se pudo obtener el token de servicio de identity"))
    try:
        r = await asyncio.to_thread(SincronizarInventario(c.uow).ejecutar, event_id, catalogo)
    except ErrorDeSales as exc:
        log.warning(
            "sincronizacion_rechazada", evento_id=event_id, code=exc.code, motivo=str(exc), cliente=principal.user_id
        )
        if isinstance(exc, CatalogoRechazo) and getattr(exc, "status_code", None) == 401:
            c.invalidar_token_de_servicio()  # catalog no aceptó el token: el próximo reintento pide otro
        return _error(exc)
    return SincronizacionOut(
        evento_id=r.evento_id,
        estado=r.estado.value,
        sectores=r.sectores,
        asientos=r.asientos,
        resultado=r.resultado.value,
    )


def _disponibilidad_out(d: Disponibilidad) -> DisponibilidadOut:
    inv = d.inventario
    return DisponibilidadOut(
        evento_id=inv.evento_id,
        nombre=inv.nombre,
        estado=inv.estado.value,
        inicia_en=inv.inicia_en,
        finaliza_en=inv.finaliza_en,
        ventas_desde=inv.ventas.desde,
        ventas_hasta=inv.ventas.hasta,
        a_la_venta=d.a_la_venta,
        sectores=[
            SectorOut(
                sector_evento_id=s.sector_evento_id,
                nombre=s.nombre,
                tipo_sector=s.tipo.value,
                precio=str(s.precio),
                capacidad=s.capacidad,
                disponibles=s.disponibles,
                asientos=[
                    AsientoOut(
                        asiento_evento_id=a.asiento_evento_id, fila=a.fila, numero=a.numero, estado=a.estado.value
                    )
                    for a in s.asientos
                ]
                if s.tipo is TipoSector.NUMERADO
                else None,
            )
            for s in inv.sectores
        ],
    )


@router.get(
    "/{event_id}/availability",
    tags=["disponibilidad"],
    summary="Disponibilidad de un evento",
    description="Disponibilidad por sector y, en los numerados, cada asiento con su estado. Público y "
    "sin caché (`Cache-Control: no-store`): siempre se lee de la base de sales. Solo consulta, no reserva.",
    response_model=DisponibilidadOut,
    responses={404: _respuesta("EVENT_NOT_FOUND", "sales no tiene el evento")},
)
async def disponibilidad(event_id: EventId, request: Request, response: Response):
    c = request.app.state.container
    try:
        d = await asyncio.to_thread(ConsultarDisponibilidad(c.lectura).ejecutar, event_id)
    except EventoNoEncontrado as exc:
        return _error(exc, NO_STORE)
    response.headers.update(NO_STORE)
    return _disponibilidad_out(d)
