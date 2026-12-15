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
    UniqueConstraint,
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
        CheckConstraint(
            "(fecha_fin IS NULL AND hora_fin IS NULL) OR (fecha_fin IS NOT NULL AND hora_fin IS NOT NULL)",
            name="ck_evento_fin_completo",
        ),
    )

    id: str = Field(primary_key=True, max_length=36)
    nombre: str = Field(max_length=200)
    descripcion: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    fecha_inicio: date = Field(sa_column=Column(Date, nullable=False))
    hora_inicio: time = Field(sa_column=Column(Time, nullable=False))
    # Opcionales: los eventos anteriores al fin quedan en NULL en ambas columnas.
    fecha_fin: date | None = Field(default=None, sa_column=Column(Date, nullable=True))
    hora_fin: time | None = Field(default=None, sa_column=Column(Time, nullable=True))
    lugar: str = Field(max_length=200)
    direccion: str | None = Field(default=None, max_length=300)
    # Localidad estructurada (opcional): la completan el formulario, el cargador del dataset
    # y el backfill de la migración desde `direccion`; el resto queda NULL sin inventar.
    ciudad: str | None = Field(default=None, max_length=100)
    provincia: str | None = Field(default=None, max_length=100)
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
        CheckConstraint(
            "(es_numerado = true AND asientos_por_fila IS NOT NULL "
            "AND asientos_por_fila >= 1 AND asientos_por_fila <= 100) "
            "OR (es_numerado = false AND asientos_por_fila IS NULL)",
            name="ck_sector_asientos_por_fila",
        ),
        CheckConstraint("orden >= 0", name="ck_sector_orden_no_negativo"),
    )

    id: str = Field(primary_key=True, max_length=36)
    evento_id: str = Field(sa_column=Column(String(36), ForeignKey("evento.id", ondelete="CASCADE"), nullable=False))
    nombre: str = Field(max_length=100)
    es_numerado: bool = Field(nullable=False)
    capacidad: int = Field(nullable=False)
    precio: Decimal = Field(sa_column=Column(Numeric(10, 2), nullable=False))
    asientos_por_fila: int | None = Field(default=None, nullable=True)
    orden: int = Field(nullable=False)


class AsientoRow(SQLModel, table=True):
    """Butaca numerada de un sector; su id es un UUID5 determinista por sector, fila y número."""

    __tablename__ = "asiento"
    __table_args__ = (
        UniqueConstraint("sector_id", "fila", "numero", name="uq_asiento_sector_fila_numero"),
        Index("ix_asiento_sector_id", "sector_id"),
        CheckConstraint("numero > 0", name="ck_asiento_numero_positivo"),
    )

    id: str = Field(primary_key=True, max_length=36)
    sector_id: str = Field(sa_column=Column(String(36), ForeignKey("sector.id", ondelete="CASCADE"), nullable=False))
    fila: str = Field(max_length=10, nullable=False)
    numero: int = Field(nullable=False)
