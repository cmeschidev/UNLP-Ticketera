"""El contenedor arma la caché de la disponibilidad según `SALES_CACHE_HABILITADA` (design D5)."""

from dataclasses import replace

import pytest
from structlog.testing import capture_logs

from sales.container import Container
from sales.domain.puertos import SinCache
from sales.infrastructure.cache_inventario import CacheDeInventarioRedis
from sales.settings import SalesSettings
from ticketera_auth import load_config

pytestmark = pytest.mark.cache_real


def _container(**settings) -> Container:
    return Container(replace(SalesSettings(), **settings), load_config({}))


def test_cache_apagada_da_sin_cache_y_avisa():
    with capture_logs() as logs:
        cache = _container(cache_habilitada=False).cache_inventario
    assert isinstance(cache, SinCache)
    assert any(e["event"] == "cache_deshabilitada" for e in logs)


def test_cache_encendida_usa_redis_con_timeouts_cortos():
    cache = _container(cache_habilitada=True, cache_timeout_segundos=0.4).cache_inventario
    assert isinstance(cache, CacheDeInventarioRedis)
    kwargs = cache.client.connection_pool.connection_kwargs
    assert (kwargs["socket_timeout"], kwargs["socket_connect_timeout"]) == (0.4, 0.2)


def test_los_casos_de_uso_reciben_la_misma_cache():
    c = _container(cache_habilitada=False)
    cache = c.cache_inventario
    assert c.consultar_disponibilidad().cache is cache
    assert c.sincronizar_inventario().cache is cache
    assert c.reservar().refrescar.cache is cache
    assert c.vencer_reservas().refrescar.cache is cache
    assert c.consultar_pagos_en_curso().aplicar.refrescar.cache is cache
    assert c.consultar_pagos_en_curso().vencer.refrescar.cache is cache
    assert c.actualizar_compra().aplicar.refrescar.cache is cache


async def test_el_aviso_de_cache_apagada_sale_al_arrancar(monkeypatch):
    from sales.presentation.api import app as app_module

    monkeypatch.setattr(app_module, "tareas", lambda c: [])
    app = app_module.create_app(_container(cache_habilitada=False), run_lifespan=False)
    with capture_logs() as logs:
        async with app_module.lifespan(app):
            pass
    assert [e["event"] for e in logs].count("cache_deshabilitada") == 1
