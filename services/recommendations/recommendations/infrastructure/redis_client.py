"""Cliente de Redis del servicio (mismo patrón que notifications, timeouts del ADR-0003)."""

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry


def crear_cliente_redis(url: str, *, timeout_seconds: float = 0.5, connect_timeout_seconds: float = 0.2) -> redis.Redis:
    """Cliente con timeouts cortos y sin reintentos propios: si Redis no responde, quien lo usa
    se entera enseguida y aplica su comportamiento degradado (ADR-0003: 0,5 s / 0,2 s)."""
    return redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=connect_timeout_seconds,
        socket_timeout=timeout_seconds,
        retry=Retry(NoBackoff(), 0),
        health_check_interval=0,
    )
