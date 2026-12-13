"""`GET /api/v1/cache/estadisticas` con Redis de testcontainers (design D6)."""

import time
from dataclasses import replace

import httpx
import pytest
from conftest import KEYPAIR
from fabricas import config

from sales.container import Container
from sales.domain.inventario import InventarioDeEvento
from sales.infrastructure.cache_inventario import CLAVE_ACIERTOS, CLAVE_FALLOS, CacheDeInventarioRedis
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.presentation.api.app import create_app
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

URL = "/api/v1/cache/estadisticas"
REDIS_CAIDO = "redis://127.0.0.1:1/0"


def auth(token) -> dict:
    return {"Authorization": f"Bearer {token}"}


def usuario(*roles):
    return issue_token(KEYPAIR, sub="u-1", roles=list(roles))


def servicio(*roles):
    return issue_service_token(KEYPAIR, "simulador", roles=list(roles))


@pytest.fixture
def redis_cache(redis_url):
    """Base 14 de Redis, limpia, para contar solo lo de cada test."""
    client = crear_cliente_redis(redis_url.rsplit("/", 1)[0] + "/14", decode_responses=False)
    client.flushdb()
    yield client
    client.flushdb()


def app_con(engine, database_url, redis_url, *, cache=None, **settings):
    c = Container(
        replace(SalesSettings(database_url=database_url, redis_url=redis_url), **settings),
        load_config({}),
        engine=engine,
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        cache=cache,
    )
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver"), c


@pytest.mark.parametrize("token", [usuario("admin"), usuario("sales:admin"), servicio("sales:stats_reader")])
async def test_lo_leen_admin_sales_admin_y_un_servicio_con_el_rol(engine, database_url, redis_url, redis_cache, token):
    cache = CacheDeInventarioRedis(redis_cache)
    cache.escribir(InventarioDeEvento.desde_configuracion(config(101)), time.time_ns())
    for _ in range(9):
        cache.leer("101")
    cache.leer("otro")
    client, _ = app_con(engine, database_url, redis_url, cache=cache)
    async with client:
        r = await client.get(URL, headers=auth(token))
    assert r.status_code == 200
    assert r.json() == {
        "servicio": "sales",
        "habilitada": True,
        "errores": 0,
        "datos": {"disponibilidad": {"aciertos": 9, "fallos": 1, "tasa_aciertos": 0.9}},
    }


async def test_sin_token_401(engine, database_url, redis_url):
    client, _ = app_con(engine, database_url, redis_url)
    async with client:
        assert (await client.get(URL)).status_code == 401


@pytest.mark.parametrize("token", [usuario("customer"), servicio("payments:client")])
async def test_sin_el_rol_403(engine, database_url, redis_url, token):
    client, _ = app_con(engine, database_url, redis_url)
    async with client:
        assert (await client.get(URL, headers=auth(token))).status_code == 403


async def test_sin_lecturas_la_tasa_es_null(engine, database_url, redis_url, redis_cache):
    client, _ = app_con(engine, database_url, redis_url, cache=CacheDeInventarioRedis(redis_cache))
    async with client:
        d = (await client.get(URL, headers=auth(usuario("admin")))).json()
    assert d["datos"]["disponibilidad"] == {"aciertos": 0, "fallos": 0, "tasa_aciertos": None}


async def test_con_la_cache_apagada_informa_habilitada_false_y_lee_los_contadores(
    engine, database_url, redis_url, redis_cache
):
    redis_cache.mset({CLAVE_ACIERTOS: 3, CLAVE_FALLOS: 1})
    url_14 = redis_url.rsplit("/", 1)[0] + "/14"
    client, c = app_con(engine, database_url, url_14, cache_habilitada=False)
    async with client:
        d = (await client.get(URL, headers=auth(usuario("admin")))).json()
    assert d["habilitada"] is False
    assert d["datos"]["disponibilidad"] == {"aciertos": 3, "fallos": 1, "tasa_aciertos": 0.75}


async def test_con_redis_caido_los_contadores_son_null_y_suma_un_error(engine, database_url):
    client, _ = app_con(engine, database_url, REDIS_CAIDO)
    async with client:
        r = await client.get(URL, headers=auth(usuario("admin")))
    assert r.status_code == 200
    d = r.json()
    assert d["errores"] == 1
    assert d["datos"]["disponibilidad"] == {"aciertos": None, "fallos": None, "tasa_aciertos": None}


async def test_esta_en_openapi(engine, database_url, redis_url):
    client, _ = app_con(engine, database_url, redis_url)
    async with client:
        spec = (await client.get("/openapi.json")).json()
    op = spec["paths"][URL]["get"]
    assert op["tags"] == ["cache"] and {"200", "401", "403"} <= set(op["responses"])
