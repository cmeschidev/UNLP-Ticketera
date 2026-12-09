"""sectores con asientos numerados

Revision ID: b7e4c2a9d1f6
Revises: a3d8f2c6e9b1
Create Date: 2026-12-07 10:00:00.000000

Migración aditiva de la gestión de sectores y asientos de catalog:

- agrega `sector.asientos_por_fila`, obligatorio para un sector numerado y `NULL` para uno general;
- crea la tabla `asiento`, con FK en cascada a `sector` y unicidad por (sector, fila, número);
- rellena los sectores numerados existentes con 10 asientos por fila y genera sus asientos con el
  mismo UUID5 que usa `sales.domain.listado`, de modo que los ids ya emitidos al inventario de Sales
  no cambien.

El `downgrade` elimina la tabla y la columna: los asientos generados no se conservan.
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e4c2a9d1f6"
down_revision: str | Sequence[str] | None = "a3d8f2c6e9b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Restricción transitoria de rollout: Sales todavía genera filas de 10.
ASIENTOS_POR_FILA_BACKFILL = 10
# Mismo namespace y formato que `sales.domain.listado`: cambiarlos rompería los ids existentes.
NAMESPACE_ASIENTOS = uuid.UUID("5a1e5c47-0000-4000-8000-00000000a51e")


def nombre_de_fila(indice: int) -> str:
    """0 → A, 25 → Z, 26 → AA, 27 → AB… (como columnas de planilla)."""
    letras = ""
    n = indice + 1
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(ord("A") + resto) + letras
    return letras


def id_de_asiento(sector_id: str, fila: str, numero: int) -> str:
    return str(uuid.uuid5(NAMESPACE_ASIENTOS, f"{sector_id}:{fila}:{numero}"))


def _asientos(sector_id: str, capacidad: int) -> list[dict[str, object]]:
    filas: list[dict[str, object]] = []
    for indice in range(capacidad):
        fila = nombre_de_fila(indice // ASIENTOS_POR_FILA_BACKFILL)
        numero = indice % ASIENTOS_POR_FILA_BACKFILL + 1
        filas.append(
            {
                "id": id_de_asiento(sector_id, fila, numero),
                "sector_id": sector_id,
                "fila": fila,
                "numero": numero,
            }
        )
    return filas


def upgrade() -> None:
    """Agrega las columnas, la tabla de asientos y el backfill compatible con Sales."""
    with op.batch_alter_table("sector", schema=None) as batch_op:
        batch_op.add_column(sa.Column("asientos_por_fila", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("orden", sa.Integer(), nullable=True))

    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE sector SET asientos_por_fila = :filas WHERE es_numerado = true AND asientos_por_fila IS NULL"),
        {"filas": ASIENTOS_POR_FILA_BACKFILL},
    )
    # Orden estable de los sectores existentes: no hay dato histórico de creación, se usa el id.
    bind.execute(
        sa.text(
            "UPDATE sector AS s SET orden = sub.posicion FROM ("
            " SELECT id, row_number() OVER (PARTITION BY evento_id ORDER BY id) - 1 AS posicion"
            " FROM sector"
            ") AS sub WHERE s.id = sub.id AND s.orden IS NULL"
        )
    )

    with op.batch_alter_table("sector", schema=None) as batch_op:
        batch_op.alter_column("orden", existing_type=sa.Integer(), nullable=False)
        batch_op.create_check_constraint(
            "ck_sector_asientos_por_fila",
            "(es_numerado = true AND asientos_por_fila IS NOT NULL "
            "AND asientos_por_fila >= 1 AND asientos_por_fila <= 100) "
            "OR (es_numerado = false AND asientos_por_fila IS NULL)",
        )
        batch_op.create_check_constraint("ck_sector_orden_no_negativo", "orden >= 0")

    op.create_table(
        "asiento",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sector_id", sa.String(length=36), nullable=False),
        sa.Column("fila", sa.String(length=10), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.CheckConstraint("numero > 0", name="ck_asiento_numero_positivo"),
        sa.ForeignKeyConstraint(["sector_id"], ["sector.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sector_id", "fila", "numero", name="uq_asiento_sector_fila_numero"),
    )
    op.create_index("ix_asiento_sector_id", "asiento", ["sector_id"], unique=False)

    sectores = bind.execute(
        sa.text("SELECT id, capacidad FROM sector WHERE es_numerado = true AND asientos_por_fila = :filas"),
        {"filas": ASIENTOS_POR_FILA_BACKFILL},
    ).all()
    asientos = [asiento for sector_id, capacidad in sectores for asiento in _asientos(sector_id, capacidad)]
    if asientos:
        bind.execute(
            sa.text("INSERT INTO asiento (id, sector_id, fila, numero) VALUES (:id, :sector_id, :fila, :numero)"),
            asientos,
        )


def downgrade() -> None:
    """Elimina la tabla de asientos y las columnas nuevas; el backfill se pierde."""
    op.drop_index("ix_asiento_sector_id", table_name="asiento")
    op.drop_table("asiento")
    with op.batch_alter_table("sector", schema=None) as batch_op:
        batch_op.drop_constraint("ck_sector_orden_no_negativo", type_="check")
        batch_op.drop_constraint("ck_sector_asientos_por_fila", type_="check")
        batch_op.drop_column("orden")
        batch_op.drop_column("asientos_por_fila")
