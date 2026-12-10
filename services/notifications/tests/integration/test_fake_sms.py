"""API del gateway SMS simulado con Redis real: bandeja, tope, vaciado, fallas y sin Redis."""

import httpx
import pytest
from conftest import KEYPAIR

from notifications.container import Container
from notifications.fake_sms.bandeja import CLAVE_BANDEJA, MAX_BANDEJA, BandejaSms
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config

pytestmark = pytest.mark.integration

MSJ = {"para": "+5492215550101", "texto": "tiketeAR: hola"}


def cliente(redis_url: str) -> httpx.AsyncClient:
    c = Container(
        NotificationsSettings(redis_url=redis_url),
        load_config({}),
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(c, run_lifespan=False)), base_url="http://t")


async def test_recibe_y_lista_del_mas_reciente_al_mas_antiguo(redis_url, redis_client):
    async with cliente(redis_url) as api:
        r = await api.post("/fake-sms/api/mensajes", json=MSJ)
        assert r.status_code == 202 and r.json()["mensaje_id"]
        await api.post("/fake-sms/api/mensajes", json={**MSJ, "texto": "segundo"})
        bandeja = (await api.get("/fake-sms/api/mensajes")).json()
    assert [m["texto"] for m in bandeja] == ["segundo", "tiketeAR: hola"]
    assert bandeja[1]["para"] == "+5492215550101" and bandeja[1]["recibido_en"]


async def test_vaciar(redis_url, redis_client):
    async with cliente(redis_url) as api:
        await api.post("/fake-sms/api/mensajes", json=MSJ)
        assert (await api.delete("/fake-sms/api/mensajes")).status_code == 204
        assert (await api.get("/fake-sms/api/mensajes")).json() == []


def test_tope_de_la_bandeja(redis_url, redis_client):
    bandeja = BandejaSms(redis_client)
    for i in range(MAX_BANDEJA + 5):
        bandeja.recibir("+5492215550101", f"m-{i}")
    assert redis_client.llen(CLAVE_BANDEJA) == MAX_BANDEJA
    assert bandeja.listar(1)[0].texto == f"m-{MAX_BANDEJA + 4}"


async def test_fallas_inyectadas(redis_url, redis_client):
    async with cliente(redis_url) as api:
        assert (await api.get("/fake-sms/api/fallas")).json() == {"caido": False, "latencia_ms": 0, "tasa_error": 0}
        assert (await api.put("/fake-sms/api/fallas", json={"caido": True})).status_code == 200
        assert (await api.post("/fake-sms/api/mensajes", json=MSJ)).status_code == 503
        await api.put("/fake-sms/api/fallas", json={"tasa_error": 1})
        assert (await api.post("/fake-sms/api/mensajes", json=MSJ)).status_code == 500
        await api.put("/fake-sms/api/fallas", json={})
        assert (await api.post("/fake-sms/api/mensajes", json=MSJ)).status_code == 202
        assert (await api.put("/fake-sms/api/fallas", json={"tasa_error": 2})).status_code == 422


async def test_numero_inexistente(redis_url, redis_client):
    async with cliente(redis_url) as api:
        r = await api.post("/fake-sms/api/mensajes", json={**MSJ, "para": "+5492215550000"})
    assert r.status_code == 404


async def test_sin_redis_responde_503():
    async with cliente("redis://127.0.0.1:1/0") as api:
        assert (await api.post("/fake-sms/api/mensajes", json=MSJ)).status_code == 503
        assert (await api.get("/fake-sms/api/mensajes")).status_code == 503
