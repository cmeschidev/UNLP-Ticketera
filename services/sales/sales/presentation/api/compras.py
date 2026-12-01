"""Checkout, órdenes y tickets (change etapa1-sales-checkout, design D8):

- `POST /api/v1/reservations/{reservation_id}/checkout`: crea o recupera la orden y su intento de
  pago, idempotente por `Idempotency-Key` (K2). Dueño de la reserva con rol `customer` y sin `admin`.
- `GET /api/v1/orders/{order_id}` y `GET /api/v1/orders/{order_id}/tickets`: dueño o `admin`; una
  orden ajena responde 404 igual que una inexistente. Solo leen la base de sales.
- `GET /api/v1/tickets`: los tickets del usuario (`customer` o `admin`).
- `POST /api/v1/tickets/consulta`: el detalle de un ticket para su dueño o un `admin`, con el código en el
  cuerpo para que no quede en la URL ni en la bitácora; uno ajeno responde 404 igual que uno
  inexistente (etapa1-sales-tickets, design D3).
"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request, Response, status
from fastapi.responses import JSONResponse

from sales.domain.compras import Orden
from sales.domain.errores import (
    ClaveIdempotenciaInvalida,
    ClaveIdempotenciaRequerida,
    ClaveIdempotenciaReutilizada,
    ErrorDeSales,
    EventoNoALaVenta,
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
from sales.presentation.api.reservas import NO_STORE, ReservationId, _respuesta, _usuario_invalido, usuario_de
from sales.presentation.api.schemas import ConsultaTicketIn, ErrorOut, OrdenOut, TicketDetalleOut, TicketOut
from sales.presentation.roles import require_comprador
from ticketera_auth import (
    AUTH_RESPONSES,
    AuthConfigError,
    Principal,
    ServiceTokenUnavailable,
    current_user,
    require_roles,
)
from ticketera_logging import get_logger

log = get_logger("sales.api.compras")

router = APIRouter()

RETRY_AFTER_PAGOS = 5
RETRY_AFTER_OCUPADA = 2

OrderId = Annotated[int, Path(ge=1, le=2**63 - 1, description="Id de la orden")]

_ESTADOS: list[tuple[type[ErrorDeSales], int]] = [
    (ClaveIdempotenciaRequerida, 400),
    (ClaveIdempotenciaInvalida, 400),
    (ReservaNoEncontrada, 404),
    (OrdenNoEncontrada, 404),
    (TicketNoEncontrado, 404),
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
    if isinstance(exc, PagosNoDisponible):
        headers["Retry-After"] = str(RETRY_AFTER_PAGOS)
    elif isinstance(exc, ReservaOcupada):
        headers["Retry-After"] = str(RETRY_AFTER_OCUPADA)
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
    "`Idempotency-Key` (UUID) usada para otra reserva responde 409 `IDEMPOTENCY_KEY_REUSED`. Solo el dueño, "
    "con el rol `customer`. Un `admin` recibe 403 aunque tenga `customer`.",
    response_model=OrdenOut,
    responses={
        200: {"model": OrdenOut, "description": "La reserva ya tenía orden: la orden existente"},
        **AUTH_RESPONSES,
        400: _respuesta(
            ErrorOut, "`IDEMPOTENCY_KEY_REQUIRED` | `IDEMPOTENCY_KEY_INVALID`", "falta el header o no es un UUID"
        ),
        404: _respuesta(ErrorOut, "`RESERVATION_NOT_FOUND`", "no existe o es de otro usuario"),
        409: _respuesta(
            ErrorOut,
            "`RESERVATION_NOT_PAYABLE` | `EVENT_NOT_ON_SALE` | `IDEMPOTENCY_KEY_REUSED`",
            "la reserva no se puede pagar o la clave es de otra reserva",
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
    principal: Principal = Depends(require_comprador),
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", max_length=255, description="UUID por checkout"
    ),
):
    c = request.app.state.container
    try:
        clave = ClaveIdempotencia.desde_header(idempotency_key)
    except ErrorDeSales as exc:
        return _error(exc)
    usuario = usuario_de(principal)
    if usuario is None:
        return _usuario_invalido()
    pagos = await pasarela(c)
    try:
        r = await asyncio.to_thread(c.iniciar_checkout().ejecutar, usuario, reservation_id, clave, pagos)
    except ErrorDeSales as exc:
        log.info("checkout_rechazado", reserva_id=reservation_id, code=exc.code)
        return _error(exc)
    response.headers.update(NO_STORE)
    if not r.nueva:
        response.status_code = status.HTTP_200_OK
    return orden_out(r.orden)


_RESPUESTAS_ORDEN = {
    **AUTH_RESPONSES,
    404: _respuesta(ErrorOut, "`ORDER_NOT_FOUND`", "no existe o es de otro usuario"),
}


def _es_admin(principal: Principal) -> bool:
    return principal.has_any_role(frozenset({"admin"}))


@router.get(
    "/api/v1/orders/{order_id}",
    tags=["compras"],
    summary="Consultar una orden",
    description="Estado comercial de la compra, tal como está en sales (no consulta a payments). Solo para el "
    "dueño o un `admin`; una orden ajena responde 404 igual que una inexistente.",
    response_model=OrdenOut,
    responses=_RESPUESTAS_ORDEN,
)
async def consultar_orden(
    order_id: OrderId, request: Request, response: Response, principal: Principal = Depends(current_user)
):
    c = request.app.state.container
    try:
        orden = await asyncio.to_thread(
            c.consultar_orden().ejecutar, order_id, usuario_de(principal), _es_admin(principal)
        )
    except OrdenNoEncontrada as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return orden_out(orden)


@router.get(
    "/api/v1/orders/{order_id}/tickets",
    tags=["compras"],
    summary="Tickets de una orden",
    description="Los tickets emitidos al confirmarse la compra (lista vacía si la orden no está pagada). Solo "
    "para el dueño o un `admin`.",
    response_model=list[TicketOut],
    responses=_RESPUESTAS_ORDEN,
)
async def tickets_de_orden(
    order_id: OrderId, request: Request, response: Response, principal: Principal = Depends(current_user)
):
    c = request.app.state.container
    try:
        tickets = await asyncio.to_thread(
            c.consultar_tickets().de_orden, order_id, usuario_de(principal), _es_admin(principal)
        )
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
    "dueño o un `admin`; un ticket ajeno responde 404 igual que uno inexistente, sin revelar si el código "
    "existe.",
    response_model=TicketDetalleOut,
    responses={
        **AUTH_RESPONSES,
        404: _respuesta(ErrorOut, "`TICKET_NOT_FOUND`", "no existe o es de otro usuario"),
    },
)
async def detalle_ticket(
    cuerpo: ConsultaTicketIn,
    request: Request,
    response: Response,
    principal: Principal = Depends(current_user),
):
    c = request.app.state.container
    es_admin = principal.has_any_role(frozenset({"admin"}))
    try:
        t = await asyncio.to_thread(
            c.consultar_tickets().por_codigo, cuerpo.codigo_ticket, usuario_de(principal), es_admin
        )
    except TicketNoEncontrado as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return TicketDetalleOut(**ticket_out(t).model_dump(), evento_finaliza_en=t.evento_finaliza_en)
