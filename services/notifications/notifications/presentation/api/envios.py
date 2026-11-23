"""`/api/v1/envios`: envío directo (servicios con `notifications:send`) y registro de envíos (admin)."""

import asyncio

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status

from notifications.application import casos as uc
from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.puertos import FiltroEnvios
from notifications.presentation.api.schemas import EnvioDetalleOut, EnvioDirectoIn, EnvioOut, EnviosOut, ErrorOut
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles, require_service

router = APIRouter(prefix="/api/v1/envios", tags=["envios"])

servicio_envios = require_service("notifications:send")
admin = require_roles("admin")


def _c(request: Request):
    return request.app.state.container


def detalle(n: Notificacion) -> EnvioDetalleOut:
    return EnvioDetalleOut(
        envio_id=n.id,
        plantilla=n.plantilla,
        user_id=n.user_id,
        estado=n.estado.value,
        enviada_en=n.enviada_en,
        origen=n.origen.value,
        stream=n.stream,
        event_id=n.event_id,
        event_type=n.event_type,
        cliente=n.cliente,
        parametros=n.parametros,
        intentos=n.intentos,
        proximo_intento_en=n.proximo_intento_en,
        ultimo_error=n.ultimo_error,
        creada_en=n.creada_en,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Envío directo de un mensaje (servicios con notifications:send)",
    description="Envía en el momento un mensaje transaccional con secretos (por ejemplo, el link de un "
    "solo uso para completar el registro). Idempotente: la misma `Idempotency-Key` del mismo cliente con "
    "el mismo cuerpo devuelve la respuesta original; con otro cuerpo, 409. Los parámetros secretos no se "
    "guardan. Si el servidor de mail no lo acepta, 503 sin reintentos: reintenta quien lo pidió.",
    response_model=EnvioOut,
    responses={
        **AUTH_RESPONSES,
        400: {"model": ErrorOut, "description": "Falta el header Idempotency-Key"},
        409: {"model": ErrorOut, "description": "La Idempotency-Key ya se usó con otro cuerpo"},
        422: {"description": "Plantilla sin envío directo, parámetros faltantes o email inválido"},
        503: {"model": ErrorOut, "description": "El servidor de mail no aceptó el envío"},
    },
)
async def enviar_directo(
    cuerpo: EnvioDirectoIn,
    request: Request,
    principal: Principal = Depends(servicio_envios),
    idempotency_key: str | None = Header(default=None, max_length=128),
) -> EnvioOut:
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta el header Idempotency-Key")
    respuesta = await asyncio.to_thread(
        _c(request).caso(uc.EnviarDirecto),
        cliente=principal.user_id.removeprefix("svc:"),
        clave=idempotency_key.strip(),
        plantilla_nombre=cuerpo.plantilla,
        user_id=cuerpo.destinatario.user_id,
        email=str(cuerpo.destinatario.email),
        parametros=cuerpo.parametros,
    )
    return EnvioOut(**respuesta)


@router.get(
    "",
    summary="Registro de envíos (admin)",
    description="Notificaciones de la más reciente a la más antigua, con filtros. Paginado por cursor: "
    "`siguiente` se pasa como `desde` para la página siguiente.",
    response_model=EnviosOut,
    responses=AUTH_RESPONSES,
)
async def listar_envios(
    request: Request,
    _: Principal = Depends(admin),
    estado: EstadoNotificacion | None = Query(default=None),
    plantilla: str | None = Query(default=None, max_length=64),
    user_id: str | None = Query(default=None, max_length=64),
    limite: int = Query(default=50, ge=1, le=200),
    desde: str | None = Query(default=None, max_length=36),
) -> EnviosOut:
    filtro = FiltroEnvios(estado=estado, plantilla=plantilla, user_id=user_id, limite=limite, desde=desde)
    items, siguiente = await asyncio.to_thread(_c(request).caso(uc.ConsultarEnvios), filtro)
    return EnviosOut(items=[detalle(n) for n in items], siguiente=siguiente)


@router.get(
    "/{envio_id}",
    summary="Detalle de un envío (admin)",
    response_model=EnvioDetalleOut,
    responses={**AUTH_RESPONSES, 404: {"model": ErrorOut, "description": "No existe el envío"}},
)
async def ver_envio(envio_id: str, request: Request, _: Principal = Depends(admin)) -> EnvioDetalleOut:
    return detalle(await asyncio.to_thread(_c(request).caso(uc.VerEnvio), envio_id))
