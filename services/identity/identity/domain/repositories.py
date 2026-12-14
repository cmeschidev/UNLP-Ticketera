"""Interfaces de persistencia del dominio (implementadas en `infrastructure`).

Los cambios de roles y de estado son escrituras condicionales que devuelven si cambiaron una
fila: así dos requests concurrentes no generan dos eventos.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, Self

from identity.domain.cliente_servicio import ClienteDeServicio
from identity.domain.events import EventoDominio
from identity.domain.recuperacion import TokenRecuperacion
from identity.domain.sesion import RefreshToken, SesionRefresh
from identity.domain.solicitud_rol import EstadoSolicitud, SolicitudRol
from identity.domain.usuario import Usuario
from identity.domain.values import Email


@dataclass(frozen=True)
class FiltroUsuarios:
    email: str | None = None  # coincidencia parcial
    rol: str | None = None
    page: int = 1
    size: int = 20


@dataclass(frozen=True)
class FiltroSolicitudes:
    servicio: str | None = None
    estado: EstadoSolicitud | None = None
    rol: str | None = None
    usuario_id: str | None = None
    page: int = 1
    size: int = 20


class EmailDuplicado(Exception):
    """Ya existe una cuenta con ese email (lo garantiza la base)."""


class UsuarioRepository(Protocol):
    def agregar(self, usuario: Usuario) -> None:
        """Inserta la cuenta. Lanza `EmailDuplicado` si el email ya existe."""
        ...

    def agregar_si_no_existe(self, usuario: Usuario) -> bool:
        """Inserta la cuenta si no existe una con ese email. Devuelve si la insertó."""
        ...

    def por_id(self, usuario_id: str) -> Usuario | None: ...

    def por_id_bloqueado(self, usuario_id: str) -> Usuario | None:
        """La cuenta, bloqueada hasta el final de la transacción.

        Toda operación que cambia roles, estado o solicitudes de una cuenta la bloquea primero: así
        compiten en orden y no hay interbloqueos.
        """
        ...

    def por_ids(self, usuario_ids: Sequence[str]) -> Sequence[Usuario]: ...

    def por_email(self, email: Email) -> Usuario | None: ...

    def listar(self, filtro: FiltroUsuarios) -> tuple[Sequence[Usuario], int]:
        """Página de cuentas ordenada por fecha de alta, y el total que cumple el filtro."""
        ...

    def agregar_rol(self, usuario_id: str, rol: str) -> bool: ...

    def quitar_rol(self, usuario_id: str, rol: str) -> bool: ...

    def cambiar_activo(self, usuario_id: str, activo: bool) -> bool:
        """Cambia `activo` solo si tenía el valor contrario."""
        ...

    def cambiar_password(self, usuario_id: str, password_hash: str) -> None: ...

    def contar_por_estado(self) -> tuple[int, int]:
        """Cuentas activas e inactivas."""
        ...

    def contar_activos_por_rol(self) -> Sequence[tuple[str, int]]:
        """Cuentas activas por rol, ordenadas por rol; sin los roles que no tiene ninguna."""
        ...

    def contactos_admin(self) -> Sequence[Usuario]:
        """Cuentas activas con `admin` o `identity:admin`, sin repetidos y ordenadas por email."""
        ...


class SesionRepository(Protocol):
    def agregar(self, sesion: SesionRefresh, token: RefreshToken) -> None: ...

    def token_para_renovar(self, token_hash: str) -> tuple[SesionRefresh, RefreshToken] | None:
        """Busca el token y lo bloquea hasta el final de la transacción (`FOR UPDATE`)."""
        ...

    def guardar_renovacion(self, sesion: SesionRefresh, token: RefreshToken, nuevo: RefreshToken | None) -> None: ...

    def revocar_por_token(self, token_hash: str, ahora: datetime) -> bool:
        """Revoca la sesión a la que pertenece el token (logout). Devuelve si revocó una."""
        ...

    def revocar_de_usuario(self, usuario_id: str, ahora: datetime) -> int:
        """Revoca todas las sesiones abiertas del usuario. Devuelve cuántas revocó."""
        ...

    def borrar_vencidos(self, antes_de: datetime) -> int: ...


class ClienteDeServicioRepository(Protocol):
    def bloquear_para_sincronizar(self) -> None:
        """Bloquea hasta el final de la transacción: dos sincronizaciones no corren a la vez."""
        ...

    def por_id(self, client_id: str) -> ClienteDeServicio | None: ...

    def todos(self) -> Sequence[ClienteDeServicio]: ...

    def guardar(self, cliente: ClienteDeServicio) -> None:
        """Inserta el cliente o reemplaza sus datos y roles si ya existe."""
        ...


class SolicitudRolRepository(Protocol):
    def agregar(self, solicitud: SolicitudRol) -> bool:
        """La inserta si no hay otra pendiente del mismo usuario y rol. Devuelve si la insertó."""
        ...

    def usuario_de(self, solicitud_id: str) -> str | None:
        """Id de la cuenta de la solicitud, sin bloquear (nunca cambia)."""
        ...

    def por_id(self, solicitud_id: str) -> SolicitudRol | None: ...

    def pendiente(self, usuario_id: str, rol: str) -> SolicitudRol | None: ...

    def pendientes_de(self, usuario_id: str) -> Sequence[SolicitudRol]: ...

    def guardar(self, solicitud: SolicitudRol) -> None: ...

    def listar(self, filtro: FiltroSolicitudes) -> tuple[Sequence[SolicitudRol], int]:
        """Página y total: las pendientes de la más antigua a la más nueva; si no, al revés."""
        ...

    def contar_pendientes(self) -> int: ...


class TokenRecuperacionRepository(Protocol):
    def guardar(self, token: TokenRecuperacion) -> None:
        """Guarda el token de la cuenta y reemplaza el anterior, si había."""
        ...

    def anular(self, usuario_id: str, token_hash: str) -> bool:
        """Borra el token de la cuenta solo si es ese (no uno que lo reemplazó después)."""
        ...

    def consumir(self, token_hash: str, ahora: datetime) -> str | None:
        """Marca usado un token vigente y devuelve su cuenta, o `None` si no existe, se usó o venció.

        Es una escritura condicional: de dos consumos concurrentes, solo uno obtiene la cuenta.
        """
        ...

    def borrar_viejos(self, antes_de: datetime) -> int:
        """Borra los tokens vencidos o usados antes de `antes_de`."""
        ...


class Outbox(Protocol):
    def registrar(self, evento: EventoDominio) -> None: ...

    def contar_sin_publicar(self) -> int: ...


class UnitOfWork(Protocol):
    """Transacción: lo que se hace dentro se confirma junto con `commit()` o no se confirma."""

    usuarios: UsuarioRepository
    sesiones: SesionRepository
    clientes: ClienteDeServicioRepository
    solicitudes: SolicitudRolRepository
    recuperaciones: TokenRecuperacionRepository
    outbox: Outbox

    def __enter__(self) -> Self: ...

    def __exit__(self, *exc: object) -> None: ...

    def commit(self) -> None: ...
