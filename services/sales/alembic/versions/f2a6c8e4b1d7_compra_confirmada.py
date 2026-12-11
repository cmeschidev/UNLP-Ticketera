"""Compra confirmada (etapa2-sales-compra-confirmada, design D1, D2 y D9)

La orden de un invitado guarda el hash de su código de compra (`codigo_compra_hash`), único y solo
para órdenes de invitado. `envio_confirmacion` encola, en la transacción del pago aprobado, el mail y
el SMS de compra confirmada: uno por orden y canal, con su estado, intentos y próximo intento. No
guarda datos personales ni el código.

Sin backfill: las órdenes pagadas antes de esta revisión quedan sin código ni envíos.

Revision ID: f2a6c8e4b1d7
Revises: e7b3c1d9a5f2
Create Date: 2026-12-11 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2a6c8e4b1d7"
down_revision: str | Sequence[str] | None = "e7b3c1d9a5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("orden", sa.Column("codigo_compra_hash", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_orden_codigo_compra", "orden", ["codigo_compra_hash"])
    op.create_check_constraint(
        "ck_orden_codigo_compra_invitado", "orden", "codigo_compra_hash IS NULL OR invitado_id IS NOT NULL"
    )

    op.create_table(
        "envio_confirmacion",
        sa.Column("orden_id", sa.BigInteger(), sa.ForeignKey("orden.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canal", sa.String(10), nullable=False),
        sa.Column("estado", sa.String(10), nullable=False),
        sa.Column("intentos", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("proximo_intento_en", TS, nullable=False),
        sa.Column("enviado_en", TS, nullable=True),
        sa.Column("ultimo_error", sa.String(80), nullable=True),
        sa.Column("creado_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("orden_id", "canal", name="pk_envio_confirmacion"),
        sa.CheckConstraint("canal IN ('email', 'sms')", name="ck_envio_confirmacion_canal"),
        sa.CheckConstraint("estado IN ('PENDIENTE', 'ENVIADO', 'FALLIDO')", name="ck_envio_confirmacion_estado"),
        sa.CheckConstraint("intentos >= 0", name="ck_envio_confirmacion_intentos"),
        sa.CheckConstraint("(estado = 'ENVIADO') = (enviado_en IS NOT NULL)", name="ck_envio_confirmacion_enviado"),
    )
    op.create_index(
        "ix_sales_envio_confirmacion_pendientes",
        "envio_confirmacion",
        ["proximo_intento_en"],
        postgresql_where=sa.text("estado = 'PENDIENTE'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_sales_envio_confirmacion_pendientes", table_name="envio_confirmacion")
    op.drop_table("envio_confirmacion")
    op.drop_constraint("ck_orden_codigo_compra_invitado", "orden", type_="check")
    op.drop_constraint("uq_orden_codigo_compra", "orden", type_="unique")
    op.drop_column("orden", "codigo_compra_hash")
