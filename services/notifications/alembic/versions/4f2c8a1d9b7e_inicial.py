"""Inicial: log_entry, notificacion e idempotencia_envio

Revision ID: 4f2c8a1d9b7e
Revises:
Create Date: 2026-11-22 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4f2c8a1d9b7e"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "log_entry",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("level", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("service", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("logger", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("event", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("request_id", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("user_id", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("log_entry", schema=None) as batch_op:
        batch_op.create_index("ix_log_entry_event", ["event"], unique=False)
        batch_op.create_index("ix_log_entry_request_id", ["request_id"], unique=False)
        batch_op.create_index("ix_log_entry_timestamp", ["timestamp"], unique=False)

    op.create_table(
        "notificacion",
        sa.Column("id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("origen", sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
        sa.Column("stream", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=True),
        sa.Column("event_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("event_type", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=True),
        sa.Column("cliente", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("user_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("plantilla", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("parametros", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("estado", sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
        sa.Column("intentos", sa.Integer(), nullable=False),
        sa.Column("proximo_intento_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ultimo_error", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enviada_en", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", "plantilla", name="uq_notificacion_evento"),
    )
    op.create_index("ix_notificacion_entrega", "notificacion", ["estado", "proximo_intento_en"], unique=False)
    op.create_index("ix_notificacion_creada", "notificacion", ["creada_en"], unique=False)
    op.create_index("ix_notificacion_user_id", "notificacion", ["user_id"], unique=False)
    op.create_table(
        "idempotencia_envio",
        sa.Column("cliente", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("clave", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
        sa.Column("hash_cuerpo", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("notificacion_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=True),
        sa.Column("respuesta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("cliente", "clave"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("idempotencia_envio")
    op.drop_index("ix_notificacion_user_id", table_name="notificacion")
    op.drop_index("ix_notificacion_creada", table_name="notificacion")
    op.drop_index("ix_notificacion_entrega", table_name="notificacion")
    op.drop_table("notificacion")
    with op.batch_alter_table("log_entry", schema=None) as batch_op:
        batch_op.drop_index("ix_log_entry_timestamp")
        batch_op.drop_index("ix_log_entry_request_id")
        batch_op.drop_index("ix_log_entry_event")
    op.drop_table("log_entry")
