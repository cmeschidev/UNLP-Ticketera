"""5.4: `/users/me` y la administración de usuarios y roles."""

import asyncio

import jwt
import pytest
from sqlalchemy import select

from identity.infrastructure.models import OutboxRow

pytestmark = pytest.mark.integration


async def bearer(client, email, password):
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    client.cookies.clear()  # cada request usa solo el header, salvo que el test diga otra cosa
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def admin(client):
    return await bearer(client, "admin@ticketera.local", "admin1234")


@pytest.fixture
async def cliente(client):
    return await bearer(client, "cliente@ticketera.local", "demo1234")


@pytest.fixture
async def owner(client):
    return await bearer(client, "owner@ticketera.local", "demo1234")


async def id_de(client, admin, email):
    response = await client.get("/api/v1/users", params={"email": email}, headers=admin)
    return response.json()["items"][0]["id"]


def eventos(db, tipo=None):
    with db.connect() as conn:
        rows = conn.execute(select(OutboxRow.event_type, OutboxRow.payload).order_by(OutboxRow.id)).all()
    return [p for t, p in rows if tipo is None or t == tipo]


def sub(headers):
    return jwt.decode(headers["Authorization"].split()[1], options={"verify_signature": False})["sub"]


# --- Mi cuenta -----------------------------------------------------------------------------------


async def test_me_autenticado(client, cliente):
    response = await client.get("/api/v1/users/me", headers=cliente)

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "cliente@ticketera.local" and body["roles"] == ["customer"] and body["activo"] is True
    assert "password_hash" not in body


async def test_me_con_cookie(client):
    await client.post("/api/v1/auth/login", json={"email": "cliente@ticketera.local", "password": "demo1234"})
    assert (await client.get("/api/v1/users/me")).status_code == 200


async def test_me_sin_token(client):
    response = await client.get("/api/v1/users/me")
    assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"


# --- Consulta por un admin -----------------------------------------------------------------------


async def test_listado_filtrado_por_rol(client, admin):
    response = await client.get("/api/v1/users", params={"role": "event_owner"}, headers=admin)

    assert response.status_code == 200
    body = response.json()
    assert [u["email"] for u in body["items"]] == ["owner@ticketera.local"]
    assert body["total"] == 1 and body["page"] == 1 and body["size"] == 20


async def test_listado_paginado_y_ordenado(client, admin):
    response = await client.get("/api/v1/users", params={"size": 2, "page": 2}, headers=admin)

    body = response.json()
    assert body["total"] == 3 and len(body["items"]) == 1
    todos = (await client.get("/api/v1/users", headers=admin)).json()["items"]
    assert [u["email"] for u in todos][0] == "admin@ticketera.local"


@pytest.mark.parametrize("params", [{"size": 101}, {"size": 0}, {"page": 0}])
async def test_listado_con_parametros_invalidos(client, admin, params):
    assert (await client.get("/api/v1/users", params=params, headers=admin)).status_code == 422


async def test_usuario_inexistente(client, admin):
    assert (await client.get("/api/v1/users/no-existe", headers=admin)).status_code == 404


async def test_ver_un_usuario(client, admin):
    usuario_id = await id_de(client, admin, "cliente@")
    response = await client.get(f"/api/v1/users/{usuario_id}", headers=admin)
    assert response.status_code == 200 and response.json()["id"] == usuario_id


async def test_usuario_sin_rol_admin(client, cliente):
    assert (await client.get("/api/v1/users", headers=cliente)).status_code == 403


async def test_anonimo_en_endpoints_de_admin(client):
    assert (await client.get("/api/v1/users")).status_code == 401
    assert (await client.put("/api/v1/users/x/roles/admin")).status_code == 401


# --- Roles ---------------------------------------------------------------------------------------


async def test_customer_no_se_asigna_a_un_owner(client, admin):
    """Roles excluyentes: asignar `customer` a una cuenta con `event_owner` responde 409."""
    owner_id = await id_de(client, admin, "owner@")

    r = await client.put(f"/api/v1/users/{owner_id}/roles/customer", headers=admin)

    assert r.status_code == 409 and "no puede tener customer" in r.text
    usuario = await client.get(f"/api/v1/users/{owner_id}", headers=admin)
    assert usuario.json()["roles"] == ["event_owner"]


