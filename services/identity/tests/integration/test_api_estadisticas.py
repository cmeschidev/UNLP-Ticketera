"""`GET /api/v1/estadisticas`: conteos, salud según la base y Redis, y quién lo puede leer."""

import asyncio

import pytest
from sqlalchemy import create_engine

from identity.infrastructure.ratelimit import crear_cliente_redis
from identity.settings import ConfigClienteServicio
from ticketera_estadisticas import EstadoServicio

pytestmark = pytest.mark.integration

RUTA = "/api/v1/estadisticas"
SECRETO = "secreto-de-prueba-123"
CLIENTES = (
    ConfigClienteServicio("dashboard", SECRETO, frozenset({"identity:stats_reader"})),
    ConfigClienteServicio("notifications", SECRETO, frozenset({"identity:contact_reader"})),
)


@pytest.fixture
def container(make_container):
    c = make_container(service_clients=CLIENTES)
    c.bootstrap()
    return c


async def de_servicio(client, client_id):
    datos = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": SECRETO}
    r = await client.post("/api/v1/oauth/token", data=datos)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def de_usuario(client, email, password="secreta123"):
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def registrar(client, email):
    r = await client.post("/api/v1/auth/register", json={"email": email, "nombre": "Ana", "password": "secreta123"})
    assert r.status_code == 201, r.text
    client.cookies.clear()
    return r.json()["id"]


@pytest.fixture
async def dashboard(client):
    return await de_servicio(client, "dashboard")


@pytest.fixture
async def admin(client):
    return await de_usuario(client, "admin@ticketera.local", "admin1234")


def indicadores(cuerpo) -> dict:
    return {i["clave"]: i for i in cuerpo["indicadores"]}


def dependencias(cuerpo) -> dict:
    return {d["nombre"]: d["estado"] for d in cuerpo["dependencias"]}


async def test_conteos_con_el_token_del_dashboard(client, dashboard, admin):
    # Demo: admin (admin), owner (event_owner) y cliente (customer). Se suman un cliente y una baja.
    await registrar(client, "nuevo@example.com")
    baja = await registrar(client, "baja@example.com")
    assert (await client.post(f"/api/v1/users/{baja}/deactivate", headers=admin)).status_code == 200

    r = await client.get(RUTA, headers=dashboard)

    assert r.status_code == 200, r.text
    cuerpo = r.json()
    EstadoServicio.model_validate(cuerpo)
    assert (cuerpo["servicio"], cuerpo["salud"]) == ("identity", "ok") and cuerpo["version"]
    assert dependencias(cuerpo) == {"postgres": "ok", "redis": "ok"}
    ind = indicadores(cuerpo)
    assert (ind["usuarios_activos"]["valor"], ind["usuarios_inactivos"]["valor"]) == (4, 1)
    assert ind["usuarios_por_rol"]["columnas"] == ["rol", "activos"]
    assert ind["usuarios_por_rol"]["filas"] == [["admin", 1], ["customer", 2], ["event_owner", 1]]
    assert ind["solicitudes_pendientes"]["valor"] == 0
    assert ind["eventos_sin_publicar"]["valor"] >= 1  # sin relay en los tests: nada se publica


async def test_pedidos_simultaneos_ven_los_mismos_conteos(client, dashboard):
    a, b = await asyncio.gather(client.get(RUTA, headers=dashboard), client.get(RUTA, headers=dashboard))

    assert a.status_code == b.status_code == 200
    assert a.json()["indicadores"] == b.json()["indicadores"]


async def test_redis_caido_degradado_con_indicadores(make_container, make_client, client, dashboard):
    container = make_container(service_clients=CLIENTES)
    container._redis = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.3)
    container.__dict__.pop("redis", None)

    async with make_client(container) as otro:
        r = await otro.get(RUTA, headers=dashboard)

    assert r.status_code == 200
    assert r.json()["salud"] == "degradado"
    assert dependencias(r.json()) == {"postgres": "ok", "redis": "caido"}
    assert indicadores(r.json())["usuarios_activos"]["valor"] == 3


async def test_base_caida_responde_caido_sin_indicadores(make_container, make_client, client, dashboard):
    container = make_container(service_clients=CLIENTES)
    malo = create_engine("postgresql+psycopg://x:x@127.0.0.1:1/x", connect_args={"connect_timeout": 1})
    container._engine = malo
    container.__dict__.pop("engine", None)
    container.__dict__.pop("deps", None)

    async with make_client(container) as otro:
        r = await otro.get(RUTA, headers=dashboard)
    malo.dispose()

    assert r.status_code == 200
    assert r.json()["salud"] == "caido" and r.json()["indicadores"] == []
    assert dependencias(r.json()) == {"postgres": "caido", "redis": "ok"}


async def test_lo_lee_identity_admin(client, admin):
    usuario = await registrar(client, "ia@example.com")
    assert (await client.put(f"/api/v1/users/{usuario}/roles/identity:admin", headers=admin)).status_code == 200

    assert (await client.get(RUTA, headers=admin)).status_code == 200
    assert (await client.get(RUTA, headers=await de_usuario(client, "ia@example.com"))).status_code == 200


async def test_sin_token_401(client):
    assert (await client.get(RUTA)).status_code == 401


async def test_cliente_403(client):
    await registrar(client, "ana@example.com")
    assert (await client.get(RUTA, headers=await de_usuario(client, "ana@example.com"))).status_code == 403


async def test_servicio_sin_el_rol_403(client):
    assert (await client.get(RUTA, headers=await de_servicio(client, "notifications"))).status_code == 403


async def test_usuario_con_el_rol_de_servicio_403(client, admin):
    usuario = await registrar(client, "lectora@example.com")
    r = await client.put(f"/api/v1/users/{usuario}/roles/identity:stats_reader", headers=admin)
    assert r.status_code == 200, r.text

    assert (await client.get(RUTA, headers=await de_usuario(client, "lectora@example.com"))).status_code == 403
