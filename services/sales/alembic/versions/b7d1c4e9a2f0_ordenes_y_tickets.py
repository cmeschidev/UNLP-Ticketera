"""Órdenes y tickets: orden y ticket

Restricciones e índices de `docs/sales/modelo-de-datos.md` §2.6, 2.7 y 4 (incluido el índice único
parcial que impide dos tickets del mismo asiento). El downgrade borra `ticket` y `orden`; antes hay
que vencer las reservas `PROCESANDO_PAGO` liberando su inventario (ver el rollback del proposal).

Revision ID: b7d1c4e9a2f0
Revises: 2560b5bb9475
Create Date: 2026-11-23 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d1c4e9a2f0"
down_revision: str | Sequence[str] | None = "2560b5bb9475"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "orden",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("reserva_id", sa.BigInteger(), nullable=False),
        sa.Column("usuario_id", sa.UUID(), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("monto_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("moneda", sa.String(length=3), nullable=False),
        sa.Column("clave_idempotencia", sa.UUID(), nullable=False),
        sa.Column("hash_solicitud", sa.String(length=64), nullable=False),
        sa.Column("intento_pago_id", sa.String(length=64), nullable=True),
        sa.Column("checkout_url", sa.String(length=500), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pagada_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(estado = 'PAGADA') = (pagada_en IS NOT NULL)", name="ck_orden_pagada_en"),
        sa.CheckConstraint("estado IN ('PENDIENTE', 'PAGADA', 'VENCIDA', 'CANCELADA')", name="ck_orden_estado"),
        sa.CheckConstraint("moneda = 'ARS'", name="ck_orden_moneda"),
        sa.CheckConstraint("monto_total > 0", name="ck_orden_monto"),
        sa.ForeignKeyConstraint(["reserva_id"], ["reserva.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("intento_pago_id", name="uq_orden_intento_pago"),
        sa.UniqueConstraint("reserva_id", name="uq_orden_reserva"),
        sa.UniqueConstraint("usuario_id", "clave_idempotencia", name="uq_orden_usuario_clave"),
    )
    with op.batch_alter_table("orden", schema=None) as batch_op:
        batch_op.create_index(
            "ix_sales_orden_usuario", ["usuario_id", sa.literal_column("creado_en DESC")], unique=False
        )

    op.create_table(
        "ticket",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("orden_id", sa.BigInteger(), nullable=False),
        sa.Column("item_reserva_id", sa.BigInteger(), nullable=False),
        sa.Column("evento_id", sa.BigInteger(), nullable=False),
        sa.Column("sector_evento_id", sa.BigInteger(), nullable=False),
        sa.Column("asiento_evento_id", sa.BigInteger(), nullable=True),
        sa.Column("usuario_id", sa.UUID(), nullable=False),
        sa.Column("codigo_ticket", sa.UUID(), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("precio_pagado", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("estado IN ('VALIDO', 'CANCELADO', 'DEVUELTO')", name="ck_ticket_estado"),
        sa.CheckConstraint("precio_pagado >= 0", name="ck_ticket_precio"),
        sa.ForeignKeyConstraint(["item_reserva_id"], ["item_reserva.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["orden_id"], ["orden.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("codigo_ticket", name="uq_ticket_codigo"),
    )
    with op.batch_alter_table("ticket", schema=None) as batch_op:
        batch_op.create_index("ix_sales_ticket_item_reserva", ["item_reserva_id"], unique=False)
        batch_op.create_index("ix_sales_ticket_orden", ["orden_id"], unique=False)
        batch_op.create_index(
            "ix_sales_ticket_usuario", ["usuario_id", sa.literal_column("creado_en DESC")], unique=False
        )
        batch_op.create_index(
            "uq_sales_ticket_asiento_evento",
            ["asiento_evento_id"],
            unique=True,
            postgresql_where=sa.text("asiento_evento_id IS NOT NULL"),
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("ticket", schema=None) as batch_op:
        batch_op.drop_index("uq_sales_ticket_asiento_evento", postgresql_where=sa.text("asiento_evento_id IS NOT NULL"))
        batch_op.drop_index("ix_sales_ticket_usuario")
        batch_op.drop_index("ix_sales_ticket_orden")
        batch_op.drop_index("ix_sales_ticket_item_reserva")

    op.drop_table("ticket")
    with op.batch_alter_table("orden", schema=None) as batch_op:
        batch_op.drop_index("ix_sales_orden_usuario")

    op.drop_table("orden")
