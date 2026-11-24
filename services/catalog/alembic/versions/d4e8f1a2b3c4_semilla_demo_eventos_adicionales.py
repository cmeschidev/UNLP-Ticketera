"""semilla demo eventos adicionales para carrusel

Revision ID: d4e8f1a2b3c4
Revises: c7f3a91d6e20
Create Date: 2026-11-23 20:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "d4e8f1a2b3c4"
down_revision: str | Sequence[str] | None = "c7f3a91d6e20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EVENTOS = ("e-4", "e-5", "e-6")
SECTORES = ("s-7", "s-8", "s-9", "s-10", "s-11", "s-12")


def upgrade() -> None:
    """Agrega eventos demo variados de forma idempotente."""
    op.execute("""
        INSERT INTO evento
            (id, nombre, descripcion, fecha_inicio, hora_inicio, lugar, direccion,
             inicio_venta, owner_id, publicado)
        VALUES
            ('e-4', 'Festival de Rock', 'Una noche a puro rock nacional',
             '2026-12-27', '21:00:00', 'Estadio Único', 'Av. 32 y 25',
             '2026-11-15T00:00:00Z', 'o-4', true),
            ('e-5', 'Una noche de comedia', 'Stand up y humor en vivo',
             '2026-12-28', '20:30:00', 'Teatro Coliseo', 'Calle 10 1234',
             '2026-11-16T00:00:00Z', 'o-5', true),
            ('e-6', 'Jazz bajo las estrellas', 'Concierto de jazz al aire libre',
             '2026-12-29', '19:30:00', 'Anfiteatro del Lago', 'Paseo del Bosque',
             '2026-11-17T00:00:00Z', 'o-6', true)
        ON CONFLICT (id) DO NOTHING
    """)
    op.execute("""
        INSERT INTO sector (id, evento_id, nombre, es_numerado, capacidad, precio)
        VALUES
            ('s-7', 'e-4', 'Campo general', false, 500, 80.00),
            ('s-8', 'e-4', 'Platea preferencial', true, 120, 150.00),
            ('s-9', 'e-5', 'Platea', true, 180, 70.00),
            ('s-10', 'e-5', 'Pullman', true, 90, 55.00),
            ('s-11', 'e-6', 'Platea', true, 140, 95.00),
            ('s-12', 'e-6', 'Césped', false, 250, 65.00)
        ON CONFLICT (id) DO NOTHING
    """)


def downgrade() -> None:
    sectores = ", ".join(f"'{id_}'" for id_ in SECTORES)
    eventos = ", ".join(f"'{id_}'" for id_ in EVENTOS)
    op.execute(f"DELETE FROM sector WHERE id IN ({sectores})")
    op.execute(f"DELETE FROM evento WHERE id IN ({eventos})")
