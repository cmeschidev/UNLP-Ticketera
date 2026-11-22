"""Casos de uso de notifications.

| Caso | Lo llama | Qué hace |
|---|---|---|
| `RegistrarNotificacionDeEvento` | consumidor de Redis Streams | evento → notificación pendiente (una por `event_id`) |
| `EntregarPendientes` | tarea periódica | resuelve el destinatario, envía y aplica reintentos o fallida |
| `EnviarDirecto` | `POST /api/v1/envios` | envío inmediato e idempotente de un mensaje con secretos |
| `ConsultarEnvios` / `VerEnvio` | API y página `/envios` (admin) | registro de envíos |
"""

import hashlib
import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from notifications.application.errores import Conflicto, DatosInvalidos, EnvioNoDisponible, NoEncontrado
from notifications.domain.errores import EventoInvalido, PlantillaInvalida, VersionNoSoportada
from notifications.domain.eventos import ContextoReglas, aplicar_regla, parsear_envoltorio
from notifications.domain.notificacion import Notificacion
from notifications.domain.plantillas import plantilla, plantilla_directa
from notifications.domain.puertos import (
    CanalEmail,
    DirectorioDeContactos,
    EventoDuplicado,
    FallaDefinitiva,
    FallaTransitoria,
    FiltroEnvios,
    IdempotenciaRepository,
    NotificacionRepository,
    Reloj,
)
from ticketera_logging import get_logger

log = get_logger("notifications.casos")


class UnidadDeTrabajo(Protocol):
    notificaciones: NotificacionRepository
    idempotencia: IdempotenciaRepository


@dataclass
class Dependencias:
    uow: Callable[[], AbstractContextManager[UnidadDeTrabajo]]
    canal: CanalEmail
    directorio: DirectorioDeContactos
    reloj: Reloj
    contexto_reglas: ContextoReglas
    backoff_segundos: int = 30
    max_intentos: int = 6
    lote_entrega: int = 20


class ResultadoEvento(StrEnum):
    REGISTRADA = "registrada"
    DUPLICADO = "duplicado"
    SIN_REGLA = "sin_regla"
    INVALIDO = "invalido"
    VERSION_NO_SOPORTADA = "version_no_soportada"


@dataclass(frozen=True)
class EventoProcesado:
    resultado: ResultadoEvento
    motivo: str | None = None
    notificacion_id: str | None = None


class RegistrarNotificacionDeEvento:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(self, stream: str, campos: dict[str, str]) -> EventoProcesado:
        try:
            evento = parsear_envoltorio(campos)
            aviso = aplicar_regla(evento, self.deps.contexto_reglas)
            if aviso is not None:
                plantilla(aviso.plantilla).validar(aviso.parametros)
        except VersionNoSoportada as exc:
            return EventoProcesado(ResultadoEvento.VERSION_NO_SOPORTADA, motivo=str(exc))
        except (EventoInvalido, PlantillaInvalida) as exc:
            return EventoProcesado(ResultadoEvento.INVALIDO, motivo=str(exc))
        if aviso is None:
            return EventoProcesado(ResultadoEvento.SIN_REGLA)
        n = Notificacion.por_evento(
            user_id=aviso.user_id,
            plantilla=aviso.plantilla,
            parametros=plantilla(aviso.plantilla).redactar(aviso.parametros),
            stream=stream,
            event_id=evento.event_id,
            event_type=evento.event_type,
            ahora=self.deps.reloj.ahora(),
        )
        try:
            with self.deps.uow() as uow:
                uow.notificaciones.agregar(n)
        except EventoDuplicado:
            return EventoProcesado(ResultadoEvento.DUPLICADO)
        log.info("notificacion_registrada", notificacion_id=n.id, event_id=evento.event_id, plantilla=n.plantilla)
        return EventoProcesado(ResultadoEvento.REGISTRADA, notificacion_id=n.id)


