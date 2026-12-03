"""semilla de la landing: tipo, imágenes y fechas de los eventos demo, y tres eventos nuevos

Revision ID: f1c9a4e6b2d8
Revises: e5b2c8d1f7a3
Create Date: 2026-12-03 18:05:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "f1c9a4e6b2d8"
down_revision: str | Sequence[str] | None = "e5b2c8d1f7a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# id, tipo, foto (las imágenes son eventos/<foto>-hero.jpg y eventos/<foto>-tile.jpg)
TIPOS_DEMO = (
    ("e-1", "concierto", "concierto"),
    ("e-2", "jazz", "jazz"),
    ("e-3", "teatro", "teatro"),
    ("e-4", "concierto", "concierto"),
    ("e-5", "teatro", "teatro"),
    ("e-6", "jazz", "jazz"),
)
# Todos los eventos demo quedan después del 20 de diciembre de 2026.
FECHAS_NUEVAS = (("e-1", "2026-12-21"), ("e-2", "2026-12-23"))
FECHAS_ORIGINALES = (("e-1", "2026-12-15"), ("e-2", "2026-12-20"))

EVENTOS_NUEVOS = ("e-7", "e-8", "e-9")
SECTORES_NUEVOS = ("s-13", "s-14", "s-15", "s-16", "s-17", "s-18")


def upgrade() -> None:
    """Completa los demo existentes e inserta los nuevos; idempotente al reaplicarse."""
    for evento_id, tipo, foto in TIPOS_DEMO:
        op.execute(f"""
            UPDATE evento
            SET tipo = '{tipo}',
                imagen_hero = 'eventos/{foto}-hero.jpg',
                imagen_tile = 'eventos/{foto}-tile.jpg'
            WHERE id = '{evento_id}'
        """)
    for evento_id, fecha in FECHAS_NUEVAS:
        op.execute(f"UPDATE evento SET fecha_inicio = '{fecha}' WHERE id = '{evento_id}'")
    op.execute("""
        INSERT INTO evento
            (id, nombre, descripcion, fecha_inicio, hora_inicio, lugar, direccion,
             inicio_venta, owner_id, publicado, tipo, imagen_hero, imagen_tile)
        VALUES
            ('e-7', 'Noche electrónica', 'DJs en vivo hasta el amanecer',
             '2026-12-26', '23:00:00', 'Galpón Meridiano', 'Calle 1 y 57',
             '2026-11-20T00:00:00Z', 'o-7', true, 'electronica',
             'eventos/electronica-hero.jpg', 'eventos/electronica-tile.jpg'),
            ('e-8', 'Peña folklórica', 'Zambas, chacareras y empanadas',
             '2026-12-27', '18:00:00', 'Club Atenas', 'Calle 13 1320',
             '2026-11-21T00:00:00Z', 'o-8', true, 'folk',
             'eventos/folk-hero.jpg', 'eventos/folk-tile.jpg'),
            ('e-9', 'Danza contemporánea', 'Compañía de danza en su gira de verano',
             '2026-12-30', '20:30:00', 'Teatro Argentino', 'Av. 51 entre 9 y 10',
             '2026-11-22T00:00:00Z', 'o-9', true, 'danza',
             'eventos/danza-hero.jpg', 'eventos/danza-tile.jpg')
        ON CONFLICT (id) DO NOTHING
    """)
    op.execute("""
        INSERT INTO sector (id, evento_id, nombre, es_numerado, capacidad, precio)
        VALUES
            ('s-13', 'e-7', 'Pista', false, 600, 45.00),
            ('s-14', 'e-7', 'VIP', false, 80, 110.00),
            ('s-15', 'e-8', 'Mesas', true, 120, 60.00),
            ('s-16', 'e-8', 'General', false, 200, 35.00),
            ('s-17', 'e-9', 'Platea', true, 160, 85.00),
            ('s-18', 'e-9', 'Tertulia', true, 90, 50.00)
        ON CONFLICT (id) DO NOTHING
    """)


def downgrade() -> None:
    """Borra los eventos nuevos y deja los demo como estaban: sin tipo ni imágenes y con sus fechas."""
    sectores = ", ".join(f"'{id_}'" for id_ in SECTORES_NUEVOS)
    eventos = ", ".join(f"'{id_}'" for id_ in EVENTOS_NUEVOS)
    op.execute(f"DELETE FROM sector WHERE id IN ({sectores})")
    op.execute(f"DELETE FROM evento WHERE id IN ({eventos})")
    demo = ", ".join(f"'{evento_id}'" for evento_id, _, _ in TIPOS_DEMO)
    op.execute(f"UPDATE evento SET tipo = NULL, imagen_hero = NULL, imagen_tile = NULL WHERE id IN ({demo})")
    for evento_id, fecha in FECHAS_ORIGINALES:
        op.execute(f"UPDATE evento SET fecha_inicio = '{fecha}' WHERE id = '{evento_id}'")
