"""Puertos del dominio: lo que notifications necesita de afuera, sin saber cómo se implementa."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.plantillas import MailRenderizado


class FallaTransitoria(Exception):
    """La dependencia no respondió o respondió con un error temporal: se puede reintentar."""


class FallaDefinitiva(Exception):
    """Reintentar no va a cambiar el resultado (destinatario inexistente, dirección rechazada...)."""


@dataclass(frozen=True)
class Contacto:
    user_id: str
    email: str
    nombre: str | None = None


class CanalEmail(Protocol):
    def enviar(self, destinatario: str, mail: MailRenderizado) -> None:
        """Entrega el mail al servidor; lanza `FallaTransitoria` o `FallaDefinitiva`."""


class DirectorioDeContactos(Protocol):
    def contacto(self, user_id: str) -> Contacto:
        """El email vigente del usuario; lanza `FallaDefinitiva` si no existe, `FallaTransitoria` si
        el directorio no está disponible."""


class Reloj(Protocol):
    def ahora(self) -> datetime: ...


class EventoDuplicado(Exception):
    """Ya existe una notificación para ese `event_id` y plantilla."""


@dataclass(frozen=True)
class RegistroIdempotencia:
    cliente: str
    clave: str
    hash_cuerpo: str
    notificacion_id: str | None
    respuesta: dict | None


@dataclass(frozen=True)
class FiltroEnvios:
    estado: EstadoNotificacion | None = None
    plantilla: str | None = None
    user_id: str | None = None
    limite: int = 50
    desde: str | None = None  # cursor: id de la última notificación de la página anterior


class NotificacionRepository(Protocol):
    def agregar(self, n: Notificacion) -> None:
        """Lanza `EventoDuplicado` si ya existe la notificación del mismo evento y plantilla."""

    def guardar(self, n: Notificacion) -> None: ...

    def por_id(self, notificacion_id: str) -> Notificacion | None: ...

    def tomar_pendiente(self, ahora: datetime) -> Notificacion | None:
        """La pendiente más antigua lista para entregar, bloqueada para esta transacción."""

    def listar(self, filtro: FiltroEnvios) -> tuple[list[Notificacion], str | None]: ...


class IdempotenciaRepository(Protocol):
    def reservar(self, cliente: str, clave: str, hash_cuerpo: str) -> RegistroIdempotencia:
        """Crea el registro si no existe y lo bloquea para esta transacción; devuelve el vigente."""

    def completar(self, cliente: str, clave: str, notificacion_id: str, respuesta: dict) -> None: ...
