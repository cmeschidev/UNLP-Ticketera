"""Fakes en memoria de los puertos de notifications, para los tests unitarios y de integración."""

import copy
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.plantillas import MailRenderizado
from notifications.domain.puertos import (
    Contacto,
    EventoDuplicado,
    FallaDefinitiva,
    FallaTransitoria,
    FiltroEnvios,
    RegistroIdempotencia,
)


class RelojFijo:
    def __init__(self, ahora: datetime | None = None) -> None:
        self.momento = ahora or datetime(2026, 11, 22, 12, 0, tzinfo=UTC)

    def ahora(self) -> datetime:
        return self.momento

    def avanzar(self, segundos: float) -> None:
        self.momento += timedelta(seconds=segundos)


@dataclass
class MailEnviado:
    destinatario: str
    mail: MailRenderizado


@dataclass
class CanalFake:
    """Captura los mails. `fallas` es una lista de excepciones a lanzar en los próximos envíos."""

    enviados: list[MailEnviado] = field(default_factory=list)
    fallas: list[Exception] = field(default_factory=list)
    siempre_falla: Exception | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def enviar(self, destinatario: str, mail: MailRenderizado) -> None:
        with self._lock:
            if self.siempre_falla is not None:
                raise self.siempre_falla
            if self.fallas:
                raise self.fallas.pop(0)
            self.enviados.append(MailEnviado(destinatario, mail))


@dataclass
class DirectorioFake:
    contactos: dict[str, str] = field(default_factory=dict)
    caido: bool = False
    consultas: list[str] = field(default_factory=list)

    def contacto(self, user_id: str) -> Contacto:
        self.consultas.append(user_id)
        if self.caido:
            raise FallaTransitoria("identity no disponible")
        if user_id not in self.contactos:
            raise FallaDefinitiva("destinatario_inexistente")
        return Contacto(user_id, self.contactos[user_id])


class _Repos:
    def __init__(self, datos: "DatosEnMemoria") -> None:
        self.d = datos
        self.notificaciones = self
        self.idempotencia = _Idempotencia(datos)

    # NotificacionRepository
    def agregar(self, n: Notificacion) -> None:
        if n.event_id and any(
            x.event_id == n.event_id and x.plantilla == n.plantilla for x in self.d.notificaciones.values()
        ):
            raise EventoDuplicado(n.event_id)
        self.d.notificaciones[n.id] = copy.deepcopy(n)

    def guardar(self, n: Notificacion) -> None:
        self.d.notificaciones[n.id] = copy.deepcopy(n)

    def por_id(self, notificacion_id: str) -> Notificacion | None:
        n = self.d.notificaciones.get(notificacion_id)
        return copy.deepcopy(n) if n else None

    def tomar_pendiente(self, ahora: datetime) -> Notificacion | None:
        listas = [
            n
            for n in self.d.notificaciones.values()
            if n.estado is EstadoNotificacion.PENDIENTE and n.proximo_intento_en and n.proximo_intento_en <= ahora
        ]
        return copy.deepcopy(min(listas, key=lambda n: n.creada_en)) if listas else None

    def listar(self, filtro: FiltroEnvios) -> tuple[list[Notificacion], str | None]:
        items = sorted(self.d.notificaciones.values(), key=lambda n: n.creada_en, reverse=True)
        items = [
            n
            for n in items
            if (filtro.estado is None or n.estado is filtro.estado)
            and (filtro.plantilla is None or n.plantilla == filtro.plantilla)
            and (filtro.user_id is None or n.user_id == filtro.user_id)
        ]
        return [copy.deepcopy(n) for n in items[: filtro.limite]], None


class _Idempotencia:
    def __init__(self, datos: "DatosEnMemoria") -> None:
        self.d = datos

    def reservar(self, cliente: str, clave: str, hash_cuerpo: str) -> RegistroIdempotencia:
        return self.d.idempotencia.setdefault(
            (cliente, clave), RegistroIdempotencia(cliente, clave, hash_cuerpo, None, None)
        )

    def completar(self, cliente: str, clave: str, notificacion_id: str, respuesta: dict) -> None:
        r = self.d.idempotencia[(cliente, clave)]
        self.d.idempotencia[(cliente, clave)] = RegistroIdempotencia(
            cliente, clave, r.hash_cuerpo, notificacion_id, respuesta
        )


@dataclass
class DatosEnMemoria:
    notificaciones: dict[str, Notificacion] = field(default_factory=dict)
    idempotencia: dict[tuple[str, str], RegistroIdempotencia] = field(default_factory=dict)

    @contextmanager
    def uow(self):
        """Transacción en memoria: si el bloque falla, se descartan los cambios."""
        respaldo = (copy.deepcopy(self.notificaciones), dict(self.idempotencia))
        try:
            yield _Repos(self)
        except BaseException:
            self.notificaciones, self.idempotencia = respaldo
            raise
