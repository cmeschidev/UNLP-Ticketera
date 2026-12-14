"""Una notificación por evento, plantilla y destinatario: `uq_notificacion_evento` suma `user_id`

Revision ID: c8f2b6e1a374
Revises: b7e4d2a9c513
Create Date: 2026-12-13 20:00:00.000000

El aviso de una solicitud de rol nueva va a cada admin: el mismo `event_id` y la misma plantilla con
distintos `user_id` (change `etapa2-notifications-avisos-identity`). Los envíos directos tienen `event_id`
nulo y no chocan. El `downgrade` vuelve a `(event_id, plantilla)` y falla si ya hay avisos a varios
destinatarios del mismo evento: hay que borrarlos antes.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8f2b6e1a374"
down_revision: str | Sequence[str] | None = "b7e4d2a9c513"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("uq_notificacion_evento", "notificacion", type_="unique")
    op.create_unique_constraint("uq_notificacion_evento", "notificacion", ["event_id", "plantilla", "user_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("uq_notificacion_evento", "notificacion", type_="unique")
    op.create_unique_constraint("uq_notificacion_evento", "notificacion", ["event_id", "plantilla"])
