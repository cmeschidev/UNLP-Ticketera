"""Tarea periódica: corre el trabajo, sobrevive a una falla y se detiene con `stop`."""

import asyncio

from sales.infrastructure.tareas import TareaPeriodica


async def test_corre_periodicamente_y_se_detiene():
    corridas = []
    stop = asyncio.Event()
    tarea = asyncio.create_task(TareaPeriodica("t", lambda: corridas.append(1) or 1, intervalo=0.01).run(stop))
    while len(corridas) < 3:
        await asyncio.sleep(0.01)
    stop.set()
    await asyncio.wait_for(tarea, timeout=1)
    assert tarea.done() and not tarea.exception()


async def test_sobrevive_a_una_falla_y_vuelve_a_correr():
    llamadas = []

    def trabajo():
        llamadas.append(1)
        if len(llamadas) == 1:
            raise ConnectionError("base caída")
        return 0

    stop = asyncio.Event()
    t = TareaPeriodica("t", trabajo, intervalo=0.01, max_backoff=0.02)
    tarea = asyncio.create_task(t.run(stop))
    while len(llamadas) < 3:
        await asyncio.sleep(0.01)
    stop.set()
    await asyncio.wait_for(tarea, timeout=1)
    assert len(llamadas) >= 3


async def test_stop_corta_la_espera():
    stop = asyncio.Event()
    tarea = asyncio.create_task(TareaPeriodica("t", lambda: 0, intervalo=3600).run(stop))
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(tarea, timeout=1)


async def test_trabajo_asincrono():
    corridas = []

    async def trabajo():
        corridas.append(1)
        if len(corridas) == 1:
            raise ConnectionError("payments caído")
        return 1

    stop = asyncio.Event()
    tarea = asyncio.create_task(TareaPeriodica("t", trabajo, intervalo=0.01, max_backoff=0.02).run(stop))
    while len(corridas) < 3:
        await asyncio.sleep(0.01)
    stop.set()
    await asyncio.wait_for(tarea, timeout=1)
    assert len(corridas) >= 3 and not tarea.exception()


def test_el_lifespan_lanza_las_cuatro_tareas():
    from sales.container import Container
    from sales.presentation.api.app import tareas
    from sales.settings import SalesSettings
    from ticketera_auth import load_config

    settings = SalesSettings(
        pagos_consulta_intervalo_segundos=7, catalog_sync_intervalo_segundos=30, confirmaciones_intervalo_segundos=3
    )
    c = Container(settings, load_config({}))
    nombres = {t.nombre: t.intervalo for t in tareas(c)}
    assert nombres == {
        "sincronizacion_catalog": 30.0,
        "vencimiento_reservas": 5.0,
        "consulta_pagos": 7.0,
        "confirmaciones": 3.0,
    }
    assert tareas(c)[0].nombre == "sincronizacion_catalog"  # la primera: los eventos llegan al arrancar


class _CasoConfirmaciones:
    def __init__(self, envios):
        self.envios = envios
        self.enviados = []

    def reclamar(self):
        return self.envios

    def enviar(self, envios, notificador):
        self.enviados.append((envios, notificador))
        return len(envios)


class _ContainerConfirmaciones:
    def __init__(self, caso):
        self.caso = caso
        self.pedidos_de_notificador = 0

    def enviar_confirmaciones(self):
        return self.caso

    async def notificador(self):
        self.pedidos_de_notificador += 1
        return "notificador"


async def test_confirmaciones_sin_envios_no_pide_el_token_de_servicio():
    from sales.presentation.api.app import envio_de_confirmaciones

    c = _ContainerConfirmaciones(_CasoConfirmaciones([]))
    assert await envio_de_confirmaciones(c)() == 0
    assert c.pedidos_de_notificador == 0


async def test_confirmaciones_con_envios_usa_el_notificador():
    from sales.presentation.api.app import envio_de_confirmaciones

    caso = _CasoConfirmaciones(["e1", "e2"])
    c = _ContainerConfirmaciones(caso)
    assert await envio_de_confirmaciones(c)() == 2
    assert caso.enviados == [(["e1", "e2"], "notificador")]
