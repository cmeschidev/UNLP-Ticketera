"""Reservas de entradas (design D9):

- `POST /api/v1/reservations`: reserva atómica e idempotente (`Idempotency-Key`), rol `customer` y sin `admin`.
- `GET /api/v1/reservations/mine`: el reservas pendientes del usuario autenticado, leído de la base.
- `GET /api/v1/reservations/{reservation_id}`: la reserva para su dueño o un `admin`; una ajena
  responde 404 igual que una inexistente.
"""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status
from fastapi.responses import JSONResponse

from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaInvalida,
    ClaveIdempotenciaRequerida,
    ClaveIdempotenciaReutilizada,
    CupoInsuficiente,
    DemasiadasEntradas,
    ErrorDeSales,
    EventoNoALaVenta,
    EventoNoEncontrado,
    ReservaNoEncontrada,
    ReservaOcupada,
    SolicitudInvalida,
)
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado, Reserva
from sales.presentation.api.schemas import ConflictoReservaOut, ErrorOut, ItemReservaOut, ReservaIn, ReservaOut
from sales.presentation.roles import require_comprador
from ticketera_auth import AUTH_RESPONSES, Principal, current_user, require_roles
from ticketera_logging import get_logger

log = get_logger("sales.api.reservas")

router = APIRouter(prefix="/api/v1/reservations", tags=["reservas"])

NO_STORE = {"Cache-Control": "no-store"}
RETRY_AFTER_SEGUNDOS = 2

ReservationId = Annotated[int, Path(ge=1, le=2**63 - 1, description="Id de la reserva")]

_ESTADOS: list[tuple[type[ErrorDeSales], int]] = [
    (ClaveIdempotenciaRequerida, 400),
    (ClaveIdempotenciaInvalida, 400),
    (EventoNoEncontrado, 404),
    (ReservaNoEncontrada, 404),
    (AsientosNoDisponibles, 409),
    (CupoInsuficiente, 409),
    (ClaveIdempotenciaReutilizada, 409),
    (EventoNoALaVenta, 409),
    (SolicitudInvalida, 422),
    (DemasiadasEntradas, 422),
    (ReservaOcupada, 503),
]


def codigo_http(exc: ErrorDeSales) -> int:
    return next((s for tipo, s in _ESTADOS if isinstance(exc, tipo)), 500)


def _error(exc: ErrorDeSales) -> JSONResponse:
    codigo = codigo_http(exc)
    headers = dict(NO_STORE)
    if codigo == 503:
        headers["Retry-After"] = str(RETRY_AFTER_SEGUNDOS)
    if codigo == 409:
        cuerpo = ConflictoReservaOut(
            detail=str(exc),
            code=exc.code,
            asientos_evento_id=getattr(exc, "asientos", []),
            sectores_evento_id=getattr(exc, "sectores", []),
        )
    else:
        cuerpo = ErrorOut(detail=str(exc), code=exc.code)
    return JSONResponse(cuerpo.model_dump(), status_code=codigo, headers=headers)


def _respuesta(modelo, codigos: str, descripcion: str) -> dict:
    return {"model": modelo, "description": f"{codigos}: {descripcion}"}


def reserva_out(
    reserva: Reserva, ahora: datetime, orden_id: int | None = None, checkout_url: str | None = None
) -> ReservaOut:
    return ReservaOut(
        reserva_id=reserva.id,
        evento_id=reserva.evento_id,
        estado=reserva.estado_efectivo(ahora).value,
        creada_en=reserva.creada_en,
        vence_en=reserva.vence_en,
        total=f"{reserva.total:.2f}",
        items=[
            ItemReservaOut(
                sector_evento_id=i.sector_evento_id,
                sector_nombre=i.sector_nombre,
                tipo_sector=i.tipo_sector.value,
                asiento_evento_id=i.asiento_evento_id,
                fila=i.fila,
                numero=i.numero,
                cantidad=i.cantidad,
                precio_unitario=str(i.precio_unitario),
                subtotal=f"{i.subtotal:.2f}",
            )
            for i in reserva.items
        ],
        orden_id=orden_id,
        checkout_url=checkout_url,
    )


def usuario_de(principal: Principal) -> uuid.UUID | None:
    try:
        return uuid.UUID(principal.user_id)
    except (ValueError, TypeError):
        return None


