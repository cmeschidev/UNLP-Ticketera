"""Datos del comprador invitado y verificación de su email (etapa2-sales-checkout-invitado, design D7):

- `PUT /api/v1/reservations/{reservation_id}/comprador`: guarda nombre, apellido, email y teléfono
  opcional y manda un código de 6 dígitos al email (si los datos cambiaron o no hay uno vigente).
- `POST /api/v1/reservations/{reservation_id}/comprador/codigo`: reenvía un código nuevo.
- `POST /api/v1/reservations/{reservation_id}/comprador/verificacion`: verifica el código.

Los tres se autorizan con el token de invitado (`X-Guest-Token` o la cookie `tiketear_invitado`), no
con la sesión: los datos son del comprador de una reserva de invitado. El código viaja solo en el
cuerpo: no queda en la URL ni en la bitácora de solicitudes.
"""

import asyncio

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from sales.domain.comprador import DatosDeComprador, VerificacionComprador
from sales.domain.errores import (
    CodigoInvalido,
    CodigoVencido,
    DatosDeCompradorRequeridos,
    ErrorDeSales,
    IntentosAgotados,
    InvitadoNoIdentificado,
    NotificacionesNoDisponibles,
    ReenvioDemasiadoPronto,
    ReservaNoEncontrada,
    ReservaNoPagable,
    ReservaOcupada,
)
from sales.presentation.api.reservas import NO_STORE, ReservationId, Solicitante, _respuesta, solicitante
from sales.presentation.api.schemas import CodigoInvalidoOut, CompradorIn, CompradorOut, ErrorOut, VerificacionIn
from ticketera_logging import get_logger

log = get_logger("sales.api.comprador")

router = APIRouter(prefix="/api/v1/reservations/{reservation_id}/comprador", tags=["comprador invitado"])

RETRY_AFTER_NOTIFICACIONES = 5
RETRY_AFTER_OCUPADA = 2

_ESTADOS: list[tuple[type[ErrorDeSales], int]] = [
    (InvitadoNoIdentificado, 401),
    (ReservaNoEncontrada, 404),
    (ReservaNoPagable, 409),
    (DatosDeCompradorRequeridos, 409),
    (CodigoVencido, 409),
    (IntentosAgotados, 409),
    (CodigoInvalido, 422),
    (ReenvioDemasiadoPronto, 429),
    (NotificacionesNoDisponibles, 503),
    (ReservaOcupada, 503),
]


def _error(exc: ErrorDeSales) -> JSONResponse:
    codigo = next((s for tipo, s in _ESTADOS if isinstance(exc, tipo)), 500)
    headers = dict(NO_STORE)
    cuerpo = ErrorOut(detail=str(exc), code=exc.code).model_dump()
    if isinstance(exc, InvitadoNoIdentificado):
        headers["WWW-Authenticate"] = "Bearer"
        cuerpo["detail"] = "No autenticado"
    elif isinstance(exc, ReenvioDemasiadoPronto):
        headers["Retry-After"] = str(exc.segundos)
    elif isinstance(exc, NotificacionesNoDisponibles):
        headers["Retry-After"] = str(RETRY_AFTER_NOTIFICACIONES)
        cuerpo["detail"] = "No pudimos enviar el código, probá de nuevo"
    elif isinstance(exc, ReservaOcupada):
        headers["Retry-After"] = str(RETRY_AFTER_OCUPADA)
    elif isinstance(exc, CodigoInvalido):
        cuerpo = CodigoInvalidoOut(
            detail=str(exc), code=exc.code, intentos_restantes=exc.intentos_restantes
        ).model_dump()
    return JSONResponse(cuerpo, status_code=codigo, headers=headers)


def comprador_out(v: VerificacionComprador) -> CompradorOut:
    return CompradorOut(
        nombre=v.datos.nombre,
        apellido=v.datos.apellido,
        email=v.datos.email,
        telefono=v.datos.telefono,
        verificacion=v.estado.value,
        codigo_vence_en=None if v.verificada else v.codigo_vence_en,
        reenvio_desde=None if v.verificada else v.reenvio_desde,
    )


_COMUNES = {
    401: {"description": "Sin token de invitado vigente (`X-Guest-Token` o la cookie `tiketear_invitado`)"},
    404: _respuesta(ErrorOut, "`RESERVATION_NOT_FOUND`", "no existe o es de otro dueño"),
    503: _respuesta(
        ErrorOut,
        "`NOTIFICATIONS_UNAVAILABLE` | `RESERVATION_BUSY`",
        "no se pudo enviar el código o bloquear la reserva; reintentar (`Retry-After`)",
    ),
}


