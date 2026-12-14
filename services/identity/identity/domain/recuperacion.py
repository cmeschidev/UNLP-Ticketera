"""Token de recuperación de contraseña: un solo uso, 30 minutos y uno vigente por cuenta.

El valor viaja solo en el link del mail; la base guarda su hash. Un token nuevo reemplaza al
anterior de la misma cuenta, así el link viejo deja de servir.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from identity.domain.sesion import generar_refresh, hash_refresh

VIGENCIA = timedelta(minutes=30)


def hash_token(valor: str) -> str:
    return hash_refresh(valor)


@dataclass(frozen=True)
class TokenRecuperacion:
    usuario_id: str
    token_hash: str
    creado_en: datetime
    vence_en: datetime
    usado_en: datetime | None = None

    def __repr__(self) -> str:  # el hash no va a logs ni tracebacks
        return f"TokenRecuperacion(usuario_id={self.usuario_id!r}, vence_en={self.vence_en.isoformat()})"

    @classmethod
    def emitir(cls, usuario_id: str, *, ahora: datetime) -> tuple["TokenRecuperacion", str]:
        """El token y su valor en claro, que solo va en el link."""
        valor, token_hash = generar_refresh()
        return cls(usuario_id, token_hash, ahora, ahora + VIGENCIA), valor

    def vigente(self, ahora: datetime) -> bool:
        return self.usado_en is None and ahora < self.vence_en
