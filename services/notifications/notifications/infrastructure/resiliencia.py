"""Circuit breakers y el loop asincrónico en un hilo para el token de servicio.

- Breakers por dependencia (`identity`, `smtp`) con estado en Redis bajo `notifications:breaker:<nombre>`,
  compartido entre procesos. Si Redis no responde al crearlo, en memoria (fail-open).
  Las fallas definitivas no cuentan: un destinatario inexistente no abre el circuito.
- `LoopEnHilo`: `ServiceTokenProvider` de `ticketera-auth` es asincrónico y la entrega corre en hilos
  (código sincrónico). Un loop propio en un hilo de fondo ejecuta esas corrutinas y deja el token en
  caché en un único loop.
"""

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any, TypeVar

import pybreaker
import redis

from notifications.domain.puertos import FallaDefinitiva
from ticketera_logging import get_logger

log = get_logger("notifications.resiliencia")
T = TypeVar("T")

FAIL_MAX = 5
RESET_TIMEOUT = 30


def crear_breaker(nombre: str, client: redis.Redis | None) -> pybreaker.CircuitBreaker:
    storage: pybreaker.CircuitBreakerStorage
    try:
        if client is None:
            raise redis.RedisError("sin cliente")
        storage = pybreaker.CircuitRedisStorage(
            pybreaker.STATE_CLOSED, client, namespace=f"notifications:breaker:{nombre}"
        )
    except redis.RedisError as exc:
        log.warning("breaker_en_memoria", dependencia=nombre, error_type=type(exc).__name__)
        storage = pybreaker.CircuitMemoryStorage(pybreaker.STATE_CLOSED)
    return pybreaker.CircuitBreaker(
        fail_max=FAIL_MAX, reset_timeout=RESET_TIMEOUT, exclude=[FallaDefinitiva], state_storage=storage, name=nombre
    )


class LoopEnHilo:
    """Un event loop corriendo en un hilo daemon; `ejecutar` corre una corrutina ahí y espera el resultado."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def _asegurar(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                threading.Thread(target=loop.run_forever, name="notifications-loop", daemon=True).start()
                self._loop = loop
            return self._loop

    def ejecutar(self, coro: Coroutine[Any, Any, T], timeout: float) -> T:
        return asyncio.run_coroutine_threadsafe(coro, self._asegurar()).result(timeout)