async def test_promover_a_event_owner(client, admin, db):
    usuario_id = await id_de(client, admin, "cliente@")
    antes = len(eventos(db, "RolAsignado"))

    response = await client.put(
        f"/api/v1/users/{usuario_id}/roles/event_owner", headers={**admin, "X-Request-ID": "rid-promo"}
    )

    assert response.status_code == 200 and response.json()["roles"] == ["event_owner"]
    [evento] = eventos(db, "RolAsignado")[antes:]
    assert evento["version"] == 1 and evento["request_id"] == "rid-promo"
    assert evento["data"] == {"user_id": usuario_id, "rol": "event_owner", "asignado_por": sub(admin)}


async def test_asignacion_repetida(client, admin, db):
    usuario_id = await id_de(client, admin, "owner@")
    antes = len(eventos(db))

    response = await client.put(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin)

    assert response.status_code == 200 and response.json()["roles"].count("event_owner") == 1
    assert len(eventos(db)) == antes


async def test_asignaciones_concurrentes(client, admin, db):
    usuario_id = await id_de(client, admin, "cliente@")

    respuestas = await asyncio.gather(
        *(client.put(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin) for _ in range(2))
    )

    assert [r.status_code for r in respuestas] == [200, 200]
    assert len([e for e in eventos(db, "RolAsignado") if e["data"]["user_id"] == usuario_id]) == 1


@pytest.mark.parametrize("rol", ["superuser", "Catalog:X"])
async def test_rol_invalido(client, admin, rol):
    usuario_id = await id_de(client, admin, "cliente@")
    response = await client.put(f"/api/v1/users/{usuario_id}/roles/{rol}", headers=admin)
    assert response.status_code == 422
    assert (await client.get(f"/api/v1/users/{usuario_id}", headers=admin)).json()["roles"] == ["customer"]


async def test_permiso_con_prefijo(client, admin):
    usuario_id = await id_de(client, admin, "cliente@")
    response = await client.put(f"/api/v1/users/{usuario_id}/roles/catalog:moderator", headers=admin)
    assert response.status_code == 200 and "catalog:moderator" in response.json()["roles"]


async def test_asignacion_a_inexistente(client, admin):
    assert (await client.put("/api/v1/users/no-existe/roles/event_owner", headers=admin)).status_code == 404


async def test_asignacion_sin_rol_admin(client, admin, owner):
    usuario_id = await id_de(client, admin, "cliente@")
    response = await client.put(f"/api/v1/users/{usuario_id}/roles/admin", headers=owner)
    assert response.status_code == 403
    assert (await client.get(f"/api/v1/users/{usuario_id}", headers=admin)).json()["roles"] == ["customer"]


async def test_revocar_event_owner(client, admin, db):
    usuario_id = await id_de(client, admin, "owner@")

    response = await client.delete(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin)

    assert response.status_code == 200 and response.json()["roles"] == ["customer"]
    [evento] = eventos(db, "RolRevocado")
    assert evento["data"] == {"user_id": usuario_id, "rol": "event_owner", "revocado_por": sub(admin)}


async def test_revocar_rol_que_no_tiene(client, admin, db):
    usuario_id = await id_de(client, admin, "cliente@")
    response = await client.delete(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin)
    assert response.status_code == 200 and eventos(db, "RolRevocado") == []


async def test_revocar_customer_da_409(client, admin, db):
    usuario_id = await id_de(client, admin, "cliente@")

    response = await client.delete(f"/api/v1/users/{usuario_id}/roles/customer", headers=admin)

    assert response.status_code == 409
    assert "customer solo se quita" in response.json()["detail"]
    assert (await client.get(f"/api/v1/users/{usuario_id}", headers=admin)).json()["roles"] == ["customer"]
    assert eventos(db, "RolRevocado") == []


async def test_revocar_customer_a_un_owner_no_cambia_nada(client, admin, db):
    usuario_id = await id_de(client, admin, "owner@")

    response = await client.delete(f"/api/v1/users/{usuario_id}/roles/customer", headers=admin)

    assert response.status_code == 200 and response.json()["roles"] == ["event_owner"]
    assert eventos(db, "RolRevocado") == []


async def test_revocar_customer_y_asignar_event_owner_a_la_vez(client, admin, db):
    usuario_id = await id_de(client, admin, "cliente@")

    revocacion, asignacion = await asyncio.gather(
        client.delete(f"/api/v1/users/{usuario_id}/roles/customer", headers=admin),
        client.put(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin),
    )

    assert asignacion.status_code == 200 and revocacion.status_code in (200, 409)
    assert (await client.get(f"/api/v1/users/{usuario_id}", headers=admin)).json()["roles"] == ["event_owner"]
    # el customer se quita una sola vez, por la asignación de event_owner
    revocados = [e["data"] for e in eventos(db, "RolRevocado") if e["data"]["user_id"] == usuario_id]
    assert revocados == [{"user_id": usuario_id, "rol": "customer", "revocado_por": sub(admin)}]


