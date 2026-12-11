"""El limitador de invitados deja pasar si Redis falla (fail-open, design D5)."""

import redis

from sales.infrastructure.limitador_redis import LimitadorRedis, Limite


class RedisCaido:
    def pipeline(self, transaction=False):
        raise redis.ConnectionError("sin redis")


class RespuestaRara:
    """Un cliente que falla con algo que no es un `RedisError`."""

    def pipeline(self, transaction=False):
        raise TimeoutError("timeout")


def test_redis_caido_deja_pasar():
    limitador = LimitadorRedis(RedisCaido(), {"reservas": Limite(1, 60)})
    for _ in range(5):
        limitador.consumir("reservas", "10.0.0.1")


def test_cualquier_falla_deja_pasar():
    limitador = LimitadorRedis(RespuestaRara(), {"tokens": Limite(1, 60)})
    for _ in range(5):
        limitador.consumir("tokens", "10.0.0.1")
