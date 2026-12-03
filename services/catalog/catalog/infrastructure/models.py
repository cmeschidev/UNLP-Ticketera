"""Tablas del servicio (SQLModel). Este módulo lo importa la app para que
`reflex db makemigrations` las detecte."""

from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Time,
)
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


class EventoRow(SQLModel, table=True):
    """Evento del catálogo. `owner_id` es texto: identity es otro bounded context."""

    __tablename__ = "evento"
    __table_args__ = (
        Index("ix_evento_publicado_fecha_inicio_id", "publicado", "fecha_inicio", "id"),
        Index("ix_evento_owner_publicado_fecha_inicio_id", "owner_id", "publicado", "fecha_inicio", "id"),
        CheckConstraint(
            "tipo IS NULL OR tipo IN ('concierto', 'jazz', 'teatro', 'electronica', 'folk', 'danza')",
            name="ck_evento_tipo",
        ),
    )

    id: str = Field(primary_key=True, max_length=36)
    nombre: str = Field(max_length=200)
    descripcion: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    fecha_inicio: date = Field(sa_column=Column(Date, nullable=False))
    hora_inicio: time = Field(sa_column=Column(Time, nullable=False))
    lugar: str = Field(max_length=200)
    direccion: str | None = Field(default=None, max_length=300)
    inicio_venta: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    owner_id: str = Field(max_length=64)
    publicado: bool = Field(nullable=False)
    # Opcionales: los eventos anteriores al tipo y a las imágenes quedan en NULL.
    tipo: str | None = Field(default=None, max_length=20)
    imagen_hero: str | None = Field(default=None, max_length=200)
    imagen_tile: str | None = Field(default=None, max_length=200)


class SectorRow(SQLModel, table=True):
    """Sector local de un evento; su nombre es descriptivo, no único."""

    __tablename__ = "sector"
    __table_args__ = (
        CheckConstraint("capacidad > 0", name="ck_sector_capacidad_positiva"),
        CheckConstraint("precio >= 0", name="ck_sector_precio_no_negativo"),
    )

    id: str = Field(primary_key=True, max_length=36)
    evento_id: str = Field(sa_column=Column(String(36), ForeignKey("evento.id", ondelete="CASCADE"), nullable=False))
    nombre: str = Field(max_length=100)
    es_numerado: bool = Field(nullable=False)
    capacidad: int = Field(nullable=False)
    precio: Decimal = Field(sa_column=Column(Numeric(10, 2), nullable=False))