@router.put(
    "",
    summary="Guardar los datos del comprador invitado",
    description="Para el invitado dueño de una reserva `PENDIENTE` vigente sin orden: guarda nombre, apellido, "
    "email y teléfono opcional (E.164) y manda un código de 6 dígitos al email con la plantilla "
    "`verificacion-email`. El código vale 10 minutos (nunca más que la reserva) y admite 5 intentos. Repetir "
    "los mismos datos no manda otro código; datos nuevos invalidan la verificación y mandan uno nuevo (como "
    "máximo uno cada 60 segundos). Con `SALES_VERIFICACION_EMAIL=false` la verificación queda hecha sin código.",
    response_model=CompradorOut,
    responses={
        **_COMUNES,
        409: _respuesta(ErrorOut, "`RESERVATION_NOT_PAYABLE`", "la reserva venció o ya tiene orden"),
        422: {"description": "Datos inválidos"},
        429: _respuesta(ErrorOut, "`VERIFICATION_RESEND_TOO_SOON`", "esperar `Retry-After` segundos"),
    },
)
async def guardar_comprador(
    reservation_id: ReservationId,
    cuerpo: CompradorIn,
    request: Request,
    response: Response,
    s: Solicitante = Depends(solicitante),
):
    c = request.app.state.container
    try:
        datos = DatosDeComprador.crear(cuerpo.nombre, cuerpo.apellido, cuerpo.email, cuerpo.telefono)
    except ValueError as exc:
        return JSONResponse(
            ErrorOut(detail=str(exc), code="INVALID_BUYER").model_dump(),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            headers=NO_STORE,
        )
    notificador = await c.notificador()
    try:
        v = await asyncio.to_thread(
            c.guardar_comprador().ejecutar, reservation_id, s.token_invitado, datos, notificador
        )
    except ErrorDeSales as exc:
        log.info("comprador_rechazado", reserva_id=reservation_id, code=exc.code)
        return _error(exc)
    response.headers.update(NO_STORE)
    return comprador_out(v)


@router.post(
    "/codigo",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reenviar el código de verificación",
    description="Manda un código nuevo al email guardado; el anterior deja de valer y los intentos vuelven a 5. "
    "Entre dos envíos tienen que pasar 60 segundos.",
    response_model=CompradorOut,
    responses={
        **_COMUNES,
        409: _respuesta(
            ErrorOut,
            "`RESERVATION_NOT_PAYABLE` | `BUYER_DATA_REQUIRED`",
            "la reserva ya no se puede pagar, o todavía no hay datos guardados",
        ),
        429: _respuesta(ErrorOut, "`VERIFICATION_RESEND_TOO_SOON`", "esperar `Retry-After` segundos"),
    },
)
async def reenviar_codigo(
    reservation_id: ReservationId, request: Request, response: Response, s: Solicitante = Depends(solicitante)
):
    c = request.app.state.container
    notificador = await c.notificador()
    try:
        v = await asyncio.to_thread(c.reenviar_codigo().ejecutar, reservation_id, s.token_invitado, notificador)
    except ErrorDeSales as exc:
        log.info("reenvio_rechazado", reserva_id=reservation_id, code=exc.code)
        return _error(exc)
    response.headers.update(NO_STORE)
    return comprador_out(v)


@router.post(
    "/verificacion",
    summary="Verificar el email del comprador",
    description="Marca el email como verificado si el código es el vigente. Sin email verificado, el checkout "
    "de una reserva de invitado responde 409 `BUYER_NOT_VERIFIED`. Repetir un código ya verificado responde 200.",
    response_model=CompradorOut,
    responses={
        **_COMUNES,
        409: _respuesta(
            ErrorOut,
            "`RESERVATION_NOT_PAYABLE` | `BUYER_DATA_REQUIRED` | `VERIFICATION_CODE_EXPIRED` | "
            "`VERIFICATION_ATTEMPTS_EXCEEDED`",
            "hay que pedir otro código (o la reserva ya no se puede pagar)",
        ),
        422: _respuesta(CodigoInvalidoOut, "`VERIFICATION_CODE_INVALID`", "código equivocado; informa los intentos"),
    },
)
async def verificar_codigo(
    reservation_id: ReservationId,
    cuerpo: VerificacionIn,
    request: Request,
    response: Response,
    s: Solicitante = Depends(solicitante),
):
    c = request.app.state.container
    try:
        v = await asyncio.to_thread(c.verificar_codigo().ejecutar, reservation_id, s.token_invitado, cuerpo.codigo)
    except ErrorDeSales as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return comprador_out(v)
