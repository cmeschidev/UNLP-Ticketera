"""Cliente de Redis del servicio."""

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry


def crear_cliente_redis(
    url: str,
    *,
    timeout_seconds: float = 0.5,
    decode_responses: bool = True,
    connect_timeout_seconds: float | None = None,
    max_connections: int | None = None,
) -> redis.Redis:
    """Cliente con timeouts cortos y sin reintentos propios: si Redis no responde, quien lo usa
    se entera enseguida y aplica su propio comportamiento degradado. `connect_timeout_seconds`
    acota aparte la conexión (por defecto, el mismo valor que `timeout_seconds`) y
    `max_connections`, el tamaño del pool de conexiones (por defecto, el de redis-py)."""
    return redis.Redis.from_url(
        url,
        decode_responses=decode_responses,
        socket_connect_timeout=connect_timeout_seconds if connect_timeout_seconds is not None else timeout_seconds,
        socket_timeout=timeout_seconds,
        retry=Retry(NoBackoff(), 0),
        health_check_interval=0,
        **({"max_connections": max_connections} if max_connections is not None else {}),
    )
