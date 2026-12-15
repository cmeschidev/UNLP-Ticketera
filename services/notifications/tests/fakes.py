"""Fakes en memoria de los puertos de notifications, para los tests unitarios y de integración."""

import copy
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from notifications.domain.canales import Canal
from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.plantillas import PLANTILLAS_SISTEMA, MensajeRenderizado, Plantilla
from notifications.domain.puertos import (
    Contacto,
    ConteoCanal,
    EventoDuplicado,
    FallaDefinitiva,
    FallaTransitoria,
    FiltroEnvios,
    FiltroPlantillas,
    PlantillaDuplicada,
    RegistroIdempotencia,
    SecretoIlegible,
    VersionDesactualizada,
)


class RelojFijo:
    def __init__(self, ahora: datetime | None = None) -> None:
        self.momento = ahora or datetime(2026, 11, 22, 12, 0, tzinfo=UTC)

    def ahora(self) -> datetime:
        return self.momento

    def avanzar(self, segundos: float) -> None:
        self.momento += timedelta(seconds=segundos)


@dataclass
class Enviado:
    destino: str
    mensaje: MensajeRenderizado


@dataclass
class CanalFake:
    """Captura los mensajes de un canal. `fallas` es una lista de excepciones para los próximos envíos."""

    enviados: list[Enviado] = field(default_factory=list)
    fallas: list[Exception] = field(default_factory=list)
    siempre_falla: Exception | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def enviar(self, destino: str, mensaje: MensajeRenderizado) -> None:
        with self._lock:
            if self.siempre_falla is not None:
                raise self.siempre_falla
            if self.fallas:
                raise self.fallas.pop(0)
            self.enviados.append(Enviado(destino, mensaje))


def canales_fake() -> dict[Canal, CanalFake]:
    return {Canal.EMAIL: CanalFake(), Canal.SMS: CanalFake()}


class CifradorFake:
    """'Cifra' con JSON al revés: alcanza para comprobar que lo guardado no es el texto plano."""

    ilegible: bool = False

    def cifrar(self, secretos: dict[str, Any]) -> bytes:
        return json.dumps(secretos, sort_keys=True).encode()[::-1]

    def descifrar(self, cifrado: bytes) -> dict[str, Any]:
        if self.ilegible:
            raise SecretoIlegible("clave desconocida")
        return json.loads(cifrado[::-1])


@dataclass
class AvisoFake:
    avisos: list[str] = field(default_factory=list)
    falla: bool = False

    def avisar(self, envio_id: str) -> None:
        # como el real: si Redis falla, no lanza (el sondeo lo entrega igual)
        if not self.falla:
            self.avisos.append(envio_id)


@dataclass
class DirectorioFake:
    """`contactos`: user_id → email; `nombres`: user_id → nombre (opcional); `admins`: los user_id que devuelve
    `contactos_admin`, en ese orden. `caido` hace fallar las dos consultas con una falla transitoria."""

    contactos: dict[str, str] = field(default_factory=dict)
    caido: bool = False
    consultas: list[str] = field(default_factory=list)
    nombres: dict[str, str] = field(default_factory=dict)
    admins: list[str] = field(default_factory=list)
    consultas_admins: int = 0

    def contacto(self, user_id: str) -> Contacto:
        self.consultas.append(user_id)
        if self.caido:
            raise FallaTransitoria("identity no disponible")
        if user_id not in self.contactos:
            raise FallaDefinitiva("destinatario_inexistente")
        return Contacto(user_id, self.contactos[user_id], self.nombres.get(user_id))

    def contactos_admin(self) -> list[Contacto]:
        self.consultas_admins += 1
        if self.caido:
            raise FallaTransitoria("identity no disponible")
        return [Contacto(u, self.contactos[u], self.nombres.get(u)) for u in self.admins]


class _Repos:
    def __init__(self, datos: "DatosEnMemoria") -> None:
        self.d = datos
        self.notificaciones = self
        self.idempotencia = _Idempotencia(datos)
        self.plantillas = _Plantillas(datos)

    # NotificacionRepository
    def agregar(self, n: Notificacion) -> None:
        if n.event_id and any(
            (x.event_id, x.plantilla, x.user_id) == (n.event_id, n.plantilla, n.user_id)
            for x in self.d.notificaciones.values()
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
            and (filtro.canal is None or n.canal is filtro.canal)
            and (filtro.plantilla is None or n.plantilla == filtro.plantilla)
            and (filtro.user_id is None or n.user_id == filtro.user_id)
        ]
        return [copy.deepcopy(n) for n in items[: filtro.limite]], None

    def contar_por_canal(self, desde: datetime) -> dict[Canal, ConteoCanal]:
        conteos: dict[Canal, ConteoCanal] = {}
        for n in self.d.notificaciones.values():
            pendiente = n.estado is EstadoNotificacion.PENDIENTE
            reciente = n.creada_en >= desde
            if not (pendiente or reciente):
                continue
            c = conteos.get(n.canal, ConteoCanal())
            conteos[n.canal] = ConteoCanal(
                c.pendientes + pendiente,
                c.enviadas + (reciente and n.estado is EstadoNotificacion.ENVIADA),
                c.fallidas + (reciente and n.estado is EstadoNotificacion.FALLIDA),
            )
        return conteos

    def pendiente_mas_antiguo(self) -> datetime | None:
        fechas = [n.creada_en for n in self.d.notificaciones.values() if n.estado is EstadoNotificacion.PENDIENTE]
        return min(fechas, default=None)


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


class _Plantillas:
    def __init__(self, datos: "DatosEnMemoria") -> None:
        self.d = datos

    def listar(self, filtro: FiltroPlantillas) -> list[Plantilla]:
        return [
            p
            for p in sorted(self.d.plantillas.values(), key=lambda p: p.nombre)
            if (filtro.activa is None or p.activa is filtro.activa)
            and (filtro.canal is None or p.tiene_canal(filtro.canal))
        ]

    def por_nombre(self, nombre: str) -> Plantilla | None:
        return self.d.plantillas.get(nombre)

    def agregar(self, p: Plantilla) -> None:
        if p.nombre in self.d.plantillas:
            raise PlantillaDuplicada(p.nombre)
        self.d.plantillas[p.nombre] = p

    def actualizar(self, p: Plantilla, version_leida: int) -> None:
        actual = self.d.plantillas.get(p.nombre)
        if actual is None or actual.version != version_leida:
            raise VersionDesactualizada(p.nombre)
        self.d.plantillas[p.nombre] = p


def _plantillas_sistema() -> dict[str, Plantilla]:
    return {p.nombre: replace(p) for p in PLANTILLAS_SISTEMA}


@dataclass
class DatosEnMemoria:
    notificaciones: dict[str, Notificacion] = field(default_factory=dict)
    idempotencia: dict[tuple[str, str], RegistroIdempotencia] = field(default_factory=dict)
    plantillas: dict[str, Plantilla] = field(default_factory=_plantillas_sistema)

    @contextmanager
    def uow(self):
        """Transacción en memoria: si el bloque falla, se descartan los cambios."""
        respaldo = (copy.deepcopy(self.notificaciones), dict(self.idempotencia), dict(self.plantillas))
        try:
            yield _Repos(self)
        except BaseException:
            self.notificaciones, self.idempotencia, self.plantillas = respaldo
            raise
