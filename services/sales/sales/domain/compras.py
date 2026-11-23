"""Compras: orden, intento de pago y tickets (change etapa1-sales-checkout, design D1–D3).

- `SolicitudDeCheckout`: reserva + K2, con el `hash_solicitud` que detecta la reutilización de la
  K2 para otra reserva.
- Agregado `Orden`: la orden comercial de una reserva completa y su único intento de pago.
- `ResultadoDePago` y `PedidoDeIntento`: lo que sales recibe de payments y lo que le pide (contrato
  `payments/payment-intents`).
- `EmisorDeTickets`: un ticket por asiento y `cantidad` tickets por ítem general.
- Eventos de dominio `OrdenCreada` y `CompraConfirmada`.
"""

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sales.domain.errores import ReservaNoPagable, TransicionInvalida
from sales.domain.reservas import ClaveIdempotencia, EventoDeDominio, Reserva
from sales.domain.valores import EstadoVenta, Precio

MONEDA = "ARS"
MAX_DESCRIPCION = 300


class EstadoOrden(StrEnum):
    PENDIENTE = "PENDIENTE"
    PAGADA = "PAGADA"
    VENCIDA = "VENCIDA"
    CANCELADA = "CANCELADA"


class EstadoTicket(StrEnum):
    VALIDO = "VALIDO"
    CANCELADO = "CANCELADO"
    DEVUELTO = "DEVUELTO"


class EstadoIntento(StrEnum):
    """Estados de un intento de pago en payments."""

    PENDIENTE = "pendiente"
    EN_GATEWAY = "en_gateway"
    APROBADO = "aprobado"
    VENCIDO = "vencido"

    @property
    def final(self) -> bool:
        return self in (EstadoIntento.APROBADO, EstadoIntento.VENCIDO)


@dataclass(frozen=True)
class SolicitudDeCheckout:
    reserva_id: int
    clave: ClaveIdempotencia

    @property
    def hash(self) -> str:
        """SHA-256 de `checkout:<reserva_id>`: la misma K2 solo vale para la misma reserva."""
        return hashlib.sha256(f"checkout:{self.reserva_id}".encode()).hexdigest()


@dataclass(frozen=True)
class DatosDeEvento:
    """Lo que payments necesita del evento (desde `estado_venta_evento`)."""

    evento_id: int
    nombre: str
    owner_id: uuid.UUID
    estado: EstadoVenta
    inicia_en: datetime
    finaliza_en: datetime


@dataclass(frozen=True)
class Orden:
    """Agregado raíz: la orden de una reserva completa, con como máximo un intento de pago."""

    id: int | None
    reserva_id: int
    evento_id: int
    usuario_id: uuid.UUID
    estado: EstadoOrden
    monto_total: Precio
    clave: uuid.UUID
    hash_solicitud: str
    creada_en: datetime
    moneda: str = MONEDA
    intento_pago_id: str | None = None
    checkout_url: str | None = None
    pagada_en: datetime | None = None

    @classmethod
    def para(cls, reserva: Reserva, solicitud: SolicitudDeCheckout, ahora: datetime) -> "Orden":
        if reserva.id != solicitud.reserva_id:
            raise TransicionInvalida("la solicitud de checkout es de otra reserva")
        if reserva.total <= 0:
            # Payments exige un monto mayor que 0 (y la base, `monto_total > 0`).
            raise ReservaNoPagable(f"la reserva {reserva.id} no tiene importe a pagar")
        return cls(
            id=None,
            reserva_id=reserva.id,
            evento_id=reserva.evento_id,
            usuario_id=reserva.usuario_id,
            estado=EstadoOrden.PENDIENTE,
            monto_total=Precio.de(reserva.total),
            clave=solicitud.clave.valor,
            hash_solicitud=solicitud.hash,
            creada_en=ahora,
        )

    @property
    def pendiente(self) -> bool:
        return self.estado is EstadoOrden.PENDIENTE

    def pagar(self, aprobado_en: datetime) -> "Orden":
        if not self.pendiente:
            raise TransicionInvalida(f"la orden {self.id} no está PENDIENTE")
        return replace(self, estado=EstadoOrden.PAGADA, pagada_en=aprobado_en)

    def vencer(self) -> "Orden":
        if not self.pendiente:
            raise TransicionInvalida(f"la orden {self.id} no está PENDIENTE")
        return replace(self, estado=EstadoOrden.VENCIDA)

    def vincular_intento(self, intento_id: str, checkout_url: str) -> "Orden":
        """Solo una vez: un intento de payments corresponde a una sola orden y viceversa."""
        if self.intento_pago_id is not None:
            if self.intento_pago_id != intento_id:
                raise TransicionInvalida(f"la orden {self.id} ya tiene otro intento de pago")
            return self
        return replace(self, intento_pago_id=intento_id, checkout_url=checkout_url)


