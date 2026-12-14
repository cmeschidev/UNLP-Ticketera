"""Caché contra Redis real (testcontainers): TTL, invalidación por patrón y estadísticas."""

import time

import pytest
from testcontainers.community.redis import RedisContainer

from recommendations.infrastructure.cache import CacheRedis
from recommendations.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration


@pytest.fixture(scope="session")
def redis_url():
    container = RedisContainer("redis:7-alpine").start()
    yield f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0"
    container.stop()


@pytest.fixture
def cache(redis_url):
    cliente = crear_cliente_redis(redis_url)
    cliente.flushdb()
    yield CacheRedis(cliente)
    cliente.flushdb()
    cliente.close()


def test_guardar_obtener_y_expiracion(cache):
    assert cache.obtener("k", "candidatos") is None
    cache.guardar("k", "valor", 60)
    assert cache.obtener("k", "candidatos") == "valor"
    cache.guardar("corta", "v", 1)
    time.sleep(1.2)
    assert cache.obtener("corta", "candidatos") is None
    stats = cache.estadisticas()
    assert stats["datos"]["candidatos"]["aciertos"] == 1
    assert stats["datos"]["candidatos"]["fallos"] == 2


def test_borrar_con_patron_solo_afecta_al_usuario(cache):
    cache.guardar("recommendations:cache:resultado:u-1:a", "1", 60)
    cache.guardar("recommendations:cache:resultado:u-1:b", "2", 60)
    cache.guardar("recommendations:cache:resultado:u-2:a", "3", 60)
    cache.borrar_con_patron("recommendations:cache:resultado:u-1:*")
    assert cache.obtener("recommendations:cache:resultado:u-1:a", "resultados") is None
    assert cache.obtener("recommendations:cache:resultado:u-2:a", "resultados") == "3"
