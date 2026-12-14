"""Tablas del servicio (SQLModel), en el schema `recommendations`. Este módulo lo importa la app para
que `reflex db makemigrations` las detecte.

- `preferencia`: una fila por usuario (PK `usuario_id`); los tipos van como JSONB (array).
- `vista`: la PK es (usuario, evento, minuto) — la unicidad es la deduplicación misma; el índice
  por (usuario, vista_en) sirve la ventana de últimas 24 h y el de `vista_en`, la purga por retención.
"""

from datetime import datetime

from sqlalchemy import Column, DateTime, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from ticketera_logging import LogEntry  # noqa: F401  (registra la tabla log_entry en las migraciones)


def _fecha(*, nullable: bool = False):
    return Field(sa_column=Column(DateTime(timezone=True), nullable=nullable))


class PreferenciaRow(SQLModel, table=True):
    __tablename__ = "preferencia"

    usuario_id: str = Field(primary_key=True, max_length=64)
    provincia: str | None = Field(default=None, max_length=100)
    ciudad: str | None = Field(default=None, max_length=100)
    tipos: list = Field(sa_column=Column(JSONB, nullable=False, server_default="[]"))
    creada_en: datetime = _fecha()
    actualizada_en: datetime = _fecha()


class VistaRow(SQLModel, table=True):
    __tablename__ = "vista"
    __table_args__ = (
        Index("ix_recommendations_vista_usuario_en", "usuario_id", "vista_en"),
        Index("ix_recommendations_vista_en", "vista_en"),
    )

    usuario_id: str = Field(primary_key=True, max_length=64)
    evento_id: str = Field(primary_key=True, max_length=36)
    minuto: datetime = Field(sa_column=Column(DateTime(timezone=True), primary_key=True))
    vista_en: datetime = _fecha()
