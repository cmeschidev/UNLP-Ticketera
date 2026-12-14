"""DTOs de la API (Pydantic)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from sales.domain.valores import PATRON_ID_CATALOGO

# Ids de catalog: strings de 1 a 36 letras, dígitos, `-` o `_` (etapa1-sales-ids-catalog). En las
# entradas son estrictos: un número JSON responde 422.
IdCatalogoIn = Annotated[
    str,
    Field(pattern=PATRON_ID_CATALOGO, strict=True, description="Id de catalog (texto)", examples=["900001"]),
]


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: bool
    redis: bool


class SesionOut(BaseModel):
    user_id: str
    roles: list[str]


class ErrorOut(BaseModel):
    detail: str
    code: str | None = Field(default=None, description="Código del error, por ejemplo `EVENT_NOT_FOUND`")


class CompraOut(BaseModel):
    evento_id: str
    tickets: int = Field(description="Entradas efectivamente vendidas de este usuario en el evento")
    ultima_compra: datetime = Field(description="Compra más reciente del usuario en el evento")


class HistorialOut(BaseModel):
    usuario_id: str
    compras: list[CompraOut] = Field(description="Compras confirmadas por evento, lo más reciente primero")


class EventoVendidoOut(BaseModel):
    evento_id: str
    vendidos: int = Field(description="Entradas efectivamente vendidas (tickets VALIDO)")


class EstadisticasEventosOut(BaseModel):
    eventos: list[EventoVendidoOut] = Field(description="Vendidos por evento, de mayor a menor")


class SincronizacionOut(BaseModel):
    evento_id: str
    estado: Literal["PENDIENTE", "HABILITADO", "SUSPENDIDO", "CANCELADO"]
    sectores: int = Field(description="Cantidad de sectores del evento")
    asientos: int = Field(description="Cantidad de asientos numerados del evento")
    resultado: Literal["creado", "actualizado", "sin_cambios"]


class AsientoOut(BaseModel):
    asiento_evento_id: str
    fila: str
    numero: int
    estado: Literal["DISPONIBLE", "RESERVADO", "VENDIDO"]


class SectorOut(BaseModel):
    sector_evento_id: str
    nombre: str
    tipo_sector: Literal["NUMERADO", "GENERAL"]
    precio: str = Field(description="Precio unitario en ARS con 2 decimales", examples=["15000.00"])
    capacidad: int
    disponibles: int
    asientos: list[AsientoOut] | None = Field(
        default=None, description="Asientos ordenados por fila y número; `null` en los sectores generales"
    )


class DisponibilidadOut(BaseModel):
    evento_id: str
    nombre: str
    estado: Literal["PENDIENTE", "HABILITADO", "SUSPENDIDO", "CANCELADO"]
    inicia_en: datetime
    finaliza_en: datetime
    ventas_desde: datetime
    ventas_hasta: datetime = Field(description="Cierre efectivo de la venta: como máximo, una hora antes de inicia_en")
    a_la_venta: bool = Field(
        description="HABILITADO y dentro de [ventas_desde, ventas_hasta), con el cierre fijo una hora antes del inicio"
    )
    sectores: list[SectorOut]


# --- Reservas -----------------------------------------------------------------------------------

EstadoReservaLiteral = Literal["PENDIENTE", "PROCESANDO_PAGO", "CONFIRMADA", "VENCIDA", "CANCELADA"]


class ItemIn(BaseModel):
    """Un asiento de un sector numerado (`asiento_evento_id`) o una cantidad de un sector general."""

    sector_evento_id: IdCatalogoIn = Field(description="Id del sector en catalog", examples=["900101"])
    asiento_evento_id: IdCatalogoIn | None = Field(
        default=None, description="Id del asiento (solo sectores numerados)", examples=["9001001"]
    )
    cantidad: int | None = Field(default=None, description="Cantidad de entradas (solo sectores generales)")


class ReservaIn(BaseModel):
    evento_id: IdCatalogoIn
    items: list[ItemIn] = Field(max_length=50, description="Asientos y cantidades; hasta 10 entradas en total")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "evento_id": "900001",
                    "items": [
                        {"sector_evento_id": "900101", "asiento_evento_id": "9001001"},
                        {"sector_evento_id": "900102", "cantidad": 3},
                    ],
                }
            ]
        }
    }


class ItemReservaOut(BaseModel):
    sector_evento_id: str
    sector_nombre: str
    tipo_sector: Literal["NUMERADO", "GENERAL"]
    asiento_evento_id: str | None
    fila: str | None
    numero: int | None
    cantidad: int
    precio_unitario: str = Field(examples=["15000.00"])
    subtotal: str = Field(examples=["15000.00"])


class ReservaOut(BaseModel):
    reserva_id: int
    evento_id: str
    estado: EstadoReservaLiteral = Field(description="Estado efectivo: una PENDIENTE vencida se informa VENCIDA")
    creada_en: datetime
    vence_en: datetime
    total: str = Field(examples=["54000.00"])
    moneda: Literal["ARS"] = "ARS"
    items: list[ItemReservaOut]
    orden_id: int | None = Field(default=None, description="Orden de la reserva, si ya se inició el pago")
    checkout_url: str | None = Field(default=None, description="Checkout vigente de la orden, si ya se inició el pago")


class ConflictoReservaOut(ErrorOut):
    asientos_evento_id: list[str] = Field(default_factory=list, description="Asientos no disponibles")
    sectores_evento_id: list[str] = Field(default_factory=list, description="Sectores generales sin cupo")


# --- Compras: órdenes y tickets ------------------------------------------------------------------


class OrdenOut(BaseModel):
    orden_id: int
    reserva_id: int
    evento_id: str
    estado: Literal["PENDIENTE", "PAGADA", "VENCIDA", "CANCELADA"]
    monto_total: str = Field(examples=["39000.00"])
    moneda: Literal["ARS"] = "ARS"
    checkout_url: str | None = Field(
        description="Checkout de payments al que se redirige al cliente; null si payments todavía no creó el intento"
    )
    creada_en: datetime
    pagada_en: datetime | None


class TicketOut(BaseModel):
    codigo_ticket: uuid.UUID = Field(description="Código público del ticket (UUID v4)")
    estado: Literal["VALIDO", "CANCELADO", "DEVUELTO"]
    orden_id: int
    evento_id: str
    evento_nombre: str
    evento_inicia_en: datetime
    sector_evento_id: str
    sector_nombre: str
    asiento_evento_id: str | None
    fila: str | None
    numero: int | None
    precio_pagado: str = Field(examples=["15000.00"])
    creado_en: datetime


class ConsultaTicketIn(BaseModel):
    codigo_ticket: uuid.UUID = Field(description="Código público del ticket (UUID v4)")


class TicketDetalleOut(TicketOut):
    """Detalle de un ticket (etapa1-sales-tickets): agrega el fin del evento."""

    evento_finaliza_en: datetime


# --- "Ver mi compra" (etapa2-sales-compra-confirmada, design D6) ------------------------------------


class ConsultaCompraIn(BaseModel):
    """El código de compra del mail con el email del comprador o con el id de la orden (uno solo)."""

    codigo: str = Field(
        min_length=10,
        max_length=14,
        description="Código de compra del mail; sin distinguir mayúsculas, guiones ni espacios",
        examples=["K7QF-M2XP-9R"],
    )
    email: str | None = Field(
        default=None, min_length=3, max_length=320, description="Email del comprador", examples=["ana@example.com"]
    )
    orden_id: int | None = Field(default=None, ge=1, le=2**63 - 1, description="Id de la orden", examples=[55])

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"email": "ana@example.com", "codigo": "K7QF-M2XP-9R"},
                {"orden_id": 55, "codigo": "K7QF-M2XP-9R"},
            ]
        }
    }

    @model_validator(mode="after")
    def _email_u_orden(self) -> "ConsultaCompraIn":
        if (self.email is None) == (self.orden_id is None):
            raise ValueError("hace falta `email` u `orden_id`, uno de los dos")
        return self


class CompraConsultadaOut(BaseModel):
    """La compra de un invitado: la orden, sus tickets y el nombre del evento."""

    orden: OrdenOut
    tickets: list[TicketOut]
    evento_nombre: str | None = Field(description="Nombre del evento, de la foto guardada en los tickets")


# --- comprador invitado (etapa2-sales-checkout-invitado, design D7) --------------------------------

PATRON_TELEFONO = r"^\+[1-9]\d{6,14}$"


class CompradorIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, examples=["Ana"])
    apellido: str = Field(min_length=1, max_length=100, examples=["Pérez"])
    email: str = Field(
        min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", examples=["ana@example.com"]
    )
    telefono: str | None = Field(
        default=None, pattern=PATRON_TELEFONO, description="Opcional, en formato E.164", examples=["+5492215550101"]
    )


class CompradorOut(BaseModel):
    nombre: str
    apellido: str
    email: str
    telefono: str | None
    verificacion: Literal["PENDIENTE", "VERIFICADA"]
    codigo_vence_en: datetime | None = Field(default=None, description="Vencimiento del código enviado")
    reenvio_desde: datetime | None = Field(default=None, description="Desde cuándo se puede pedir otro código")


class VerificacionIn(BaseModel):
    codigo: str = Field(pattern=r"^\d{6}$", description="El código de 6 dígitos que llegó por email")


class CodigoInvalidoOut(ErrorOut):
    intentos_restantes: int = Field(description="Intentos que quedan antes de tener que pedir otro código")
