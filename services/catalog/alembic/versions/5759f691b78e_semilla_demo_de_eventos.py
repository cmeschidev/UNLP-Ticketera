"""semilla demo de eventos

Revision ID: 5759f691b78e
Revises: 2f647bd02629
Create Date: 2026-11-22 16:57:28.068515

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '5759f691b78e'
down_revision: Union[str, Sequence[str], None] = '2f647bd02629'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EVENTOS = ('e-1', 'e-2', 'e-3')
SECTORES = ('s-1', 's-2', 's-3', 's-4', 's-5', 's-6')


def upgrade() -> None:
    """Carga los eventos demo de forma idempotente."""
    op.execute("""
        INSERT INTO evento
            (id, nombre, descripcion, fecha_inicio, hora_inicio, lugar, direccion,
             inicio_venta, owner_id, publicado)
        VALUES
            ('e-1', 'Concierto de primavera', NULL, '2026-12-15', '20:00:00',
             'Teatro Argentino', NULL, '2026-11-01T00:00:00Z', 'o-1', true),
            ('e-2', 'Festival de jazz', 'Tres noches de jazz en el auditorio',
             '2026-12-20', '19:00:00', 'Auditorio Nacional', 'Av. Colón 1234',
             '2026-11-05T00:00:00Z', 'o-2', true),
            ('e-3', 'Obra de teatro', 'Estreno de la temporada', '2026-12-22',
             '21:00:00', 'Sala Municipal', NULL, '2026-11-10T00:00:00Z', 'o-3', true)
        ON CONFLICT (id) DO NOTHING
    """)
    op.execute("""
        INSERT INTO sector (id, evento_id, nombre, es_numerado, capacidad, precio)
        VALUES
            ('s-1', 'e-1', 'Platea numerada', true, 100, 100.00),
            ('s-2', 'e-1', 'Campo no numerado', false, 200, 50.00),
            ('s-3', 'e-2', 'Platea numerada', true, 120, 120.00),
            ('s-4', 'e-2', 'Campo no numerado', false, 300, 60.00),
            ('s-5', 'e-3', 'Platea numerada', true, 80, 90.00),
            ('s-6', 'e-3', 'Campo no numerado', false, 150, 40.00)
        ON CONFLICT (id) DO NOTHING
    """)


def downgrade() -> None:
    """Elimina únicamente los datos insertados por esta revisión."""
    sectores = ", ".join(f"'{id_}'" for id_ in SECTORES)
    eventos = ", ".join(f"'{id_}'" for id_ in EVENTOS)
    op.execute(f"DELETE FROM sector WHERE id IN ({sectores})")
    op.execute(f"DELETE FROM evento WHERE id IN ({eventos})")
