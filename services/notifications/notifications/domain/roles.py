"""Nombres legibles de los roles de identity, para los avisos. Un rol que no está en la tabla se muestra tal cual."""

ROLES_LEGIBLES: dict[str, str] = {
    "admin": "administrador",
    "event_owner": "organizador de eventos",
    "customer": "cliente",
    "identity:admin": "administrador de usuarios",
}


def rol_legible(rol: str) -> str:
    return ROLES_LEGIBLES.get(rol, rol)
