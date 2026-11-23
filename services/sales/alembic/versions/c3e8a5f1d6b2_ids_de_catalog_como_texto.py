"""Ids de catalog como texto (etapa1-sales-ids-catalog, design D4)

Los ids que vienen de catalog (`evento_id`, `sector_evento_id`, `asiento_evento_id`) pasan de
BIGINT a VARCHAR(36) y el `owner_id` del evento de UUID a VARCHAR(64), convirtiendo los datos
existentes. Las FKs hacia `estado_venta_evento.evento_id` se borran y se recrean, porque PostgreSQL
no cambia el tipo de una columna referenciada mientras la FK la ata a otra de distinto tipo. Los
índices y UNIQUE (incluido el índice único parcial de tickets) se reconstruyen solos con el tipo
nuevo. Los ids de catalog dentro de `outbox.datos` pasan de número a string.

El downgrade solo vuelve atrás si todos los ids siguen siendo numéricos y los owners UUID; si no,
falla sin cambiar nada e indica qué valor lo impide.

Revision ID: c3e8a5f1d6b2
Revises: b7d1c4e9a2f0
Create Date: 2026-11-23 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3e8a5f1d6b2"
down_revision: str | Sequence[str] | None = "b7d1c4e9a2f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LARGO_ID = 36
LARGO_OWNER = 64

# (tabla, columna, admite NULL)
COLUMNAS_ID = (
    ("estado_venta_evento", "evento_id", False),
    ("inventario_sector", "evento_id", False),
    ("inventario_sector", "sector_evento_id", False),
    ("inventario_asiento", "asiento_evento_id", False),
    ("reserva", "evento_id", False),
    ("intento_reserva", "evento_id", False),
    ("ticket", "evento_id", False),
    ("ticket", "sector_evento_id", False),
    ("ticket", "asiento_evento_id", True),
)

# FKs hacia estado_venta_evento.evento_id (nombres por defecto de PostgreSQL en las revisiones
# 71ca82877f34 y 2560b5bb9475).
FKS_EVENTO = (
    ("inventario_sector_evento_id_fkey", "inventario_sector"),
    ("reserva_evento_id_fkey", "reserva"),
)

UUID_REGEX = "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


def _borrar_fks() -> None:
    for nombre, tabla in FKS_EVENTO:
        op.drop_constraint(nombre, tabla, type_="foreignkey")


def _crear_fks() -> None:
    for nombre, tabla in FKS_EVENTO:
        op.create_foreign_key(nombre, tabla, "estado_venta_evento", ["evento_id"], ["evento_id"], ondelete="CASCADE")


def upgrade() -> None:
    """Upgrade schema."""
    _borrar_fks()
    for tabla, columna, nullable in COLUMNAS_ID:
        op.alter_column(
            tabla,
            columna,
            existing_type=sa.BigInteger(),
            type_=sa.String(length=LARGO_ID),
            existing_nullable=nullable,
            postgresql_using=f"{columna}::text",
        )
    op.alter_column(
        "estado_venta_evento",
        "owner_id",
        existing_type=sa.UUID(),
        type_=sa.String(length=LARGO_OWNER),
        existing_nullable=False,
        postgresql_using="owner_id::text",
    )
    _crear_fks()

    # Outbox: ids de catalog como strings en los eventos que todavía no se publicaron.
    op.execute(
        """
        UPDATE outbox
           SET datos = jsonb_set(datos, '{evento_id}', to_jsonb(datos->>'evento_id'))
         WHERE publicado_en IS NULL AND jsonb_typeof(datos->'evento_id') = 'number'
        """
    )
    op.execute(
        """
        UPDATE outbox
           SET datos = jsonb_set(datos, '{items}', (
                 SELECT jsonb_agg(
                          item
                          || jsonb_build_object('sector_evento_id', item->>'sector_evento_id')
                          || CASE WHEN jsonb_typeof(item->'asiento_evento_id') = 'number'
                                  THEN jsonb_build_object('asiento_evento_id', item->>'asiento_evento_id')
                                  ELSE '{}'::jsonb END
                          ORDER BY orden)
                   FROM jsonb_array_elements(datos->'items') WITH ORDINALITY AS t(item, orden)))
         WHERE publicado_en IS NULL
           AND jsonb_typeof(datos->'items') = 'array'
           AND jsonb_array_length(datos->'items') > 0
        """
    )


def _verificar_downgrade() -> None:
    """Falla sin cambios si algún valor no se puede volver a BIGINT/UUID (design D4)."""
    conn = op.get_bind()
    for tabla, columna, _ in COLUMNAS_ID:
        valor = conn.execute(
            sa.text(f"SELECT {columna} FROM {tabla} WHERE {columna} !~ '^[0-9]{{1,18}}$' LIMIT 1")
        ).scalar()
        if valor is not None:
            raise RuntimeError(
                f"no se puede volver a ids numéricos: {tabla}.{columna} tiene el valor {valor!r}. "
                "Borrá esos eventos (o recreá la base) antes del downgrade."
            )
    valor = conn.execute(
        sa.text("SELECT owner_id FROM estado_venta_evento WHERE owner_id !~ :patron LIMIT 1"), {"patron": UUID_REGEX}
    ).scalar()
    if valor is not None:
        raise RuntimeError(
            f"no se puede volver a owners UUID: estado_venta_evento.owner_id tiene el valor {valor!r}. "
            "Borrá esos eventos (o recreá la base) antes del downgrade."
        )


def downgrade() -> None:
    """Downgrade schema."""
    _verificar_downgrade()
    op.execute(
        """
        UPDATE outbox
           SET datos = jsonb_set(datos, '{items}', (
                 SELECT jsonb_agg(
                          item
                          || jsonb_build_object('sector_evento_id', (item->>'sector_evento_id')::bigint)
                          || CASE WHEN jsonb_typeof(item->'asiento_evento_id') = 'string'
                                  THEN jsonb_build_object('asiento_evento_id', (item->>'asiento_evento_id')::bigint)
                                  ELSE '{}'::jsonb END
                          ORDER BY orden)
                   FROM jsonb_array_elements(datos->'items') WITH ORDINALITY AS t(item, orden)))
         WHERE publicado_en IS NULL
           AND jsonb_typeof(datos->'items') = 'array'
           AND jsonb_array_length(datos->'items') > 0
        """
    )
    op.execute(
        """
        UPDATE outbox
           SET datos = jsonb_set(datos, '{evento_id}', to_jsonb((datos->>'evento_id')::bigint))
         WHERE publicado_en IS NULL
           AND jsonb_typeof(datos->'evento_id') = 'string'
           AND datos->>'evento_id' ~ '^[0-9]{1,18}$'
        """
    )
    _borrar_fks()
    op.alter_column(
        "estado_venta_evento",
        "owner_id",
        existing_type=sa.String(length=LARGO_OWNER),
        type_=sa.UUID(),
        existing_nullable=False,
        postgresql_using="owner_id::uuid",
    )
    for tabla, columna, nullable in COLUMNAS_ID:
        op.alter_column(
            tabla,
            columna,
            existing_type=sa.String(length=LARGO_ID),
            type_=sa.BigInteger(),
            existing_nullable=nullable,
            postgresql_using=f"{columna}::bigint",
        )
    _crear_fks()
