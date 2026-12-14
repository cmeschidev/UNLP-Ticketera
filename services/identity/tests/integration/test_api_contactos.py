"""Contactos para servicios: `/api/v1/users/{id}/contact` y `/api/v1/users/contacts`."""

import pytest

from identity.settings import ConfigClienteServicio

pytestmark = pytest.mark.integration

SECRETO = "secreto-de-prueba-123"
CLIENTES = (
    ConfigClienteServicio("notifications", SECRETO, frozenset({"identity:contact_reader"})),
    ConfigClienteServicio("sales", SECRETO, frozenset({"payments:client"})),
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


async def de_usuario(client, email, password):
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def notifications(client):
    return await de_servicio(client, "notifications")


@pytest.fixture
async def admin(client):
    return await de_usuario(client, "admin@ticketera.local", "admin1234")


async def registrar(client, email, nombre="Ana"):
    r = await client.post("/api/v1/auth/register", json={"email": email, "nombre": nombre, "password": "secreta123"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_contacto_de_una_cuenta(client, notifications):
    ana = await registrar(client, "ana@example.com")

    r = await client.get(f"/api/v1/users/{ana}/contact", headers=notifications)

    assert r.status_code == 200
    assert r.json() == {"user_id": ana, "email": "ana@example.com", "nombre": "Ana", "registro_pendiente": False}


async def test_contacto_de_una_cuenta_desactivada(client, notifications, admin):
    ana = await registrar(client, "ana@example.com")
    assert (await client.post(f"/api/v1/users/{ana}/deactivate", headers=admin)).status_code == 200

    r = await client.get(f"/api/v1/users/{ana}/contact", headers=notifications)

    assert r.status_code == 200 and r.json()["email"] == "ana@example.com"


async def test_contacto_inexistente(client, notifications):
    r = await client.get("/api/v1/users/no-existe/contact", headers=notifications)
    assert r.status_code == 404


async def test_contacto_sin_token_o_sin_rol(client, admin):
    ana = await registrar(client, "ana@example.com")
    sales = await de_servicio(client, "sales")

    assert (await client.get(f"/api/v1/users/{ana}/contact")).status_code == 401
    assert (await client.get(f"/api/v1/users/{ana}/contact", headers=admin)).status_code == 403
    assert (await client.get(f"/api/v1/users/{ana}/contact", headers=sales)).status_code == 403


async def test_contactos_de_los_admins(client, notifications, admin):
    ia = await registrar(client, "a-ia@example.com", "IA")
    inactivo = await registrar(client, "c-inactivo@example.com", "Inactivo")
    await registrar(client, "cliente@example.com", "Cliente")
    for usuario, rol in ((ia, "identity:admin"), (inactivo, "admin")):
        assert (await client.put(f"/api/v1/users/{usuario}/roles/{rol}", headers=admin)).status_code == 200
    assert (await client.post(f"/api/v1/users/{inactivo}/deactivate", headers=admin)).status_code == 200

    r = await client.get("/api/v1/users/contacts", params={"role": "admin"}, headers=notifications)

    assert r.status_code == 200
    assert [c["email"] for c in r.json()] == ["a-ia@example.com", "admin@ticketera.local"]
    assert r.json()[0] == {"user_id": ia, "email": "a-ia@example.com", "nombre": "IA", "registro_pendiente": False}


@pytest.mark.parametrize("params", [{"role": "customer"}, {}])
async def test_contactos_con_rol_no_admitido(client, notifications, params):
    r = await client.get("/api/v1/users/contacts", params=params, headers=notifications)
    assert r.status_code == 422


async def test_contactos_sin_rol_de_servicio(client, admin):
    sales = await de_servicio(client, "sales")

    assert (await client.get("/api/v1/users/contacts", params={"role": "admin"}, headers=sales)).status_code == 403
    assert (await client.get("/api/v1/users/contacts", params={"role": "admin"}, headers=admin)).status_code == 403
    assert (await client.get("/api/v1/users/contacts", params={"role": "admin"})).status_code == 401
