"""`CacheDeInventarioRedis` contra un Redis real (testcontainers): copia, contadores, escritura
ordenada, plazo total, corte y recuperación (design D3, D9, D10 y D11).

Usa la base 15 de Redis para no cruzarse con los locks y límites de los otros tests. Los escenarios
que detienen o pausan Redis usan un contenedor propio.
"""

import contextlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
import redis
from fabricas import config
from testcontainers.community.redis import RedisContainer

from sales.domain.inventario import InventarioDeEvento
from sales.infrastructure.cache_inventario import (
    CLAVE_ACIERTOS,
    CLAVE_FALLOS,
    OPERACIONES_EN_CURSO,
    PREFIJO,
    CacheDeInventarioRedis,
)
from sales.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration

REDIS_CAIDO = "redis://127.0.0.1:1/0"
PLAZO = 0.5
MARGEN = 0.25  # hilos, GIL y Docker: holgura sobre el plazo para quien espera


class Reloj:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def cliente_de(url: str) -> redis.Redis:
    return crear_cliente_redis(
        url,
        timeout_seconds=PLAZO,
        connect_timeout_seconds=0.2,
        decode_responses=False,
        max_connections=OPERACIONES_EN_CURSO,
    )


@pytest.fixture
def cliente(redis_url):
    client = cliente_de(redis_url.rsplit("/", 1)[0] + "/15")
    client.flushdb()
    yield client
    client.flushdb()


@pytest.fixture
def propio():
    """Redis propio, para pausarlo o detenerlo sin tocar el de los demás tests."""
    contenedor = RedisContainer("redis:7-alpine").start()
    url = f"redis://{contenedor.get_container_host_ip()}:{contenedor.get_exposed_port(6379)}/0"
    yield contenedor, url
    with contextlib.suppress(Exception):  # no estaba pausado
        contenedor.get_wrapped_container().unpause()
    with contextlib.suppress(Exception):  # ya estaba detenido
        contenedor.stop()


def _inventario(evento_id: str = "101") -> InventarioDeEvento:
    return InventarioDeEvento.desde_configuracion(config(int(evento_id)))


def _contadores(client) -> tuple[int, int]:
    return tuple(int(v or 0) for v in client.mget(CLAVE_ACIERTOS, CLAVE_FALLOS))


def _pausar(url: str, ms: int) -> None:
    """`CLIENT PAUSE`: Redis vivo que no contesta durante `ms` (Redis lento)."""
    redis.Redis.from_url(url).execute_command("CLIENT", "PAUSE", ms, "ALL")


def _cronometrar(fn):
    t = time.perf_counter()
    resultado = fn()
    return resultado, time.perf_counter() - t


# --- copia y contadores -------------------------------------------------------------------------


def test_fallo_y_despues_acierto(cliente):
    cache = CacheDeInventarioRedis(cliente)
    inv = _inventario()

    assert cache.leer("101") is None
    cache.escribir(inv, time.time_ns())
    assert cache.leer("101") == inv

    assert _contadores(cliente) == (1, 1)
    assert cache.contadores() == (1, 1)
    assert cache.errores == 0


def test_la_copia_vence_a_los_5_segundos(cliente):
    CacheDeInventarioRedis(cliente).escribir(_inventario(), time.time_ns())
    assert 0 < cliente.ttl(PREFIJO + "101") <= 5


def test_la_copia_vencida_es_un_fallo(cliente):
    cache = CacheDeInventarioRedis(cliente, ttl_segundos=1)
    cache.escribir(_inventario(), time.time_ns())
    time.sleep(1.2)
    assert cache.leer("101") is None
    assert _contadores(cliente) == (0, 1)


def test_contadores_exactos_con_100_lecturas_concurrentes(cliente):
    cache = CacheDeInventarioRedis(cliente)
    cache.escribir(_inventario(), time.time_ns())
    with ThreadPoolExecutor(max_workers=20) as pool:
        leidos = list(pool.map(lambda _: cache.leer("101"), range(100)))
    assert all(x is not None for x in leidos)

    with ThreadPoolExecutor(max_workers=20) as pool:
        list(pool.map(lambda _: cache.leer("no-existe"), range(100)))

    assert _contadores(cliente) == (100, 100)
    assert cache.errores == 0


def test_copia_ilegible_es_un_fallo(cliente):
    cliente.hset(PREFIJO + "101", mapping={"v": "0", "d": b"{roto"})
    cache = CacheDeInventarioRedis(cliente)
    assert cache.leer("101") is None
    assert _contadores(cliente) == (0, 1)
    assert cache.errores == 0


def test_copia_de_la_version_anterior_cuenta_como_fallo_y_se_reemplaza(cliente):
    cliente.set(PREFIJO + "101", b"copia string de la primera version")
    cache = CacheDeInventarioRedis(cliente)
    assert cache.leer("101") is None
    assert cache.errores == 0

    inv = _inventario()
    cache.escribir(inv, time.time_ns())
    assert cache.leer("101") == inv
    assert _contadores(cliente) == (1, 1)


# --- escritura ordenada (design D10) ------------------------------------------------------------


def test_una_escritura_con_marca_vieja_no_pisa_una_nueva(cliente):
    cache = CacheDeInventarioRedis(cliente)
    vieja, nueva = _inventario(), replace(_inventario(), nombre="Leído después")

    cache.escribir(nueva, 2_000)
    cache.escribir(vieja, 1_000)  # leyó antes, terminó después

    assert cache.leer("101") == nueva
    cache.escribir(replace(nueva, nombre="Más nueva"), 3_000)
    assert cache.leer("101").nombre == "Más nueva"


