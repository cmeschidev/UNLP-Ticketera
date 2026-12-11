"""Checkout, órdenes y tickets (change etapa1-sales-checkout, design D8):

- `POST /api/v1/reservations/{reservation_id}/checkout`: crea o recupera la orden y su intento de
  pago, idempotente por `Idempotency-Key` (K2). El dueño de una reserva de usuario, con rol `customer`
  y sin `admin` ni `event_owner`; el de una reserva de invitado, por su token y con el email
  verificado (etapa2-sales-checkout-invitado, design D7).
- `GET /api/v1/orders/{order_id}` y `GET /api/v1/orders/{order_id}/tickets`: dueño (por sesión o
  por token de invitado) o `admin`; una orden ajena responde 404 igual que una inexistente. Solo
  leen la base de sales.
- `GET /api/v1/tickets`: los tickets del usuario (`customer` o `admin`).
- `POST /api/v1/orders/consulta`: "Ver mi compra" de un invitado, con el código de compra y el email o
  el id de la orden, sin sesión ni token; 404 igual para cualquier combinación incorrecta y 429 por
  intentos fallidos (etapa2-sales-compra-confirmada, design D6).
- `POST /api/v1/tickets/consulta`: el detalle de un ticket para su dueño o un `admin`, con el código en el
  cuerpo para que no quede en la URL ni en la bitácora; uno ajeno responde 404 igual que uno
  inexistente (etapa1-sales-tickets, design D3).
"""

import asyncio
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, Response, status
from fastapi.responses import JSONResponse

from sales.application.compras import QuienPaga
from sales.domain.compras import Orden
from sales.domain.errores import (
    ClaveIdempotenciaInvalida,
    ClaveIdempotenciaRequerida,
    ClaveIdempotenciaReutilizada,
    CompradorNoVerificado,
    CompraNoEncontrada,
    CompraNoPermitida,
    DemasiadosIntentos,
    ErrorDeSales,
    EventoNoALaVenta,
    InvitadoNoIdentificado,
    OrdenNoEncontrada,
    PagosNoDisponible,
    PagosRechazo,
    ReservaNoEncontrada,
    ReservaNoPagable,
    ReservaOcupada,
    TicketNoEncontrado,
)
from sales.domain.puertos import PasarelaDePagos, TicketVista
from sales.domain.reservas import ClaveIdempotencia
from sales.presentation.api.reservas import (
    NO_STORE,
    ReservationId,
    Solicitante,
    _respuesta,
    _usuario_invalido,
    solicitante,
    usuario_de,
)
from sales.presentation.api.schemas import (
    CompraConsultadaOut,
    ConsultaCompraIn,
    ConsultaTicketIn,
    ErrorOut,
    OrdenOut,
    TicketDetalleOut,
    TicketOut,
)
from sales.presentation.roles import MENSAJE_NO_COMPRA, ROLES_QUE_NO_COMPRAN, puede_comprar
from ticketera_auth import (
    AUTH_RESPONSES,
    AuthConfigError,
    Principal,
    ServiceTokenUnavailable,
    extract_token,
    require_roles,
)
from ticketera_logging import get_logger

log = get_logger("sales.api.compras")

router = APIRouter()

RETRY_AFTER_PAGOS = 5
RETRY_AFTER_OCUPADA = 2

OrderId = Annotated[int, Path(ge=1, le=2**63 - 1, description="Id de la orden")]

_ESTADOS: list[tuple[type[ErrorDeSales], int]] = [
    (InvitadoNoIdentificado, 401),
    (CompraNoPermitida, 403),
    (CompradorNoVerificado, 409),
    (ClaveIdempotenciaRequerida, 400),
    (ClaveIdempotenciaInvalida, 400),
    (ReservaNoEncontrada, 404),
    (OrdenNoEncontrada, 404),
    (TicketNoEncontrado, 404),
    (CompraNoEncontrada, 404),
    (DemasiadosIntentos, 429),
    (ReservaNoPagable, 409),
    (EventoNoALaVenta, 409),
    (ClaveIdempotenciaReutilizada, 409),
    (PagosRechazo, 502),
    (PagosNoDisponible, 503),
    (ReservaOcupada, 503),
]


