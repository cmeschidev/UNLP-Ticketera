"""Autorización pura de la gestión de eventos de `catalog`.

Toda decisión se toma desde el `Principal` autenticado: nunca desde parámetros del request.
`owner_id=None` (alcance global) solo se produce para un usuario con el rol `admin`; el
repositorio sigue aplicando únicamente el filtro que recibe.
"""

from __future__ import annotations

from catalog.application.errors import SinPermiso
from ticketera_auth import Principal

ROL_ADMIN = "admin"
ROL_EVENT_OWNER = "event_owner"


def es_admin(principal: Principal) -> bool:
    """Rol global de administración, rechazando explícitamente tokens de servicio."""
    return principal is not None and not principal.is_service and ROL_ADMIN in principal.roles


def es_event_owner(principal: Principal) -> bool:
    """Rol de organizador, rechazando explícitamente tokens de servicio."""
    return principal is not None and not principal.is_service and ROL_EVENT_OWNER in principal.roles


def _exigir_usuario(principal: Principal) -> None:
    if (
        principal is None
        or principal.is_service
        or not isinstance(principal.user_id, str)
        or not principal.user_id.strip()
    ):
        raise SinPermiso()


def exigir_event_owner(principal: Principal) -> None:
    """Alta y listado propio: se exige `event_owner`, incluso para un admin sin ese rol."""
    _exigir_usuario(principal)
    if not es_event_owner(principal):
        raise SinPermiso()


def exigir_gestion(principal: Principal) -> None:
    """Detalle, edición y publicación: `admin` global o `event_owner`."""
    _exigir_usuario(principal)
    if not (es_admin(principal) or es_event_owner(principal)):
        raise SinPermiso()


def alcance_para_gestion(principal: Principal) -> str | None:
    """Devuelve `None` solo para admin; en cualquier otro caso el id del propio usuario."""
    exigir_gestion(principal)
    return None if es_admin(principal) else principal.user_id


def owner_id_para_alta(principal: Principal) -> str:
    """El propietario de un borrador nuevo es siempre el `sub` del token verificado."""
    exigir_event_owner(principal)
    return principal.user_id


def owner_id_para_listado(principal: Principal) -> str:
    """`Mis eventos` nunca es global, ni siquiera para un admin que también sea owner."""
    exigir_event_owner(principal)
    return principal.user_id
