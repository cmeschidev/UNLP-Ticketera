"""Comprador invitado (etapa2-sales-reserva-invitado, design D1)

Crea `token_invitado` (solo el hash del token) y deja que una reserva sea de un usuario o de un
invitado: `reserva.usuario_id` admite NULL, se agrega `reserva.invitado_id` con FK al token y el
`CHECK` de exactamente un dueño. La clave de idempotencia es única por invitado como ya lo era por
usuario (en PostgreSQL los NULL no chocan en un UNIQUE), y un índice parcial cuenta las reservas
activas de cada invitado. `intento_reserva` admite un intento sin dueño y registra el invitado.

Las filas existentes ya cumplen el `CHECK`: todas tienen `usuario_id`.

El downgrade falla sin cambiar nada si hay reservas o intentos de invitados: volver a
`usuario_id NOT NULL` los perdería.

Revision ID: d4f2a7c9e1b3
Revises: c3e8a5f1d6b2
Create Date: 2026-12-11 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d4f2a7c9e1b3"
down_revision: str | Sequence[str] | None = "c3e8a5f1d6b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "token_invitado",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("hash_token", sa.String(length=64), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("vence_en", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("hash_token", name="uq_token_invitado_hash"),
        sa.CheckConstraint("vence_en > creado_en", name="ck_token_invitado_vencimiento"),
    )

    op.alter_column("reserva", "usuario_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column("reserva", sa.Column("invitado_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_reserva_invitado", "reserva", "token_invitado", ["invitado_id"], ["id"])
    op.create_check_constraint("ck_reserva_un_dueno", "reserva", "num_nonnulls(usuario_id, invitado_id) = 1")
    op.create_unique_constraint("uq_reserva_invitado_clave", "reserva", ["invitado_id", "clave_idempotencia"])
    op.create_index(
        "ix_sales_reserva_invitado_activas",
        "reserva",
        ["invitado_id"],
        postgresql_where=sa.text("estado IN ('PENDIENTE', 'PROCESANDO_PAGO')"),
    )

    op.alter_column("intento_reserva", "usuario_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column("intento_reserva", sa.Column("invitado_id", postgresql.UUID(as_uuid=True), nullable=True))


def _verificar_downgrade() -> None:
    conn = op.get_bind()
    for tabla in ("reserva", "intento_reserva"):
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
    op.drop_column("intento_reserva", "invitado_id")
    op.alter_column("intento_reserva", "usuario_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    op.drop_index("ix_sales_reserva_invitado_activas", table_name="reserva")
    op.drop_constraint("uq_reserva_invitado_clave", "reserva", type_="unique")
    op.drop_constraint("ck_reserva_un_dueno", "reserva", type_="check")
    op.drop_constraint("fk_reserva_invitado", "reserva", type_="foreignkey")
    op.drop_column("reserva", "invitado_id")
    op.alter_column("reserva", "usuario_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    op.drop_table("token_invitado")
