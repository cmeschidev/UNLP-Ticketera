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
def cliente(redis_url):
    c = crear_cliente_redis(redis_url)
    c.flushdb()
    yield c
    c.flushdb()
    c.close()


@pytest.fixture
def cache(cliente):
    return CacheRedis(cliente)


def esperar_clave(cliente, clave, plazo=2.0):
    """Las escrituras corren en segundo plano: espera a que la clave aparezca."""
    limite = time.monotonic() + plazo
    while cliente.get(clave) is None:
        assert time.monotonic() < limite, f"{clave} no se escribió"
        time.sleep(0.01)


def test_guardar_obtener_y_expiracion(cache, cliente):
    assert cache.obtener("k", "candidatos") is None
    cache.guardar("k", "valor", 60)
    esperar_clave(cliente, "k")
    assert cache.obtener("k", "candidatos") == "valor"
    cache.guardar("corta", "v", 1)
    esperar_clave(cliente, "corta")
    time.sleep(1.2)
    assert cache.obtener("corta", "candidatos") is None
    stats = cache.estadisticas()
    assert stats["datos"]["candidatos"]["aciertos"] == 1
    assert stats["datos"]["candidatos"]["fallos"] == 2


def test_borrar_con_patron_solo_afecta_al_usuario(cache, cliente):
    for clave, valor in (("u-1:a", "1"), ("u-1:b", "2"), ("u-2:a", "3")):
        cache.guardar(f"recommendations:cache:resultado:{clave}", valor, 60)
        esperar_clave(cliente, f"recommendations:cache:resultado:{clave}")
    cache.borrar_con_patron("recommendations:cache:resultado:u-1:*")
    assert cache.obtener("recommendations:cache:resultado:u-1:a", "resultados") is None
    assert cache.obtener("recommendations:cache:resultado:u-2:a", "resultados") == "3"


def test_la_lectura_cuenta_en_redis_en_el_mismo_viaje(cache, cliente):
    cache.obtener("k", "ventas")
    cliente.set("k", "v")
    assert cache.obtener("k", "ventas") == "v"
    assert cliente.get("recommendations:cache:stats:ventas:aciertos") == "1"
    assert cliente.get("recommendations:cache:stats:ventas:fallos") == "1"
