"""Casos de uso de envío de notifications.

| Caso | Lo llama | Qué hace |
|---|---|---|
| `RegistrarNotificacionDeEvento` | consumidor de Redis Streams | evento → notificaciones pendientes (una por `event_id` y destinatario) |
| `EncolarEnvioDirecto` | `POST /api/v1/envios` | valida el pedido, cifra los secretos y lo encola (idempotente) |
| `EntregarPendientes` | worker de entrega | descifra, renderiza, entrega por el canal y aplica reintentos o fallida |
| `ConsultarEnvios` / `VerEnvio` | API y página `/envios` (admin) | registro de envíos |

Todo envío pasa por la cola (la tabla de notificaciones). Después de confirmar la transacción se avisa a
los workers por Redis (`AvisoDeCola`); si el aviso falla, el sondeo periódico lo entrega igual.
Los casos de uso de plantillas están en `application.plantillas`.
"""

import hashlib
import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from notifications.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from notifications.domain.canales import Canal, validar_destino
from notifications.domain.errores import (
    DestinoInvalido,
    ErrorDeCampo,
    EventoInvalido,
    PlantillaInvalida,
    VersionNoSoportada,
)
from notifications.domain.eventos import (
    AvisoAAdmins,
    AvisoAGenerar,
    ContextoReglas,
    Envoltorio,
    aplicar_regla,
    parsear_envoltorio,
)
from notifications.domain.notificacion import Notificacion
from notifications.domain.plantillas import Plantilla
from notifications.domain.puertos import (
    AvisoDeCola,
    CanalDeEnvio,
    CifradorDeSecretos,
    DirectorioDeContactos,
    EventoDuplicado,
    FallaDefinitiva,
    FallaTransitoria,
    FiltroEnvios,
    IdempotenciaRepository,
    NotificacionRepository,
    PlantillaRepository,
    Reloj,
    SecretoIlegible,
)
from notifications.domain.renderizado import renderizar
from ticketera_logging import get_logger

log = get_logger("notifications.casos")


class UnidadDeTrabajo(Protocol):
    notificaciones: NotificacionRepository
    idempotencia: IdempotenciaRepository
    plantillas: PlantillaRepository


@dataclass
class Dependencias:
    uow: Callable[[], AbstractContextManager[UnidadDeTrabajo]]
    canales: dict[Canal, CanalDeEnvio]
    directorio: DirectorioDeContactos
    reloj: Reloj
    contexto_reglas: ContextoReglas
    cifrador: CifradorDeSecretos
    aviso: AvisoDeCola
    backoff_segundos: int = 30
    max_intentos: int = 6
    lote_entrega: int = 20


def _cifrar(deps: Dependencias, secretos: dict[str, Any]) -> bytes | None:
    return deps.cifrador.cifrar(secretos) if secretos else None