class EntregarPendientes:
    """Entrega hasta `lote_entrega` notificaciones pendientes, cada una en su transacción."""

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(self) -> int:
        entregadas = 0
        for _ in range(self.deps.lote_entrega):
            if not self.entregar_una():
                break
            entregadas += 1
        return entregadas

    def entregar_una(self) -> bool:
        d = self.deps
        with d.uow() as uow:
            n = uow.notificaciones.tomar_pendiente(d.reloj.ahora())
            if n is None:
                return False
            try:
                mail = plantilla(n.plantilla).renderizar(n.parametros)
                contacto = d.directorio.contacto(n.user_id)
                d.canal.enviar(contacto.email, mail)
            except (FallaDefinitiva, PlantillaInvalida) as exc:
                n.registrar_falla_definitiva(_motivo(exc))
                log.warning("notificacion_fallida", notificacion_id=n.id, error=n.ultimo_error)
            except FallaTransitoria as exc:
                n.registrar_falla_transitoria(
                    _motivo(exc), d.reloj.ahora(), base_segundos=d.backoff_segundos, max_intentos=d.max_intentos
                )
                log.info(
                    "notificacion_reintento" if not n.final else "notificacion_fallida",
                    notificacion_id=n.id,
                    intentos=n.intentos,
                    error=n.ultimo_error,
                )
            else:
                n.marcar_enviada(d.reloj.ahora())
                log.info("notificacion_enviada", notificacion_id=n.id, plantilla=n.plantilla, intentos=n.intentos)
            uow.notificaciones.guardar(n)
            return True


def _motivo(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def respuesta_envio(n: Notificacion) -> dict:
    return {
        "envio_id": n.id,
        "plantilla": n.plantilla,
        "user_id": n.user_id,
        "estado": n.estado.value,
        "enviada_en": n.enviada_en.isoformat() if n.enviada_en else None,
    }


def hash_pedido(plantilla_nombre: str, user_id: str, email: str, parametros: dict[str, str]) -> str:
    cuerpo = json.dumps(
        {"plantilla": plantilla_nombre, "user_id": user_id, "email": email, "parametros": parametros},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(cuerpo.encode()).hexdigest()


class EnviarDirecto:
    """Envío inmediato pedido por otro servicio. Sin reintentos propios: si el mail falla, 503."""

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(
        self, *, cliente: str, clave: str, plantilla_nombre: str, user_id: str, email: str, parametros: dict[str, str]
    ) -> dict:
        d = self.deps
        try:
            p = plantilla_directa(plantilla_nombre)
            mail = p.renderizar(parametros)
        except PlantillaInvalida as exc:
            raise DatosInvalidos(str(exc)) from exc
        firma = hash_pedido(plantilla_nombre, user_id, email, parametros)
        error: str | None = None
        with d.uow() as uow:
            # La fila de idempotencia queda bloqueada hasta el final de la transacción: un pedido
            # simultáneo con la misma clave espera y después lee la respuesta guardada.
            registro = uow.idempotencia.reservar(cliente, clave, firma)
            if registro.hash_cuerpo != firma:
                raise Conflicto("La Idempotency-Key ya se usó con otro cuerpo")
            if registro.respuesta is not None:
                return registro.respuesta
            n = Notificacion.directa(
                user_id=user_id,
                plantilla=p.nombre,
                parametros=p.redactar(parametros),
                cliente=cliente,
                ahora=d.reloj.ahora(),
            )
            try:
                d.canal.enviar(email, mail)
            except (FallaTransitoria, FallaDefinitiva) as exc:
                error = _motivo(exc)
                n.registrar_falla_definitiva(error)
                uow.notificaciones.agregar(n)
                log.warning("envio_directo_fallido", notificacion_id=n.id, cliente=cliente, error=error)
            else:
                n.marcar_enviada(d.reloj.ahora())
                uow.notificaciones.agregar(n)
                respuesta = respuesta_envio(n)
                uow.idempotencia.completar(cliente, clave, n.id, respuesta)
                log.info("envio_directo", notificacion_id=n.id, cliente=cliente, plantilla=n.plantilla)
                return respuesta
        raise EnvioNoDisponible(f"No se pudo enviar el mail: {error}")


class ConsultarEnvios:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(self, filtro: FiltroEnvios) -> tuple[list[Notificacion], str | None]:
        with self.deps.uow() as uow:
            return uow.notificaciones.listar(filtro)


class VerEnvio:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(self, notificacion_id: str) -> Notificacion:
        with self.deps.uow() as uow:
            n = uow.notificaciones.por_id(notificacion_id)
        if n is None:
            raise NoEncontrado(f"No existe el envío {notificacion_id}")
        return n