def _usuario_invalido() -> JSONResponse:
    return JSONResponse(
        ErrorOut(detail="El token no identifica a un usuario válido", code="INVALID_USER").model_dump(),
        status_code=status.HTTP_403_FORBIDDEN,
        headers=NO_STORE,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Reservar entradas",
    description="Aparta, todo o nada, asientos numerados y cantidades de sectores generales de un evento por "
    "`RESERVA_TTL_MINUTOS` (10). Idempotente: la misma `Idempotency-Key` (UUID) con el mismo contenido "
    "devuelve la reserva original con 200; con otro contenido, 409 `IDEMPOTENCY_KEY_REUSED`. Requiere el "
    "rol `customer` (un `admin` recibe 403 aunque lo tenga). Hasta 10 entradas por reserva (y por compra).",
    response_model=ReservaOut,
    responses={
        200: {"model": ReservaOut, "description": "Reintento con la misma clave: la reserva original"},
        **AUTH_RESPONSES,
        400: _respuesta(
            ErrorOut, "`IDEMPOTENCY_KEY_REQUIRED` | `IDEMPOTENCY_KEY_INVALID`", "falta el header o no es un UUID"
        ),
        404: _respuesta(ErrorOut, "`EVENT_NOT_FOUND`", "sales no tiene el evento"),
        409: _respuesta(
            ConflictoReservaOut,
            "`SEATS_NOT_AVAILABLE` | `INSUFFICIENT_CAPACITY` | `IDEMPOTENCY_KEY_REUSED` | `EVENT_NOT_ON_SALE`",
            "no se puede reservar; no quedó ningún cambio",
        ),
        422: _respuesta(ErrorOut, "`INVALID_ITEMS` | `TOO_MANY_TICKETS`", "solicitud inválida (o cuerpo mal formado)"),
        503: _respuesta(
            ErrorOut,
            "`RESERVATION_BUSY`",
            "la base no pudo bloquear el inventario a tiempo; reintentar (`Retry-After`)",
        ),
    },
)
async def reservar(
    cuerpo: ReservaIn,
    request: Request,
    response: Response,
    principal: Principal = Depends(require_comprador),
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", max_length=255, description="UUID por intento lógico de reserva"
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
    items = [ItemSolicitado(i.sector_evento_id, i.asiento_evento_id, i.cantidad) for i in cuerpo.items]
    try:
        r = await asyncio.to_thread(c.reservar().ejecutar, usuario, clave, cuerpo.evento_id, items)
    except ErrorDeSales as exc:
        log.info("reserva_rechazada", evento_id=cuerpo.evento_id, code=exc.code)
        return _error(exc)
    response.headers.update(NO_STORE)
    if not r.nueva:
        response.status_code = status.HTTP_200_OK
    return reserva_out(r.reserva, datetime.now(UTC))


@router.get(
    "/mine",
    summary="Mis reservas pendientes",
    description="Reservas del usuario autenticado que todavía no se pagaron, más recientes primero. Lee la base: "
    "no recrea ni renueva el vencimiento original. Una `PENDIENTE` vencida se informa `VENCIDA`.",
    response_model=list[ReservaOut],
    responses={**AUTH_RESPONSES},
)
async def mis_reservas(
    request: Request,
    response: Response,
    principal: Principal = Depends(require_roles("customer")),
    limite: int = Query(default=100, ge=1, le=100, description="Máximo de reservas devueltas"),
    offset: int = Query(default=0, ge=0, description="Desplazamiento para paginar"),
):
    c = request.app.state.container
    usuario = usuario_de(principal)
    if usuario is None:
        return _usuario_invalido()
    vistas = await asyncio.to_thread(c.listar_reservas_del_usuario().ejecutar, usuario, limite=limite, offset=offset)
    response.headers.update(NO_STORE)
    ahora = datetime.now(UTC)
    return [reserva_out(v.reserva, ahora, v.orden_id, v.checkout_url) for v in vistas]


@router.get(
    "/{reservation_id}",
    summary="Consultar una reserva",
    description="Estado, ítems, total, vencimiento y la orden (si ya se inició el pago). Solo para el dueño o un `admin`; una reserva ajena "
    "responde 404 igual que una inexistente. Una `PENDIENTE` vencida se informa `VENCIDA`.",
    response_model=ReservaOut,
    responses={
        **AUTH_RESPONSES,
        404: _respuesta(ErrorOut, "`RESERVATION_NOT_FOUND`", "no existe o es de otro usuario"),
    },
)
async def consultar(
    reservation_id: ReservationId, request: Request, response: Response, principal: Principal = Depends(current_user)
):
    c = request.app.state.container
    es_admin = principal.has_any_role(frozenset({"admin"}))
    try:
        v = await asyncio.to_thread(c.consultar_reserva().ejecutar, reservation_id, usuario_de(principal), es_admin)
    except ReservaNoEncontrada as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return reserva_out(v.reserva, datetime.now(UTC), v.orden_id, v.checkout_url)
