"""Plantillas de los avisos de identity: carga las ocho como plantillas del sistema

Revision ID: d4a1f7c3e925
Revises: c8f2b6e1a374
Create Date: 2026-12-13 20:10:00.000000

`recuperar-contrasena` la pide identity por envío directo; las otras siete las usan las reglas de los
eventos de identity (change `etapa2-notifications-avisos-identity`). Igual que `b7e4d2a9c513`:
`ON CONFLICT (nombre) DO NOTHING` (no pisa una plantilla con el mismo nombre creada a mano) y el contenido
congelado acá, no importado del dominio. El `downgrade` solo borra las que siguen siendo del sistema en la
versión 1.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d4a1f7c3e925"
down_revision: str | Sequence[str] | None = "c8f2b6e1a374"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLANTILLAS_SISTEMA = [
    {
        "nombre": "bienvenida",
        "descripcion": "Bienvenida a una persona que se registra, con el link a la cartelera.",
        "variables": [
            {"nombre": "nombre", "requerida": True, "secreta": False, "descripcion": "Nombre de la persona"},
            {
                "nombre": "link_eventos",
                "requerida": True,
                "secreta": False,
                "descripcion": "Link a la cartelera de eventos (/events de catalog)",
            },
        ],
        "variantes": {
            "email": {
                "asunto": "Te damos la bienvenida a tiketeAR",
                "html": "<p>¡Hola {{ nombre }}!</p><p>Tu cuenta en tiketeAR quedó creada con este "
                'email. Ya podés buscar eventos y comprar entradas.</p><p><a href="{{ '
                'link_eventos }}" style="color:#7c5cff">Ver la cartelera</a></p>',
                "texto": "¡Hola {{ nombre }}!\n"
                "\n"
                "Tu cuenta en tiketeAR quedó creada con este email. Ya podés buscar "
                "eventos y comprar entradas.\n"
                "\n"
                "Ver la cartelera: {{ link_eventos }}\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "recuperar-contrasena",
        "descripcion": "Link de un solo uso para elegir una contraseña nueva (lo pide identity).",
        "variables": [
            {
                "nombre": "link",
                "requerida": True,
                "secreta": True,
                "descripcion": "Link de un solo uso para restablecer la contraseña (secreto)",
            },
            {
                "nombre": "vigencia_minutos",
                "requerida": True,
                "secreta": False,
                "descripcion": "Minutos que vale el link",
            },
            {"nombre": "nombre", "requerida": False, "secreta": False, "descripcion": "Nombre de la persona"},
        ],
        "variantes": {
            "email": {
                "asunto": "Restablecé tu contraseña de tiketeAR",
                "html": "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p><p>Pediste "
                "restablecer tu contraseña de tiketeAR. Usá este link para elegir una "
                "nueva: sirve una sola vez y vale {{ vigencia_minutos }} minutos.</p><p><a "
                'href="{{ link }}" style="color:#7c5cff">Elegir una contraseña '
                "nueva</a></p><p>Si no lo pediste, ignorá este mail: tu contraseña no "
                "cambia.</p>",
                "texto": "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n"
                "\n"
                "Pediste restablecer tu contraseña de tiketeAR. Usá este link para elegir "
                "una nueva: sirve una sola vez y vale {{ vigencia_minutos }} minutos.\n"
                "\n"
                "{{ link }}\n"
                "\n"
                "Si no lo pediste, ignorá este mail: tu contraseña no cambia.\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "contrasena-restablecida",
        "descripcion": "Aviso de que se cambió la contraseña y se cerraron las sesiones.",
        "variables": [
            {"nombre": "link_login", "requerida": True, "secreta": False, "descripcion": "Link al login de identity"}
        ],
        "variantes": {
            "email": {
                "asunto": "Cambiaste tu contraseña de tiketeAR",
                "html": "<p>¡Hola!</p><p>La contraseña de tu cuenta de tiketeAR se cambió y se "
                "cerraron todas tus sesiones abiertas.</p><p>Si fuiste vos, iniciá sesión "
                'con la contraseña nueva: <a href="{{ link_login }}" '
                'style="color:#7c5cff">Iniciar sesión</a></p><p><strong>Si no fuiste vos, '
                "hablá enseguida con un administrador de tiketeAR.</strong></p>",
                "texto": "¡Hola!\n"
                "\n"
                "La contraseña de tu cuenta de tiketeAR se cambió y se cerraron todas tus "
                "sesiones abiertas.\n"
                "\n"
                "Si fuiste vos, iniciá sesión con la contraseña nueva: {{ link_login }}\n"
                "\n"
                "Si no fuiste vos, hablá enseguida con un administrador de tiketeAR.\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "solicitud-rol-nueva",
        "descripcion": "Aviso a cada admin de una solicitud de rol nueva, con el link a las solicitudes.",
        "variables": [
            {
                "nombre": "solicitante_nombre",
                "requerida": True,
                "secreta": False,
                "descripcion": "Nombre de quien pide el rol",
            },
            {
                "nombre": "solicitante_email",
                "requerida": True,
                "secreta": True,
                "descripcion": "Email de quien pide el rol (secreto)",
            },
            {"nombre": "rol", "requerida": True, "secreta": False, "descripcion": "Rol pedido, con su nombre legible"},
            {"nombre": "servicio", "requerida": True, "secreta": False, "descripcion": "Servicio que pide el rol"},
            {
                "nombre": "link_solicitudes",
                "requerida": True,
                "secreta": False,
                "descripcion": "Link a la página de solicitudes de identity",
            },
        ],
        "variantes": {
            "email": {
                "asunto": "Nueva solicitud de rol: {{ rol }}",
                "html": "<p>¡Hola!</p><p>{{ solicitante_nombre }} ({{ solicitante_email }}) pidió "
                'el rol <strong>{{ rol }}</strong> desde {{ servicio }}.</p><p><a href="{{ '
                'link_solicitudes }}" style="color:#7c5cff">Ver las solicitudes '
                "pendientes</a></p>",
                "texto": "¡Hola!\n"
                "\n"
                "{{ solicitante_nombre }} ({{ solicitante_email }}) pidió el rol {{ rol "
                "}} desde {{ servicio }}.\n"
                "\n"
                "Ver las solicitudes pendientes: {{ link_solicitudes }}\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "solicitud-rol-aprobada",
        "descripcion": "Aviso a quien pidió un rol de que se lo aprobaron.",
        "variables": [
            {
                "nombre": "rol",
                "requerida": True,
                "secreta": False,
                "descripcion": "Rol aprobado, con su nombre legible",
            },
            {"nombre": "link_login", "requerida": True, "secreta": False, "descripcion": "Link al login de identity"},
        ],
        "variantes": {
            "email": {
                "asunto": "Te aprobaron el rol de {{ rol }}",
                "html": "<p>¡Hola!</p><p>Aprobaron tu solicitud: ahora tenés el rol <strong>{{ rol "
                "}}</strong> en tiketeAR.</p><p>Para empezar a usarlo, volvé a iniciar "
                'sesión.</p><p><a href="{{ link_login }}" style="color:#7c5cff">Iniciar '
                "sesión</a></p>",
                "texto": "¡Hola!\n"
                "\n"
                "Aprobaron tu solicitud: ahora tenés el rol {{ rol }} en tiketeAR.\n"
                "\n"
                "Para empezar a usarlo, volvé a iniciar sesión: {{ link_login }}\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "solicitud-rol-rechazada",
        "descripcion": "Aviso a quien pidió un rol de que no se lo aprobaron.",
        "variables": [
            {"nombre": "rol", "requerida": True, "secreta": False, "descripcion": "Rol pedido, con su nombre legible"}
        ],
        "variantes": {
            "email": {
                "asunto": "Tu solicitud del rol de {{ rol }} no fue aprobada",
                "html": "<p>¡Hola!</p><p>Revisamos tu solicitud del rol <strong>{{ rol }}</strong> "
                "y no fue aprobada. Tu cuenta sigue funcionando como hasta ahora.</p><p>Si "
                "tenés dudas, hablá con un administrador de tiketeAR.</p>",
                "texto": "¡Hola!\n"
                "\n"
                "Revisamos tu solicitud del rol {{ rol }} y no fue aprobada. Tu cuenta "
                "sigue funcionando como hasta ahora.\n"
                "\n"
                "Si tenés dudas, hablá con un administrador de tiketeAR.\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "rol-actualizado",
        "descripcion": "Aviso de un rol que un admin asignó o quitó directamente.",
        "variables": [
            {"nombre": "accion", "requerida": True, "secreta": False, "descripcion": "asignado o revocado"},
            {"nombre": "rol", "requerida": True, "secreta": False, "descripcion": "Rol, con su nombre legible"},
        ],
        "variantes": {
            "email": {
                "asunto": '{% if accion == "asignado" %}Ahora tenés el rol de {{ rol }}{% else '
                "%}Ya no tenés el rol de {{ rol }}{% endif %}",
                "html": '<p>¡Hola!</p>{% if accion == "asignado" %}<p>Un administrador te asignó '
                "el rol <strong>{{ rol }}</strong> en tiketeAR. Para verlo reflejado, "
                "volvé a iniciar sesión.</p>{% else %}<p>Un administrador te quitó el rol "
                "<strong>{{ rol }}</strong> en tiketeAR: ya no vas a ver las páginas de "
                "ese rol.</p>{% endif %}<p>Si tenés dudas, hablá con un administrador de "
                "tiketeAR.</p>",
                "texto": "¡Hola!\n"
                "\n"
                '{% if accion == "asignado" %}Un administrador te asignó el rol {{ rol }} '
                "en tiketeAR. Para verlo reflejado, volvé a iniciar sesión.{% else %}Un "
                "administrador te quitó el rol {{ rol }} en tiketeAR: ya no vas a ver las "
                "páginas de ese rol.{% endif %}\n"
                "\n"
                "Si tenés dudas, hablá con un administrador de tiketeAR.\n"
                "\n"
                "tiketeAR",
            }
        },
    },
    {
        "nombre": "cuenta-estado",
        "descripcion": "Aviso de que un admin desactivó o reactivó la cuenta.",
        "variables": [
            {"nombre": "estado", "requerida": True, "secreta": False, "descripcion": "desactivada o reactivada"},
            {
                "nombre": "link_login",
                "requerida": True,
                "secreta": False,
                "descripcion": "Link al login de identity (solo se muestra al reactivar)",
            },
        ],
        "variantes": {
            "email": {
                "asunto": '{% if estado == "desactivada" %}Tu cuenta de tiketeAR fue desactivada{% '
                "else %}Tu cuenta de tiketeAR está activa de nuevo{% endif %}",
                "html": '<p>¡Hola!</p>{% if estado == "desactivada" %}<p>Un administrador '
                "desactivó tu cuenta de tiketeAR: no vas a poder iniciar sesión.</p><p>Si "
                "creés que es un error, hablá con un administrador de tiketeAR.</p>{% else "
                "%}<p>Un administrador reactivó tu cuenta de tiketeAR: ya podés volver a "
                'iniciar sesión.</p><p><a href="{{ link_login }}" '
                'style="color:#7c5cff">Iniciar sesión</a></p>{% endif %}',
                "texto": "¡Hola!\n"
                "\n"
                '{% if estado == "desactivada" %}Un administrador desactivó tu cuenta de '
                "tiketeAR: no vas a poder iniciar sesión.\n"
                "\n"
                "Si creés que es un error, hablá con un administrador de tiketeAR.{% else "
                "%}Un administrador reactivó tu cuenta de tiketeAR: ya podés volver a "
                "iniciar sesión.\n"
                "\n"
                "Iniciar sesión: {{ link_login }}{% endif %}\n"
                "\n"
                "tiketeAR",
            }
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
    """Inserta las plantillas de identity que falten (no pisa las existentes)."""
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
    """Downgrade schema: borra solo las plantillas de identity que nadie editó."""
    plantilla = _tabla()
    op.execute(
        plantilla.delete().where(
            plantilla.c.nombre.in_([p["nombre"] for p in PLANTILLAS_SISTEMA]),
            plantilla.c.sistema.is_(True),
            plantilla.c.version == 1,
        )
    )
