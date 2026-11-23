"""índice owner + publicado + fecha_inicio + id

Revision ID: c7f3a91d6e20
Revises: 5759f691b78e
Create Date: 2026-11-23 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7f3a91d6e20"
down_revision: str | Sequence[str] | None = "5759f691b78e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Crea el índice del listado propio; no toca columnas ni datos."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.create_index(
            "ix_evento_owner_publicado_fecha_inicio_id",
            ["owner_id", "publicado", "fecha_inicio", "id"],
            unique=False,
        )


def downgrade() -> None:
    """Quita solo el índice nuevo."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.drop_index("ix_evento_owner_publicado_fecha_inicio_id")
