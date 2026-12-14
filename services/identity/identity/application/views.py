"""Datos que devuelven los casos de uso (sin hash de contraseña)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from identity.application.ports import AccessToken
from identity.domain.usuario import Usuario


@dataclass(frozen=True)
class UsuarioView:
    id: str
    email: str
    nombre: str
    roles: list[str]
    activo: bool
    creado_en: datetime

    @classmethod
    def de(cls, usuario: Usuario) -> "UsuarioView":
        return cls(
            id=usuario.id,
            email=usuario.email.valor,
            nombre=usuario.nombre,
            roles=sorted(usuario.roles),
            activo=usuario.activo,
            creado_en=usuario.creado_en,
        )


@dataclass(frozen=True)
class Pagina:
    items: Sequence[UsuarioView]
    page: int
    size: int
    total: int


@dataclass(frozen=True)
class SesionEmitida:
    """Resultado de un login o una renovación. `refresh` es `None` si no se rotó (gracia)."""

    usuario_id: str
    access: AccessToken
    refresh: str | None
    roles: frozenset[str]

    def __repr__(self) -> str:
        return f"SesionEmitida(usuario_id={self.usuario_id!r}, rota_refresh={self.refresh is not None})"


@dataclass(frozen=True)
class ContactoView:
    """Lo que un servicio necesita para escribirle a una persona."""

    user_id: str
    email: str
    nombre: str
    registro_pendiente: bool = False  # true solo para los usuarios provisionales (Etapa III)

    @classmethod
    def de(cls, usuario: Usuario) -> "ContactoView":
        return cls(user_id=usuario.id, email=usuario.email.valor, nombre=usuario.nombre)