def _motivo(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def _plantilla(uow: UnidadDeTrabajo, nombre: str) -> Plantilla:
    p = uow.plantillas.por_nombre(nombre)
    if p is None:
        raise PlantillaInvalida(
            f"La plantilla '{nombre}' no existe", [ErrorDeCampo("plantilla", f"La plantilla '{nombre}' no existe")]
        )
    return p


# --- eventos ---


class ResultadoEvento(StrEnum):
    REGISTRADA = "registrada"
    DUPLICADO = "duplicado"
    SIN_REGLA = "sin_regla"
    SIN_AVISO = "sin_aviso"  # el evento tiene regla, pero no corresponde avisar (o no hay admins)
    PLANTILLA_INACTIVA = "plantilla_inactiva"
    INVALIDO = "invalido"
    VERSION_NO_SOPORTADA = "version_no_soportada"


@dataclass(frozen=True)
class EventoProcesado:
    resultado: ResultadoEvento
    motivo: str | None = None
    notificacion_ids: tuple[str, ...] = ()

    @property
    def notificacion_id(self) -> str | None:
        return self.notificacion_ids[0] if self.notificacion_ids else None


class _Invalido(Exception):
    pass


class _Inactiva(Exception):
    pass


class RegistrarNotificacionDeEvento:
    """Aplica la regla del evento y registra sus notificaciones pendientes, todas en una transacción.

    Un aviso a los admins se expande antes de abrir la transacción (la base no queda esperando a identity):
    pide los contactos de los admins y el de quien pide el rol. Si identity no está disponible, la
    `FallaTransitoria` se propaga y el consumidor no confirma el mensaje, que se reprocesa más tarde."""

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(self, stream: str, campos: dict[str, str]) -> EventoProcesado:
        d = self.deps
        try:
            evento = parsear_envoltorio(campos)
            avisos = aplicar_regla(evento, d.contexto_reglas)
        except VersionNoSoportada as exc:
            return EventoProcesado(ResultadoEvento.VERSION_NO_SOPORTADA, motivo=str(exc))
        except EventoInvalido as exc:
            return EventoProcesado(ResultadoEvento.INVALIDO, motivo=str(exc))
        if avisos is None:
            return EventoProcesado(ResultadoEvento.SIN_REGLA)
        try:
            destinados = self._expandir(avisos)
        except FallaDefinitiva as exc:
            return EventoProcesado(ResultadoEvento.INVALIDO, motivo=f"quien pide el rol no existe en identity: {exc}")
        if not destinados:
            if any(isinstance(a, AvisoAAdmins) for a in avisos):
                log.warning("solicitud_sin_admins", event_id=evento.event_id, event_type=evento.event_type)
                return EventoProcesado(ResultadoEvento.SIN_AVISO, motivo="no hay admins activos")
            return EventoProcesado(ResultadoEvento.SIN_AVISO)
        try:
            with d.uow() as uow:
                registradas = [self._registrar(uow, stream, evento, aviso) for aviso in destinados]
        except _Inactiva as exc:
            return EventoProcesado(ResultadoEvento.PLANTILLA_INACTIVA, motivo=str(exc))
        except _Invalido as exc:
            return EventoProcesado(ResultadoEvento.INVALIDO, motivo=str(exc))
        except EventoDuplicado:
            return EventoProcesado(ResultadoEvento.DUPLICADO)
        for n in registradas:
            d.aviso.avisar(n.id)
            log.info("notificacion_registrada", notificacion_id=n.id, event_id=evento.event_id, plantilla=n.plantilla)
        return EventoProcesado(ResultadoEvento.REGISTRADA, notificacion_ids=tuple(n.id for n in registradas))

    def _expandir(self, avisos: list[AvisoAGenerar | AvisoAAdmins]) -> list[AvisoAGenerar]:
        """Cada `AvisoAAdmins` se convierte en un aviso por admin, con los datos de quien pide."""
        destinados: list[AvisoAGenerar] = []
        for aviso in avisos:
            if isinstance(aviso, AvisoAGenerar):
                destinados.append(aviso)
                continue
            admins = self.deps.directorio.contactos_admin()
            if not admins:
                continue
            solicitante = self.deps.directorio.contacto(aviso.solicitante_id)
            parametros = {
                **aviso.parametros,
                "solicitante_nombre": solicitante.nombre or solicitante.email,
                "solicitante_email": solicitante.email,
            }
            destinados += [AvisoAGenerar(a.user_id, aviso.plantilla, parametros, aviso.canal) for a in admins]
        return destinados

    def _registrar(self, uow: UnidadDeTrabajo, stream: str, evento: Envoltorio, aviso: AvisoAGenerar) -> Notificacion:
        try:
            p = _plantilla(uow, aviso.plantilla)
        except PlantillaInvalida as exc:
            raise _Invalido(str(exc)) from exc
        if not p.activa:
            raise _Inactiva(f"La plantilla '{p.nombre}' está inactiva")
        try:
            renderizar(p, aviso.canal, aviso.parametros)
        except PlantillaInvalida as exc:
            raise _Invalido(str(exc)) from exc
        guardados, secretos = p.separar_secretos(aviso.parametros)
        n = Notificacion.por_evento(
            user_id=aviso.user_id,
            plantilla=p.nombre,
            parametros=guardados,
            stream=stream,
            event_id=evento.event_id,
            event_type=evento.event_type,
            ahora=self.deps.reloj.ahora(),
            canal=aviso.canal,
            secretos_cifrados=_cifrar(self.deps, secretos),
        )
        uow.notificaciones.agregar(n)
        return n


# --- envío directo ---


def respuesta_encolado(n: Notificacion) -> dict:
    return {"envio_id": n.id, "estado": n.estado.value, "creada_en": n.creada_en.isoformat()}


def hash_pedido(
    plantilla_nombre: str, canal: Canal, user_id: str | None, destino: str, parametros: dict[str, Any]
) -> str:
    cuerpo = json.dumps(
        {
            "plantilla": plantilla_nombre,
            "canal": canal.value,
            "user_id": user_id,
            "destino": destino,
            "parametros": parametros,
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(cuerpo.encode()).hexdigest()


class EncolarEnvioDirecto:
    """Pedido de otro servicio: se valida, se encola y se responde sin esperar la entrega (202)."""

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def __call__(
        self,
        *,
        cliente: str,
        clave: str,
        plantilla_nombre: str,
        canal: Canal,
        parametros: dict[str, Any],
        user_id: str | None = None,
        email: str | None = None,
        telefono: str | None = None,
    ) -> dict:
        d = self.deps
        try:
            destino = validar_destino(canal, email=email, telefono=telefono)
        except DestinoInvalido as exc:
            raise DatosInvalidos(str(exc), [ErrorDeCampo(exc.campo, str(exc))]) from exc
        firma = hash_pedido(plantilla_nombre, canal, user_id, destino, parametros)
        with d.uow() as uow:
            # La fila de idempotencia queda bloqueada hasta el final de la transacción: un pedido
            # simultáneo con la misma clave espera y después lee la respuesta guardada. Si el pedido no es
            # válido, la transacción se deshace y la clave queda libre.
            registro = uow.idempotencia.reservar(cliente, clave, firma)
            if registro.hash_cuerpo != firma:
                raise Conflicto("La Idempotency-Key ya se usó con otro cuerpo")
            if registro.respuesta is not None:
                return registro.respuesta
            try:
                p = _plantilla(uow, plantilla_nombre)
                renderizar(p, canal, parametros)
            except PlantillaInvalida as exc:
                raise DatosInvalidos(str(exc), exc.errores) from exc
            guardados, secretos = p.separar_secretos(parametros)
            n = Notificacion.directa(
                user_id=user_id,
                plantilla=p.nombre,
                parametros=guardados,
                cliente=cliente,
                canal=canal,
                destino=destino,
                ahora=d.reloj.ahora(),
                secretos_cifrados=_cifrar(d, secretos),
            )
            uow.notificaciones.agregar(n)
            respuesta = respuesta_encolado(n)
            uow.idempotencia.completar(cliente, clave, n.id, respuesta)
        d.aviso.avisar(n.id)
        log.info("envio_encolado", notificacion_id=n.id, cliente=cliente, plantilla=n.plantilla, canal=canal.value)
        return respuesta


# --- entrega ---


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

    def _destino(self, n: Notificacion) -> str:
        if n.destino:
            return n.destino
        if n.user_id is None or n.canal is not Canal.EMAIL:
            raise FallaDefinitiva("destinatario_inexistente")
        return self.deps.directorio.contacto(n.user_id).email

    def entregar_una(self) -> bool:
        d = self.deps
        with d.uow() as uow:
            n = uow.notificaciones.tomar_pendiente(d.reloj.ahora())
            if n is None:
                return False
            version: int | None = None
            try:
                parametros = dict(n.parametros)
                if n.secretos_cifrados:
                    try:
                        parametros |= d.cifrador.descifrar(n.secretos_cifrados)
                    except SecretoIlegible as exc:
                        raise FallaDefinitiva("secreto_ilegible") from exc
                try:
                    p = _plantilla(uow, n.plantilla)
                    mensaje = renderizar(p, n.canal, parametros)
                except PlantillaInvalida as exc:
                    raise FallaDefinitiva(f"plantilla_invalida: {exc}") from exc
                version = p.version
                d.canales[n.canal].enviar(self._destino(n), mensaje)
            except FallaDefinitiva as exc:
                n.registrar_falla_definitiva(_motivo(exc))
                log.warning("notificacion_fallida", notificacion_id=n.id, canal=n.canal.value, error=n.ultimo_error)
            except FallaTransitoria as exc:
                n.registrar_falla_transitoria(
                    _motivo(exc), d.reloj.ahora(), base_segundos=d.backoff_segundos, max_intentos=d.max_intentos
                )
                log.info(
                    "notificacion_reintento" if not n.final else "notificacion_fallida",
                    notificacion_id=n.id,
                    canal=n.canal.value,
                    intentos=n.intentos,
                    error=n.ultimo_error,
                )
            else:
                n.marcar_enviada(d.reloj.ahora(), plantilla_version=version)
                log.info(
                    "notificacion_enviada",
                    notificacion_id=n.id,
                    plantilla=n.plantilla,
                    canal=n.canal.value,
                    intentos=n.intentos,
                )
            uow.notificaciones.guardar(n)
            return True


# --- registro ---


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
