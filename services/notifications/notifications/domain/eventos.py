"""Eventos de dominio de otros servicios y las reglas que los convierten en notificaciones.

Cada mensaje de un stream trae el envoltorio estándar del proyecto en campos planos: `event_id`,
`event_type`, `version`, `occurred_at`, `request_id` y `data` (JSON). Una regla decide, para un
`(event_type, version)`, a quién se avisa, con qué plantilla y con qué parámetros, y devuelve una lista:
- vacía, si ese evento no lleva aviso (por ejemplo, un registro hecho por el sistema);
- `AvisoAGenerar` para un `user_id`;
- `AvisoAAdmins` para avisar a cada admin: los destinatarios los resuelve la aplicación con identity,
  porque las reglas no hacen I/O.

Sumar una notificación nueva es agregar una regla (y su plantilla). Cada regla declara qué usa de su
plantilla (`UsoDePlantilla`: nombre, canal y variables). Así, la modificación de una plantilla del sistema
puede verificar que no rompe ninguna regla.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from notifications.domain.canales import Canal
from notifications.domain.errores import EventoInvalido, VersionNoSoportada
from notifications.domain.plantillas import (
    BIENVENIDA,
    CONTRASENA_RESTABLECIDA,
    CORTESIA_EMITIDA,
    CUENTA_ESTADO,
    ROL_ACTUALIZADO,
    SOLICITUD_ROL_APROBADA,
    SOLICITUD_ROL_NUEVA,
    SOLICITUD_ROL_RECHAZADA,
)
from notifications.domain.roles import rol_legible


@dataclass(frozen=True)
class Envoltorio:
    event_id: str
    event_type: str
    version: int
    occurred_at: str
    request_id: str
    data: dict


def parsear_envoltorio(campos: Mapping[str, str]) -> Envoltorio:
    """Valida los campos del mensaje; lanza `EventoInvalido` con el motivo si no sirven."""
    faltan = [c for c in ("event_id", "event_type", "version", "data") if not (campos.get(c) or "").strip()]
    if faltan:
        raise EventoInvalido(f"faltan campos del envoltorio: {', '.join(faltan)}")
    try:
        version = int(campos["version"])
    except ValueError:
        raise EventoInvalido(f"version no es un entero: {campos['version']!r}") from None
    try:
        data = json.loads(campos["data"])
    except ValueError:
        raise EventoInvalido("data no es JSON válido") from None
    if not isinstance(data, dict):
        raise EventoInvalido("data no es un objeto JSON")
    return Envoltorio(
        event_id=campos["event_id"].strip(),
        event_type=campos["event_type"].strip(),
        version=version,
        occurred_at=campos.get("occurred_at") or "",
        request_id=campos.get("request_id") or "",
        data=data,
    )


@dataclass(frozen=True)
class AvisoAGenerar:
    user_id: str
    plantilla: str
    parametros: dict[str, str]
    canal: Canal = Canal.EMAIL


@dataclass(frozen=True)
class AvisoAAdmins:
    """Un aviso para cada admin activo. La aplicación suma a los parámetros `solicitante_nombre` y
    `solicitante_email`, el contacto de `solicitante_id` en identity."""

    plantilla: str
    parametros: dict[str, str]
    solicitante_id: str
    canal: Canal = Canal.EMAIL


Aviso = AvisoAGenerar | AvisoAAdmins


@dataclass(frozen=True)
class UsoDePlantilla:
    """Lo que una regla necesita de una plantilla: la variante de un canal y estas variables."""

    plantilla: str
    canal: Canal
    variables: frozenset[str]


@dataclass(frozen=True)
class ContextoReglas:
    """Datos del servicio que las reglas necesitan (por ejemplo, URLs de otras interfaces)."""

    identity_ui_url: str
    catalog_ui_url: str = "http://localhost:3002"

    def link_identity(self, ruta: str) -> str:
        return f"{self.identity_ui_url.rstrip('/')}{ruta}"


Regla = Callable[[Envoltorio, ContextoReglas], list[Aviso]]


def _texto(data: dict, campo: str) -> str:
    valor = data.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise EventoInvalido(f"falta {campo} en data")
    return valor.strip()


def formatear_inicio(iso: str) -> str:
    """`2026-12-01T21:00:00-03:00` → `01/12/2026 21:00`; si no es ISO 8601, lo deja como vino."""
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def _opcional(data: dict, campo: str) -> str | None:
    """El valor de un campo opcional: `None` si falta, es `null` o es un texto vacío."""
    valor = data.get(campo)
    return valor.strip() if isinstance(valor, str) and valor.strip() else None


def regla_cortesia_emitida(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    """`sales.cortesia.emitida` v1 → aviso `cortesia-emitida` al invitado, sin secretos."""
    data = evento.data
    _texto(data, "entrada_id")
    _texto(data, "evento_id")
    aviso = AvisoAGenerar(
        user_id=_texto(data, "user_id"),
        plantilla=CORTESIA_EMITIDA.nombre,
        parametros={
            "evento_nombre": _texto(data, "evento_nombre"),
            "inicio_evento": formatear_inicio(_texto(data, "inicio_evento")),
            "link_registro": contexto.link_identity("/completar-registro"),
        },
    )
    return [aviso]


# --- identity (streams `identity.usuario` e `identity.solicitud_rol`) ---
# `origen` y `solicitud_id` son campos aditivos de la versión 1: un evento anterior sin `origen` se toma como
# del sistema, y uno de rol sin `solicitud_id`, como un cambio directo de un admin.


def regla_usuario_registrado(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    """Bienvenida solo a quien se registra (`origen=registro`), no a las cuentas que crea el sistema."""
    data = evento.data
    user_id = _texto(data, "user_id")
    if _opcional(data, "origen") != "registro":
        return []
    return [
        AvisoAGenerar(
            user_id=user_id,
            plantilla=BIENVENIDA.nombre,
            parametros={
                "nombre": _texto(data, "nombre"),
                "link_eventos": f"{contexto.catalog_ui_url.rstrip('/')}/events",
            },
        )
    ]


def regla_contrasena_restablecida(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    return [
        AvisoAGenerar(
            user_id=_texto(evento.data, "user_id"),
            plantilla=CONTRASENA_RESTABLECIDA.nombre,
            parametros={"link_login": contexto.link_identity("/login")},
        )
    ]


def regla_solicitud_creada(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    """Un aviso a cada admin; quien pide no recibe nada por algo que acaba de hacer."""
    data = evento.data
    return [
        AvisoAAdmins(
            plantilla=SOLICITUD_ROL_NUEVA.nombre,
            parametros={
                "rol": rol_legible(_texto(data, "rol")),
                "servicio": _texto(data, "servicio"),
                "link_solicitudes": contexto.link_identity("/admin/solicitudes"),
            },
            solicitante_id=_texto(data, "user_id"),
        )
    ]


def regla_solicitud_aprobada(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    data = evento.data
    return [
        AvisoAGenerar(
            user_id=_texto(data, "user_id"),
            plantilla=SOLICITUD_ROL_APROBADA.nombre,
            parametros={"rol": rol_legible(_texto(data, "rol")), "link_login": contexto.link_identity("/login")},
        )
    ]


def regla_solicitud_rechazada(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    data = evento.data
    return [
        AvisoAGenerar(
            user_id=_texto(data, "user_id"),
            plantilla=SOLICITUD_ROL_RECHAZADA.nombre,
            parametros={"rol": rol_legible(_texto(data, "rol"))},
        )
    ]


def regla_solicitud_cancelada(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    """La cancela el servicio que la pidió: no se avisa a nadie (a propósito, por eso tiene regla)."""
    _texto(evento.data, "user_id")
    return []


def _rol_actualizado(evento: Envoltorio, accion: str) -> list[Aviso]:
    data = evento.data
    user_id = _texto(data, "user_id")
    rol = _texto(data, "rol")
    if _opcional(data, "solicitud_id") is not None:
        return []  # lo cubre el aviso de la solicitud aprobada
    if accion == "revocado" and rol == "customer":
        return []  # consecuencia automática de recibir un rol excluyente
    return [
        AvisoAGenerar(
            user_id=user_id,
            plantilla=ROL_ACTUALIZADO.nombre,
            parametros={"accion": accion, "rol": rol_legible(rol)},
        )
    ]


def regla_rol_asignado(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    return _rol_actualizado(evento, "asignado")


def regla_rol_revocado(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    return _rol_actualizado(evento, "revocado")


def _cuenta_estado(evento: Envoltorio, contexto: ContextoReglas, estado: str) -> list[Aviso]:
    return [
        AvisoAGenerar(
            user_id=_texto(evento.data, "user_id"),
            plantilla=CUENTA_ESTADO.nombre,
            parametros={"estado": estado, "link_login": contexto.link_identity("/login")},
        )
    ]


def regla_usuario_desactivado(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    return _cuenta_estado(evento, contexto, "desactivada")


def regla_usuario_reactivado(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso]:
    return _cuenta_estado(evento, contexto, "reactivada")


# (event_type, version) → regla; los tipos de evento de cada stream; y lo que cada regla usa de su plantilla.
REGLAS: dict[tuple[str, int], Regla] = {
    ("sales.cortesia.emitida", 1): regla_cortesia_emitida,
    ("UsuarioRegistrado", 1): regla_usuario_registrado,
    ("ContrasenaRestablecida", 1): regla_contrasena_restablecida,
    ("RolAsignado", 1): regla_rol_asignado,
    ("RolRevocado", 1): regla_rol_revocado,
    ("UsuarioDesactivado", 1): regla_usuario_desactivado,
    ("UsuarioReactivado", 1): regla_usuario_reactivado,
    ("SolicitudRolCreada", 1): regla_solicitud_creada,
    ("SolicitudRolAprobada", 1): regla_solicitud_aprobada,
    ("SolicitudRolRechazada", 1): regla_solicitud_rechazada,
    ("SolicitudRolCancelada", 1): regla_solicitud_cancelada,
}
STREAMS: dict[str, frozenset[str]] = {
    "sales.cortesia": frozenset({"sales.cortesia.emitida"}),
    "identity.usuario": frozenset(
        {
            "UsuarioRegistrado",
            "ContrasenaRestablecida",
            "RolAsignado",
            "RolRevocado",
            "UsuarioDesactivado",
            "UsuarioReactivado",
        }
    ),
    "identity.solicitud_rol": frozenset(
        {"SolicitudRolCreada", "SolicitudRolAprobada", "SolicitudRolRechazada", "SolicitudRolCancelada"}
    ),
}
# Streams cuyo productor llega en la Etapa III: no se crean ni se leen hasta entonces (ADR-0004).
STREAMS_ETAPA_III: frozenset[str] = frozenset({"sales.cortesia"})


def _uso(plantilla: str, *variables: str) -> UsoDePlantilla:
    return UsoDePlantilla(plantilla, Canal.EMAIL, frozenset(variables))


USOS: tuple[UsoDePlantilla, ...] = (
    _uso(CORTESIA_EMITIDA.nombre, "evento_nombre", "inicio_evento", "link_registro"),
    _uso(BIENVENIDA.nombre, "nombre", "link_eventos"),
    _uso(CONTRASENA_RESTABLECIDA.nombre, "link_login"),
    _uso(SOLICITUD_ROL_NUEVA.nombre, "solicitante_nombre", "solicitante_email", "rol", "servicio", "link_solicitudes"),
    _uso(SOLICITUD_ROL_APROBADA.nombre, "rol", "link_login"),
    _uso(SOLICITUD_ROL_RECHAZADA.nombre, "rol"),
    _uso(ROL_ACTUALIZADO.nombre, "accion", "rol"),
    _uso(CUENTA_ESTADO.nombre, "estado", "link_login"),
)


def usos_de(plantilla: str) -> list[UsoDePlantilla]:
    return [u for u in USOS if u.plantilla == plantilla]


def streams_con_regla(*, incluir_etapa_iii: bool = False) -> list[str]:
    """Los streams que el consumidor lee: los que tienen regla, sin los de la Etapa III salvo que se pidan."""
    return sorted(s for s in STREAMS if incluir_etapa_iii or s not in STREAMS_ETAPA_III)


def aplicar_regla(evento: Envoltorio, contexto: ContextoReglas) -> list[Aviso] | None:
    """Los avisos a generar (lista vacía si el evento no lleva aviso), o `None` si el tipo no tiene regla.

    Lanza `VersionNoSoportada` si el tipo tiene regla pero no para esta versión, y `EventoInvalido`
    si los datos no alcanzan."""
    regla = REGLAS.get((evento.event_type, evento.version))
    if regla is not None:
        return regla(evento, contexto)
    if any(tipo == evento.event_type for tipo, _ in REGLAS):
        raise VersionNoSoportada(f"{evento.event_type} versión {evento.version} no soportada")
    return None