def test_marcas_de_distinta_cantidad_de_digitos_se_comparan_bien(cliente):
    cache = CacheDeInventarioRedis(cliente)
    cache.escribir(replace(_inventario(), nombre="nueva"), 10_000)
    cache.escribir(replace(_inventario(), nombre="vieja"), 9_999)
    assert cache.leer("101").nombre == "nueva"


# --- Redis caído, detenido, lento y con DNS lento (design D9) ------------------------------------


def test_redis_caido_no_corta_y_cuenta_errores():
    cache = CacheDeInventarioRedis(cliente_de(REDIS_CAIDO))
    assert cache.leer("101") is None
    cache.escribir(_inventario(), time.time_ns())  # no lanza
    assert cache.contadores() is None
    assert cache.errores == 3


def test_redis_detenido_con_10_consultas_simultaneas_cada_una_termina_en_el_plazo(propio):
    contenedor, url = propio
    cache = CacheDeInventarioRedis(cliente_de(url))
    cache.escribir(_inventario(), time.time_ns())
    assert cache.leer("101") is not None
    contenedor.stop()

    with ThreadPoolExecutor(max_workers=10) as pool:
        tiempos = list(pool.map(lambda _: _cronometrar(lambda: cache.leer("101")), range(10)))

    assert all(r is None for r, _ in tiempos)
    assert max(t for _, t in tiempos) < PLAZO + MARGEN, tiempos
    assert cache.errores >= 5 and cache.corte.estado == "abierto"


def test_redis_vivo_pero_lento_se_abandona_en_el_plazo(propio):
    _, url = propio
    cache = CacheDeInventarioRedis(cliente_de(url))
    cache.escribir(_inventario(), time.time_ns())
    _pausar(url, 2000)

    resultado, demora = _cronometrar(lambda: cache.leer("101"))

    assert resultado is None and demora < PLAZO + MARGEN
    assert cache.errores == 1
    time.sleep(2.2)  # termina la pausa: la caché vuelve a responder
    assert cache.leer("101") is not None


def test_dns_lento_se_abandona_en_el_plazo(monkeypatch):
    import socket

    original = socket.getaddrinfo

    def lento(host, *args, **kwargs):
        if host == "redis-lento.test":
            time.sleep(3)
            raise socket.gaierror(-2, "Name or service not known")
        return original(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", lento)
    cache = CacheDeInventarioRedis(cliente_de("redis://redis-lento.test:6379/0"))

    with ThreadPoolExecutor(max_workers=10) as pool:
        tiempos = list(pool.map(lambda _: _cronometrar(lambda: cache.leer("101")), range(10)))

    assert all(r is None for r, _ in tiempos)
    assert max(t for _, t in tiempos) < PLAZO + MARGEN, tiempos
    # Sin acumulación: como mucho 8 hilos de la caché, aunque haya 10 pedidos colgados.
    assert len(cache.ejecutor._pool._threads) <= OPERACIONES_EN_CURSO


def test_50_consultas_con_redis_colgado_no_pasan_de_8_conexiones(propio):
    contenedor, url = propio
    client = cliente_de(url)
    cache = CacheDeInventarioRedis(client)
    contenedor.get_wrapped_container().pause()  # acepta la conexión y no contesta nada

    with ThreadPoolExecutor(max_workers=50) as pool:
        tiempos = list(pool.map(lambda _: _cronometrar(lambda: cache.leer("101")), range(50)))

    assert all(r is None for r, _ in tiempos)
    assert max(t for _, t in tiempos) < PLAZO + MARGEN, max(t for _, t in tiempos)
    pool_conexiones = client.connection_pool
    assert len(pool_conexiones._available_connections) + len(pool_conexiones._in_use_connections) <= 8
    assert len(cache.ejecutor._pool._threads) <= OPERACIONES_EN_CURSO


# --- corte y recuperación (design D11) -----------------------------------------------------------


def test_el_corte_se_abre_a_las_5_fallas_y_vuelve_a_probar_a_los_10_segundos():
    reloj = Reloj()
    cache = CacheDeInventarioRedis(cliente_de(REDIS_CAIDO), reloj=reloj)

    for _ in range(5):
        assert cache.leer("101") is None
    assert cache.errores == 5 and cache.corte.estado == "abierto"

    for _ in range(10):  # abierto: no toca Redis ni suma errores
        assert cache.leer("101") is None
        cache.escribir(_inventario(), time.time_ns())
    assert cache.errores == 5

    reloj.t += 9.9
    cache.leer("101")
    assert cache.errores == 5

    reloj.t += 0.2
    assert cache.leer("101") is None  # la prueba falla: un error más y se abre otra vez
    assert cache.errores == 6 and cache.corte.estado == "abierto"


def test_recuperacion_con_una_sola_prueba_entre_20_consultas_simultaneas(propio):
    contenedor, url = propio
    reloj = Reloj()
    client = cliente_de(url)
    cache = CacheDeInventarioRedis(client, reloj=reloj)
    cache.escribir(_inventario(), time.time_ns())

    contenedor.get_wrapped_container().pause()
    for _ in range(5):
        cache.leer("101")
    assert cache.corte.estado == "abierto"
    contenedor.get_wrapped_container().unpause()
    time.sleep(PLAZO + 0.3)  # que terminen los hilos que quedaron colgados
    antes = _contadores(client)

    reloj.t += 10.1
    barrera = threading.Barrier(20)

    def consultar(_):
        barrera.wait()
        return cache.leer("101")

    with ThreadPoolExecutor(max_workers=20) as pool:
        resultados = list(pool.map(consultar, range(20)))

    aciertos, fallos = _contadores(client)
    assert (aciertos - antes[0]) + (fallos - antes[1]) == 1  # una sola consulta tocó Redis
    assert sum(r is not None for r in resultados) == 1
    assert cache.corte.estado == "cerrado"
    assert cache.leer("101") is not None  # y la caché se vuelve a usar