def _error(exc: ErrorDeSales) -> JSONResponse:
    codigo = next((s for tipo, s in _ESTADOS if isinstance(exc, tipo)), 500)
    headers = dict(NO_STORE)
    if isinstance(exc, InvitadoNoIdentificado):
        headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse(
            ErrorOut(detail="No autenticado", code=exc.code).model_dump(), status_code=401, headers=headers
        )
    if isinstance(exc, CompraNoPermitida):
        return JSONResponse(ErrorOut(detail=MENSAJE_NO_COMPRA).model_dump(), status_code=403, headers=headers)
    if isinstance(exc, PagosNoDisponible):
        headers["Retry-After"] = str(RETRY_AFTER_PAGOS)
    elif isinstance(exc, ReservaOcupada):
        headers["Retry-After"] = str(RETRY_AFTER_OCUPADA)
    elif isinstance(exc, DemasiadosIntentos):
        headers["Retry-After"] = str(exc.segundos)
    # PagosRechazo / TokenRechazado: se expone su código público, no el detalle de payments.
    detalle = "payments rechazó el pedido" if isinstance(exc, PagosRechazo) else str(exc)
    return JSONResponse(ErrorOut(detail=detalle, code=exc.code).model_dump(), status_code=codigo, headers=headers)


class PagosSinToken:
    """Pasarela usada cuando no hay token de servicio: el checkout sigue (puede recuperar una orden
    que ya tiene intento) y solo falla con 503 si de verdad necesita hablar con payments."""

    def crear_intento(self, pedido, clave):
        raise PagosNoDisponible("no hay token de servicio para llamar a payments")

    def consultar_intento(self, intento_id):
        raise PagosNoDisponible("no hay token de servicio para llamar a payments")


async def pasarela(container) -> PasarelaDePagos:
    try:
        return await container.pagos()
    except (ServiceTokenUnavailable, AuthConfigError) as exc:
        log.warning("token_de_servicio_no_disponible", dependencia="payments", error_type=type(exc).__name__)
        return PagosSinToken()


def orden_out(o: Orden) -> OrdenOut:
    return OrdenOut(
        orden_id=o.id,
        reserva_id=o.reserva_id,
        evento_id=o.evento_id,
        estado=o.estado.value,
        monto_total=str(o.monto_total),
        moneda=o.moneda,
        checkout_url=o.checkout_url,
        creada_en=o.creada_en,
        pagada_en=o.pagada_en,
    )


def ticket_out(t: TicketVista) -> TicketOut:
    return TicketOut(
        codigo_ticket=t.codigo,
        estado=t.estado,
        orden_id=t.orden_id,
        evento_id=t.evento_id,
        evento_nombre=t.evento_nombre,
        evento_inicia_en=t.evento_inicia_en,
        sector_evento_id=t.sector_evento_id,
        sector_nombre=t.sector_nombre,
        asiento_evento_id=t.asiento_evento_id,
        fila=t.fila,
        numero=t.numero,
        precio_pagado=t.precio_pagado,
        creado_en=t.creado_en,
    )


