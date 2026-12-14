"""Localidad estructurada del evento: ciudad y provincia opcionales

Revision ID: b8e4f2a6c1d9
Revises: a8d3f1c5e7b2
Create Date: 2026-12-12 00:00:00.000000

Migración aditiva:

- agrega `evento.ciudad` y `evento.provincia`, ambas opcionales (NULL = sin localidad
  estructurada, válido para eventos anteriores y para organizadores que no la cargan);
- backfill conservador desde `direccion`: solo completa cuando el último segmento (tras `, `)
  es una provincia conocida y el penúltimo calza en la longitud de la columna. Todo lo demás
  queda NULL sin inventar datos.

El `downgrade` elimina las columnas. No toca sectores, asientos ni ningún otro dato.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8e4f2a6c1d9"
down_revision: str | Sequence[str] | None = "a8d3f1c5e7b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROVINCIAS = (
    "Ciudad Autónoma de Buenos Aires",
    "Buenos Aires",
    "Catamarca",
    "Chaco",
    "Chubut",
    "Córdoba",
    "Corrientes",
    "Entre Ríos",
    "Formosa",
    "Jujuy",
    "La Pampa",
    "La Rioja",
    "Mendoza",
    "Misiones",
    "Neuquén",
    "Río Negro",
    "Salta",
    "San Juan",
    "San Luis",
    "Santa Cruz",
    "Santa Fe",
    "Santiago del Estero",
    "Tierra del Fuego",
    "Tucumán",
)


def upgrade() -> None:
    """Agrega ciudad/provincia y completa solo lo derivable sin ambigüedad de `direccion`."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.add_column(sa.Column("ciudad", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("provincia", sa.String(length=100), nullable=True))

    lista = ", ".join(f"'{provincia}'" for provincia in PROVINCIAS)
    op.execute(
        f"""
        UPDATE evento
        SET provincia = split_part(direccion, ', ', -1),
            ciudad = split_part(direccion, ', ', -2)
        WHERE direccion IS NOT NULL
          AND length(direccion) - length(replace(direccion, ', ', '')) >= 4
          AND split_part(direccion, ', ', -1) IN ({lista})
          AND length(split_part(direccion, ', ', -2)) BETWEEN 1 AND 100
          AND split_part(direccion, ', ', -2) <> split_part(direccion, ', ', -1)
        """
    )


def downgrade() -> None:
    """Quita la localidad estructurada; los valores cargados se pierden."""
    with op.batch_alter_table("evento", schema=None) as batch_op:
        batch_op.drop_column("provincia")
        batch_op.drop_column("ciudad")