@dataclass(frozen=True)
class ResultadoDePago:
    """Un intento de pago tal como lo informa payments (al crearlo o al consultarlo)."""

    intento_id: str
    orden_id: str
    estado: EstadoIntento
    monto: Decimal
    moneda: str
    checkout_url: str
    vence_en: datetime
    aprobado_en: datetime | None = None
    gateway: str | None = None


@dataclass(frozen=True)
class PedidoDeIntento:
    """Cuerpo de `POST /api/v1/intentos-de-pago` (design D1)."""

    orden_id: str
    cliente_id: str
    monto: str
    moneda: str
    evento_id: str
    owner_id: str
    evento_nombre: str
    fin_evento: datetime
    descripcion: str
    return_url: str
    vence_en: datetime

    @classmethod
    def para(cls, orden: Orden, reserva: Reserva, evento: DatosDeEvento, sales_ui_url: str) -> "PedidoDeIntento":
        return cls(
            orden_id=str(orden.id),
            cliente_id=str(orden.usuario_id),
            monto=str(orden.monto_total),
            moneda=orden.moneda,
            evento_id=str(evento.evento_id),
            owner_id=str(evento.owner_id),
            evento_nombre=evento.nombre,
            fin_evento=evento.finaliza_en,
            descripcion=descripcion_de_items(reserva),
            return_url=f"{sales_ui_url.rstrip('/')}/compra/{orden.id}",
            vence_en=reserva.vence_en,
        )


def descripcion_de_items(reserva: Reserva) -> str:
    """Cantidades por sector en el orden de los ítems: `"2 Platea, 3 Campo"` (hasta 300 caracteres)."""
    cantidades: dict[str, int] = {}
    for item in reserva.items:
        cantidades[item.sector_nombre] = cantidades.get(item.sector_nombre, 0) + item.cantidad
    texto = ", ".join(f"{n} {nombre}" for nombre, n in cantidades.items())
    return texto if len(texto) <= MAX_DESCRIPCION else texto[: MAX_DESCRIPCION - 1] + "…"


@dataclass(frozen=True)
class Ticket:
    codigo: uuid.UUID
    orden_id: int
    item_reserva_id: int
    evento_id: int
    sector_evento_id: int
    asiento_evento_id: int | None
    usuario_id: uuid.UUID
    estado: EstadoTicket
    precio_pagado: Precio
    creado_en: datetime


class EmisorDeTickets:
    """Emite los tickets de una compra confirmada: uno por asiento numerado y `cantidad` por cada
    ítem general, con el precio unitario histórico. El código es UUID v4 (aleatorio, no
    secuencial): es el identificador público del ticket."""

    def __init__(self, generar_codigo: Callable[[], uuid.UUID] = uuid.uuid4) -> None:
        self.generar_codigo = generar_codigo

    def emitir(self, reserva: Reserva, orden: Orden, ahora: datetime) -> tuple[Ticket, ...]:
        if orden.reserva_id != reserva.id or orden.id is None:
            raise TransicionInvalida("la orden no es de esta reserva")
        tickets: list[Ticket] = []
        for item in reserva.items:
            if item.id is None:
                raise TransicionInvalida("los ítems de la reserva no tienen id")
            for _ in range(item.cantidad):
                tickets.append(
                    Ticket(
                        codigo=self.generar_codigo(),
                        orden_id=orden.id,
                        item_reserva_id=item.id,
                        evento_id=reserva.evento_id,
                        sector_evento_id=item.sector_evento_id,
                        asiento_evento_id=item.asiento_evento_id,
                        usuario_id=orden.usuario_id,
                        estado=EstadoTicket.VALIDO,
                        precio_pagado=item.precio_unitario,
                        creado_en=ahora,
                    )
                )
        return tuple(tickets)


def orden_creada(orden: Orden, ahora: datetime) -> EventoDeDominio:
    return EventoDeDominio(
        tipo="OrdenCreada",
        ocurrido_en=ahora,
        datos={
            "orden_id": orden.id,
            "reserva_id": orden.reserva_id,
            "evento_id": orden.evento_id,
            "usuario_id": str(orden.usuario_id),
            "monto_total": str(orden.monto_total),
            "moneda": orden.moneda,
        },
    )


def compra_confirmada(orden: Orden, tickets: tuple[Ticket, ...], ahora: datetime) -> EventoDeDominio:
    return EventoDeDominio(
        tipo="CompraConfirmada",
        ocurrido_en=ahora,
        datos={
            "orden_id": orden.id,
            "reserva_id": orden.reserva_id,
            "usuario_id": str(orden.usuario_id),
            "evento_id": orden.evento_id,
            "monto_total": str(orden.monto_total),
            "codigos_ticket": [str(t.codigo) for t in tickets],
        },
    )
