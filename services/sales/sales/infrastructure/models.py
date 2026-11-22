"""Tablas del schema `sales` (SQLModel). La app importa este módulo para que
`reflex db makemigrations` las detecte.

Las invariantes del inventario las garantiza la base con `CHECK` y unique (ver
`docs/sales/modelo-de-datos.md`, sección 4). `inventario_asiento.reserva_id` todavía no tiene FK:
la agrega el change de reservas, cuando exista la tabla `reserva`.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Identity, Index, Integer, Numeric, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _ts(nullable: bool = False) -> Any:
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable))


def _bigint(nullable: bool = False, **kwargs: Any) -> Any:
    return Field(sa_column=Column(BigInteger, nullable=nullable, **kwargs))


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

    evento_id: int = Field(sa_column=Column(BigInteger, primary_key=True, autoincrement=False))
    nombre: str = Field(sa_column=Column(String(200), nullable=False))
    owner_id: uuid.UUID = Field(sa_column=Column(UUID(as_uuid=True), nullable=False))
    estado: str = Field(sa_column=Column(String(20), nullable=False))
    inicia_en: datetime = _ts()
    finaliza_en: datetime = _ts()
    ventas_desde: datetime = _ts()
    ventas_hasta: datetime = _ts()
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
        CheckConstraint("cantidad_reservada + cantidad_vendida <= capacidad", name="ck_inventario_sector_sin_sobreventa"),
        Index("ix_sales_inventario_sector_evento", "evento_id"),
    )

    id: int | None = _identity()
    evento_id: int = Field(
        sa_column=Column(BigInteger, ForeignKey("estado_venta_evento.evento_id", ondelete="CASCADE"), nullable=False)
    )
    sector_evento_id: int = _bigint(unique=True)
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
    asiento_evento_id: int = _bigint(unique=True)
    fila: str = Field(sa_column=Column(String(10), nullable=False))
    numero: int = Field(sa_column=Column(Integer, nullable=False))
    estado: str = Field(sa_column=Column(String(20), nullable=False))
    reserva_id: int | None = _bigint(nullable=True)
    retencion_vence_en: datetime | None = _ts(nullable=True)
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()
