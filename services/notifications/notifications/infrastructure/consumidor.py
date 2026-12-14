"""Consumidor de Redis Streams con el grupo `notifications`.

- Al arrancar crea el grupo de cada stream con regla (`XGROUP CREATE ... $ MKSTREAM`, ignora `BUSYGROUP`) y
  borra los consumidores de reinicios anteriores que no tienen mensajes pendientes (el nombre cambia con el
  pid, así que cada reinicio deja uno). Sin streams que leer, no hace nada hasta que se detiene.
- Lee con `XREADGROUP` y confirma (`XACK`) recién después de registrar el resultado. Si la base o identity
  fallan (por ejemplo, al buscar los admins de una solicitud de rol), no confirma: el mensaje queda
  pendiente y se vuelve a procesar.
- Cada `intervalo_reclamo` reclama (`XAUTOCLAIM`) los mensajes que otro consumidor dejó sin confirmar por
  más de `reclamo_ms`.
- Si Redis no responde, espera con backoff (1 s → 30 s) sin terminar el proceso.

El cliente de Redis del consumidor necesita un timeout de socket mayor que el bloqueo de `XREADGROUP`.
"""

import asyncio
import contextlib
import os
import socket
import time

import redis

from notifications.application.casos import RegistrarNotificacionDeEvento, ResultadoEvento
from ticketera_logging import get_logger

log = get_logger("notifications.consumidor")

GRUPO = "notifications"


def nombre_consumidor() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


class ConsumidorDeEventos:
    def __init__(
        self,
        client: redis.Redis,
        registrar: RegistrarNotificacionDeEvento,
        streams: list[str],
        *,
        consumidor: str | None = None,
        bloqueo_ms: int = 2000,
        lote: int = 10,
        reclamo_ms: int = 60_000,
        intervalo_reclamo: float = 30.0,
        max_backoff: float = 30.0,
    ) -> None:
        self.client = client
        self.registrar = registrar
        self.streams = streams
        self.consumidor = consumidor or nombre_consumidor()
        self.bloqueo_ms = bloqueo_ms
        self.lote = lote
        self.reclamo_ms = reclamo_ms
        self.intervalo_reclamo = intervalo_reclamo
        self.max_backoff = max_backoff

    def asegurar_grupos(self) -> None:
        for stream in self.streams:
            try:
                self.client.xgroup_create(stream, GRUPO, id="$", mkstream=True)
                log.info("grupo_creado", stream=stream, grupo=GRUPO)
            except redis.ResponseError as exc:
                if "BUSYGROUP" not in str(exc):
                    raise
            self._borrar_consumidores_viejos(stream)

    def _borrar_consumidores_viejos(self, stream: str) -> None:
        """Borra los consumidores sin pendientes que no leen hace más de `reclamo_ms`. Uno con pendientes se
        conserva: sus mensajes los reclama `XAUTOCLAIM`."""
        borrados = 0
        for info in self.client.xinfo_consumers(stream, GRUPO):
            nombre = _texto(info["name"])
            if nombre != self.consumidor and int(info["pending"]) == 0 and int(info["idle"]) >= self.reclamo_ms:
                self.client.xgroup_delconsumer(stream, GRUPO, nombre)
                borrados += 1
        if borrados:
            log.info("consumidores_borrados", stream=stream, cantidad=borrados)

    def procesar_lote(self) -> int:
        respuesta = self.client.xreadgroup(
            GRUPO, self.consumidor, dict.fromkeys(self.streams, ">"), count=self.lote, block=self.bloqueo_ms
        )
        procesados = 0
        for stream, mensajes in respuesta or []:
            for message_id, campos in mensajes:
                self._procesar(_texto(stream), _texto(message_id), campos)
                procesados += 1
        return procesados

    def reclamar(self) -> int:
        reclamados = 0
        for stream in self.streams:
            inicio = "0-0"
            while True:
                siguiente, mensajes, *_ = self.client.xautoclaim(
                    stream, GRUPO, self.consumidor, min_idle_time=self.reclamo_ms, start_id=inicio, count=self.lote
                )
                for message_id, campos in mensajes:
                    if campos is None:  # el mensaje se borró del stream: solo se confirma
                        self.client.xack(stream, GRUPO, message_id)
                        continue
                    self._procesar(stream, _texto(message_id), campos)
                    reclamados += 1
                inicio = _texto(siguiente)
                if inicio == "0-0" or not mensajes:
                    break
        if reclamados:
            log.info("mensajes_reclamados", cantidad=reclamados)
        return reclamados

    def _procesar(self, stream: str, message_id: str, campos: dict) -> None:
        campos = {_texto(k): _texto(v) for k, v in campos.items()}
        r = self.registrar(stream, campos)  # si la base falla, lanza y el mensaje no se confirma
        if r.resultado in (ResultadoEvento.INVALIDO, ResultadoEvento.VERSION_NO_SOPORTADA):
            log.warning(
                "version_no_soportada" if r.resultado is ResultadoEvento.VERSION_NO_SOPORTADA else "evento_invalido",
                stream=stream,
                message_id=message_id,
                motivo=r.motivo,
            )
        elif r.resultado is ResultadoEvento.SIN_REGLA:
            log.info("evento_sin_regla", stream=stream, message_id=message_id, event_type=campos.get("event_type"))
        elif r.resultado is ResultadoEvento.SIN_AVISO:
            log.info("evento_sin_aviso", stream=stream, message_id=message_id, event_type=campos.get("event_type"))
        elif r.resultado is ResultadoEvento.PLANTILLA_INACTIVA:
            log.info("plantilla_inactiva", stream=stream, message_id=message_id, motivo=r.motivo)
        self.client.xack(stream, GRUPO, message_id)

    async def run(self, stop: asyncio.Event) -> None:
        if not self.streams:
            log.info("consumidor_sin_streams")
            await stop.wait()
            return
        espera = 0.0
        grupos_listos = False
        ultimo_reclamo = 0.0
        while not stop.is_set():
            try:
                if not grupos_listos:
                    await asyncio.to_thread(self.asegurar_grupos)
                    grupos_listos = True
                if time.monotonic() - ultimo_reclamo >= self.intervalo_reclamo:
                    await asyncio.to_thread(self.reclamar)
                    ultimo_reclamo = time.monotonic()
                await asyncio.to_thread(self.procesar_lote)
                espera = 0.0
            except Exception as exc:  # noqa: BLE001 - Redis o la base caídos no tienen que matar al consumidor
                espera = min(max(espera * 2, 1.0), self.max_backoff)
                log.warning("consumidor_error", error_type=type(exc).__name__, reintento_en=espera)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=espera)


def _texto(valor: object) -> str:
    return valor.decode() if isinstance(valor, bytes) else str(valor)
