"""Cola y plantillas: canal, destino, versión y secretos cifrados en notificacion; tabla plantilla

Revision ID: 9c3e5b7a2d41
Revises: 4f2c8a1d9b7e
Create Date: 2026-12-09 00:00:00.000000

Carga las plantillas del sistema con `ON CONFLICT (nombre) DO NOTHING`: si un admin ya las editó, no se
pisan. El contenido queda congelado acá (no se importa del código) para que la migración no cambie si
cambian las constantes del dominio.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "9c3e5b7a2d41"
down_revision: str | Sequence[str] | None = "4f2c8a1d9b7e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ENLACE = 'style="color:#7c5cff"'

PLANTILLAS_SISTEMA = [
    {
        "nombre": "cortesia-emitida",
        "descripcion": "Aviso al invitado de una entrada de cortesía, con el enlace para completar su registro.",
        "variables": [
            {"nombre": "evento_nombre", "requerida": True, "secreta": False, "descripcion": "Nombre del evento"},
            {
                "nombre": "inicio_evento",
                "requerida": True,
                "secreta": False,
                "descripcion": "Fecha y hora de inicio, ya formateadas",
            },
            {
                "nombre": "link_registro",
                "requerida": True,
                "secreta": False,
                "descripcion": "Enlace a completar el registro en identity",
            },
        ],
        "variantes": {
            "email": {
                "asunto": "Tenés una entrada de cortesía para {{ evento_nombre }}",
                "html": (
                    "<p>¡Hola!</p>"
                    "<p>Te regalaron una entrada de cortesía para <strong>{{ evento_nombre }}</strong>"
                    " ({{ inicio_evento }}).</p>"
                    "<p>Para ver tu entrada, completá tu registro en tiketeAR con este mismo email:</p>"
                    f'<p><a href="{{{{ link_registro }}}}" {_ENLACE}>Completar mi registro</a></p>'
                    "<p>Tu entrada vale para ingresar aunque todavía no completes el registro.</p>"
                ),
                "texto": (
                    "¡Hola!\n\n"
                    "Te regalaron una entrada de cortesía para {{ evento_nombre }} ({{ inicio_evento }}).\n\n"
                    "Para ver tu entrada, completá tu registro en tiketeAR con este mismo email:\n"
                    "{{ link_registro }}\n\n"
                    "Tu entrada vale para ingresar aunque todavía no completes el registro.\n\n"
                    "tiketeAR"
                ),
            }
        },
    },
    {
        "nombre": "completar-registro",
        "descripcion": "Link de un solo uso para completar el registro (lo pide identity).",
        "variables": [
            {"nombre": "link", "requerida": True, "secreta": True, "descripcion": "Link de un solo uso (secreto)"},
            {"nombre": "nombre", "requerida": False, "secreta": False, "descripcion": "Nombre de la persona"},
        ],
        "variantes": {
            "email": {
                "asunto": "Completá tu registro en tiketeAR",
                "html": (
                    "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p>"
                    "<p>Pediste completar tu registro en tiketeAR. Usá este link (es de un solo uso y vence"
                    " pronto):</p>"
                    f'<p><a href="{{{{ link }}}}" {_ENLACE}>Completar mi registro</a></p>'
                    "<p>Si no lo pediste, ignorá este mail.</p>"
                ),
                "texto": (
                    "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n\n"
                    "Pediste completar tu registro en tiketeAR. Usá este link (es de un solo uso y vence pronto):\n"
                    "{{ link }}\n\n"
                    "Si no lo pediste, ignorá este mail.\n\n"
                    "tiketeAR"
                ),
            },
            "sms": {"texto": "Completá tu registro con este link de un solo uso: {{ link }}"},
        },
    },
]


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("notificacion", "user_id", existing_type=sa.String(length=64), nullable=True)
    op.add_column("notificacion", sa.Column("plantilla_version", sa.Integer(), nullable=True))
    op.add_column(
        "notificacion",
        sa.Column(
            "canal", sqlmodel.sql.sqltypes.AutoString(length=8), server_default=sa.text("'email'"), nullable=False
        ),
    )
    op.add_column("notificacion", sa.Column("destino", sqlmodel.sql.sqltypes.AutoString(length=320), nullable=True))
    op.add_column("notificacion", sa.Column("secretos_cifrados", sa.LargeBinary(), nullable=True))

    plantilla = op.create_table(
        "plantilla",
        sa.Column("nombre", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("descripcion", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=False),
        sa.Column("variables", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("variantes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False),
        sa.Column("sistema", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actualizada_por", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.PrimaryKeyConstraint("nombre"),
    )
    sembrar(op.get_bind(), plantilla)


def sembrar(conn, plantilla: sa.Table) -> None:
    """Inserta las plantillas del sistema que falten (no pisa las existentes)."""
    for p in PLANTILLAS_SISTEMA:
        conn.execute(
            postgresql.insert(plantilla)
            .values(
                nombre=p["nombre"],
                descripcion=p["descripcion"],
                variables=json.loads(json.dumps(p["variables"])),
                variantes=json.loads(json.dumps(p["variantes"])),
                activa=True,
                sistema=True,
                version=1,
                creada_en=sa.func.now(),
                actualizada_en=sa.func.now(),
                actualizada_por=None,
            )
            .on_conflict_do_nothing(index_elements=["nombre"])
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("plantilla")
    op.drop_column("notificacion", "secretos_cifrados")
    op.drop_column("notificacion", "destino")
    op.drop_column("notificacion", "canal")
    op.drop_column("notificacion", "plantilla_version")
    # los envíos directos sin usuario no entran en el esquema anterior
    op.execute("DELETE FROM notificacion WHERE user_id IS NULL")
    op.alter_column("notificacion", "user_id", existing_type=sa.String(length=64), nullable=False)