@router.post(
    "/api/v1/reservations/{reservation_id}/checkout",
    tags=["compras"],
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar el pago de una reserva",
    description="Crea la orden de una reserva `PENDIENTE` vigente (la reserva pasa a `PROCESANDO_PAGO`) y su "
    "intento de pago en payments, y devuelve la `checkout_url` a la que se redirige al cliente. Una reserva "
    "tiene una sola orden: repetir el checkout, con cualquier clave, devuelve la misma orden con 200. La misma "
    "`Idempotency-Key` (UUID) usada para otra reserva responde 409 `IDEMPOTENCY_KEY_REUSED`. Una reserva de "
    "usuario la paga su dueño, con el rol `customer`; un `admin` o `event_owner` recibe 403 aunque tenga "
    "`customer`. Una reserva de invitado la paga quien trae su token (header `X-Guest-Token` o cookie) y "
    "después de verificar el email del comprador; si no, 409 `BUYER_NOT_VERIFIED`.",
    response_model=OrdenOut,
    responses={
        200: {"model": OrdenOut, "description": "La reserva ya tenía orden: la orden existente"},
        **AUTH_RESPONSES,
        401: {"description": "Sin access token ni token de invitado vigente, o con un access token inválido"},
        400: _respuesta(
            ErrorOut, "`IDEMPOTENCY_KEY_REQUIRED` | `IDEMPOTENCY_KEY_INVALID`", "falta el header o no es un UUID"
        ),
        404: _respuesta(ErrorOut, "`RESERVATION_NOT_FOUND`", "no existe o es de otro dueño"),
        409: _respuesta(
            ErrorOut,
            "`RESERVATION_NOT_PAYABLE` | `EVENT_NOT_ON_SALE` | `IDEMPOTENCY_KEY_REUSED` | `BUYER_NOT_VERIFIED`",
            "la reserva no se puede pagar, la clave es de otra reserva o falta verificar al comprador",
        ),
        502: _respuesta(ErrorOut, "`PAYMENTS_REJECTED`", "payments rechazó el intento (error de contrato)"),
        503: _respuesta(
            ErrorOut,
            "`PAYMENTS_UNAVAILABLE` | `RESERVATION_BUSY`",
            "payments no responde o la base no pudo bloquear la reserva; reintentar (`Retry-After`)",
        ),
    },
)
async def checkout(
    reservation_id: ReservationId,
    request: Request,
    response: Response,
    s: Solicitante = Depends(solicitante),
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", max_length=255, description="UUID por checkout"
    ),
):
    c = request.app.state.container
    _identificado(s)
    try:
        clave = ClaveIdempotencia.desde_header(idempotency_key)
    except ErrorDeSales as exc:
        return _error(exc)
    quien = QuienPaga(None, False, s.token_invitado)
    if s.principal is not None:
        if s.principal.roles & ROLES_QUE_NO_COMPRAN:
            log.warning("auth_no_compra", roles=sorted(set(s.principal.roles) & ROLES_QUE_NO_COMPRAN))
            raise HTTPException(status.HTTP_403_FORBIDDEN, MENSAJE_NO_COMPRA)
        usuario = usuario_de(s.principal)
        if usuario is None:
            return _usuario_invalido()
        extraido = extract_token(request.headers)
        quien = QuienPaga(
            usuario,
            puede_comprar(s.principal.roles),
            s.token_invitado,
            access_token=getattr(extraido, "token", None),
        )
    pagos = await pasarela(c)
    try:
        r = await asyncio.to_thread(c.iniciar_checkout().ejecutar, quien, reservation_id, clave, pagos)
    except ErrorDeSales as exc:
        log.info("checkout_rechazado", reserva_id=reservation_id, code=exc.code)
        return _error(exc)
    response.headers.update(NO_STORE)
    if not r.nueva:
        response.status_code = status.HTTP_200_OK
    return orden_out(r.orden)


_RESPUESTAS_ORDEN = {
    **AUTH_RESPONSES,
    401: {"description": "Sin access token ni token de invitado, o con un access token inválido"},
    404: _respuesta(ErrorOut, "`ORDER_NOT_FOUND`", "no existe o es de otro dueño"),
}


def _identificado(s: Solicitante) -> tuple[uuid.UUID | None, bool]:
    """El usuario y si es `admin`; sin sesión ni token de invitado, 401."""
    if s.principal is None:
        if not s.token_invitado:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado", headers={"WWW-Authenticate": "Bearer"})
        return None, False
    return usuario_de(s.principal), s.principal.has_any_role(frozenset({"admin"}))


@router.post(
    "/api/v1/orders/consulta",
    tags=["compras"],
    summary="Ver mi compra (invitado)",
    description="La compra de un invitado con el código de compra que le llegó por mail, junto con su email o con "
    "el id de la orden (uno de los dos). No pide sesión ni token de invitado. El código se compara sin distinguir "
    "mayúsculas, guiones ni espacios, y el email sin distinguir mayúsculas. Solo responde órdenes de invitado "
    "pagadas; cualquier otra combinación responde 404 con el mismo mensaje. Los intentos fallidos se cuentan por IP "
    "y por email u orden: al llegar al límite de la ventana responde 429 con `Retry-After`, aunque el código sea "
    "correcto. Va por POST para que el código no quede en la URL ni en la bitácora de solicitudes.",
    response_model=CompraConsultadaOut,
    responses={
        404: _respuesta(ErrorOut, "`PURCHASE_NOT_FOUND`", "no hay una compra pagada de invitado con esos datos"),
        422: {"description": "Falta el código, o no viene ni el email ni el id de la orden, o vienen los dos"},
        429: _respuesta(
            ErrorOut, "`TOO_MANY_ATTEMPTS`", "demasiados intentos fallidos; reintentar después de `Retry-After`"
        ),
    },
)
async def ver_mi_compra(cuerpo: ConsultaCompraIn, request: Request, response: Response):
    c = request.app.state.container
    ip = request.client.host if request.client else None
    try:
        compra = await asyncio.to_thread(
            c.consultar_compra_por_codigo().ejecutar,
            cuerpo.codigo,
            email=cuerpo.email,
            orden_id=cuerpo.orden_id,
            ip=ip,
        )
    except (CompraNoEncontrada, DemasiadosIntentos) as exc:
        log.info("mi_compra_rechazada", code=exc.code)
        return _error(exc)
    response.headers.update(NO_STORE)
    return CompraConsultadaOut(
        orden=orden_out(compra.orden),
        tickets=[ticket_out(t) for t in compra.tickets],
        evento_nombre=compra.evento_nombre,
    )


