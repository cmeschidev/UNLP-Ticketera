"""API HTTP de los gateways simulados, montada bajo `/fake-gw/<gateway>/api`.

Es la "API del gateway" que payments consume por HTTP con sus adaptadores. Aplica las fallas
inyectadas en cada request: caído (503), latencia y tasa de error (500).
"""

import asyncio
import random
from decimal import Decimal

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from payments.fake_gateways.protocolo import ETIQUETAS

router = APIRouter(prefix="/fake-gw/{gateway}/api", tags=["fake-gateways"])

E_FALLAS = {
    404: {"description": "Gateway o cobro desconocido"},
    500: {"description": "Error simulado (tasa de error inyectada)"},
    503: {"description": "Gateway simulado caído"},
}


class CobroIn(BaseModel):
    monto: Decimal = Field(gt=0, decimal_places=2, examples=["15000.00"])
    moneda: str = Field(examples=["ARS"])
    descripcion: str = Field(max_length=500)
    return_url: str = Field(max_length=500)


class CobroOut(BaseModel):
    referencia: str
    estado: str
    monto: Decimal
    url_pago: str


def _c(request: Request):
    return request.app.state.container


async def _gateway(request: Request, gateway: str) -> None:
    """Valida el gateway y aplica sus fallas inyectadas."""
    if gateway not in ETIQUETAS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gateway desconocido")
    fallas = await asyncio.to_thread(_c(request).fallas.obtener, gateway)
    if fallas.latencia_ms:
        await asyncio.sleep(fallas.latencia_ms / 1000)
    if fallas.caido:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Gateway simulado caído")
    if fallas.tasa_error and random.random() < fallas.tasa_error:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Error simulado del gateway")


def _out(request: Request, cobro) -> CobroOut:
    return CobroOut(
        referencia=cobro.referencia,
        estado=cobro.estado,
        monto=cobro.monto,
        url_pago=_c(request).fake_gateways.url_pago(cobro.gateway, cobro.referencia),
    )


@router.post(
    "/cobros",
    summary="Gateway simulado: crear un cobro",
    status_code=status.HTTP_201_CREATED,
    response_model=CobroOut,
    responses={**E_FALLAS, 400: {"description": "Falta X-Idempotency-Key"}},
)
async def crear(
    gateway: str, body: CobroIn, request: Request, x_idempotency_key: str | None = Header(default=None, max_length=64)
) -> CobroOut:
    await _gateway(request, gateway)
    if not x_idempotency_key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta X-Idempotency-Key")
    cobro = await asyncio.to_thread(
        _c(request).fake_gateways.crear,
        gateway,
        x_idempotency_key,
        monto=body.monto,
        moneda=body.moneda,
        descripcion=body.descripcion,
        return_url=body.return_url,
    )
    return _out(request, cobro)


@router.get(
    "/cobros/{referencia}", summary="Gateway simulado: consultar un cobro", response_model=CobroOut, responses=E_FALLAS
)
async def consultar(gateway: str, referencia: str, request: Request) -> CobroOut:
    await _gateway(request, gateway)
    cobro = await asyncio.to_thread(_c(request).fake_gateways.consultar, gateway, referencia)
    if cobro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cobro desconocido")
    return _out(request, cobro)


@router.post(
    "/cobros/{referencia}/resolver-automatico",
    summary="Gateway simulado: resolver sin la página (montos de prueba)",
    response_model=CobroOut,
    responses=E_FALLAS,
)
async def resolver_automatico(gateway: str, referencia: str, request: Request) -> JSONResponse:
    await _gateway(request, gateway)
    c = _c(request)
    cobro, cambio = await asyncio.to_thread(c.fake_gateways.resolver_automatico, gateway, referencia)
    if cobro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cobro desconocido")
    if cambio:
        c.enviador_webhooks.enviar_en_segundo_plano(gateway, referencia, cobro.estado)
    return JSONResponse(_out(request, cobro).model_dump(mode="json"))
