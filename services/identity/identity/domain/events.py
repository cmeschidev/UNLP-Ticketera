"""Eventos de dominio de `Usuario`. Sus datos nunca incluyen el email ni credenciales."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

USUARIO_REGISTRADO = "UsuarioRegistrado"
ROL_ASIGNADO = "RolAsignado"
ROL_REVOCADO = "RolRevocado"
USUARIO_DESACTIVADO = "UsuarioDesactivado"
USUARIO_REACTIVADO = "UsuarioReactivado"
CONTRASENA_RESTABLECIDA = "ContrasenaRestablecida"

ORIGEN_REGISTRO = "registro"  # la cuenta la crea la persona
ORIGEN_SISTEMA = "sistema"  # la crea identity al arrancar (admin inicial y usuarios demo)


@dataclass(frozen=True)
class EventoDominio:
    event_type: str
    occurred_at: datetime
    data: dict[str, Any]
    version: int = 1
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))


def usuario_registrado(
    user_id: str, nombre: str, roles: Iterable[str], ahora: datetime, origen: str = ORIGEN_REGISTRO
) -> EventoDominio:
    datos = {"user_id": user_id, "nombre": nombre, "roles": sorted(roles), "origen": origen}
    return EventoDominio(USUARIO_REGISTRADO, ahora, datos)


def _con_solicitud(datos: dict[str, Any], solicitud_id: str | None) -> dict[str, Any]:
    """`solicitud_id` va solo cuando el cambio de rol cierra una solicitud (campo aditivo de la v1)."""
    return datos if solicitud_id is None else {**datos, "solicitud_id": solicitud_id}


def rol_asignado(user_id: str, rol: str, por: str, ahora: datetime, solicitud_id: str | None = None) -> EventoDominio:
    datos = _con_solicitud({"user_id": user_id, "rol": rol, "asignado_por": por}, solicitud_id)
    return EventoDominio(ROL_ASIGNADO, ahora, datos)


def rol_revocado(user_id: str, rol: str, por: str, ahora: datetime, solicitud_id: str | None = None) -> EventoDominio:
    datos = _con_solicitud({"user_id": user_id, "rol": rol, "revocado_por": por}, solicitud_id)
    return EventoDominio(ROL_REVOCADO, ahora, datos)


def usuario_desactivado(user_id: str, por: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(USUARIO_DESACTIVADO, ahora, {"user_id": user_id, "desactivado_por": por})


def usuario_reactivado(user_id: str, por: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(USUARIO_REACTIVADO, ahora, {"user_id": user_id, "reactivado_por": por})


def contrasena_restablecida(user_id: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(CONTRASENA_RESTABLECIDA, ahora, {"user_id": user_id})
