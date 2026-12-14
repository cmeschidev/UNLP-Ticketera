"""Corte en memoria y plazo total de la caché, sin Redis (design D9 y D11 de
etapa2-sales-cache-disponibilidad)."""

import contextlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from sales.infrastructure.cache_inventario import CacheDeInventarioRedis, CorteDeCache, EjecutorConPlazo


class Reloj:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def abierto(reloj: Reloj) -> CorteDeCache:
    corte = CorteDeCache(reloj=reloj)
    for _ in range(5):
        assert corte.permitir()
        corte.falla()
    return corte


# --- CorteDeCache -------------------------------------------------------------------------------


def test_se_abre_a_las_5_fallas_seguidas():
    corte = CorteDeCache(reloj=Reloj())
    for _ in range(4):
        corte.falla()
    assert corte.estado == "cerrado" and corte.permitir()
    corte.falla()
    assert corte.estado == "abierto" and not corte.permitir()


def test_un_exito_reinicia_la_cuenta():
    corte = CorteDeCache(reloj=Reloj())
    for _ in range(4):
        corte.falla()
    corte.exito()
    for _ in range(4):
        corte.falla()
    assert corte.estado == "cerrado"


def test_abierto_niega_durante_10_segundos_y_despues_da_una_prueba():
    reloj = Reloj()
    corte = abierto(reloj)
    reloj.t = 9.99
    assert not corte.permitir()
    reloj.t = 10.0
    assert corte.permitir()  # la prueba
    assert corte.estado == "probando"
    assert not corte.permitir()  # nadie más mientras tanto


def test_prueba_exitosa_cierra():
    reloj = Reloj()
    corte = abierto(reloj)
    reloj.t = 10
    assert corte.permitir()
    corte.exito()
    assert corte.estado == "cerrado" and corte.permitir()


def test_prueba_fallida_reabre_otros_10_segundos():
    reloj = Reloj()
    corte = abierto(reloj)
    reloj.t = 10
    assert corte.permitir()
    corte.falla()
    assert corte.estado == "abierto"
    reloj.t = 19.9
    assert not corte.permitir()
    reloj.t = 20
    assert corte.permitir()


def test_con_20_hilos_a_la_vez_solo_uno_obtiene_la_prueba():
    reloj = Reloj()
    corte = abierto(reloj)
    reloj.t = 10
    barrera = threading.Barrier(20)

    def intentar(_):
        barrera.wait()
        return corte.permitir()

    with ThreadPoolExecutor(max_workers=20) as pool:
        permisos = list(pool.map(intentar, range(20)))
    assert sum(permisos) == 1


# --- EjecutorConPlazo ---------------------------------------------------------------------------


def test_devuelve_el_resultado_y_relanza_el_error():
    ejecutor = EjecutorConPlazo()
    assert ejecutor.correr(lambda: 42, 0.5) == 42
    with pytest.raises(ConnectionError):
        ejecutor.correr(lambda: (_ for _ in ()).throw(ConnectionError("x")), 0.5)


def test_una_operacion_colgada_se_abandona_en_el_plazo():
    ejecutor = EjecutorConPlazo()
    soltar = threading.Event()
    t = time.perf_counter()
    with pytest.raises(TimeoutError):
        ejecutor.correr(lambda: soltar.wait(5), 0.2)
    assert time.perf_counter() - t < 0.4
    soltar.set()


def test_50_pedidos_colgados_no_pasan_de_8_en_curso_ni_esperan_mas_que_el_plazo():
    ejecutor = EjecutorConPlazo(en_curso=8)
    soltar = threading.Event()
    lock = threading.Lock()
    en_curso = {"ahora": 0, "maximo": 0}

    def colgada():
        with lock:
            en_curso["ahora"] += 1
            en_curso["maximo"] = max(en_curso["maximo"], en_curso["ahora"])
        soltar.wait(5)
        with lock:
            en_curso["ahora"] -= 1

    def pedir(_):
        t = time.perf_counter()
        with contextlib.suppress(TimeoutError):
            ejecutor.correr(colgada, 0.3)
        return time.perf_counter() - t

    with ThreadPoolExecutor(max_workers=50) as pool:
        tiempos = list(pool.map(pedir, range(50)))

    assert max(tiempos) < 0.6, max(tiempos)
    assert en_curso["maximo"] <= 8
    assert len(ejecutor._pool._threads) <= 8

    soltar.set()  # los colgados terminan y liberan sus lugares
    time.sleep(0.1)
    assert ejecutor.correr(lambda: "libre", 0.3) == "libre"