@router.get(
    "/api/v1/orders/{order_id}",
    tags=["compras"],
    summary="Consultar una orden",
    description="Estado comercial de la compra, tal como está en sales (no consulta a payments). Solo para el "
    "dueño (por sesión o por su token de invitado) o un `admin`; una orden ajena responde 404 igual que una "
    "inexistente.",
    response_model=OrdenOut,
    responses=_RESPUESTAS_ORDEN,
)
async def consultar_orden(
    order_id: OrderId, request: Request, response: Response, s: Solicitante = Depends(solicitante)
):
    c = request.app.state.container
    usuario, es_admin = _identificado(s)
    try:
        orden = await asyncio.to_thread(c.consultar_orden().ejecutar, order_id, usuario, es_admin, s.token_invitado)
    except OrdenNoEncontrada as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return orden_out(orden)


@router.get(
    "/api/v1/orders/{order_id}/tickets",
    tags=["compras"],
    summary="Tickets de una orden",
    description="Los tickets emitidos al confirmarse la compra (lista vacía si la orden no está pagada). Solo "
    "para el dueño (por sesión o por su token de invitado) o un `admin`.",
    response_model=list[TicketOut],
    responses=_RESPUESTAS_ORDEN,
)
async def tickets_de_orden(
    order_id: OrderId, request: Request, response: Response, s: Solicitante = Depends(solicitante)
):
    c = request.app.state.container
    usuario, es_admin = _identificado(s)
    try:
        tickets = await asyncio.to_thread(c.consultar_tickets().de_orden, order_id, usuario, es_admin, s.token_invitado)
    except OrdenNoEncontrada as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return [ticket_out(t) for t in tickets]


@router.get(
    "/api/v1/tickets",
    tags=["tickets"],
    summary="Mis entradas",
    description="Los tickets del usuario autenticado, de todas sus compras, del más reciente al más antiguo "
    "(hasta 200). Requiere el rol `customer` o `admin`.",
    response_model=list[TicketOut],
    responses={**AUTH_RESPONSES},
)
async def mis_tickets(
    request: Request, response: Response, principal: Principal = Depends(require_roles("customer", "admin"))
):
    c = request.app.state.container
    usuario = usuario_de(principal)
    if usuario is None:
        return _usuario_invalido()
    tickets = await asyncio.to_thread(c.consultar_tickets().de_usuario, usuario)
    response.headers.update(NO_STORE)
    return [ticket_out(t) for t in tickets]


@router.post(
    "/api/v1/tickets/consulta",
    tags=["tickets"],
    summary="Detalle de un ticket (consulta sin efectos)",
    description="Un ticket por su código público (UUID), enviado en el cuerpo para que no quede en URLs ni en "
    "la bitácora de solicitudes. Es una lectura: no cambia nada y no exige `Idempotency-Key`. Solo para el "
    "dueño (por sesión o por su token de invitado) o un `admin`; un ticket ajeno responde 404 igual que uno inexistente, sin revelar si el código "
    "existe.",
    response_model=TicketDetalleOut,
    responses={
        **AUTH_RESPONSES,
        401: {"description": "Sin access token ni token de invitado, o con un access token inválido"},
        404: _respuesta(ErrorOut, "`TICKET_NOT_FOUND`", "no existe o es de otro dueño"),
    },
)
async def detalle_ticket(
    cuerpo: ConsultaTicketIn,
    request: Request,
    response: Response,
    s: Solicitante = Depends(solicitante),
):
    c = request.app.state.container
    usuario, es_admin = _identificado(s)
    try:
        t = await asyncio.to_thread(
            c.consultar_tickets().por_codigo, cuerpo.codigo_ticket, usuario, es_admin, s.token_invitado
        )
    except TicketNoEncontrado as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return TicketDetalleOut(**ticket_out(t).model_dump(), evento_finaliza_en=t.evento_finaliza_en)
