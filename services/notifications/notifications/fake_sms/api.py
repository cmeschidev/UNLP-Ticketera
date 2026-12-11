"""API HTTP del gateway SMS simulado, bajo `/fake-sms/api`. Herramienta de desarrollo: sin sesión.

Es la "API del proveedor" que el canal SMS consume por HTTP. Aplica las fallas inyectadas en cada
`POST /mensajes`: caído (503), latencia y tasa de error (500). Sin Redis responde 503.
"""

import asyncio
import random
from dataclasses import asdict

import redis
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from notifications.fake_sms.bandeja import BandejaSms, FallasSms, numero_inexistente

router = APIRouter(prefix="/fake-sms/api", tags=["fake-sms"])

E_SIN_REDIS = {503: {"description": "Simulador caído (inyectado) o sin Redis"}}


class MensajeIn(BaseModel):
    para: str = Field(min_length=1, max_length=32, examples=["+5492215550101"])
    texto: str = Field(min_length=1, max_length=1000)


class MensajeAceptadoOut(BaseModel):
    mensaje_id: str


class SmsOut(BaseModel):
    mensaje_id: str
    para: str
    texto: str
    recibido_en: str


class FallasSmsIn(BaseModel):
    caido: bool = False
    latencia_ms: int = Field(default=0, ge=0, le=30000)
    tasa_error: float = Field(default=0, ge=0, le=1)


class FallasSmsOut(FallasSmsIn):
    pass


def _bandeja(request: Request) -> BandejaSms:
    return request.app.state.container.bandeja_sms


async def _llamar(fn, *args):
    try:
        return await asyncio.to_thread(fn, *args)
    except redis.RedisError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Simulador SMS sin Redis") from exc


@router.post(
    "/mensajes",
    summary="Gateway SMS simulado: recibir un mensaje",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MensajeAceptadoOut,
    responses={
        **E_SIN_REDIS,
        404: {"description": "Número inexistente (los que terminan en 0000)"},
        500: {"description": "Error simulado (tasa de error inyectada)"},
    },
)
async def recibir(body: MensajeIn, request: Request) -> MensajeAceptadoOut:
    bandeja = _bandeja(request)
    fallas: FallasSms = await _llamar(bandeja.fallas)
    if fallas.latencia_ms:
        await asyncio.sleep(fallas.latencia_ms / 1000)
    if fallas.caido:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Gateway SMS simulado caído")
    if fallas.tasa_error and random.random() < fallas.tasa_error:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Error simulado del gateway SMS")
    if numero_inexistente(body.para):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Número inexistente")
    sms = await _llamar(bandeja.recibir, body.para, body.texto)
    return MensajeAceptadoOut(mensaje_id=sms.mensaje_id)


@router.get(
    "/mensajes",
    summary="Bandeja del simulador (más reciente primero)",
    response_model=list[SmsOut],
    responses=E_SIN_REDIS,
)
async def listar(request: Request) -> list[SmsOut]:
    return [SmsOut(**asdict(s)) for s in await _llamar(_bandeja(request).listar)]


@router.delete("/mensajes", summary="Vaciar la bandeja", status_code=status.HTTP_204_NO_CONTENT, responses=E_SIN_REDIS)
async def vaciar(request: Request) -> None:
    await _llamar(_bandeja(request).vaciar)


@router.get("/fallas", summary="Fallas inyectadas", response_model=FallasSmsOut, responses=E_SIN_REDIS)
async def ver_fallas(request: Request) -> FallasSmsOut:
    return FallasSmsOut(**asdict(await _llamar(_bandeja(request).fallas)))


@router.put("/fallas", summary="Cambiar las fallas inyectadas", response_model=FallasSmsOut, responses=E_SIN_REDIS)
async def cambiar_fallas(body: FallasSmsIn, request: Request) -> FallasSmsOut:
    f = FallasSms(**body.model_dump())
    await _llamar(_bandeja(request).guardar_fallas, f)
    return FallasSmsOut(**asdict(f))
