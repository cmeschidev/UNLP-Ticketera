"""Tablas del schema `sales` (SQLModel). La app importa este módulo para que
`reflex db makemigrations` las detecte.

Las invariantes del inventario las garantiza la base con `CHECK` y unique (ver
`docs/sales/modelo-de-datos.md`, sección 4). Las reglas que cruzan tablas (sector del ítem del
mismo evento, asiento del mismo sector) se validan en la capa de servicio: no se usan triggers.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _ts(nullable: bool = False) -> Any:
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable))


# Ids que vienen de catalog: texto de hasta 36 caracteres, como en catalog (etapa1-sales-ids-catalog).
LARGO_ID_CATALOGO = 36
LARGO_OWNER_ID = 64


def _id_catalogo(nullable: bool = False, **kwargs: Any) -> Any:
    return Field(sa_column=Column(String(LARGO_ID_CATALOGO), nullable=nullable, **kwargs))


def _evento_fk() -> Any:
    return Field(
        sa_column=Column(
            String(LARGO_ID_CATALOGO),
            ForeignKey("estado_venta_evento.evento_id", ondelete="CASCADE"),
            nullable=False,
        )
    )


def _identity() -> Any:
    return Field(default=None, sa_column=Column(BigInteger, Identity(always=False), primary_key=True))


class EstadoVentaEventoRow(SQLModel, table=True):
    __tablename__ = "estado_venta_evento"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('PENDIENTE', 'HABILITADO', 'SUSPENDIDO', 'CANCELADO')", name="ck_estado_venta_evento_estado"
        ),
        CheckConstraint("inicia_en < finaliza_en", name="ck_estado_venta_evento_fechas_evento"),
        CheckConstraint("ventas_desde < ventas_hasta", name="ck_estado_venta_evento_ventana"),
        CheckConstraint("ventas_hasta <= inicia_en", name="ck_estado_venta_evento_venta_antes_del_inicio"),
    )

    evento_id: str = Field(sa_column=Column(String(LARGO_ID_CATALOGO), primary_key=True))
    nombre: str = Field(sa_column=Column(String(200), nullable=False))
    owner_id: str = Field(sa_column=Column(String(LARGO_OWNER_ID), nullable=False))
    estado: str = Field(sa_column=Column(String(20), nullable=False))
    inicia_en: datetime = _ts()
    finaliza_en: datetime = _ts()
    ventas_desde: datetime = _ts()
    ventas_hasta: datetime = _ts()
    # Descriptivos para mis entradas (etapa2-sales-mis-entradas-visual): nulos hasta que catalog los informe.
    lugar: str | None = Field(default=None, sa_column=Column(String(200), nullable=True))
    imagen_hero: str | None = Field(default=None, sa_column=Column(String(200), nullable=True))
    imagen_tile: str | None = Field(default=None, sa_column=Column(String(200), nullable=True))
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()


class InventarioSectorRow(SQLModel, table=True):
    __tablename__ = "inventario_sector"
    __table_args__ = (
        CheckConstraint("tipo_sector IN ('NUMERADO', 'GENERAL')", name="ck_inventario_sector_tipo"),
        CheckConstraint("capacidad >= 0", name="ck_inventario_sector_capacidad"),
        CheckConstraint("cantidad_reservada >= 0", name="ck_inventario_sector_reservada"),
        CheckConstraint("cantidad_vendida >= 0", name="ck_inventario_sector_vendida"),
        CheckConstraint("precio >= 0", name="ck_inventario_sector_precio"),
        CheckConstraint(
            "cantidad_reservada + cantidad_vendida <= capacidad", name="ck_inventario_sector_sin_sobreventa"
        ),
        Index("ix_sales_inventario_sector_evento", "evento_id"),
    )

    id: int | None = _identity()
    evento_id: str = _evento_fk()
    sector_evento_id: str = _id_catalogo(unique=True)
    nombre: str = Field(sa_column=Column(String(100), nullable=False))
    tipo_sector: str = Field(sa_column=Column(String(20), nullable=False))
    capacidad: int = Field(sa_column=Column(Integer, nullable=False))
    cantidad_reservada: int = Field(default=0, sa_column=Column(Integer, nullable=False, server_default=text("0")))
    cantidad_vendida: int = Field(default=0, sa_column=Column(Integer, nullable=False, server_default=text("0")))
    precio: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()


class InventarioAsientoRow(SQLModel, table=True):
    __tablename__ = "inventario_asiento"
    __table_args__ = (
        CheckConstraint("estado IN ('DISPONIBLE', 'RESERVADO', 'VENDIDO')", name="ck_inventario_asiento_estado"),
        CheckConstraint(
            "(estado = 'RESERVADO' AND reserva_id IS NOT NULL AND retencion_vence_en IS NOT NULL)"
            " OR (estado <> 'RESERVADO' AND reserva_id IS NULL AND retencion_vence_en IS NULL)",
            name="ck_inventario_asiento_retencion",
        ),
        Index("ix_sales_inventario_asiento_sector", "inventario_sector_id"),
        Index(
            "ix_sales_inventario_asiento_reserva",
            "reserva_id",
            postgresql_where=text("reserva_id IS NOT NULL"),
        ),
    )

    id: int | None = _identity()
    inventario_sector_id: int = Field(
        sa_column=Column(BigInteger, ForeignKey("inventario_sector.id", ondelete="CASCADE"), nullable=False)
    )
    asiento_evento_id: str = _id_catalogo(unique=True)
    fila: str = Field(sa_column=Column(String(10), nullable=False))
    numero: int = Field(sa_column=Column(Integer, nullable=False))
    estado: str = Field(sa_column=Column(String(20), nullable=False))
    # FK a la reserva activa (sin ON DELETE: NO ACTION, se verifica al final de cada sentencia).
    reserva_id: int | None = Field(
        default=None,
        sa_column=Column(BigInteger, ForeignKey("reserva.id", name="fk_inventario_asiento_reserva"), nullable=True),
    )
    retencion_vence_en: datetime | None = _ts(nullable=True)
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()


ESTADOS_RESERVA = "('PENDIENTE', 'PROCESANDO_PAGO', 'CONFIRMADA', 'VENCIDA', 'CANCELADA')"


class TokenInvitadoRow(SQLModel, table=True):
    """Token de un comprador invitado (etapa2-sales-reserva-invitado, design D1 y D2): solo el
    SHA-256 del token, nunca el token."""

    __tablename__ = "token_invitado"
    __table_args__ = (
        UniqueConstraint("hash_token", name="uq_token_invitado_hash"),
        CheckConstraint("vence_en > creado_en", name="ck_token_invitado_vencimiento"),
    )

    id: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), primary_key=True))
    hash_token: str = Field(sa_column=Column(String(64), nullable=False))
    creado_en: datetime = _ts()
    vence_en: datetime = _ts()


class ReservaRow(SQLModel, table=True):
    __tablename__ = "reserva"
    __table_args__ = (
        CheckConstraint(f"estado IN {ESTADOS_RESERVA}", name="ck_reserva_estado"),
        CheckConstraint("vence_en > creado_en", name="ck_reserva_vencimiento"),
        CheckConstraint("(estado = 'CONFIRMADA') = (confirmada_en IS NOT NULL)", name="ck_reserva_confirmada_en"),
        UniqueConstraint("usuario_id", "clave_idempotencia", name="uq_reserva_usuario_clave"),
        UniqueConstraint("invitado_id", "clave_idempotencia", name="uq_reserva_invitado_clave"),
        CheckConstraint("num_nonnulls(usuario_id, invitado_id) = 1", name="ck_reserva_un_dueno"),
        Index(
            "ix_sales_reserva_invitado_activas",
            "invitado_id",
            postgresql_where=text("estado IN ('PENDIENTE', 'PROCESANDO_PAGO')"),
        ),
        Index("ix_sales_reserva_vencimiento", "vence_en", postgresql_where=text("estado = 'PENDIENTE'")),
        Index("ix_sales_reserva_procesando_pago", "vence_en", postgresql_where=text("estado = 'PROCESANDO_PAGO'")),
        Index("ix_sales_reserva_usuario", "usuario_id", text("creado_en DESC")),
    )

    id: int | None = _identity()
    evento_id: str = _evento_fk()
    # Dueño: un usuario o un comprador invitado, exactamente uno (ck_reserva_un_dueno).
    usuario_id: uuid.UUID | None = Field(default=None, sa_column=Column(UUID(as_uuid=True), nullable=True))
    invitado_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            UUID(as_uuid=True), ForeignKey("token_invitado.id", name="fk_reserva_invitado"), nullable=True
        ),
    )
    estado: str = Field(sa_column=Column(String(25), nullable=False))
    vence_en: datetime = _ts()
    clave_idempotencia: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), nullable=False))
    hash_solicitud: str = Field(sa_column=Column(String(64), nullable=False))
    confirmada_en: datetime | None = _ts(nullable=True)
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()


class ItemReservaRow(SQLModel, table=True):
    __tablename__ = "item_reserva"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_item_reserva_cantidad"),
        CheckConstraint("precio_unitario >= 0", name="ck_item_reserva_precio"),
        CheckConstraint("inventario_asiento_id IS NULL OR cantidad = 1", name="ck_item_reserva_asiento_unitario"),
        UniqueConstraint("reserva_id", "inventario_asiento_id", name="uq_item_reserva_asiento"),
        Index("ix_sales_item_reserva_reserva", "reserva_id"),
        Index("ix_sales_item_reserva_sector", "inventario_sector_id"),
    )

    id: int | None = _identity()
    reserva_id: int = Field(sa_column=Column(BigInteger, ForeignKey("reserva.id", ondelete="CASCADE"), nullable=False))
    inventario_sector_id: int = Field(
        sa_column=Column(BigInteger, ForeignKey("inventario_sector.id", ondelete="CASCADE"), nullable=False)
    )
    inventario_asiento_id: int | None = Field(
        default=None,
        sa_column=Column(BigInteger, ForeignKey("inventario_asiento.id", ondelete="CASCADE"), nullable=True),
    )
    cantidad: int = Field(sa_column=Column(Integer, nullable=False))
    precio_unitario: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    creado_en: datetime = _ts()


class IntentoReservaRow(SQLModel, table=True):
    __tablename__ = "intento_reserva"
    __table_args__ = (
        CheckConstraint(
            "resultado IN ('EXITO', 'REPETIDA', 'RECHAZADO', 'ERROR')", name="ck_intento_reserva_resultado"
        ),
        CheckConstraint("duracion_ms IS NULL OR duracion_ms >= 0", name="ck_intento_reserva_duracion"),
        Index("ix_sales_intento_evento_fecha", "evento_id", text("creado_en DESC")),
        Index("ix_sales_intento_clave", "clave_idempotencia"),
        Index("ix_sales_intento_resultado_fecha", "resultado", text("creado_en DESC")),
    )

    id: int | None = _identity()
    clave_idempotencia: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), nullable=False))
    evento_id: str = _id_catalogo()
    # Sin dueño si un invitado fue rechazado antes de tener token. `invitado_id` sin FK: es un
    # registro y no frena el borrado de tokens.
    usuario_id: uuid.UUID | None = Field(default=None, sa_column=Column(UUID(as_uuid=True), nullable=True))
    invitado_id: uuid.UUID | None = Field(default=None, sa_column=Column(UUID(as_uuid=True), nullable=True))
    reserva_id: int | None = Field(
        default=None, sa_column=Column(BigInteger, ForeignKey("reserva.id", ondelete="SET NULL"), nullable=True)
    )
    resultado: str = Field(sa_column=Column(String(20), nullable=False))
    codigo_error: str | None = Field(default=None, sa_column=Column(String(50), nullable=True))
    detalle_error: Any = Field(default=None, sa_column=Column(JSONB, nullable=True))
    duracion_ms: int | None = Field(default=None, sa_column=Column(Integer, nullable=True))
    creado_en: datetime = _ts()


class OutboxRow(SQLModel, table=True):
    """Eventos de dominio de sales (`docs/sales/modelo-de-datos.md` §2.9). En la Etapa I solo se
    registran: `publicado_en` queda NULL hasta que exista el relay (Etapa III)."""

    __tablename__ = "outbox"
    __table_args__ = (Index("ix_sales_outbox_pendientes", "creado_en", postgresql_where=text("publicado_en IS NULL")),)

    id: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), primary_key=True))
    tipo: str = Field(sa_column=Column(String(80), nullable=False))
    version: int = Field(sa_column=Column(Integer, nullable=False))
    ocurrido_en: datetime = _ts()
    request_id: str | None = Field(default=None, sa_column=Column(String(64), nullable=True))
    datos: Any = Field(sa_column=Column(JSONB, nullable=False))
    publicado_en: datetime | None = _ts(nullable=True)
    creado_en: datetime = _ts()


class OrdenRow(SQLModel, table=True):
    """Orden de una reserva completa (`docs/sales/modelo-de-datos.md` §2.6): una por reserva y con
    como máximo un intento de pago en payments."""

    __tablename__ = "orden"
    __table_args__ = (
        CheckConstraint("estado IN ('PENDIENTE', 'PAGADA', 'VENCIDA', 'CANCELADA')", name="ck_orden_estado"),
        CheckConstraint("monto_total > 0", name="ck_orden_monto"),
        CheckConstraint("moneda = 'ARS'", name="ck_orden_moneda"),
        CheckConstraint("(estado = 'PAGADA') = (pagada_en IS NOT NULL)", name="ck_orden_pagada_en"),
        UniqueConstraint("reserva_id", name="uq_orden_reserva"),
        UniqueConstraint("usuario_id", "clave_idempotencia", name="uq_orden_usuario_clave"),
        UniqueConstraint("invitado_id", "clave_idempotencia", name="uq_orden_invitado_clave"),
        UniqueConstraint("intento_pago_id", name="uq_orden_intento_pago"),
        CheckConstraint("num_nonnulls(usuario_id, invitado_id) = 1", name="ck_orden_un_dueno"),
        CheckConstraint(
            "invitado_id IS NULL OR (comprador_nombre IS NOT NULL AND comprador_apellido IS NOT NULL "
            "AND comprador_email IS NOT NULL)",
            name="ck_orden_comprador_invitado",
        ),
        UniqueConstraint("codigo_compra_hash", name="uq_orden_codigo_compra"),
        CheckConstraint(
            "codigo_compra_hash IS NULL OR invitado_id IS NOT NULL", name="ck_orden_codigo_compra_invitado"
        ),
        Index("ix_sales_orden_usuario", "usuario_id", text("creado_en DESC")),
        Index("ix_sales_orden_invitado", "invitado_id", text("creado_en DESC")),
    )

    id: int | None = _identity()
    reserva_id: int = Field(sa_column=Column(BigInteger, ForeignKey("reserva.id", ondelete="CASCADE"), nullable=False))
    # Dueño: el de la reserva, un usuario o un comprador invitado (etapa2-sales-checkout-invitado, D1).
    usuario_id: uuid.UUID | None = Field(default=None, sa_column=Column(UUID(as_uuid=True), nullable=True))
    invitado_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(UUID(as_uuid=True), ForeignKey("token_invitado.id", name="fk_orden_invitado"), nullable=True),
    )
    # Datos del comprador invitado, verificados antes del checkout (design D2).
    comprador_nombre: str | None = Field(default=None, sa_column=Column(String(100), nullable=True))
    comprador_apellido: str | None = Field(default=None, sa_column=Column(String(100), nullable=True))
    comprador_email: str | None = Field(default=None, sa_column=Column(String(320), nullable=True))
    comprador_telefono: str | None = Field(default=None, sa_column=Column(String(32), nullable=True))
    # Hash del código de compra de un invitado (etapa2-sales-compra-confirmada, design D1).
    codigo_compra_hash: str | None = Field(default=None, sa_column=Column(String(64), nullable=True))
    estado: str = Field(sa_column=Column(String(20), nullable=False))
    monto_total: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    moneda: str = Field(sa_column=Column(String(3), nullable=False))
    clave_idempotencia: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), nullable=False))
    hash_solicitud: str = Field(sa_column=Column(String(64), nullable=False))
    intento_pago_id: str | None = Field(default=None, sa_column=Column(String(64), nullable=True))
    checkout_url: str | None = Field(default=None, sa_column=Column(String(500), nullable=True))
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()
    pagada_en: datetime | None = _ts(nullable=True)


class TicketRow(SQLModel, table=True):
    """Una entrada emitida después del pago (§2.7). `codigo_ticket` (UUID v4) es su id público; un
    asiento numerado no genera dos tickets, aunque uno esté cancelado o devuelto."""

    __tablename__ = "ticket"
    __table_args__ = (
        CheckConstraint("estado IN ('VALIDO', 'CANCELADO', 'DEVUELTO')", name="ck_ticket_estado"),
        CheckConstraint("precio_pagado >= 0", name="ck_ticket_precio"),
        UniqueConstraint("codigo_ticket", name="uq_ticket_codigo"),
        Index(
            "uq_sales_ticket_asiento_evento",
            "asiento_evento_id",
            unique=True,
            postgresql_where=text("asiento_evento_id IS NOT NULL"),
        ),
        Index("ix_sales_ticket_orden", "orden_id"),
        Index("ix_sales_ticket_item_reserva", "item_reserva_id"),
        Index("ix_sales_ticket_usuario", "usuario_id", text("creado_en DESC")),
        Index("ix_sales_ticket_invitado", "invitado_id"),
        CheckConstraint("num_nonnulls(usuario_id, invitado_id) = 1", name="ck_ticket_un_dueno"),
    )

    id: int | None = _identity()
    orden_id: int = Field(sa_column=Column(BigInteger, ForeignKey("orden.id", ondelete="CASCADE"), nullable=False))
    item_reserva_id: int = Field(
        sa_column=Column(BigInteger, ForeignKey("item_reserva.id", ondelete="CASCADE"), nullable=False)
    )
    evento_id: str = _id_catalogo()
    sector_evento_id: str = _id_catalogo()
    asiento_evento_id: str | None = _id_catalogo(nullable=True)
    usuario_id: uuid.UUID | None = Field(default=None, sa_column=Column(UUID(as_uuid=True), nullable=True))
    invitado_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(UUID(as_uuid=True), ForeignKey("token_invitado.id", name="fk_ticket_invitado"), nullable=True),
    )
    codigo_ticket: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), nullable=False))
    estado: str = Field(sa_column=Column(String(20), nullable=False))
    precio_pagado: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()


class VerificacionCompradorRow(SQLModel, table=True):
    """Datos del comprador de una reserva de invitado y verificación de su email (etapa2-sales-checkout-
    invitado, design D2 y D3): del código solo se guarda su HMAC. Se lee y escribe bajo el lock de la
    reserva."""

    __tablename__ = "verificacion_comprador"
    __table_args__ = (
        CheckConstraint("intentos_fallidos BETWEEN 0 AND 5", name="ck_verificacion_comprador_intentos"),
        CheckConstraint("(hash_codigo IS NULL) = (codigo_vence_en IS NULL)", name="ck_verificacion_comprador_codigo"),
    )

    reserva_id: int = Field(
        sa_column=Column(BigInteger, ForeignKey("reserva.id", ondelete="CASCADE"), primary_key=True)
    )
    nombre: str = Field(sa_column=Column(String(100), nullable=False))
    apellido: str = Field(sa_column=Column(String(100), nullable=False))
    email: str = Field(sa_column=Column(String(320), nullable=False))
    telefono: str | None = Field(default=None, sa_column=Column(String(32), nullable=True))
    hash_codigo: str | None = Field(default=None, sa_column=Column(String(64), nullable=True))
    codigo_vence_en: datetime | None = _ts(nullable=True)
    intentos_fallidos: int = Field(default=0, sa_column=Column(SmallInteger, nullable=False))
    enviado_en: datetime | None = _ts(nullable=True)
    verificado_en: datetime | None = _ts(nullable=True)
    actualizado_en: datetime = _ts()


class EnvioConfirmacionRow(SQLModel, table=True):
    """Mail o SMS de compra confirmada, encolado con el pago aprobado y entregado por la tarea
    `confirmaciones` (etapa2-sales-compra-confirmada, design D2 y D3). Sin datos personales."""

    __tablename__ = "envio_confirmacion"
    __table_args__ = (
        PrimaryKeyConstraint("orden_id", "canal", name="pk_envio_confirmacion"),
        CheckConstraint("canal IN ('email', 'sms')", name="ck_envio_confirmacion_canal"),
        CheckConstraint("estado IN ('PENDIENTE', 'ENVIADO', 'FALLIDO')", name="ck_envio_confirmacion_estado"),
        CheckConstraint("intentos >= 0", name="ck_envio_confirmacion_intentos"),
        CheckConstraint("(estado = 'ENVIADO') = (enviado_en IS NOT NULL)", name="ck_envio_confirmacion_enviado"),
        Index(
            "ix_sales_envio_confirmacion_pendientes",
            "proximo_intento_en",
            postgresql_where=text("estado = 'PENDIENTE'"),
        ),
    )

    orden_id: int = Field(sa_column=Column(BigInteger, ForeignKey("orden.id", ondelete="CASCADE"), nullable=False))
    canal: str = Field(sa_column=Column(String(10), nullable=False))
    estado: str = Field(sa_column=Column(String(10), nullable=False))
    intentos: int = Field(default=0, sa_column=Column(SmallInteger, nullable=False, server_default="0"))
    proximo_intento_en: datetime = _ts()
    enviado_en: datetime | None = _ts(nullable=True)
    ultimo_error: str | None = Field(default=None, sa_column=Column(String(80), nullable=True))
    creado_en: datetime = _ts()
