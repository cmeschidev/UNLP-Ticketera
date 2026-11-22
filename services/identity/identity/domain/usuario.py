"""Agregado `Usuario`.

Cada operación valida sus reglas y devuelve el evento de dominio solo si hay un cambio (`None`
si el estado ya era el pedido). La persistencia aplica el cambio de forma condicional y registra
el evento solo si cambió una fila, así la idempotencia también vale con requests concurrentes.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from identity.domain import events
from identity.domain.errors import DatoInvalido, OperacionNoPermitida
from identity.domain.events import EventoDominio
from identity.domain.values import ADMIN, CUSTOMER, Email, Rol

NOMBRE_MAX = 100


def validar_nombre(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not 1 <= len(nombre) <= NOMBRE_MAX:
        raise DatoInvalido("nombre", f"El nombre debe tener entre 1 y {NOMBRE_MAX} caracteres")
    return nombre


@dataclass
class Usuario:
    id: str
    email: Email
    nombre: str
    password_hash: str
    roles: set[str] = field(default_factory=set)
    activo: bool = True
    creado_en: datetime | None = None
    version: int = 0

    @classmethod
    def registrar(
        cls,
        *,
        email: Email,
        nombre: str,
        password_hash: str,
        ahora: datetime,
        roles: Iterable[str] = (CUSTOMER,),
        id: str | None = None,
    ) -> tuple["Usuario", EventoDominio]:
        usuario = cls(
            id=id or str(uuid.uuid4()),
            email=email,
            nombre=validar_nombre(nombre),
            password_hash=password_hash,
            roles={Rol.crear(r).valor for r in roles},
            activo=True,
            creado_en=ahora,
        )
        return usuario, events.usuario_registrado(usuario.id, usuario.nombre, usuario.roles, ahora)

    def tiene_rol(self, rol: str) -> bool:
        return rol in self.roles

    def asignar_rol(self, rol: Rol, *, por: str, ahora: datetime) -> EventoDominio | None:
        if rol.valor in self.roles:
            return None
        self.roles.add(rol.valor)
        return events.rol_asignado(self.id, rol.valor, por, ahora)

    def revocar_rol(self, rol: Rol, *, por: str, ahora: datetime) -> EventoDominio | None:
        if rol.valor == ADMIN and por == self.id:
            raise OperacionNoPermitida("Un admin no puede quitarse a sí mismo el rol admin")
        if rol.valor not in self.roles:
            return None
        self.roles.discard(rol.valor)
        return events.rol_revocado(self.id, rol.valor, por, ahora)

    def desactivar(self, *, por: str, ahora: datetime) -> EventoDominio | None:
        if por == self.id:
            raise OperacionNoPermitida("Un admin no puede desactivar su propia cuenta")
        if not self.activo:
            return None
        self.activo = False
        return events.usuario_desactivado(self.id, por, ahora)

    def reactivar(self, *, por: str, ahora: datetime) -> EventoDominio | None:
        if self.activo:
            return None
        self.activo = True
        return events.usuario_reactivado(self.id, por, ahora)
