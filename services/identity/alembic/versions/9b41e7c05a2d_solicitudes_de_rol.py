"""solicitudes de rol

Revision ID: 9b41e7c05a2d
Revises: 3afef2dbf93c
Create Date: 2026-11-24 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9b41e7c05a2d"
down_revision: str | Sequence[str] | None = "3afef2dbf93c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "solicitud_rol",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("usuario_id", sa.String(length=36), nullable=False),
        sa.Column("rol", sa.String(length=64), nullable=False),
        sa.Column("servicio", sa.String(length=64), nullable=False),
        sa.Column("resumen", sa.String(length=500), nullable=False),
        sa.Column("link", sa.String(length=2048), nullable=False),
        sa.Column("referencia", sa.String(length=100), nullable=True),
        sa.Column("estado", sa.String(length=16), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decidida_por", sa.String(length=36), nullable=True),
        sa.Column("decidida_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "estado IN ('pendiente', 'aprobada', 'rechazada', 'cancelada')", name="ck_solicitud_rol_estado"
        ),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuario.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    # Una sola solicitud pendiente por usuario y rol.
    op.create_index(
        "uq_solicitud_rol_pendiente",
        "solicitud_rol",
        ["usuario_id", "rol"],
        unique=True,
        postgresql_where=sa.text("estado = 'pendiente'"),
    )
    op.create_index("ix_solicitud_rol_estado_creada", "solicitud_rol", ["estado", "creada_en", "id"])
    op.create_index("ix_solicitud_rol_servicio_creada", "solicitud_rol", ["servicio", "creada_en", "id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_solicitud_rol_servicio_creada", table_name="solicitud_rol")
    op.drop_index("ix_solicitud_rol_estado_creada", table_name="solicitud_rol")
    op.drop_index("uq_solicitud_rol_pendiente", table_name="solicitud_rol")
    op.drop_table("solicitud_rol")
