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


@dataclass(frozen=True)
class EventoDominio:
    event_type: str
    occurred_at: datetime
    data: dict[str, Any]
    version: int = 1
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))


def usuario_registrado(user_id: str, nombre: str, roles: Iterable[str], ahora: datetime) -> EventoDominio:
    return EventoDominio(USUARIO_REGISTRADO, ahora, {"user_id": user_id, "nombre": nombre, "roles": sorted(roles)})


def rol_asignado(user_id: str, rol: str, por: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(ROL_ASIGNADO, ahora, {"user_id": user_id, "rol": rol, "asignado_por": por})


def rol_revocado(user_id: str, rol: str, por: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(ROL_REVOCADO, ahora, {"user_id": user_id, "rol": rol, "revocado_por": por})


def usuario_desactivado(user_id: str, por: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(USUARIO_DESACTIVADO, ahora, {"user_id": user_id, "desactivado_por": por})


def usuario_reactivado(user_id: str, por: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(USUARIO_REACTIVADO, ahora, {"user_id": user_id, "reactivado_por": por})
