"""Locks rápidos en Redis para las reservas (design D3).

- `SET <clave> <token> NX PX <ttl>` en orden determinístico: asientos por id y después sectores
  generales por id. Se toman antes de abrir la transacción de PostgreSQL.
- Asiento tomado por otro token → `AsientosNoDisponibles` en el acto (se sueltan los ya tomados).
- Sector general tomado → reintenta cada `intervalo_ms` hasta la espera máxima; si se agota, sigue
  **sin** ese lock y la decide PostgreSQL (la espera nunca es un error).
- El token se deriva de (usuario, K1): un lock con el propio token se considera propio.
- Redis caído o lento: se sigue sin locks. Un `SET NX PX` en un único Redis no es Redlock: es una
  optimización; la garantía son el `FOR UPDATE`, el `UPDATE` condicional y los `CHECK`.
"""

import time
from collections.abc import Callable, Sequence

import redis

from ticketera_logging import get_logger

from sales.domain.errores import AsientosNoDisponibles
from sales.domain.puertos import LocksTomados

log = get_logger("sales.locks")

PREFIJO_ASIENTO = "sales:lock:asiento:"
PREFIJO_SECTOR = "sales:lock:sector:"
TTL_MS = 5_000
INTERVALO_MS = 25

# Borra la clave solo si sigue teniendo el token de quien la tomó.
_LIBERAR = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


class LocksRedis:
    def __init__(
        self,
        client: redis.Redis,
        *,
        ttl_ms: int = TTL_MS,
        intervalo_ms: int = INTERVALO_MS,
        dormir: Callable[[float], None] = time.sleep,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client
        self.ttl_ms = ttl_ms
        self.intervalo_ms = intervalo_ms
        self.dormir = dormir
        self.reloj = reloj

    def adquirir(
        self, asientos: Sequence[int], sectores: Sequence[int], token: str, espera_sector_ms: int
    ) -> LocksTomados:
        tomadas: list[str] = []
        try:
            for asiento in sorted(asientos):
                clave = f"{PREFIJO_ASIENTO}{asiento}"
                tomado = self._tomar(clave, token)
                if tomado is None:
                    self.liberar(LocksTomados(tuple(tomadas), token))
                    raise AsientosNoDisponibles([asiento], f"el asiento {asiento} se está reservando en otra solicitud")
                if tomado:
                    tomadas.append(clave)
            for sector in sorted(sectores):
                clave = f"{PREFIJO_SECTOR}{sector}"
                limite = self.reloj() + espera_sector_ms / 1000
                while True:
                    tomado = self._tomar(clave, token)
                    if tomado is not None:
                        if tomado:
                            tomadas.append(clave)
                        break
                    if self.reloj() >= limite:
                        log.info("redis_lock_espera_agotada", sector_evento_id=sector, espera_ms=espera_sector_ms)
                        break
                    self.dormir(self.intervalo_ms / 1000)
        except redis.RedisError as exc:
            log.warning("redis_lock_no_disponible", error_type=type(exc).__name__)
        return LocksTomados(tuple(tomadas), token)

    def _tomar(self, clave: str, token: str) -> bool | None:
        """True: lo tomó esta solicitud. False: ya era propio (mismo token). None: lo tiene otra."""
        if self.client.set(clave, token, nx=True, px=self.ttl_ms):
            return True
        actual = self.client.get(clave)
        if isinstance(actual, bytes):
            actual = actual.decode()
        return False if actual == token else None

    def liberar(self, tomados: LocksTomados) -> None:
        for clave in tomados.claves:
            try:
                self.client.eval(_LIBERAR, 1, clave, tomados.token)
            except redis.RedisError as exc:
                log.warning("redis_lock_no_liberado", error_type=type(exc).__name__)
                return  # el TTL lo libera


class SinLocks:
    """Para tests y para correr sin Redis: no toma nada."""

    def adquirir(self, asientos, sectores, token, espera_sector_ms) -> LocksTomados:
        return LocksTomados((), token)

    def liberar(self, tomados: LocksTomados) -> None:
        return None
