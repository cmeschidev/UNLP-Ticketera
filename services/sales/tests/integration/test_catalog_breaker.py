"""El circuito hacia catalog vive en Redis: todas las instancias de sales lo comparten."""

from datetime import timedelta

import httpx
import pybreaker
import pytest

from sales.domain.errores import CatalogoNoDisponible
from sales.domain.listado import ParametrosProvisorios
from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker
from sales.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration


def test_circuito_compartido_en_redis(redis_url):
    raw = crear_cliente_redis(redis_url, decode_responses=False)
    raw.flushdb()
    llamadas = []

    def caido(request):
        llamadas.append(request)
        return httpx.Response(503)

    def instancia():
        http = CatalogoHttp(
            "http://catalog",
            provisorios=ParametrosProvisorios(timedelta(hours=3), "o-1"),
            client=httpx.Client(transport=httpx.MockTransport(caido)),
        )
        return CatalogoResiliente(
            http, crear_breaker(crear_cliente_redis(redis_url, decode_responses=False)), esperar=False, intentos=1
        )

    a, b = instancia(), instancia()
    assert isinstance(a.breaker._state_storage, pybreaker.CircuitRedisStorage)
    for _ in range(5):
        with pytest.raises(CatalogoNoDisponible):
            a.listar()
    total = len(llamadas)

    # La otra instancia ve el circuito abierto y no llama a catalog.
    with pytest.raises(CatalogoNoDisponible, match="circuito"):
        b.listar()
    assert len(llamadas) == total
    assert any(b"sales:breaker:catalog" in k for k in raw.keys("*"))
    raw.flushdb()
