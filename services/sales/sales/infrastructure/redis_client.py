"""Cliente de Redis del servicio."""

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry


def crear_cliente_redis(url: str, *, timeout_seconds: float = 0.5, decode_responses: bool = True) -> redis.Redis:
    """Cliente con timeouts cortos y sin reintentos propios: si Redis no responde, quien lo usa
    se entera enseguida y aplica su propio comportamiento degradado."""
    return redis.Redis.from_url(
        url,
        decode_responses=decode_responses,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
        retry=Retry(NoBackoff(), 0),
        health_check_interval=0,
    )
