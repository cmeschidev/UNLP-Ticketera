"""streams de eventos con punto: identity.usuario e identity.solicitud_rol

Revision ID: e5b2c8d1f047
Revises: 673363b0e71b
Create Date: 2026-12-13 12:00:00.000000

Renombra el stream de las filas del outbox según ADR-0004 (`identity:events:<agregado>` pasa a
`identity.<agregado>`). Así los eventos que quedaron sin publicar al desplegar salen por el stream
nuevo, y el historial queda con un solo nombre. Es idempotente y el downgrade vuelve a los nombres
viejos.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5b2c8d1f047"
down_revision: str | Sequence[str] | None = "673363b0e71b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOMBRES = {"identity:events:usuario": "identity.usuario", "identity:events:solicitud_rol": "identity.solicitud_rol"}


def _renombrar(desde_hacia: dict[str, str]) -> None:
    for viejo, nuevo in desde_hacia.items():
        op.execute(f"UPDATE outbox SET stream = '{nuevo}' WHERE stream = '{viejo}'")


def upgrade() -> None:
    """Pasa las filas del outbox a los nombres con punto."""
    _renombrar(NOMBRES)


def downgrade() -> None:
    """Vuelve a los nombres con dos puntos."""
    _renombrar({nuevo: viejo for viejo, nuevo in NOMBRES.items()})
