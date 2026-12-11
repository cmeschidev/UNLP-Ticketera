"""fin del evento

Revision ID: a8d3f1c5e7b2
Revises: b7e4c2a9d1f6
Create Date: 2026-12-10 10:00:00.000000

Migración aditiva del fin del evento:

- agrega `evento.fecha_fin` y `evento.hora_fin`, ambas opcionales para conservar los eventos
  anteriores (y los que carga el dataset) sin inventar un fin;
- exige que las dos columnas estén juntas o ambas en `NULL`.

El `downgrade` elimina las columnas: los fines cargados se pierden. No toca sectores, asientos ni
ningún otro dato.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a8d3f1c5e7b2"
down_revision: str | Sequence[str] | None = "b7e4c2a9d1f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Agrega la fecha y la hora de fin, opcionales y coherentes entre sí."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.add_column(sa.Column("fecha_fin", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("hora_fin", sa.Time(), nullable=True))
        batch_op.create_check_constraint(
            "ck_evento_fin_completo",
            "(fecha_fin IS NULL AND hora_fin IS NULL) OR (fecha_fin IS NOT NULL AND hora_fin IS NOT NULL)",
        )


def downgrade() -> None:
    """Quita el fin del evento; los valores cargados se pierden."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.drop_constraint("ck_evento_fin_completo", type_="check")
        batch_op.drop_column("hora_fin")
        batch_op.drop_column("fecha_fin")
