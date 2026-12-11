"""Plantillas de compra: carga `verificacion-email` y `compra-confirmada` como plantillas del sistema

Revision ID: b7e4d2a9c513
Revises: 9c3e5b7a2d41
Create Date: 2026-12-10 00:00:00.000000

Las usa sales por envío directo en la compra sin iniciar sesión (change
`etapa2-notifications-plantillas-compra`). Igual que `9c3e5b7a2d41`: `ON CONFLICT (nombre) DO NOTHING`
(no pisa una plantilla del admin con el mismo nombre) y el contenido congelado acá, no importado del
dominio. El `downgrade` solo borra las que siguen siendo del sistema en la versión 1.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b7e4d2a9c513"
down_revision: str | Sequence[str] | None = "9c3e5b7a2d41"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLANTILLAS_SISTEMA = [
    {
        "nombre": "verificacion-email",
        "descripcion": "Código para verificar el email de un comprador invitado antes de pagar (lo pide sales).",
        "variables": [
            {
                "nombre": "codigo",
                "requerida": True,
                "secreta": True,
                "descripcion": "Código de verificación de 6 dígitos (secreto)",
            },
            {
                "nombre": "vigencia_minutos",
                "requerida": True,
                "secreta": False,
                "descripcion": "Minutos que vale el código",
            },
            {"nombre": "nombre", "requerida": False, "secreta": False, "descripcion": "Nombre del comprador"},
        ],
        "variantes": {
            "email": {
                "asunto": "Tu código para confirmar la compra en tiketeAR",
                "html": "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p><p>Usá este código "
                "para confirmar tu email y seguir con tu compra:</p><p "
                'style="font-size:28px;font-weight:bold;letter-spacing:6px">{{ codigo '
                "}}</p><p>Vale {{ vigencia_minutos }} minutos. Si no estás comprando en "
                "tiketeAR, ignorá este mail.</p>",
                "texto": "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n"
                "\n"
                "Usá este código para confirmar tu email y seguir con tu compra:\n"
                "\n"
                "{{ codigo }}\n"
                "\n"
                "Vale {{ vigencia_minutos }} minutos. Si no estás comprando en tiketeAR, "
                "ignorá este mail.\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "compra-confirmada",
        "descripcion": "Confirmación de una compra aprobada, con el link a las entradas (lo pide sales).",
        "variables": [
            {"nombre": "evento_nombre", "requerida": True, "secreta": False, "descripcion": "Nombre del evento"},
            {
                "nombre": "inicio_evento",
                "requerida": True,
                "secreta": False,
                "descripcion": "Fecha y hora de inicio, ya formateadas",
            },
            {
                "nombre": "cantidad_entradas",
                "requerida": True,
                "secreta": False,
                "descripcion": "Cantidad de entradas de la compra",
            },
            {
                "nombre": "link",
                "requerida": True,
                "secreta": True,
                "descripcion": "Link a la compra (secreto: puede llevar el código de compra)",
            },
            {"nombre": "nombre", "requerida": False, "secreta": False, "descripcion": "Nombre del comprador"},
            {
                "nombre": "entradas",
                "requerida": False,
                "secreta": False,
                "descripcion": "Lista de entradas: sector y asiento (si es numerada)",
            },
            {
                "nombre": "codigo_compra",
                "requerida": False,
                "secreta": True,
                "descripcion": "Código de compra de un invitado",
            },
        ],
        "variantes": {
            "email": {
                "asunto": "Tu compra para {{ evento_nombre }} está confirmada",
                "html": "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p><p>Tu compra para "
                "<strong>{{ evento_nombre }}</strong> ({{ inicio_evento }}) está "
                "confirmada: {{ cantidad_entradas }} entrada{% if cantidad_entradas != 1 "
                "%}s{% endif %}.</p>{% if entradas %}<ul>{% for e in entradas %}<li>{{ "
                "e.sector }}{% if e.asiento is defined and e.asiento %}, asiento {{ "
                "e.asiento }}{% endif %}</li>{% endfor %}</ul>{% endif %}{% if "
                "codigo_compra %}<p>Tu código de compra es <strong>{{ codigo_compra "
                "}}</strong>. Guardalo: con tu email y este código podés ver tus entradas "
                'en «Ver mi compra».</p>{% endif %}<p><a href="{{ link }}" '
                'style="color:#7c5cff">Ver mis entradas</a></p>',
                "texto": "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n"
                "\n"
                "Tu compra para {{ evento_nombre }} ({{ inicio_evento }}) está "
                "confirmada: {{ cantidad_entradas }} entrada{% if cantidad_entradas != 1 "
                "%}s{% endif %}.\n"
                "{% if entradas %}{% for e in entradas %}\n"
                "- {{ e.sector }}{% if e.asiento is defined and e.asiento %}, asiento {{ "
                "e.asiento }}{% endif %}{% endfor %}\n"
                "{% endif %}{% if codigo_compra %}\n"
                "Tu código de compra es {{ codigo_compra }}. Guardalo: con tu email y "
                "este código podés ver tus entradas en «Ver mi compra».\n"
                "{% endif %}\n"
                "Ver mis entradas: {{ link }}\n"
                "\n"
                "tiketeAR",
            },
            "sms": {
                "texto": "Tu compra para {{ evento_nombre }} está confirmada.{% if codigo_compra %} "
                "Código de compra: {{ codigo_compra }}.{% endif %} Tus entradas: {{ link "
                "}}"
            },
        },
    },
]


def _tabla() -> sa.Table:
    return sa.table(
        "plantilla",
        sa.column("nombre", sa.String),
        sa.column("descripcion", sa.String),
        sa.column("variables", postgresql.JSONB),
        sa.column("variantes", postgresql.JSONB),
        sa.column("activa", sa.Boolean),
        sa.column("sistema", sa.Boolean),
        sa.column("version", sa.Integer),
        sa.column("creada_en", sa.DateTime(timezone=True)),
        sa.column("actualizada_en", sa.DateTime(timezone=True)),
        sa.column("actualizada_por", sa.String),
    )


def upgrade() -> None:
    """Upgrade schema."""
    sembrar(op.get_bind(), _tabla())


def sembrar(conn, plantilla: sa.Table) -> None:
    """Inserta las plantillas de compra que falten (no pisa las existentes)."""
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
    """Downgrade schema: borra solo las plantillas de compra que el admin no editó."""
    plantilla = _tabla()
    op.execute(
        plantilla.delete().where(
            plantilla.c.nombre.in_([p["nombre"] for p in PLANTILLAS_SISTEMA]),
            plantilla.c.sistema.is_(True),
            plantilla.c.version == 1,
        )
    )
