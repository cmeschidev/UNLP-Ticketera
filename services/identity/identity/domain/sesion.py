"""Agregado `SesionRefresh`: una familia de refresh tokens, creada en cada login.

El valor del refresh token es opaco (256 bits aleatorios) y solo se guarda su `sha256`.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


def hash_refresh(valor: str) -> str:
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()


def generar_refresh() -> tuple[str, str]:
    """Devuelve `(valor, hash)` de un refresh token nuevo."""
    valor = secrets.token_urlsafe(32)
    return valor, hash_refresh(valor)


@dataclass
class RefreshToken:
    id: str
    sesion_id: str
    token_hash: str
    emitido_en: datetime
    vence_en: datetime
    rotado_en: datetime | None = None
    reemplazado_por: str | None = None

    def __repr__(self) -> str:  # el hash tampoco se muestra en logs ni tracebacks
        return f"RefreshToken(id={self.id!r}, sesion_id={self.sesion_id!r})"


class TipoRenovacion(StrEnum):
    ROTADA = "rotada"  # se emitió un refresh nuevo
    GRACIA = "gracia"  # rotado hace menos que la gracia: solo un access nuevo
    REUSO = "reuso"  # rotado fuera de la gracia: la familia quedó revocada
    RECHAZADA = "rechazada"  # vencido o sesión revocada


@dataclass(frozen=True)
class Renovacion:
    tipo: TipoRenovacion
    nuevo_token: RefreshToken | None = None
    valor: str | None = None
    motivo: str | None = None

    @property
    def emite_access(self) -> bool:
        return self.tipo in (TipoRenovacion.ROTADA, TipoRenovacion.GRACIA)


@dataclass
class SesionRefresh:
    id: str
    usuario_id: str
    creada_en: datetime
    revocada_en: datetime | None = None

    @classmethod
    def iniciar(cls, usuario_id: str, *, ahora: datetime, ttl: timedelta) -> tuple["SesionRefresh", RefreshToken, str]:
        sesion = cls(id=str(uuid.uuid4()), usuario_id=usuario_id, creada_en=ahora)
        token, valor = sesion._nuevo_token(ahora, ttl)
        return sesion, token, valor

    @property
    def revocada(self) -> bool:
        return self.revocada_en is not None

    def _nuevo_token(self, ahora: datetime, ttl: timedelta) -> tuple[RefreshToken, str]:
        valor, token_hash = generar_refresh()
        token = RefreshToken(
            id=str(uuid.uuid4()), sesion_id=self.id, token_hash=token_hash, emitido_en=ahora, vence_en=ahora + ttl
        )
        return token, valor

    def renovar(self, token: RefreshToken, *, ahora: datetime, ttl: timedelta, gracia: timedelta) -> Renovacion:
        """Decide qué hacer con un refresh token presentado (de esta sesión)."""
        if token.sesion_id != self.id:
            raise ValueError("El token no pertenece a esta sesión")
        if self.revocada:
            return Renovacion(TipoRenovacion.RECHAZADA, motivo="revocada")
        if ahora >= token.vence_en:
            return Renovacion(TipoRenovacion.RECHAZADA, motivo="vencido")
        if token.rotado_en is None:
            nuevo, valor = self._nuevo_token(ahora, ttl)
            token.rotado_en = ahora
            token.reemplazado_por = nuevo.id
            return Renovacion(TipoRenovacion.ROTADA, nuevo_token=nuevo, valor=valor)
        if ahora - token.rotado_en <= gracia:
            return Renovacion(TipoRenovacion.GRACIA)
        self.revocar(ahora)
        return Renovacion(TipoRenovacion.REUSO, motivo="reuso")

    def revocar(self, ahora: datetime) -> bool:
        """Revoca la familia. Devuelve `False` si ya estaba revocada."""
        if self.revocada:
            return False
        self.revocada_en = ahora
        return True
