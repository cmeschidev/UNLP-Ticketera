"""Routers de pagos: intentos (para sales), webhooks (para los gateways), retenciones y
liquidaciones (admin) y saldo del owner.

Los endpoints que llaman casos de uso con base o gateways son `def` (FastAPI los corre en su
threadpool), porque los adaptadores de gateway y la base son sincrónicos.
"""

import asyncio

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from payments.application import casos as uc
from payments.domain.retencion import EstadoRetencion
from payments.presentation.api.schemas import (
    CambioFinIn,
    ErrorOut,
    IntentoIn,
    IntentoOut,
    LiquidacionOut,
    RetencionOut,
    SaldoOwnerOut,
    WebhookOut,
)
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles, require_service

E400 = {400: {"model": ErrorOut, "description": "Falta el header Idempotency-Key"}}
E404 = {404: {"model": ErrorOut, "description": "No existe"}}
E409 = {409: {"model": ErrorOut, "description": "Conflicto (ver detail)"}}
E422 = {422: {"description": "Datos inválidos"}}

intentos = APIRouter(prefix="/api/v1/intentos-de-pago", tags=["intentos"])
webhooks = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])
retenciones = APIRouter(prefix="/api/v1/retenciones", tags=["retenciones"])
liquidaciones = APIRouter(prefix="/api/v1/liquidaciones", tags=["liquidaciones"])
owners = APIRouter(prefix="/api/v1/owners", tags=["owners"])

servicio_pagos = require_service("payments:client")
admin = require_roles("admin")
event_owner = require_roles("event_owner")


def _c(request: Request):
    return request.app.state.container


def _clave(valor: str | None) -> str:
    if not valor or not valor.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta el header Idempotency-Key")
    return valor.strip()


# --- Intentos ------------------------------------------------------------------------------------


@intentos.post(
    "",
    summary="Crear un intento de pago (servicios con payments:client)",
    description="Idempotente: la misma `Idempotency-Key` con el mismo cuerpo devuelve la respuesta "
    "original; con otro cuerpo, 409. Una orden tiene un solo intento.",
    status_code=status.HTTP_201_CREATED,
    response_model=IntentoOut,
    responses={**AUTH_RESPONSES, **E400, **E409, **E422},
)
def crear_intento(
    body: IntentoIn,
    request: Request,
    _: Principal = Depends(servicio_pagos),
    idempotency_key: str | None = Header(default=None, max_length=255),
) -> JSONResponse:
    clave = _clave(idempotency_key)
    datos = uc.DatosIntento(**body.model_dump())
    codigo, respuesta = _c(request).caso(uc.CrearIntentoDePago)(datos, clave)
    return JSONResponse(respuesta, status_code=codigo)


@intentos.get(
    "/{intento_id}",
    summary="Consultar un intento de pago (servicios con payments:client)",
    response_model=IntentoOut,
    responses={**AUTH_RESPONSES, **E404},
)
def consultar_intento(intento_id: str, request: Request, _: Principal = Depends(servicio_pagos)) -> dict:
    return _c(request).caso(uc.ConsultarIntento)(intento_id)


# --- Webhooks ------------------------------------------------------------------------------------


@webhooks.post(
    "/{gateway}",
    summary="Notificación de un gateway (firmada)",
    description="Se autentica con la firma HMAC del gateway, no con identity. El webhook es solo un "
    "aviso: el estado se consulta a la API del gateway.",
    response_model=WebhookOut,
    responses={
        401: {"model": ErrorOut, "description": "Firma inválida o ausente"},
        **E404,
        503: {"model": ErrorOut, "description": "El gateway no respondió la consulta: reintentar"},
    },
)
async def webhook(gateway: str, request: Request) -> WebhookOut:
    cuerpo = await request.body()
    caso = _c(request).caso(uc.ProcesarNotificacionGateway)
    resultado = await asyncio.to_thread(caso, gateway, dict(request.headers), cuerpo)
    return WebhookOut(resultado=resultado)


# --- Retenciones (admin) -------------------------------------------------------------------------


@retenciones.get("", summary="Listar retenciones", response_model=list[RetencionOut], responses=AUTH_RESPONSES)
def listar_retenciones(
    request: Request, _: Principal = Depends(admin), estado: EstadoRetencion | None = Query(default=None)
) -> list[dict]:
    return _c(request).caso(uc.AdministrarRetencion).listar(estado)


@retenciones.post(
    "/{evento_id}/bloqueo",
    summary="Bloquear la retención de un evento",
    response_model=RetencionOut,
    responses={**AUTH_RESPONSES, **E404, **E409},
)
def bloquear(evento_id: str, request: Request, _: Principal = Depends(admin)) -> dict:
    return _c(request).caso(uc.AdministrarRetencion).bloquear(evento_id)


@retenciones.delete(
    "/{evento_id}/bloqueo",
    summary="Desbloquear la retención de un evento",
    response_model=RetencionOut,
    responses={**AUTH_RESPONSES, **E404, **E409},
)
def desbloquear(evento_id: str, request: Request, _: Principal = Depends(admin)) -> dict:
    return _c(request).caso(uc.AdministrarRetencion).desbloquear(evento_id)


@retenciones.patch(
    "/{evento_id}",
    summary="Cambiar la fecha de fin de un evento (recalcula la liberación)",
    response_model=RetencionOut,
    responses={**AUTH_RESPONSES, **E404, **E409, **E422},
)
def cambiar_fin(evento_id: str, body: CambioFinIn, request: Request, _: Principal = Depends(admin)) -> dict:
    return _c(request).caso(uc.AdministrarRetencion).cambiar_fin(evento_id, body.fin_evento)


# --- Liquidaciones (admin) -----------------------------------------------------------------------


@liquidaciones.post(
    "",
    summary="Generar liquidaciones de los owners con saldo disponible",
    description="Idempotente por `Idempotency-Key`. La transferencia es simulada: la liquidación queda pagada.",
    response_model=list[LiquidacionOut],
    responses={**AUTH_RESPONSES, **E400},
)
def generar_liquidaciones(
    request: Request, _: Principal = Depends(admin), idempotency_key: str | None = Header(default=None, max_length=255)
) -> JSONResponse:
    codigo, respuesta = _c(request).caso(uc.GenerarLiquidaciones)(_clave(idempotency_key))
    return JSONResponse(respuesta, status_code=codigo)


@liquidaciones.get("", summary="Listar liquidaciones", response_model=list[LiquidacionOut], responses=AUTH_RESPONSES)
def listar_liquidaciones(
    request: Request, _: Principal = Depends(admin), owner_id: str | None = Query(default=None)
) -> list[dict]:
    return _c(request).caso(uc.ListarLiquidaciones)(owner_id)


# --- Owner -----------------------------------------------------------------------------------------


@owners.get("/me/saldo", summary="Mi saldo (event_owner)", response_model=SaldoOwnerOut, responses=AUTH_RESPONSES)
def mi_saldo(request: Request, principal: Principal = Depends(event_owner)) -> dict:
    return _c(request).caso(uc.ConsultarSaldoOwner)(principal.user_id)


ROUTERS = (intentos, webhooks, retenciones, liquidaciones, owners)
