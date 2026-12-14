"""Caché de la disponibilidad de punta a punta, con PostgreSQL y Redis de testcontainers (tarea 5.1
de etapa2-sales-cache-disponibilidad): write-through en cada cambio de inventario, la copia que no
decide una reserva, concurrencia, interruptor y Redis caído."""

import itertools
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from conftest import borrar_evento, sembrar_evento
from fabricas import config, sector_general, sector_numerado
from structlog.testing import capture_logs
from test_compras_concurrencia import PagosFalsos, RelojFijo
from test_reservas_concurrencia import en_paralelo

from sales.application.compras import VencerOrdenSinIntento
from sales.application.inventario import (
    ConsultarDisponibilidad,
    FuenteFija,
    RefrescarDisponibilidad,
    SuspenderEvento,
)
from sales.application.reservas import VencerReservas
from sales.container import Container
from sales.domain.compras import EstadoIntento
from sales.domain.errores import ErrorDeSales, PagosNoDisponible
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado
from sales.domain.valores import EstadoAsiento, EstadoVenta, VentanaDeVentas
from sales.infrastructure.cache_inventario import PREFIJO, CacheDeInventarioRedis, desde_json
from sales.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(94_000))  # ids de catalog: texto, sin cruzarse con otros archivos
U1 = uuid.UUID("13131313-1313-4131-8131-131313131313")
REDIS_CAIDO = "redis://127.0.0.1:1/0"


@pytest.fixture
def ev(container, engine):
    """Evento sembrado por SQL, sin write-through: se borra su copia por si quedó una de otro test."""
    e = sembrar_evento(engine, next(_ids), campo=50, filas="ABCD", por_fila=5)
    container.cache_redis.client.delete(PREFIJO + e["id"])
    yield e
    borrar_evento(engine, e["id"])
    container.cache_redis.client.delete(PREFIJO + e["id"])


def copia(c: Container, evento_id: str):
    valor = c.cache_redis.client.hget(PREFIJO + evento_id, "d")
    return None if valor is None else desde_json(valor)


def esperar_copia(c: Container, evento_id: str):
    """La consulta sin copia la escribe en segundo plano: espera a que aparezca."""
    limite = time.monotonic() + 1
    while (inv := copia(c, evento_id)) is None:
        assert time.monotonic() < limite, "la consulta sin copia no la escribió"
        time.sleep(0.01)
    return inv


def de_la_base(c: Container, evento_id: str):
    with c.lectura() as repo:
        return repo.obtener(evento_id)


def estado_asiento(inventario, asiento_id: str) -> EstadoAsiento:
    return next(a.estado for s in inventario.sectores for a in s.asientos if a.asiento_evento_id == asiento_id)


def reservar(c: Container, ev, asiento=0, *, usuario=None):
    items = [ItemSolicitado(ev["platea"], asiento_evento_id=ev["asientos"][asiento])]
    return c.reservar().ejecutar(usuario or uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], items).reserva


def otro_container(container: Container, engine, **kw) -> Container:
    settings = kw.pop("settings", container.settings)
    return Container(
        settings,
        container.auth_config,
        engine=engine,
        redis_client=container.redis,
        key_provider=container.key_provider,
        **kw,
    )


def vencer_intento(pagos: PagosFalsos, intento_id: str) -> None:
    with pagos.lock:
        for k, i in pagos.intentos.items():
            if i.intento_id == intento_id:
                pagos.intentos[k] = replace(i, estado=EstadoIntento.VENCIDO)


class PagosCaidos:
    def crear_intento(self, pedido, clave):
        raise PagosNoDisponible("payments caído")


# --- la copia coincide con la base después de cada cambio -----------------------------------------


def test_despues_de_reservar(container, ev):
    container.consultar_disponibilidad().ejecutar(ev["id"])  # deja la copia con A-1 libre
    assert estado_asiento(esperar_copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.DISPONIBLE

    reservar(container, ev, 0, usuario=U1)

    assert copia(container, ev["id"]) == de_la_base(container, ev["id"])
    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.RESERVADO


def test_despues_de_vencer_una_reserva(container, ev):
    r = reservar(container, ev, 0)
    vencer = VencerReservas(
        container.uow_reservas,
        RelojFijo(r.vence_en + timedelta(seconds=1)),
        lectura_inventario=container.lectura,
        cache=container.cache_inventario,
    )
    assert vencer.vencer(r.id) == 1
    assert copia(container, ev["id"]) == de_la_base(container, ev["id"])
    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.DISPONIBLE


def test_despues_de_aprobar_un_pago(container, ev):
    r = reservar(container, ev, 0, usuario=U1)
    pagos = PagosFalsos()
    orden = container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), pagos).orden
    pagos.aprobar(orden.intento_pago_id)

    container.actualizar_compra().ejecutar(orden.id, U1, False, pagos)

    assert copia(container, ev["id"]) == de_la_base(container, ev["id"])
    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.VENDIDO


