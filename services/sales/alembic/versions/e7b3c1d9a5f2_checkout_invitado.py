"""Checkout de invitados (etapa2-sales-checkout-invitado, design D1, D2 y D11)

La orden y el ticket tienen el dueño de la reserva, un usuario o un comprador invitado: `usuario_id`
admite NULL, se agrega `invitado_id` con FK al token y el `CHECK` de exactamente un dueño. La clave
de idempotencia de la orden es única por invitado como ya lo era por usuario. La orden de un invitado
guarda los datos del comprador (`comprador_*`), obligatorios salvo el teléfono.

`verificacion_comprador` guarda, por reserva, los datos del comprador y la verificación de su email:
el HMAC del código vigente, su vencimiento, los intentos fallidos y los instantes de envío y de
verificación.

Las filas existentes ya cumplen los `CHECK`: todas las órdenes y tickets tienen `usuario_id`.

El downgrade falla sin cambiar nada si hay órdenes o tickets de invitados: volver a
`usuario_id NOT NULL` los perdería.

Revision ID: e7b3c1d9a5f2
Revises: d4f2a7c9e1b3
Create Date: 2026-12-11 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e7b3c1d9a5f2"
down_revision: str | Sequence[str] | None = "d4f2a7c9e1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("orden", "usuario_id", existing_type=UUID, nullable=True)
    op.add_column("orden", sa.Column("invitado_id", UUID, nullable=True))
    op.add_column("orden", sa.Column("comprador_nombre", sa.String(length=100), nullable=True))
    op.add_column("orden", sa.Column("comprador_apellido", sa.String(length=100), nullable=True))
    op.add_column("orden", sa.Column("comprador_email", sa.String(length=320), nullable=True))
    op.add_column("orden", sa.Column("comprador_telefono", sa.String(length=32), nullable=True))
    op.create_foreign_key("fk_orden_invitado", "orden", "token_invitado", ["invitado_id"], ["id"])
    op.create_check_constraint("ck_orden_un_dueno", "orden", "num_nonnulls(usuario_id, invitado_id) = 1")
    op.create_check_constraint(
        "ck_orden_comprador_invitado",
        "orden",
        "invitado_id IS NULL OR (comprador_nombre IS NOT NULL AND comprador_apellido IS NOT NULL "
        "AND comprador_email IS NOT NULL)",
    )
    op.create_unique_constraint("uq_orden_invitado_clave", "orden", ["invitado_id", "clave_idempotencia"])
    op.create_index("ix_sales_orden_invitado", "orden", ["invitado_id", sa.text("creado_en DESC")])

    op.alter_column("ticket", "usuario_id", existing_type=UUID, nullable=True)
    op.add_column("ticket", sa.Column("invitado_id", UUID, nullable=True))
    op.create_foreign_key("fk_ticket_invitado", "ticket", "token_invitado", ["invitado_id"], ["id"])
    op.create_check_constraint("ck_ticket_un_dueno", "ticket", "num_nonnulls(usuario_id, invitado_id) = 1")
    op.create_index("ix_sales_ticket_invitado", "ticket", ["invitado_id"])

    op.create_table(
        "verificacion_comprador",
        sa.Column("reserva_id", sa.BigInteger(), sa.ForeignKey("reserva.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("apellido", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("telefono", sa.String(length=32), nullable=True),
        sa.Column("hash_codigo", sa.String(length=64), nullable=True),
        sa.Column("codigo_vence_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("intentos_fallidos", sa.SmallInteger(), nullable=False),
        sa.Column("enviado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("intentos_fallidos BETWEEN 0 AND 5", name="ck_verificacion_comprador_intentos"),
        sa.CheckConstraint(
            "(hash_codigo IS NULL) = (codigo_vence_en IS NULL)", name="ck_verificacion_comprador_codigo"
        ),
    )


def _verificar_downgrade() -> None:
    conn = op.get_bind()
    for tabla in ("orden", "ticket"):
        hay = conn.execute(
            sa.text(f"SELECT count(*) FROM {tabla} WHERE invitado_id IS NOT NULL OR usuario_id IS NULL")
        ).scalar()
        if hay:
            raise RuntimeError(
                f"no se puede volver atrás: {tabla} tiene {hay} filas de compradores invitados. "
                "Borralas (o recreá la base) antes del downgrade."
            )


def downgrade() -> None:
    """Downgrade schema."""
    _verificar_downgrade()
    op.drop_table("verificacion_comprador")

    op.drop_index("ix_sales_ticket_invitado", table_name="ticket")
    op.drop_constraint("ck_ticket_un_dueno", "ticket", type_="check")
    op.drop_constraint("fk_ticket_invitado", "ticket", type_="foreignkey")
    op.drop_column("ticket", "invitado_id")
    op.alter_column("ticket", "usuario_id", existing_type=UUID, nullable=False)

    op.drop_index("ix_sales_orden_invitado", table_name="orden")
    op.drop_constraint("uq_orden_invitado_clave", "orden", type_="unique")
    op.drop_constraint("ck_orden_comprador_invitado", "orden", type_="check")
    op.drop_constraint("ck_orden_un_dueno", "orden", type_="check")
    op.drop_constraint("fk_orden_invitado", "orden", type_="foreignkey")
    for columna in ("comprador_telefono", "comprador_email", "comprador_apellido", "comprador_nombre", "invitado_id"):
        op.drop_column("orden", columna)
    op.alter_column("orden", "usuario_id", existing_type=UUID, nullable=False)
