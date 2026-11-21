"""Usuario autenticado a partir de un access token."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class TokenSource(StrEnum):
    """De dónde salió el access token del request."""

    HEADER = "header"
    COOKIE = "cookie"


@dataclass(frozen=True)
class Principal:
    user_id: str
    roles: frozenset[str]
    jti: str
    source: TokenSource

    def has_any_role(self, roles: Iterable[str]) -> bool:
        """`True` si tiene al menos uno de `roles` (comparación exacta de strings)."""
        return not self.roles.isdisjoint(roles)