def test_despues_de_vencer_un_pago(container, ev):
    r = reservar(container, ev, 0, usuario=U1)
    pagos = PagosFalsos()
    orden = container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), pagos).orden
    vencer_intento(pagos, orden.intento_pago_id)

    container.actualizar_compra().ejecutar(orden.id, U1, False, pagos)

    assert copia(container, ev["id"]) == de_la_base(container, ev["id"])
    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.DISPONIBLE


def test_despues_de_vencer_una_orden_sin_intento(container, ev):
    r = reservar(container, ev, 0, usuario=U1)
    with pytest.raises(PagosNoDisponible):
        container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), PagosCaidos())
    with container.uow_compras() as repo:
        orden = repo.orden_de_reserva(r.id)
    assert orden is not None and orden.intento_pago_id is None

    vencer = VencerOrdenSinIntento(
        container.uow_compras,
        RelojFijo(r.vence_en + timedelta(seconds=1)),
        lectura_inventario=container.lectura,
        cache=container.cache_inventario,
    )
    assert vencer.ejecutar(orden) is True
    assert copia(container, ev["id"]) == de_la_base(container, ev["id"])
    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.DISPONIBLE


def test_despues_de_sincronizar_y_de_suspender(container, engine):
    eid = next(_ids)
    ahora = datetime.now(UTC)
    cfg = config(eid, sectores=(sector_numerado(int(eid) * 10 + 1), sector_general(int(eid) * 10 + 2)))
    cfg = replace(cfg, ventas=VentanaDeVentas(ahora - timedelta(days=1), cfg.ventas.hasta))
    try:
        container.sincronizar_inventario().ejecutar(eid, FuenteFija(cfg))
        assert copia(container, eid) == de_la_base(container, eid)

        container.sincronizar_inventario().ejecutar(eid, FuenteFija(replace(cfg, nombre="Nombre nuevo")))
        assert copia(container, eid).nombre == "Nombre nuevo"
        assert copia(container, eid) == de_la_base(container, eid)

        assert SuspenderEvento(container.uow, cache=container.cache_inventario).ejecutar(eid) is True
        assert copia(container, eid).estado is EstadoVenta.SUSPENDIDO
        assert copia(container, eid) == de_la_base(container, eid)
    finally:
        borrar_evento(engine, eid)


# --- la copia no decide una reserva ---------------------------------------------------------------