async def test_admin_se_quita_su_propio_admin(client, admin):
    response = await client.delete(f"/api/v1/users/{sub(admin)}/roles/admin", headers=admin)

    assert response.status_code == 409
    assert "admin" in (await client.get("/api/v1/users/me", headers=admin)).json()["roles"]


async def test_rol_revocado_con_sesion_abierta(client, admin):
    await client.post("/api/v1/auth/login", json={"email": "owner@ticketera.local", "password": "demo1234"})
    refresh = client.cookies.get("refresh_token")
    client.cookies.clear()
    usuario_id = await id_de(client, admin, "owner@")
    await client.delete(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin)

    renovado = await client.post("/api/v1/auth/refresh", cookies={"refresh_token": refresh})

    roles = jwt.decode(renovado.json()["access_token"], options={"verify_signature": False})["roles"]
    assert "event_owner" not in roles


# --- Desactivación y reactivación --------------------------------------------------------------


async def test_desactivar_y_reactivar(client, admin, db):
    await client.post("/api/v1/auth/login", json={"email": "cliente@ticketera.local", "password": "demo1234"})
    refresh = client.cookies.get("refresh_token")
    client.cookies.clear()
    usuario_id = await id_de(client, admin, "cliente@")

    desactivado = await client.post(f"/api/v1/users/{usuario_id}/deactivate", headers=admin)
    repetido = await client.post(f"/api/v1/users/{usuario_id}/deactivate", headers=admin)

    assert desactivado.json()["activo"] is False and repetido.status_code == 200
    assert len(eventos(db, "UsuarioDesactivado")) == 1
    assert (await client.post("/api/v1/auth/refresh", cookies={"refresh_token": refresh})).status_code == 401
    login = await client.post("/api/v1/auth/login", json={"email": "cliente@ticketera.local", "password": "demo1234"})
    assert login.status_code == 401

    reactivado = await client.post(f"/api/v1/users/{usuario_id}/activate", headers=admin)
    otra_vez = await client.post(f"/api/v1/users/{usuario_id}/activate", headers=admin)

    assert reactivado.json()["activo"] is True and otra_vez.status_code == 200
    assert len(eventos(db, "UsuarioReactivado")) == 1
    login = await client.post("/api/v1/auth/login", json={"email": "cliente@ticketera.local", "password": "demo1234"})
    assert login.status_code == 200


async def test_admin_intenta_desactivarse(client, admin):
    response = await client.post(f"/api/v1/users/{sub(admin)}/deactivate", headers=admin)
    assert response.status_code == 409
    assert (await client.get("/api/v1/users/me", headers=admin)).json()["activo"] is True


@pytest.mark.parametrize("accion", ["deactivate", "activate"])
async def test_estado_de_inexistente(client, admin, accion):
    assert (await client.post(f"/api/v1/users/no-existe/{accion}", headers=admin)).status_code == 404


async def test_admin_con_cookie_desde_otro_origen(client):
    await client.post("/api/v1/auth/login", json={"email": "admin@ticketera.local", "password": "admin1234"})
    usuario_id = (await client.get("/api/v1/users", params={"email": "cliente@"})).json()["items"][0]["id"]

    response = await client.put(f"/api/v1/users/{usuario_id}/roles/admin", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


# --- Punta a punta ---------------------------------------------------------------------------------


async def test_cliente_promovido_renueva_y_tiene_el_rol(client, admin):
    login = await client.post("/api/v1/auth/login", json={"email": "cliente@ticketera.local", "password": "demo1234"})
    assert jwt.decode(login.json()["access_token"], options={"verify_signature": False})["roles"] == ["customer"]
    refresh = client.cookies.get("refresh_token")
    client.cookies.clear()

    usuario_id = await id_de(client, admin, "cliente@")
    assert (await client.put(f"/api/v1/users/{usuario_id}/roles/event_owner", headers=admin)).status_code == 200

    renovado = await client.get(
        "/api/v1/auth/refresh", params={"next": "http://localhost:3002/mis-eventos"}, cookies={"refresh_token": refresh}
    )
    assert renovado.status_code == 302
    access = renovado.cookies.get("access_token")
    assert jwt.decode(access, options={"verify_signature": False})["roles"] == ["event_owner"]
    assert (await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {access}"})).json()["roles"] == [
        "event_owner",
    ]
