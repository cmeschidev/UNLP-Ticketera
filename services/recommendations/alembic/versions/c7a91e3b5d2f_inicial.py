"""Inicial: log_entry, preferencia y vista.

Revision ID: c7a91e3b5d2f
Revises:
Create Date: 2026-12-13 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c7a91e3b5d2f"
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
        "preferencia",
        sa.Column("usuario_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("provincia", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=True),
        sa.Column("ciudad", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=True),
        sa.Column("tipos", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizada_en", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("usuario_id"),
    )

    op.create_table(
        "vista",
        sa.Column("usuario_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("evento_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("minuto", sa.DateTime(timezone=True), nullable=False),
        sa.Column("vista_en", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("usuario_id", "evento_id", "minuto"),
    )
    op.create_index("ix_recommendations_vista_usuario_en", "vista", ["usuario_id", "vista_en"], unique=False)
    op.create_index("ix_recommendations_vista_en", "vista", ["vista_en"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_recommendations_vista_en", table_name="vista")
    op.drop_index("ix_recommendations_vista_usuario_en", table_name="vista")
    op.drop_table("vista")
    op.drop_table("preferencia")
    with op.batch_alter_table("log_entry", schema=None) as batch_op:
        batch_op.drop_index("ix_log_entry_timestamp")
        batch_op.drop_index("ix_log_entry_request_id")
        batch_op.drop_index("ix_log_entry_event")
    op.drop_table("log_entry")
