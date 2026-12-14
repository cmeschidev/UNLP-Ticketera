"""Reservas de entradas (design D9; comprador invitado, design D3 de etapa2-sales-reserva-invitado):

- `POST /api/v1/reservations`: reserva atómica e idempotente (`Idempotency-Key`). Con sesión, rol
  `customer` sin `admin` ni `event_owner`; sin sesión, como comprador invitado.
- `GET /api/v1/reservations/mine`: el reservas pendientes del usuario autenticado, leído de la base.
- `GET /api/v1/reservations/{reservation_id}`: la reserva para su dueño (por sesión o por token de
  invitado) o un `admin`; una ajena responde 404 igual que una inexistente.
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response, status
from fastapi.responses import JSONResponse

from sales.application.reservas import PedidoDeInvitado
from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaInvalida,
    ClaveIdempotenciaRequerida,
    ClaveIdempotenciaReutilizada,
    CupoInsuficiente,
    DemasiadasEntradas,
    DemasiadasReservasActivas,
    DemasiadosPedidos,
    ErrorDeSales,
    EventoNoALaVenta,
    EventoNoEncontrado,
    ReservaNoEncontrada,
    ReservaOcupada,
    SolicitudInvalida,
)
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado, Reserva
from sales.presentation.api.schemas import ConflictoReservaOut, ErrorOut, ItemReservaOut, ReservaIn, ReservaOut
from sales.presentation.invitado import HEADER_INVITADO, entregar_token, token_del_pedido
from sales.presentation.roles import MENSAJE_NO_COMPRA, ROLES_QUE_NO_COMPRAN, puede_comprar
from ticketera_auth import (
    AUTH_RESPONSES,
    AuthConfig,
    Principal,
    current_principal,
    current_user,
    get_auth_config,
    optional_user,
    require_roles,
)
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
    (DemasiadasReservasActivas, 409),
    (DemasiadosPedidos, 429),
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
    if isinstance(exc, DemasiadosPedidos):
        headers["Retry-After"] = str(exc.segundos)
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


@dataclass(frozen=True)
class Solicitante:
    """Quién hace el pedido: un usuario (`principal`) o, sin access token, un comprador invitado con
    su token (si lo trae) y su IP. Un access token inválido ya lo rechazó el middleware con 401."""

    principal: Principal | None
    token_invitado: str | None = field(default=None, repr=False)
    ip: str | None = None

    @property
    def es_invitado(self) -> bool:
        return self.principal is None


async def solicitante(
    request: Request,
    principal: Principal | None = Depends(optional_user),
    config: AuthConfig = Depends(get_auth_config),
) -> Solicitante:
    """Con access token: el usuario (403 si es un token de servicio o el origen no está permitido)."""
    if principal is not None:
        principal = await current_user(await current_principal(request, principal, config))
    token = token_del_pedido(request.headers, request.headers.get("cookie"))
    return Solicitante(principal, token, request.client.host if request.client else None)


async def dueño_del_pedido(s: Solicitante = Depends(solicitante)) -> Solicitante:
    """Quién puede reservar (design D3): un `customer` sin `admin` ni `event_owner`, o un invitado.
    Con sesión manda la sesión, aunque también traiga un token de invitado."""
    if s.principal is not None and not puede_comprar(s.principal.roles):
        if s.principal.roles & ROLES_QUE_NO_COMPRAN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, MENSAJE_NO_COMPRA)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No tiene el rol requerido")
    return s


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
    "`RESERVA_TTL_MINUTOS` (10). Idempotente por dueño: la misma `Idempotency-Key` (UUID) con el mismo contenido "
    "devuelve la reserva original con 200; con otro contenido, 409 `IDEMPOTENCY_KEY_REUSED`. Hasta 10 entradas por "
    "reserva (y por compra).\n\n"
    "**Con sesión** reserva el usuario, que necesita el rol `customer` (un `admin` o un `event_owner` recibe 403 "
    "aunque lo tenga). **Sin sesión** reserva un comprador invitado: con su token (`X-Guest-Token` o la cookie "
    "`tiketear_invitado`; el header manda) o, si no trae uno vigente, con uno nuevo que la respuesta devuelve en "
    "`X-Guest-Token` y en la cookie `HttpOnly`. Un invitado tiene hasta `INVITADO_MAX_RESERVAS_ACTIVAS` (2) reservas "
    "sin pagar y límites por IP (`INVITADO_RESERVAS_POR_IP`, `INVITADO_TOKENS_POR_IP`).",
    response_model=ReservaOut,
    responses={
        200: {"model": ReservaOut, "description": "Reintento con la misma clave: la reserva original"},
        201: {
            "model": ReservaOut,
            "description": "Reserva creada. Si sales emitió un token de invitado, viene en `X-Guest-Token` y en la "
            "cookie `tiketear_invitado`",
            "headers": {
                HEADER_INVITADO: {
                    "description": "Token de invitado emitido en este pedido",
                    "schema": {"type": "string"},
                }
            },
        },
        401: {"description": "El access token está vencido o es inválido (nunca pasa a invitado)"},
        403: {"description": "Token de servicio, usuario sin `customer`, o `admin` o `event_owner`"},
        400: _respuesta(
            ErrorOut, "`IDEMPOTENCY_KEY_REQUIRED` | `IDEMPOTENCY_KEY_INVALID`", "falta el header o no es un UUID"
        ),
        404: _respuesta(ErrorOut, "`EVENT_NOT_FOUND`", "sales no tiene el evento"),
        409: _respuesta(
            ConflictoReservaOut,
            "`SEATS_NOT_AVAILABLE` | `INSUFFICIENT_CAPACITY` | `IDEMPOTENCY_KEY_REUSED` | `EVENT_NOT_ON_SALE` | "
            "`TOO_MANY_ACTIVE_RESERVATIONS`",
            "no se puede reservar; no quedó ningún cambio",
        ),
        429: _respuesta(
            ErrorOut,
            "`TOO_MANY_REQUESTS`",
            "un invitado superó el límite de reservas o de tokens de su IP; reintentar después de `Retry-After`",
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
    s: Solicitante = Depends(dueño_del_pedido),
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", max_length=255, description="UUID por intento lógico de reserva"
    ),
):
    c = request.app.state.container
    try:
        clave = ClaveIdempotencia.desde_header(idempotency_key)
    except ErrorDeSales as exc:
        return _error(exc)
    items = [ItemSolicitado(i.sector_evento_id, i.asiento_evento_id, i.cantidad) for i in cuerpo.items]
    emitidos: list[str] = []
    try:
        if s.es_invitado:
            pedido = PedidoDeInvitado(s.token_invitado, s.ip)
            r = await asyncio.to_thread(
                c.reservar().ejecutar_invitado, pedido, clave, cuerpo.evento_id, items, emitidos.append
            )
        else:
            usuario = usuario_de(s.principal)
            if usuario is None:
                return _usuario_invalido()
            r = await asyncio.to_thread(c.reservar().ejecutar, usuario, clave, cuerpo.evento_id, items)
    except ErrorDeSales as exc:
        log.info("reserva_rechazada", evento_id=cuerpo.evento_id, code=exc.code, invitado=s.es_invitado)
        error = _error(exc)
        if emitidos:  # el token se emitió antes de que fallara la reserva: el reintento lo reusa
            entregar_token(error, emitidos[0], c.settings)
        return error
    response.headers.update(NO_STORE)
    if r.token_emitido:
        entregar_token(response, r.token_emitido, c.settings)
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
    description="Estado, ítems, total, vencimiento y la orden (si ya se inició el pago). Solo para el dueño, por su "
    "sesión o por su token de invitado (`X-Guest-Token` o la cookie `tiketear_invitado`), o un `admin`; una reserva "
    "ajena responde 404 igual que una inexistente. Una `PENDIENTE` vencida se informa `VENCIDA`.",
    response_model=ReservaOut,
    responses={
        **AUTH_RESPONSES,
        401: {"description": "Sin access token ni token de invitado, o con un access token inválido"},
        404: _respuesta(ErrorOut, "`RESERVATION_NOT_FOUND`", "no existe o es de otro dueño"),
    },
)
async def consultar(
    reservation_id: ReservationId, request: Request, response: Response, s: Solicitante = Depends(solicitante)
):
    c = request.app.state.container
    if s.principal is None and not s.token_invitado:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado", headers={"WWW-Authenticate": "Bearer"})
    es_admin = s.principal is not None and s.principal.has_any_role(frozenset({"admin"}))
    usuario = usuario_de(s.principal) if s.principal is not None else None
    try:
        v = await asyncio.to_thread(c.consultar_reserva().ejecutar, reservation_id, usuario, es_admin, s.token_invitado)
    except ReservaNoEncontrada as exc:
        return _error(exc)
    response.headers.update(NO_STORE)
    return reserva_out(v.reserva, datetime.now(UTC), v.orden_id, v.checkout_url)
