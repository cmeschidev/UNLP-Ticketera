"""Tablas del servicio (SQLModel), en el schema `notifications`. Este módulo lo importa la app para
que `reflex db makemigrations` las detecte."""

from datetime import datetime

from sqlalchemy import Column, DateTime, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _fecha(*, nullable: bool = False):
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable))


class NotificacionRow(SQLModel, table=True):
    """Agregado `Notificacion`. `UNIQUE (event_id, plantilla)` garantiza un aviso por evento (las
    notificaciones directas tienen `event_id` nulo, y en PostgreSQL los nulos no chocan)."""

    __tablename__ = "notificacion"
    __table_args__ = (
        UniqueConstraint("event_id", "plantilla", name="uq_notificacion_evento"),
        Index("ix_notificacion_entrega", "estado", "proximo_intento_en"),
        Index("ix_notificacion_creada", "creada_en"),
    )

    id: str = Field(primary_key=True, max_length=36)
    origen: str = Field(max_length=16)
    stream: str | None = Field(default=None, max_length=128)
    event_id: str | None = Field(default=None, max_length=64)
    event_type: str | None = Field(default=None, max_length=128)
    cliente: str | None = Field(default=None, max_length=64)
    user_id: str = Field(max_length=64, index=True)
    plantilla: str = Field(max_length=64)
    parametros: dict = Field(sa_column=Column(JSONB, nullable=False))
    estado: str = Field(max_length=16)
    intentos: int = 0
    proximo_intento_en: datetime | None = _fecha(nullable=True)
    ultimo_error: str | None = Field(default=None, max_length=500)
    creada_en: datetime = _fecha()
    enviada_en: datetime | None = _fecha(nullable=True)


class IdempotenciaEnvioRow(SQLModel, table=True):
    """Clave de idempotencia de `POST /api/v1/envios`, por cliente de servicio."""

    __tablename__ = "idempotencia_envio"

    cliente: str = Field(primary_key=True, max_length=64)
    clave: str = Field(primary_key=True, max_length=128)
    hash_cuerpo: str = Field(max_length=64)
    notificacion_id: str | None = Field(default=None, max_length=36)
    respuesta: dict | None = Field(default=None, sa_column=Column(JSONB, nullable=True))
    creada_en: datetime = _fecha()
