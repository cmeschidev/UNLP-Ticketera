"""token de recuperación de contraseña

Revision ID: f3a9c6d2b184
Revises: e5b2c8d1f047
Create Date: 2026-12-13 18:00:00.000000

Un token por cuenta (la PK es la cuenta): uno nuevo reemplaza al anterior. Guarda solo el hash.
El downgrade borra la tabla, y con ella los links que estaban vigentes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3a9c6d2b184"
down_revision: str | Sequence[str] | None = "e5b2c8d1f047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "token_recuperacion",
        sa.Column("usuario_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("vence_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("usado_en", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuario.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("usuario_id"),
        sa.UniqueConstraint("token_hash"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("token_recuperacion")
