"""Agregado `ClienteDeServicio`: un microservicio que se identifica ante otros con client credentials.

No es un usuario: no hace login, no tiene sesiones y solo puede tener roles con prefijo de
servicio (`<servicio>:<rol>`), nunca roles de negocio.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from identity.domain.errors import DatoInvalido, RolInvalido
from identity.domain.values import ROLES_NEGOCIO, Rol

CLIENT_ID = re.compile(r"^[a-z0-9-]+$")
CLIENT_ID_MAX = 64
SUB_PREFIX = "svc:"


def validar_client_id(raw: str) -> str:
    if not isinstance(raw, str) or len(raw) > CLIENT_ID_MAX or not CLIENT_ID.fullmatch(raw):
        raise DatoInvalido("client_id", "El client_id debe tener solo minúsculas, dígitos y guiones (máximo 64)")
    return raw


def roles_de_servicio(raw: Iterable[str]) -> frozenset[str]:
    """Valida que cada rol sea `<servicio>:<rol>`; un rol de negocio se rechaza."""
    roles = set()
    for r in raw:
        if r in ROLES_NEGOCIO:
            raise RolInvalido(f"Un cliente de servicio no puede tener el rol de negocio {r!r}")
        rol = Rol.crear(r)
        roles.add(rol.valor)
    return frozenset(roles)


@dataclass
class ClienteDeServicio:
    client_id: str
    secret_hash: str
    roles: frozenset[str] = field(default_factory=frozenset)
    activo: bool = True
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None

    @classmethod
    def crear(cls, *, client_id: str, secret_hash: str, roles: Iterable[str], ahora: datetime) -> "ClienteDeServicio":
        return cls(
            client_id=validar_client_id(client_id),
            secret_hash=secret_hash,
            roles=roles_de_servicio(roles),
            activo=True,
            creado_en=ahora,
            actualizado_en=ahora,
        )

    @property
    def sub(self) -> str:
        """`sub` de sus tokens: el prefijo evita que coincida con el id (UUID) de un usuario."""
        return SUB_PREFIX + self.client_id

    def reconfigurar(self, *, roles: Iterable[str], secret_hash: str | None, ahora: datetime) -> bool:
        """Aplica la configuración vigente. `secret_hash` es `None` si el secreto no cambió.

        Devuelve si cambió algo (roles, secreto o reactivación).
        """
        nuevos = roles_de_servicio(roles)
        cambio = nuevos != self.roles or secret_hash is not None or not self.activo
        self.roles = nuevos
        if secret_hash is not None:
            self.secret_hash = secret_hash
        self.activo = True
        if cambio:
            self.actualizado_en = ahora
        return cambio

    def desactivar(self, *, ahora: datetime) -> bool:
        if not self.activo:
            return False
        self.activo = False
        self.actualizado_en = ahora
        return True
