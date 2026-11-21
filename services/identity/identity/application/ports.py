"""Puertos que la aplicación necesita de la infraestructura."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool:
        """`True` si coincide. Nunca lanza por una contraseña incorrecta."""
        ...


@dataclass(frozen=True)
class AccessToken:
    token: str
    expires_in: int

    def __repr__(self) -> str:
        return f"AccessToken(expires_in={self.expires_in})"


class TokenIssuer(Protocol):
    def emitir(self, usuario_id: str, roles: set[str] | frozenset[str]) -> AccessToken: ...


class LimitadorNoDisponible(Exception):
    """El almacenamiento del rate limit no responde (el login sigue: fail-open)."""


class RateLimiter(Protocol):
    def registrar_intento(self, ip: str, email: str) -> int | None:
        """Cuenta un intento de login. Devuelve los segundos de espera si se superó un límite.

        Lanza `LimitadorNoDisponible` si no puede consultar el almacenamiento.
        """
        ...

    def registrar_fallo(self, email: str) -> None:
        """Cuenta un login fallido para el email. Puede lanzar `LimitadorNoDisponible`."""
        ...


class Clock(Protocol):
    def ahora(self) -> datetime: ...
