"""Rate limit del login en Redis: ventana fija con `INCR` + `EXPIRE NX`.

| Clave | Ventana | Límite | Cuenta |
|---|---|---|---|
| `identity:ratelimit:login:ip:<ip>` | 60 s | 30 | todos los intentos |
| `identity:ratelimit:login:email:<sha256(email)>` | 15 min | 5 | solo los fallidos |

Cualquier error de Redis se informa como `LimitadorNoDisponible`: el caso de uso sigue sin
límite (fail-open) y registra una advertencia.
"""

import hashlib

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from identity.application.ports import LimitadorNoDisponible

PREFIX = "identity:ratelimit:login"


def crear_cliente_redis(url: str, *, timeout_seconds: float = 0.5) -> redis.Redis:
    """Cliente con timeouts cortos y sin reintentos propios: con Redis caído, el login sigue
    enseguida (fail-open) y el relay del outbox aplica su propio backoff."""
    return redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
        retry=Retry(NoBackoff(), 0),
        health_check_interval=0,
    )


class RedisRateLimiter:
    def __init__(
        self,
        client: redis.Redis,
        *,
        ip_limit: int = 30,
        ip_window_seconds: int = 60,
        email_limit: int = 5,
        email_window_seconds: int = 900,
    ) -> None:
        self.client = client
        self.ip_limit = ip_limit
        self.ip_window = ip_window_seconds
        self.email_limit = email_limit
        self.email_window = email_window_seconds

    @staticmethod
    def _ip_key(ip: str) -> str:
        return f"{PREFIX}:ip:{ip}"

    @staticmethod
    def _email_key(email: str) -> str:
        return f"{PREFIX}:email:{hashlib.sha256(email.encode('utf-8')).hexdigest()}"

    def _ttl(self, key: str, window: int) -> int:
        ttl = self.client.ttl(key)
        return int(ttl) if ttl and ttl > 0 else window

    def registrar_intento(self, ip: str, email: str) -> int | None:
        try:
            ip_key, email_key = self._ip_key(ip), self._email_key(email)
            pipe = self.client.pipeline(transaction=False)
            pipe.incr(ip_key)
            pipe.expire(ip_key, self.ip_window, nx=True)
            pipe.get(email_key)
            intentos_ip, _, fallos_email = pipe.execute()
            if int(intentos_ip) > self.ip_limit:
                return self._ttl(ip_key, self.ip_window)
            if fallos_email is not None and int(fallos_email) >= self.email_limit:
                return self._ttl(email_key, self.email_window)
            return None
        except redis.RedisError as exc:
            raise LimitadorNoDisponible() from exc

    def registrar_fallo(self, email: str) -> None:
        try:
            key = self._email_key(email)
            pipe = self.client.pipeline(transaction=False)
            pipe.incr(key)
            pipe.expire(key, self.email_window, nx=True)
            pipe.execute()
        except redis.RedisError as exc:
            raise LimitadorNoDisponible() from exc
