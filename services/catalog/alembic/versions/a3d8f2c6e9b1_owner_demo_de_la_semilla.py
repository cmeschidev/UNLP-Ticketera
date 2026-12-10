"""owner de los eventos demo: el organizador demo de identity

Revision ID: a3d8f2c6e9b1
Revises: f1c9a4e6b2d8
Create Date: 2026-12-04 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3d8f2c6e9b1"
down_revision: str | Sequence[str] | None = "f1c9a4e6b2d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Id fijo de owner@ticketera.local en identity (`OWNER_DEMO_ID`).
OWNER_DEMO_ID = "00000000-0000-4000-8000-000000000101"
# Cada evento demo e-N tenía el owner inventado o-N.
EVENTOS_DEMO = tuple(f"e-{n}" for n in range(1, 10))


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE catalog.evento SET owner_id = :owner WHERE id = :id AND owner_id = :anterior"),
        [{"owner": OWNER_DEMO_ID, "id": id, "anterior": f"o-{id[2:]}"} for id in EVENTOS_DEMO],
    )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE catalog.evento SET owner_id = :anterior WHERE id = :id AND owner_id = :owner"),
        [{"owner": OWNER_DEMO_ID, "id": id, "anterior": f"o-{id[2:]}"} for id in EVENTOS_DEMO],
    )
