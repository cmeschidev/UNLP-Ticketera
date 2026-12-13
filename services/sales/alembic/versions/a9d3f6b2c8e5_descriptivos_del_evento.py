"""Lugar e imágenes del evento (etapa2-sales-mis-entradas-visual)

`estado_venta_evento` guarda el lugar y las rutas de `imagen_hero` e `imagen_tile` que informa
catalog, para mostrar las entradas del cliente sin consultarlo. Son datos descriptivos, nulos hasta
la próxima sincronización de cada evento: sin backfill.

Revision ID: a9d3f6b2c8e5
Revises: f2a6c8e4b1d7
Create Date: 2026-12-13 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a9d3f6b2c8e5"
down_revision: str | Sequence[str] | None = "f2a6c8e4b1d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNAS = ("lugar", "imagen_hero", "imagen_tile")


def upgrade() -> None:
    """Upgrade schema."""
    for columna in COLUMNAS:
        op.add_column("estado_venta_evento", sa.Column(columna, sa.String(200), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for columna in reversed(COLUMNAS):
        op.drop_column("estado_venta_evento", columna)
