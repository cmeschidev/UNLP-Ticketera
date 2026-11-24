"""Usuario autenticado a partir de un access token."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class TokenSource(StrEnum):
    """De dónde salió el access token del request."""

    HEADER = "header"
    COOKIE = "cookie"


class PrincipalKind(StrEnum):
    """Tipo de token, según su claim `token_use` (sin claim es un token de usuario)."""

    USUARIO = "usuario"
    SERVICIO = "servicio"


@dataclass(frozen=True)
class Principal:
    """Quien hace el request. Con un token de servicio, `user_id` es `svc:<client_id>`."""

    user_id: str
    roles: frozenset[str]
    jti: str
    source: TokenSource
    kind: PrincipalKind = PrincipalKind.USUARIO
    email: str = ""  # claim opcional `email` del token de usuario; vacío si no viene o no es texto

    @property
    def is_service(self) -> bool:
        return self.kind is PrincipalKind.SERVICIO

    def has_any_role(self, roles: Iterable[str]) -> bool:
        """`True` si tiene al menos uno de `roles` (comparación exacta de strings)."""
        return not self.roles.isdisjoint(roles)
