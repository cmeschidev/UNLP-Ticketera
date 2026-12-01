"""Quién puede comprar en sales (spec `.scratch/admin-sin-customer/`, decisión D1).

Compra quien tiene `customer` y no tiene `admin`: un admin no reserva ni paga, aunque su token
todavía traiga `customer`. Lo usan la API (reservar y pagar) y las páginas.
"""

from collections.abc import Iterable

from fastapi import Depends, HTTPException, status

from ticketera_auth import Principal, require_roles
from ticketera_logging import get_logger

log = get_logger(__name__)


def puede_comprar(roles: Iterable[str]) -> bool:
    roles = set(roles)
    return "customer" in roles and "admin" not in roles


async def require_comprador(principal: Principal = Depends(require_roles("customer"))) -> Principal:
    """Como `require_roles("customer")` (401 anónimo, 403 servicio o sin `customer`), y además 403
    si el usuario es `admin`."""
    if not puede_comprar(principal.roles):
        log.warning("auth_admin_no_compra")
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Un administrador no puede comprar entradas")
    return principal
