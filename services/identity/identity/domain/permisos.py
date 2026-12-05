"""Quién puede administrar qué rol en qué cuenta. Regla única para los casos de uso y las páginas.

- `admin` administra todos los roles.
- `identity:admin` administra roles comunes (los que no son `admin` ni terminan en `:admin`), salvo
  en cuentas ajenas que tienen `admin` o `identity:admin`.

`<servicio>:admin` queda solo para `admin`: si un `identity:admin` pudiera asignarlo, llegaría a
administrar otro servicio con una segunda cuenta.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

from identity.domain.values import ADMIN

IDENTITY_ADMIN = "identity:admin"
SUFIJO_ADMIN = ":admin"
ADMINISTRADORES = (ADMIN, IDENTITY_ADMIN)  # quienes entran a la administración de identity


@dataclass(frozen=True)
class Actor:
    """Quien hace la operación, con los roles de su token."""

    id: str
    roles: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def de(cls, id: str, roles: Iterable[str]) -> "Actor":
        return cls(id, frozenset(roles))

    @property
    def es_admin(self) -> bool:
        return ADMIN in self.roles


def es_rol_de_administracion(rol: str) -> bool:
    return rol == ADMIN or rol.endswith(SUFIJO_ADMIN)


def puede_administrar_rol(actor: Actor, rol: str, cuenta_id: str, cuenta_roles: Iterable[str]) -> bool:
    if actor.es_admin:
        return True
    if IDENTITY_ADMIN not in actor.roles or es_rol_de_administracion(rol):
        return False
    return cuenta_id == actor.id or not set(cuenta_roles) & set(ADMINISTRADORES)
