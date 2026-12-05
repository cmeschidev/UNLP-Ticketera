"""tipo e imágenes del evento

Revision ID: e5b2c8d1f7a3
Revises: d4e8f1a2b3c4
Create Date: 2026-12-03 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b2c8d1f7a3"
down_revision: str | Sequence[str] | None = "d4e8f1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPOS = ("concierto", "jazz", "teatro", "electronica", "folk", "danza")


def upgrade() -> None:
    """Agrega `tipo` (lista fija) e `imagen_hero`/`imagen_tile`, todas opcionales: las filas quedan en NULL."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.add_column(sa.Column("tipo", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("imagen_hero", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("imagen_tile", sa.String(length=200), nullable=True))
        valores = ", ".join(f"'{tipo}'" for tipo in TIPOS)
        batch_op.create_check_constraint("ck_evento_tipo", f"tipo IS NULL OR tipo IN ({valores})")


def downgrade() -> None:
    """Quita las tres columnas; los tipos cargados se pierden."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.drop_constraint("ck_evento_tipo", type_="check")
        batch_op.drop_column("imagen_tile")
        batch_op.drop_column("imagen_hero")
        batch_op.drop_column("tipo")
