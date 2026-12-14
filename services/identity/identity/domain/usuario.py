"""Agregado `Usuario`.

Cada operación valida sus reglas y devuelve el evento de dominio solo si hay un cambio (`None`
si el estado ya era el pedido). Asignar y revocar roles devuelven la lista de cambios de roles, que
incluye el `customer` que se quita o se devuelve por la exclusión de roles de negocio. La persistencia
aplica cada cambio de forma condicional y registra su evento solo si cambió una fila, así la
idempotencia también vale con requests concurrentes.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from identity.domain import events
from identity.domain.errors import DatoInvalido, OperacionNoPermitida
from identity.domain.events import EventoDominio
from identity.domain.values import ADMIN, CUSTOMER, EVENT_OWNER, ROLES_NEGOCIO, Email, Rol

NOMBRE_MAX = 100
# `customer` no se combina con estos roles: una cuenta es cliente, o administra u organiza.
ROLES_EXCLUYENTES = frozenset({ADMIN, EVENT_OWNER})
MENSAJE_CUSTOMER_EXCLUIDO = "Una cuenta con admin o event_owner no puede tener customer"
MENSAJE_CUSTOMER_OBLIGATORIO = "customer solo se quita al asignar admin o event_owner"


class RolIncompatible(OperacionNoPermitida):
    """Se pidió `customer` para una cuenta con `admin` o `event_owner`."""

    def __init__(self) -> None:
        super().__init__(MENSAJE_CUSTOMER_EXCLUIDO)


class CustomerObligatorio(OperacionNoPermitida):
    """Se pidió quitar `customer` a una cuenta que no tiene otro rol de negocio: quedaría sin ninguno."""

    def __init__(self) -> None:
        super().__init__(MENSAJE_CUSTOMER_OBLIGATORIO)


@dataclass(frozen=True)
class CambioRol:
    """Un rol que se agrega o se quita, con su evento."""

    rol: str
    agregado: bool
    evento: EventoDominio


def validar_roles(roles: set[str]) -> None:
    if CUSTOMER in roles and roles & ROLES_EXCLUYENTES:
        raise RolIncompatible()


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
        origen: str = events.ORIGEN_REGISTRO,
    ) -> tuple["Usuario", EventoDominio]:
        validar_roles({Rol.crear(r).valor for r in roles})
        usuario = cls(
            id=id or str(uuid.uuid4()),
            email=email,
            nombre=validar_nombre(nombre),
            password_hash=password_hash,
            roles={Rol.crear(r).valor for r in roles},
            activo=True,
            creado_en=ahora,
        )
        return usuario, events.usuario_registrado(usuario.id, usuario.nombre, usuario.roles, ahora, origen)

    def tiene_rol(self, rol: str) -> bool:
        return rol in self.roles

    def _agregar(self, rol: str, por: str, ahora: datetime, solicitud_id: str | None = None) -> CambioRol:
        self.roles.add(rol)
        return CambioRol(rol, True, events.rol_asignado(self.id, rol, por, ahora, solicitud_id))

    def _quitar(self, rol: str, por: str, ahora: datetime, solicitud_id: str | None = None) -> CambioRol:
        self.roles.discard(rol)
        return CambioRol(rol, False, events.rol_revocado(self.id, rol, por, ahora, solicitud_id))

    def asignar_rol(self, rol: Rol, *, por: str, ahora: datetime, solicitud_id: str | None = None) -> list[CambioRol]:
        """Agrega el rol; con `admin` o `event_owner` quita `customer`. Lista vacía si ya lo tenía.

        Con `solicitud_id` (el cambio cierra esa solicitud), los dos eventos lo llevan.
        """
        if rol.valor == CUSTOMER and self.roles & ROLES_EXCLUYENTES:
            raise RolIncompatible()
        if rol.valor in self.roles:
            return []
        cambios = [self._agregar(rol.valor, por, ahora, solicitud_id)]
        if rol.valor in ROLES_EXCLUYENTES and CUSTOMER in self.roles:
            cambios.append(self._quitar(CUSTOMER, por, ahora, solicitud_id))
        return cambios

    def revocar_rol(self, rol: Rol, *, por: str, ahora: datetime) -> list[CambioRol]:
        """Quita el rol; si era el último de `admin` y `event_owner`, devuelve `customer`.

        `customer` no se quita si es el único rol de negocio: la cuenta quedaría sin ninguno.
        """
        if rol.valor == ADMIN and por == self.id:
            raise OperacionNoPermitida("Un admin no puede quitarse a sí mismo el rol admin")
        if rol.valor not in self.roles:
            return []
        if rol.valor == CUSTOMER and not (self.roles & ROLES_NEGOCIO) - {CUSTOMER}:
            raise CustomerObligatorio()
        cambios = [self._quitar(rol.valor, por, ahora)]
        if rol.valor in ROLES_EXCLUYENTES and not self.roles & ROLES_EXCLUYENTES and CUSTOMER not in self.roles:
            cambios.append(self._agregar(CUSTOMER, por, ahora))
        return cambios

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

    def restablecer_password(self, password_hash: str, *, ahora: datetime) -> EventoDominio:
        """Reemplaza la contraseña (por la recuperación con un link de un solo uso)."""
        if not self.activo:
            raise OperacionNoPermitida("La cuenta está desactivada")
        self.password_hash = password_hash
        return events.contrasena_restablecida(self.id, ahora)
