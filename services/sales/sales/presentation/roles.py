"""Quién puede comprar en sales.

Compra quien tiene `customer` y no tiene `admin` ni `event_owner`: el administrador
(`.scratch/admin-sin-customer/`, D1) y el organizador (`.scratch/navegacion/`) no reservan ni pagan,
aunque su token todavía traiga `customer`. Lo usan la API (reservar y pagar) y las páginas.
"""

from collections.abc import Iterable

from fastapi import Depends, HTTPException, status

from ticketera_auth import Principal, require_roles
from ticketera_logging import get_logger

log = get_logger(__name__)


ROLES_QUE_NO_COMPRAN = frozenset({"admin", "event_owner"})
MENSAJE_NO_COMPRA = "Tu usuario no puede comprar entradas"


def puede_comprar(roles: Iterable[str]) -> bool:
    roles = set(roles)
    return "customer" in roles and not roles & ROLES_QUE_NO_COMPRAN


async def require_comprador(principal: Principal = Depends(require_roles("customer"))) -> Principal:
    """Como `require_roles("customer")` (401 anónimo, 403 servicio o sin `customer`), y además 403
    si el usuario es `admin` o `event_owner`."""
    if not puede_comprar(principal.roles):
        log.warning("auth_no_compra", roles=sorted(set(principal.roles) & ROLES_QUE_NO_COMPRAN))
        raise HTTPException(status.HTTP_403_FORBIDDEN, MENSAJE_NO_COMPRA)
    return principal
