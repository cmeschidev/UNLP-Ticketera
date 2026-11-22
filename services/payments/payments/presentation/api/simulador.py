"""`/api/v1/simulador/*`: fallas de los gateways, estado de los circuitos, forzar liberación y
línea de tiempo. Solo para `admin` y solo existe con `PAYMENTS_SIMULADOR=true` (se registra al
arrancar según la variable)."""

import asyncio
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from payments.application import casos as uc
from payments.infrastructure.consultas import linea_de_tiempo
from payments.presentation.api.schemas import ErrorOut, RetencionOut
from payments.settings import FallasGateway
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1/simulador", tags=["simulador"])
admin = require_roles("admin")
E404 = {404: {"model": ErrorOut, "description": "No existe"}}


class FallasIn(BaseModel):
    caido: bool = False
    latencia_ms: int = Field(default=0, ge=0, le=60000)
    tasa_error: float = Field(default=0.0, ge=0, le=1)
    perder_webhooks: bool = False


class FallasOut(FallasIn):
    gateway: str


class BreakerOut(BaseModel):
    gateway: str
    etiqueta: str
    estado: str = Field(description="cerrado | abierto | semiabierto")


class EntradaOut(BaseModel):
    ts: str
    tipo: str
    detalle: dict


def _c(request: Request):
    return request.app.state.container


def _gateway(request: Request, gateway: str) -> None:
    if _c(request).gateways.obtener(gateway) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gateway desconocido")


@router.get(
    "/fallas/{gateway}",
    summary="Simulador: fallas de un gateway",
    response_model=FallasOut,
    responses={**AUTH_RESPONSES, **E404},
)
async def ver_fallas(gateway: str, request: Request, _: Principal = Depends(admin)) -> FallasOut:
    _gateway(request, gateway)
    fallas = await asyncio.to_thread(_c(request).fallas.obtener, gateway)
    return FallasOut(gateway=gateway, **asdict(fallas))


@router.put(
    "/fallas/{gateway}",
    summary="Simulador: cambiar las fallas de un gateway en caliente",
    response_model=FallasOut,
    responses={**AUTH_RESPONSES, **E404},
)
async def cambiar_fallas(gateway: str, body: FallasIn, request: Request, _: Principal = Depends(admin)) -> FallasOut:
    _gateway(request, gateway)
    await asyncio.to_thread(_c(request).fallas.guardar, gateway, FallasGateway(**body.model_dump()))
    return FallasOut(gateway=gateway, **body.model_dump())


@router.get(
    "/breakers", summary="Simulador: estado de los circuitos", response_model=list[BreakerOut], responses=AUTH_RESPONSES
)
async def breakers(request: Request, _: Principal = Depends(admin)) -> list[BreakerOut]:
    gws = _c(request).gateways.todos()
    estados = await asyncio.gather(*(asyncio.to_thread(g.estado_circuito) for g in gws))
    return [BreakerOut(gateway=g.nombre, etiqueta=g.etiqueta, estado=e) for g, e in zip(gws, estados, strict=True)]


@router.post(
    "/retenciones/{evento_id}/forzar-liberacion",
    summary="Simulador: adelantar la liberación de una retención al momento actual",
    response_model=RetencionOut,
    responses={**AUTH_RESPONSES, **E404, 409: {"model": ErrorOut, "description": "La retención ya se liberó"}},
)
def forzar_liberacion(evento_id: str, request: Request, _: Principal = Depends(admin)) -> dict:
    return _c(request).caso(uc.AdministrarRetencion).forzar_liberacion(evento_id)


@router.get(
    "/linea-de-tiempo/{intento_id}",
    summary="Simulador: línea de tiempo de un intento",
    response_model=list[EntradaOut],
    responses=AUTH_RESPONSES,
)
def ver_linea_de_tiempo(intento_id: str, request: Request, _: Principal = Depends(admin)) -> list[dict]:
    return linea_de_tiempo(_c(request).engine, intento_id)
