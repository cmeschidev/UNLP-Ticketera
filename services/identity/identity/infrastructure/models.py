"""Tablas del schema `identity` (SQLModel, que es el ORM de Reflex).

Se definen con `SQLModel` y `table=True` en lugar de `rx.Model`, que Reflex 0.11 marca como
deprecado. `reflex db makemigrations` las incluye igual, porque comparten `SQLModel.metadata`.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _ts(nullable: bool = False, index: bool = False) -> Any:
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable, index=index))


class UsuarioRow(SQLModel, table=True):
    __tablename__ = "usuario"

    id: str = Field(primary_key=True, max_length=36)
    email: str = Field(max_length=254, unique=True)  # ya normalizado: el índice único garantiza la unicidad
    nombre: str = Field(max_length=100)
    password_hash: str = Field(max_length=255)
    activo: bool = Field(default=True)
    creado_en: datetime = _ts(index=True)
    version: int = Field(default=0)


class UsuarioRolRow(SQLModel, table=True):
    __tablename__ = "usuario_rol"

    usuario_id: str = Field(
        sa_column=Column(String(36), ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True)
    )
    rol: str = Field(primary_key=True, max_length=64, index=True)


class SesionRefreshRow(SQLModel, table=True):
    __tablename__ = "sesion_refresh"

    id: str = Field(primary_key=True, max_length=36)
    usuario_id: str = Field(
        sa_column=Column(String(36), ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True)
    )
    creada_en: datetime = _ts()
    revocada_en: datetime | None = _ts(nullable=True)


class RefreshTokenRow(SQLModel, table=True):
    __tablename__ = "refresh_token"

    id: str = Field(primary_key=True, max_length=36)
    sesion_id: str = Field(
        sa_column=Column(String(36), ForeignKey("sesion_refresh.id", ondelete="CASCADE"), nullable=False, index=True)
    )
    token_hash: str = Field(max_length=64, unique=True)
    emitido_en: datetime = _ts()
    vence_en: datetime = _ts(index=True)
    rotado_en: datetime | None = _ts(nullable=True)
    reemplazado_por: str | None = Field(default=None, max_length=36)


class OutboxRow(SQLModel, table=True):
    __tablename__ = "outbox"
    __table_args__ = (UniqueConstraint("event_id", name="uq_outbox_event_id"),)

    id: int | None = Field(default=None, primary_key=True)
    event_id: str = Field(max_length=36)
    event_type: str = Field(max_length=64)
    version: int
    stream: str = Field(max_length=128)
    payload: dict = Field(sa_column=Column(JSONB, nullable=False))
    occurred_at: datetime = _ts()
    request_id: str | None = Field(default=None, max_length=128)
    published_at: datetime | None = _ts(nullable=True, index=True)


class ClienteServicioRow(SQLModel, table=True):
    """Cliente de servicio (client credentials). Solo guarda el hash del secreto."""

    __tablename__ = "cliente_servicio"

    client_id: str = Field(primary_key=True, max_length=64)
    secret_hash: str = Field(max_length=255)
    activo: bool = Field(default=True)
    creado_en: datetime = _ts()
    actualizado_en: datetime = _ts()


class ClienteServicioRolRow(SQLModel, table=True):
    __tablename__ = "cliente_servicio_rol"

    client_id: str = Field(
        sa_column=Column(String(64), ForeignKey("cliente_servicio.client_id", ondelete="CASCADE"), primary_key=True)
    )
    rol: str = Field(primary_key=True, max_length=64)


class SolicitudRolRow(SQLModel, table=True):
    """Pedido de un servicio para que se apruebe un rol. Como máximo una pendiente por usuario y rol."""

    __tablename__ = "solicitud_rol"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('pendiente', 'aprobada', 'rechazada', 'cancelada')", name="ck_solicitud_rol_estado"
        ),
        Index(
            "uq_solicitud_rol_pendiente",
            "usuario_id",
            "rol",
            unique=True,
            postgresql_where=text("estado = 'pendiente'"),
        ),
        Index("ix_solicitud_rol_estado_creada", "estado", "creada_en", "id"),
        Index("ix_solicitud_rol_servicio_creada", "servicio", "creada_en", "id"),
    )

    id: str = Field(primary_key=True, max_length=36)
    usuario_id: str = Field(sa_column=Column(String(36), ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False))
    rol: str = Field(max_length=64)
    servicio: str = Field(max_length=64)  # sin FK: el historial queda aunque el cliente deje de existir
    resumen: str = Field(max_length=500)
    link: str = Field(max_length=2048)
    referencia: str | None = Field(default=None, max_length=100)
    estado: str = Field(max_length=16)
    creada_en: datetime = _ts()
    actualizada_en: datetime = _ts()
    decidida_por: str | None = Field(default=None, max_length=36)
    decidida_en: datetime | None = _ts(nullable=True)


class TokenRecuperacionRow(SQLModel, table=True):
    """Token de recuperación de contraseña: uno por cuenta (la PK es la cuenta) y solo su hash."""

    __tablename__ = "token_recuperacion"

    usuario_id: str = Field(
        sa_column=Column(String(36), ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True)
    )
    token_hash: str = Field(max_length=64, unique=True)
    creado_en: datetime = _ts()
    vence_en: datetime = _ts()
    usado_en: datetime | None = _ts(nullable=True)
