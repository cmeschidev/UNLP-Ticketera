"""Dueño de una reserva y token del comprador invitado (design D1 y D2 de etapa2-sales-reserva-invitado).

- `Dueño`: exactamente uno de `usuario_id` (sesión de identity) o `invitado_id` (la fila del token de
  invitado, nunca el token). Su `clave` separa a los dueños en los locks y en la idempotencia.
- `TokenInvitado`: el token tal como se guarda (solo su hash) y su vigencia.
- `emitir_token`: un token aleatorio nuevo (`secrets.token_urlsafe(32)`, 256 bits) y su fila.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Dueño:
    usuario_id: uuid.UUID | None = None
    invitado_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if (self.usuario_id is None) == (self.invitado_id is None):
            raise ValueError("una reserva tiene exactamente un dueño: un usuario o un invitado")

    @classmethod
    def de_usuario(cls, usuario_id: uuid.UUID) -> "Dueño":
        return cls(usuario_id=usuario_id)

    @classmethod
    def de_invitado(cls, invitado_id: uuid.UUID) -> "Dueño":
        return cls(invitado_id=invitado_id)

    @property
    def es_invitado(self) -> bool:
        return self.invitado_id is not None

    @property
    def clave(self) -> str:
        """`u:<usuario_id>` o `i:<invitado_id>`: un usuario y un invitado no comparten locks ni claves."""
        return f"i:{self.invitado_id}" if self.es_invitado else f"u:{self.usuario_id}"


def hash_token(token: str) -> str:
    """SHA-256 en hex. Con 256 bits de entropía no hace falta un hash lento ni sal."""
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class TokenInvitado:
    id: uuid.UUID
    hash: str
    creado_en: datetime
    vence_en: datetime

    def vigente(self, ahora: datetime) -> bool:
        return ahora < self.vence_en

    def recien_emitido(self, ahora: datetime, margen: timedelta) -> bool:
        """Emitido hace menos de `margen`: la entrega a la página solo acepta tokens nuevos (design D4)."""
        return self.vigente(ahora) and self.creado_en <= ahora < self.creado_en + margen


@dataclass(frozen=True)
class TokenEmitido:
    """El token en claro (solo para devolverlo al navegador) y la fila que se guarda."""

    token: str
    fila: TokenInvitado

    def __repr__(self) -> str:  # el token nunca va a un log
        return f"TokenEmitido(fila={self.fila.id})"


def emitir_token(ahora: datetime, vigencia: timedelta) -> TokenEmitido:
    token = secrets.token_urlsafe(32)
    return TokenEmitido(token, TokenInvitado(uuid.uuid4(), hash_token(token), ahora, ahora + vigencia))
