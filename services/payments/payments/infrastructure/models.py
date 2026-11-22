"""Tablas del schema `payments` (SQLModel). La app importa este módulo para que
`reflex db makemigrations` las detecte.

El balance de cada transacción (debe = haber) y la inmutabilidad del ledger los refuerza la base
con triggers que agrega la migración a mano (Alembic no los autogenera).
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _ts(nullable: bool = False, index: bool = False) -> Any:
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable, index=index))


def _dinero(nullable: bool = False) -> Any:
    return Field(sa_column=Column(Numeric(14, 2), nullable=nullable))


class IntentoPagoRow(SQLModel, table=True):
    __tablename__ = "intento_pago"

    id: str = Field(primary_key=True, max_length=36)
    orden_id: str = Field(max_length=128, unique=True)
    cliente_id: str = Field(max_length=64, index=True)
    owner_id: str = Field(max_length=64, index=True)
    evento_id: str = Field(max_length=64, index=True)
    evento_nombre: str = Field(max_length=200)
    fin_evento: datetime = _ts()
    descripcion: str = Field(max_length=500)
    monto: Decimal = _dinero()
    moneda: str = Field(max_length=3)
    comision_porcentaje: Decimal = Field(sa_column=Column(Numeric(5, 2), nullable=False))
    comision_fija: Decimal = _dinero()
    comision: Decimal = _dinero()
    neto: Decimal = _dinero()
    return_url: str = Field(max_length=500)
    estado: str = Field(max_length=16, index=True)
    vence_en: datetime = _ts(index=True)
    creado_en: datetime = _ts()
    aprobado_en: datetime | None = _ts(nullable=True)
    gateway_aprobado: str | None = Field(default=None, max_length=32)


class CobroRow(SQLModel, table=True):
    __tablename__ = "cobro"
    __table_args__ = (UniqueConstraint("gateway", "referencia", name="uq_cobro_gateway_referencia"),)

    id: str = Field(primary_key=True, max_length=36)
    intento_id: str = Field(
        sa_column=Column(String(36), ForeignKey("intento_pago.id", ondelete="CASCADE"), nullable=False, index=True)
    )
    gateway: str = Field(max_length=32)
    estado: str = Field(max_length=16, index=True)
    referencia: str | None = Field(default=None, max_length=64)
    url_pago: str | None = Field(default=None, max_length=500)
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts(index=True)


class IdempotenciaRow(SQLModel, table=True):
    __tablename__ = "idempotencia"

    clave: str = Field(primary_key=True, max_length=255)
    operacion: str = Field(primary_key=True, max_length=64)
    hash_cuerpo: str = Field(max_length=64)
    codigo: int
    respuesta: Any = Field(sa_column=Column(JSONB, nullable=False))
    creado_en: datetime = _ts()


class NotificacionGatewayRow(SQLModel, table=True):
    """Auditoría de cada webhook recibido, válido o no."""

    __tablename__ = "notificacion_gateway"

    id: int | None = Field(default=None, primary_key=True)
    gateway: str = Field(max_length=32)
    referencia: str | None = Field(default=None, max_length=64)
    firma_valida: bool
    intento_id: str | None = Field(default=None, max_length=36, index=True)
    recibida_en: datetime = _ts()


class BitacoraIntentoRow(SQLModel, table=True):
    """Línea de tiempo de un intento: creación, cobros, consultas y cambios de estado."""

    __tablename__ = "bitacora_intento"

    id: int | None = Field(default=None, primary_key=True)
    intento_id: str | None = Field(default=None, max_length=36, index=True)
    tipo: str = Field(max_length=64)
    detalle: Any = Field(sa_column=Column(JSONB, nullable=False))
    ts: datetime = _ts()


class OutboxRow(SQLModel, table=True):
    __tablename__ = "outbox"
    __table_args__ = (UniqueConstraint("event_id", name="uq_outbox_event_id"),)

    id: int | None = Field(default=None, primary_key=True)
    event_id: str = Field(max_length=36)
    event_type: str = Field(max_length=64)
    version: int
    stream: str = Field(max_length=128)
    payload: Any = Field(sa_column=Column(JSONB, nullable=False))
    occurred_at: datetime = _ts()
    request_id: str | None = Field(default=None, max_length=128)
    intento_id: str | None = Field(default=None, max_length=36, index=True)
    published_at: datetime | None = _ts(nullable=True, index=True)


class TransaccionRow(SQLModel, table=True):
    __tablename__ = "transaccion"
    __table_args__ = (UniqueConstraint("origen_tipo", "origen_id", name="uq_transaccion_origen"),)

    id: str = Field(primary_key=True, max_length=36)
    origen_tipo: str = Field(max_length=32)
    origen_id: str = Field(max_length=64)
    descripcion: str = Field(max_length=300)
    creada_en: datetime = _ts()


class AsientoRow(SQLModel, table=True):
    __tablename__ = "asiento"
    __table_args__ = (
        CheckConstraint("(debe > 0 AND haber = 0) OR (haber > 0 AND debe = 0)", name="ck_asiento_debe_o_haber"),
        Index("ix_asiento_cuenta_evento", "cuenta", "evento_id"),
    )

    id: int | None = Field(default=None, primary_key=True)
    transaccion_id: str = Field(
        sa_column=Column(String(36), ForeignKey("transaccion.id"), nullable=False, index=True)
    )
    cuenta: str = Field(max_length=128, index=True)
    debe: Decimal = _dinero()
    haber: Decimal = _dinero()
    evento_id: str | None = Field(default=None, max_length=64)


class RetencionEventoRow(SQLModel, table=True):
    __tablename__ = "retencion_evento"

    evento_id: str = Field(primary_key=True, max_length=64)
    owner_id: str = Field(max_length=64, index=True)
    evento_nombre: str = Field(max_length=200)
    fin_evento: datetime = _ts()
    libera_en: datetime = _ts(index=True)
    estado: str = Field(max_length=16, index=True)
    version: int = Field(default=0)
    creada_en: datetime = _ts()
    actualizada_en: datetime = _ts()


class LiquidacionRow(SQLModel, table=True):
    __tablename__ = "liquidacion"

    id: str = Field(primary_key=True, max_length=36)
    owner_id: str = Field(max_length=64, index=True)
    monto: Decimal = _dinero()
    estado: str = Field(max_length=16)
    creada_en: datetime = _ts(index=True)


class LiquidacionLineaRow(SQLModel, table=True):
    __tablename__ = "liquidacion_linea"

    liquidacion_id: str = Field(
        sa_column=Column(String(36), ForeignKey("liquidacion.id", ondelete="CASCADE"), primary_key=True)
    )
    evento_id: str = Field(primary_key=True, max_length=64)
    monto: Decimal = _dinero()


class FakeGwCobroRow(SQLModel, table=True):
    """Base de datos de los gateways simulados (representa la del gateway, no la de payments)."""

    __tablename__ = "fake_gw_cobro"
    __table_args__ = (UniqueConstraint("gateway", "clave_idempotencia", name="uq_fake_gw_idempotencia"),)

    referencia: str = Field(primary_key=True, max_length=64)
    gateway: str = Field(max_length=32)
    clave_idempotencia: str = Field(max_length=64)
    monto: Decimal = _dinero()
    moneda: str = Field(max_length=3)
    descripcion: str = Field(max_length=500)
    return_url: str = Field(max_length=500)
    estado: str = Field(max_length=16)
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()