# --- CacheDeInventarioRedis con un cliente que cuelga ------------------------------------------


class ClienteColgado:
    """Cliente de Redis falso cuyos scripts tardan `demora` (DNS o servidor colgado)."""

    def __init__(self, demora: float) -> None:
        self.demora = demora
        self.llamadas = 0
        self._lock = threading.Lock()

    def register_script(self, _):
        def script(**_):
            with self._lock:
                self.llamadas += 1
            time.sleep(self.demora)
            return None

        return script


def test_consultas_simultaneas_con_redis_colgado_no_se_esperan_entre_si():
    cliente = ClienteColgado(demora=2)
    cache = CacheDeInventarioRedis(cliente, plazo_segundos=0.3, reloj=Reloj())

    def leer(_):
        t = time.perf_counter()
        assert cache.leer("101") is None
        return time.perf_counter() - t

    with ThreadPoolExecutor(max_workers=10) as pool:
        tiempos = list(pool.map(leer, range(10)))

    assert max(tiempos) < 0.6, tiempos  # en paralelo, no 10 x 0,3 s
    assert cache.errores >= 5 and cache.corte.estado == "abierto"
    assert cliente.llamadas <= 8  # nunca más operaciones vivas que lugares


def test_con_el_corte_abierto_no_toca_redis_ni_espera():
    cliente = ClienteColgado(demora=2)
    cache = CacheDeInventarioRedis(cliente, plazo_segundos=0.2, reloj=Reloj())
    for _ in range(5):
        cache.leer("101")
    llamadas = cliente.llamadas
    t = time.perf_counter()
    for _ in range(20):
        assert cache.leer("101") is None
    assert time.perf_counter() - t < 0.05
    assert cliente.llamadas == llamadas and cache.errores == 5


def test_soltar_la_prueba_no_deja_el_corte_trabado():
    reloj = Reloj()
    corte = abierto(reloj)
    reloj.t = 10
    assert corte.permitir()
    corte.soltar()  # la operación no llegó a correr
    assert corte.estado == "abierto"
    assert corte.permitir()  # otra puede probar


def test_lanzar_sin_lugar_no_encola():
    ejecutor = EjecutorConPlazo(en_curso=2)
    soltar = threading.Event()
    terminadas = []
    assert ejecutor.lanzar(lambda: soltar.wait(5), terminadas.append)
    assert ejecutor.lanzar(lambda: soltar.wait(5), terminadas.append)
    assert not ejecutor.lanzar(lambda: "no corre", terminadas.append)
    soltar.set()
    time.sleep(0.1)
    assert terminadas == [None, None]
    assert ejecutor.lanzar(lambda: None, terminadas.append)


def test_la_escritura_de_una_consulta_sin_copia_no_espera_a_redis():
    from fabricas import config

    from sales.domain.inventario import InventarioDeEvento

    cliente = ClienteColgado(demora=2)
    cache = CacheDeInventarioRedis(cliente, plazo_segundos=0.3, reloj=Reloj())
    inventario = InventarioDeEvento.desde_configuracion(config(101))

    t = time.perf_counter()
    cache.escribir(inventario, time.time_ns(), esperar=False)
    assert time.perf_counter() - t < 0.05

    t = time.perf_counter()
    cache.escribir(inventario, time.time_ns())  # el write-through sí espera, hasta el plazo
    assert 0.25 < time.perf_counter() - t < 0.6
