"""roles excluyentes: admin y event_owner sin customer

Revision ID: c4e1a7d2f905
Revises: 9b41e7c05a2d
Create Date: 2026-12-03 10:00:00.000000

Normaliza las cuentas creadas antes de `etapa1-identity-roles-excluyentes`: quita `customer` a toda
cuenta que tenga `admin` o `event_owner`. No publica eventos (corrige datos, no es una decisión de
nadie) y es idempotente. No tiene vuelta atrás: el downgrade no restaura los roles quitados.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4e1a7d2f905"
down_revision: str | Sequence[str] | None = "9b41e7c05a2d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Quita `customer` a las cuentas con `admin` o `event_owner`."""
    op.execute(
        "DELETE FROM usuario_rol WHERE rol = 'customer' AND usuario_id IN "
        "(SELECT usuario_id FROM usuario_rol WHERE rol IN ('admin', 'event_owner'))"
    )


def downgrade() -> None:
    """Sin cambios: no se guarda qué cuentas tenían `customer`."""
