"""Puertos del dominio: lo que notifications necesita de afuera, sin saber cómo se implementa."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from notifications.domain.canales import Canal
from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.plantillas import MensajeRenderizado, Plantilla


class FallaTransitoria(Exception):
    """La dependencia no respondió o respondió con un error temporal: se puede reintentar."""


class FallaDefinitiva(Exception):
    """Reintentar no va a cambiar el resultado (destinatario inexistente, dirección rechazada...)."""


@dataclass(frozen=True)
class Contacto:
    user_id: str
    email: str
    nombre: str | None = None


class CanalDeEnvio(Protocol):
    def enviar(self, destino: str, mensaje: MensajeRenderizado) -> None:
        """Entrega el mensaje (email o SMS) a su proveedor; lanza `FallaTransitoria` o `FallaDefinitiva`."""


class SecretoIlegible(Exception):
    """Los secretos cifrados no se pueden descifrar con las claves actuales."""


class CifradorDeSecretos(Protocol):
    def cifrar(self, secretos: dict[str, Any]) -> bytes: ...

    def descifrar(self, cifrado: bytes) -> dict[str, Any]:
        """Lanza `SecretoIlegible` si ninguna clave sirve."""


class AvisoDeCola(Protocol):
    def avisar(self, envio_id: str) -> None:
        """Avisa a los workers que hay un envío nuevo en la cola. No lanza: si falla, solo registra."""


class DirectorioDeContactos(Protocol):
    def contacto(self, user_id: str) -> Contacto:
        """El email vigente del usuario; lanza `FallaDefinitiva` si no existe, `FallaTransitoria` si
        el directorio no está disponible."""

    def contactos_admin(self) -> list[Contacto]:
        """Los contactos de los admins activos (puede ser una lista vacía); lanza `FallaTransitoria` si el
        directorio no está disponible o responde algo inválido."""


class Reloj(Protocol):
    def ahora(self) -> datetime: ...


class EventoDuplicado(Exception):
    """Ya existe una notificación para ese `event_id`, plantilla y destinatario."""


@dataclass(frozen=True)
class RegistroIdempotencia:
    cliente: str
    clave: str
    hash_cuerpo: str
    notificacion_id: str | None
    respuesta: dict | None


class PlantillaDuplicada(Exception):
    """Ya existe una plantilla con ese nombre."""


class VersionDesactualizada(Exception):
    """La plantilla cambió desde que se leyó (otra versión)."""


@dataclass(frozen=True)
class FiltroPlantillas:
    activa: bool | None = None
    canal: Canal | None = None


class PlantillaRepository(Protocol):
    def listar(self, filtro: FiltroPlantillas) -> list[Plantilla]: ...

    def por_nombre(self, nombre: str) -> Plantilla | None: ...

    def agregar(self, p: Plantilla) -> None:
        """Lanza `PlantillaDuplicada` si el nombre ya existe."""

    def actualizar(self, p: Plantilla, version_leida: int) -> None:
        """Guarda `p` solo si la versión guardada sigue siendo `version_leida`; si no, `VersionDesactualizada`."""


@dataclass(frozen=True)
class FiltroEnvios:
    estado: EstadoNotificacion | None = None
    canal: Canal | None = None
    plantilla: str | None = None
    user_id: str | None = None
    limite: int = 50
    desde: str | None = None  # cursor: id de la última notificación de la página anterior


@dataclass(frozen=True)
class ConteoCanal:
    """Envíos de un canal: todos los pendientes, y los enviados y fallidos creados desde una fecha."""

    pendientes: int = 0
    enviadas: int = 0
    fallidas: int = 0


class NotificacionRepository(Protocol):
    def agregar(self, n: Notificacion) -> None:
        """Lanza `EventoDuplicado` si ya existe la notificación del mismo evento y plantilla."""

    def guardar(self, n: Notificacion) -> None: ...

    def por_id(self, notificacion_id: str) -> Notificacion | None: ...

    def tomar_pendiente(self, ahora: datetime) -> Notificacion | None:
        """La pendiente más antigua lista para entregar, bloqueada para esta transacción."""

    def listar(self, filtro: FiltroEnvios) -> tuple[list[Notificacion], str | None]: ...

    def contar_por_canal(self, desde: datetime) -> dict[Canal, ConteoCanal]:
        """Pendientes de cualquier fecha, y enviados y fallidos creados desde `desde`. Un canal sin
        envíos no aparece. Solo lee: no bloquea filas."""

    def pendiente_mas_antiguo(self) -> datetime | None:
        """`creada_en` del pendiente más antiguo, o `None` si no hay pendientes."""


class IdempotenciaRepository(Protocol):
    def reservar(self, cliente: str, clave: str, hash_cuerpo: str) -> RegistroIdempotencia:
        """Crea el registro si no existe y lo bloquea para esta transacción; devuelve el vigente."""

    def completar(self, cliente: str, clave: str, notificacion_id: str, respuesta: dict) -> None: ...
