"""Tablas del servicio (SQLModel), en el schema `notifications`. Este módulo lo importa la app para
que `reflex db makemigrations` las detecte."""

from datetime import datetime

from sqlalchemy import Column, DateTime, Index, LargeBinary, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _fecha(*, nullable: bool = False):
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable))


class NotificacionRow(SQLModel, table=True):
    """Agregado `Notificacion`. `UNIQUE (event_id, plantilla, user_id)` garantiza un aviso por evento y
    destinatario (las notificaciones directas tienen `event_id` nulo, y en PostgreSQL los nulos no chocan)."""

    __tablename__ = "notificacion"
    __table_args__ = (
        UniqueConstraint("event_id", "plantilla", "user_id", name="uq_notificacion_evento"),
        Index("ix_notificacion_entrega", "estado", "proximo_intento_en"),
        Index("ix_notificacion_creada", "creada_en"),
    )

    id: str = Field(primary_key=True, max_length=36)
    origen: str = Field(max_length=16)
    stream: str | None = Field(default=None, max_length=128)
    event_id: str | None = Field(default=None, max_length=64)
    event_type: str | None = Field(default=None, max_length=128)
    cliente: str | None = Field(default=None, max_length=64)
    user_id: str | None = Field(default=None, max_length=64, index=True)
    plantilla: str = Field(max_length=64)
    plantilla_version: int | None = None
    canal: str = Field(default="email", max_length=8, sa_column_kwargs={"server_default": text("'email'")})
    # email o teléfono del pedido directo (los de evento resuelven el email en identity al entregar)
    destino: str | None = Field(default=None, max_length=320)
    parametros: dict = Field(sa_column=Column(JSONB, nullable=False))
    # solo los parámetros secretos, cifrados con Fernet; se borran al llegar a un estado final
    secretos_cifrados: bytes | None = Field(default=None, sa_column=Column(LargeBinary, nullable=True))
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


class PlantillaRow(SQLModel, table=True):
    """Agregado `Plantilla`: variables y variantes por canal en JSONB, con versión para el control
    optimista (`UPDATE ... WHERE version = :v`)."""

    __tablename__ = "plantilla"

    nombre: str = Field(primary_key=True, max_length=64)
    descripcion: str = Field(default="", max_length=500)
    variables: list = Field(sa_column=Column(JSONB, nullable=False))
    variantes: dict = Field(sa_column=Column(JSONB, nullable=False))
    activa: bool = True
    sistema: bool = False
    version: int = 1
    creada_en: datetime = _fecha()
    actualizada_en: datetime = _fecha()
    actualizada_por: str | None = Field(default=None, max_length=64)
