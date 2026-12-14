"""Aviso de encolado por Redis Streams y worker de entrega.

La cola es la tabla `notificacion` (durable). El stream `notifications:cola` solo despierta a los workers
para que no esperen al próximo sondeo:

- `AvisoRedis.avisar(id)`: `XADD notifications:cola MAXLEN ~ 1000 * envio_id <id>` después del commit.
  Si Redis falla, solo registra: el sondeo entrega igual.
- `EsperaDeAvisos.esperar(segundos)`: `XREAD BLOCK` desde el último id visto; devuelve si llegó algo.
  Si Redis falla, duerme el intervalo (sondeo).
- `WorkerDeEntrega`: entrega hasta vaciar lo que está listo, espera un aviso o el intervalo, y repite.
  Al arrancar entrega lo pendiente que haya quedado de antes.
"""

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import redis

from ticketera_logging import get_logger

log = get_logger("notifications.cola")

STREAM_COLA = "notifications:cola"
MAXLEN_COLA = 1000


class AvisoRedis:
    def __init__(self, client: redis.Redis) -> None:
        self.client = client

    def avisar(self, envio_id: str) -> None:
        try:
            self.client.xadd(STREAM_COLA, {"envio_id": envio_id}, maxlen=MAXLEN_COLA, approximate=True)
        except redis.RedisError as exc:
            log.warning("aviso_cola_fallido", envio_id=envio_id, error_type=type(exc).__name__)


@dataclass
class EsperaDeAvisos:
    """Espera bloqueante de avisos. El cliente necesita un timeout de socket mayor que `segundos`."""

    client: redis.Redis
    dormir: Callable[[float], None] = time.sleep
    _ultimo_id: str | None = field(default=None, init=False)

    def _posicion(self) -> str:
        if self._ultimo_id is None:
            ultimos = self.client.xrevrange(STREAM_COLA, count=1)
            self._ultimo_id = ultimos[0][0] if ultimos else "0-0"
        return self._ultimo_id

    def esperar(self, segundos: float) -> bool:
        try:
            respuesta = self.client.xread({STREAM_COLA: self._posicion()}, block=int(segundos * 1000), count=100)
        except redis.RedisError as exc:
            log.warning("espera_cola_sin_redis", error_type=type(exc).__name__, sondeo_en=segundos)
            self._ultimo_id = None
            self.dormir(segundos)
            return False
        for _stream, mensajes in respuesta or []:
            if mensajes:
                self._ultimo_id = mensajes[-1][0]
                return True
        return False


@dataclass
class WorkerDeEntrega:
    entregar: Callable[[], int]
    lote: int
    espera: EsperaDeAvisos
    intervalo: float
    max_backoff: float = 60.0

    def _vaciar(self) -> int:
        total = 0
        while True:
            n = self.entregar()
            total += n
            if n < self.lote:
                return total

    async def run(self, stop: asyncio.Event) -> None:
        backoff = 0.0
        while not stop.is_set():
            try:
                entregadas = await asyncio.to_thread(self._vaciar)
                if entregadas:
                    log.info("entrega_ejecutada", procesados=entregadas)
                backoff = 0.0
            except Exception as exc:  # noqa: BLE001 - la base caída no tiene que matar al worker
                backoff = min(max(backoff * 2, 1.0), self.max_backoff)
                log.warning("entrega_fallida", error_type=type(exc).__name__, reintento_en=backoff)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=backoff)
                continue
            if stop.is_set():
                break
            await asyncio.to_thread(self.espera.esperar, self.intervalo)