def test_una_copia_vieja_con_el_asiento_libre_no_permite_reservarlo(container, ev):
    vieja = de_la_base(container, ev["id"])
    reservar(container, ev, 0, usuario=U1)
    container.cache_redis.escribir(vieja, time.time_ns())  # la copia vuelve a mostrar A-1 libre
    assert estado_asiento(container.consultar_disponibilidad().ejecutar(ev["id"]).inventario, ev["asientos"][0]) is (
        EstadoAsiento.DISPONIBLE
    )

    with pytest.raises(ErrorDeSales):
        reservar(container, ev, 0)
    assert estado_asiento(de_la_base(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.RESERVADO


def test_dos_reservas_simultaneas_del_mismo_asiento_dan_una_sola(container, ev):
    container.consultar_disponibilidad().ejecutar(ev["id"])
    resultados = en_paralelo(2, lambda i: reservar(container, ev, 0))
    assert sum(not isinstance(x, Exception) for x in resultados) == 1, resultados
    assert all(isinstance(x, ErrorDeSales) for x in resultados if isinstance(x, Exception)), resultados


def test_veinte_reservas_simultaneas_se_ven_como_maximo_5_segundos_despues(container, ev):
    container.consultar_disponibilidad().ejecutar(ev["id"])
    resultados = en_paralelo(20, lambda i: reservar(container, ev, i))
    assert all(not isinstance(x, Exception) for x in resultados), resultados

    limite = time.monotonic() + 5.5
    while True:
        inv = container.consultar_disponibilidad().ejecutar(ev["id"]).inventario
        if all(estado_asiento(inv, a) is EstadoAsiento.RESERVADO for a in ev["asientos"][:20]):
            break
        assert time.monotonic() < limite, "la disponibilidad no reflejó las 20 reservas en 5 s"
        time.sleep(0.2)


# --- interruptor y Redis caído --------------------------------------------------------------------


def test_con_la_cache_apagada_no_queda_ninguna_clave(container, engine, ev, redis_url):
    url_13 = redis_url.rsplit("/", 1)[0] + "/13"
    crear_cliente_redis(url_13).flushdb()
    settings = replace(container.settings, redis_url=url_13, cache_habilitada=False)
    c = otro_container(container, engine, settings=settings)

    reservar(c, ev, 0)
    c.consultar_disponibilidad().ejecutar(ev["id"])
    c.vencer_reservas().ejecutar()

    assert crear_cliente_redis(url_13).keys("sales:cache:*") == []


def test_con_redis_caido_responde_igual_que_sin_cache_y_lo_loguea(container, engine, ev):
    caida = CacheDeInventarioRedis(crear_cliente_redis(REDIS_CAIDO, timeout_seconds=0.3, decode_responses=False))
    c = otro_container(container, engine, cache=caida)

    with capture_logs() as logs:
        antes = c.consultar_disponibilidad().ejecutar(ev["id"])
        r = reservar(c, ev, 0, usuario=U1)
        despues = c.consultar_disponibilidad().ejecutar(ev["id"])

    assert estado_asiento(antes.inventario, ev["asientos"][0]) is EstadoAsiento.DISPONIBLE
    assert r.id is not None
    assert despues.inventario == de_la_base(c, ev["id"])
    assert estado_asiento(despues.inventario, ev["asientos"][0]) is EstadoAsiento.RESERVADO
    assert any(e["event"] == "cache_no_disponible" for e in logs)
    assert caida.errores >= 3


# --- escritura ordenada entre refrescos concurrentes (design D10) ---------------------------------


class LecturaQueEspera:
    """Lectura del inventario que, después de leer la base, espera a que el test la suelte: así
    termina después de un refresco posterior, con datos más viejos."""

    def __init__(self, lectura):
        self.lectura = lectura
        self.leyo = threading.Event()
        self.seguir = threading.Event()

    @contextmanager
    def __call__(self):
        with self.lectura() as repo:
            yield self._envolver(repo)

    def _envolver(self, repo):
        original = repo.obtener

        def obtener(evento_id):
            inventario = original(evento_id)
            self.leyo.set()
            assert self.seguir.wait(10)
            return inventario

        repo.obtener = obtener
        return repo


def _en_hilo(fn):
    hilo = threading.Thread(target=fn)
    hilo.start()
    return hilo


def test_un_refresco_que_leyo_antes_y_termina_despues_no_pisa_la_copia(container, ev):
    lenta = LecturaQueEspera(container.lectura)
    hilo = _en_hilo(lambda: RefrescarDisponibilidad(lenta, container.cache_redis).ejecutar(ev["id"]))
    assert lenta.leyo.wait(10)  # leyó A-1 libre

    reservar(container, ev, 0, usuario=U1)  # confirma y refresca la copia con A-1 reservado
    lenta.seguir.set()
    hilo.join(10)

    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.RESERVADO
    assert copia(container, ev["id"]) == de_la_base(container, ev["id"])


def test_una_consulta_sin_copia_que_termina_despues_de_un_refresco_no_pisa_la_copia(container, ev):
    lenta = LecturaQueEspera(container.lectura)
    hilo = _en_hilo(lambda: ConsultarDisponibilidad(lenta, container.cache_redis).ejecutar(ev["id"]))
    assert lenta.leyo.wait(10)  # sin copia: leyó la base con A-1 libre

    reservar(container, ev, 0, usuario=U1)
    lenta.seguir.set()
    hilo.join(10)
    time.sleep(0.3)  # su escritura va en segundo plano: que llegue (y se descarte)

    assert estado_asiento(copia(container, ev["id"]), ev["asientos"][0]) is EstadoAsiento.RESERVADO


def test_con_dns_lento_10_consultas_simultaneas_terminan_en_el_plazo_mas_la_base(container, engine, ev, monkeypatch):
    import socket
    from concurrent.futures import ThreadPoolExecutor

    original = socket.getaddrinfo

    def lento(host, *args, **kwargs):
        if host == "redis-lento.test":
            time.sleep(3)
            raise socket.gaierror(-2, "Name or service not known")
        return original(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", lento)
    settings = replace(container.settings, redis_url="redis://redis-lento.test:6379/0", cache_timeout_segundos=0.5)
    c = otro_container(container, engine, settings=settings)
    esperado = de_la_base(container, ev["id"])

    def consultar(_):
        t = time.perf_counter()
        d = c.consultar_disponibilidad().ejecutar(ev["id"])
        return d.inventario, time.perf_counter() - t

    with ThreadPoolExecutor(max_workers=10) as pool:
        resultados = list(pool.map(consultar, range(10)))

    assert all(inv == esperado for inv, _ in resultados)
    # 0,5 s de plazo para leer la copia, más la base; la escritura va en segundo plano.
    assert max(t for _, t in resultados) < 0.5 + 0.4, [round(t, 2) for _, t in resultados]
