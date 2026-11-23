"""Locks rápidos contra el Redis de testcontainers (design D3)."""

import itertools
import threading
import time

import pytest

from sales.domain.errores import AsientosNoDisponibles
from sales.infrastructure.locks_redis import PREFIJO_ASIENTO, PREFIJO_SECTOR, LocksRedis
from sales.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration

_ids = itertools.count(1_000_000)


@pytest.fixture
def r(redis_url):
    return crear_cliente_redis(redis_url, timeout_seconds=0.2)


@pytest.fixture
def locks(r):
    return LocksRedis(r)


def ids(n):
    return [next(_ids) for _ in range(n)]


def test_toma_asientos_y_sectores_y_los_libera(r, locks):
    a1, a2, s1 = ids(3)
    tomados = locks.adquirir([a2, a1], [s1], "t1", 1000)
    assert tomados.claves == (f"{PREFIJO_ASIENTO}{a1}", f"{PREFIJO_ASIENTO}{a2}", f"{PREFIJO_SECTOR}{s1}")
    assert r.get(f"{PREFIJO_ASIENTO}{a1}") == "t1"
    assert 0 < r.pttl(f"{PREFIJO_ASIENTO}{a1}") <= 5000
    locks.liberar(tomados)
    assert r.exists(*tomados.claves) == 0


def test_asiento_tomado_por_otro_falla_rapido_y_suelta_lo_tomado(r, locks):
    a1, a2 = ids(2)
    r.set(f"{PREFIJO_ASIENTO}{a2}", "otro", px=5000)
    inicio = time.monotonic()
    with pytest.raises(AsientosNoDisponibles) as e:
        locks.adquirir([a1, a2], [], "t1", 1000)
    assert time.monotonic() - inicio < 0.5
    assert e.value.asientos == [a2]
    assert r.exists(f"{PREFIJO_ASIENTO}{a1}") == 0


def test_mismo_token_no_se_bloquea_a_si_mismo(r, locks):
    a1, s1 = ids(2)
    primero = locks.adquirir([a1], [s1], "mismo", 1000)
    segundo = locks.adquirir([a1], [s1], "mismo", 50)
    assert segundo.claves == ()  # ya eran propios: no los suelta el segundo
    locks.liberar(segundo)
    assert r.exists(*primero.claves) == 2
    locks.liberar(primero)


def test_sector_que_se_libera_dentro_de_la_espera(r, locks):
    (s1,) = ids(1)
    clave = f"{PREFIJO_SECTOR}{s1}"
    r.set(clave, "otro", px=5000)
    threading.Timer(0.15, lambda: r.delete(clave)).start()
    tomados = locks.adquirir([], [s1], "t1", 1000)
    assert tomados.claves == (clave,)
    assert r.get(clave) == "t1"
    locks.liberar(tomados)


def test_espera_agotada_sigue_sin_el_lock(r, locks):
    (s1,) = ids(1)
    clave = f"{PREFIJO_SECTOR}{s1}"
    r.set(clave, "otro", px=5000)
    inicio = time.monotonic()
    tomados = locks.adquirir([], [s1], "t1", 120)
    assert 0.1 <= time.monotonic() - inicio < 1.0
    assert tomados.claves == ()
    assert r.get(clave) == "otro"


def test_liberar_no_borra_un_lock_ajeno(r, locks):
    (a1,) = ids(1)
    tomados = locks.adquirir([a1], [], "t1", 0)
    r.set(f"{PREFIJO_ASIENTO}{a1}", "otro", px=5000)  # venció y lo tomó otra solicitud
    locks.liberar(tomados)
    assert r.get(f"{PREFIJO_ASIENTO}{a1}") == "otro"


def test_expira_por_ttl(r):
    (a1,) = ids(1)
    LocksRedis(r, ttl_ms=100).adquirir([a1], [], "t1", 0)
    time.sleep(0.25)
    assert r.exists(f"{PREFIJO_ASIENTO}{a1}") == 0


def test_redis_inalcanzable_sigue_sin_locks():
    caido = LocksRedis(crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2))
    tomados = caido.adquirir([1, 2], [3], "t1", 1000)
    assert tomados.claves == ()
    caido.liberar(tomados)
