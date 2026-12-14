"""customer mínimo: toda cuenta tiene un rol de negocio

Revision ID: 673363b0e71b
Revises: c4e1a7d2f905
Create Date: 2026-12-11 12:00:00.000000

Repara las cuentas que quedaron sin `admin`, `event_owner` ni `customer` (bases anteriores a la regla
de roles excluyentes, o un `customer` revocado antes de `etapa2-identity-customer-minimo`): les asigna
`customer`, estén activas o no. Los permisos `<servicio>:<rol>` no cuentan y se conservan. No publica
eventos (corrige datos, no es una decisión de nadie) y es idempotente. El downgrade no hace nada: no
se guarda qué cuentas se repararon.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "673363b0e71b"
down_revision: str | Sequence[str] | None = "c4e1a7d2f905"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Asigna `customer` a las cuentas sin rol de negocio."""
    op.execute(
        "INSERT INTO usuario_rol (usuario_id, rol) "
        "SELECT u.id, 'customer' FROM usuario u WHERE NOT EXISTS ("
        "SELECT 1 FROM usuario_rol r WHERE r.usuario_id = u.id AND r.rol IN ('admin', 'event_owner', 'customer'))"
    )


def downgrade() -> None:
    """Sin cambios: no se guarda qué cuentas se repararon."""
