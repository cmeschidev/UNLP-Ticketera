"""API sin base ni Redis: OpenAPI, `/api/v1/sesion` con tokens de prueba y `/health/ready`."""

import httpx
import pytest
from fastapi.testclient import TestClient

from notifications.container import Container
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-notifications")


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


class Roto:
    def connect(self):
        raise OSError("sin base")

    def ping(self):
        raise OSError("sin redis")


class Ok:
    def ping(self):
        return True


def container(key_provider=None, **kwargs) -> Container:
    return Container(
        NotificationsSettings(), load_config({}), key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks), **kwargs
    )


def client(c: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def test_openapi_documenta_los_endpoints():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    assert spec["info"]["title"] == "tiketeAR - notifications"
    assert spec["paths"]["/health"]["get"]["tags"] == ["health"]
    assert set(spec["paths"]["/health/ready"]["get"]["responses"]) == {"200", "503"}
    sesion = spec["paths"]["/api/v1/sesion"]["get"]
    assert sesion["tags"] == ["sesion"] and sesion["summary"] == "Usuario autenticado"
    assert {"200", "401", "403", "503"} <= set(sesion["responses"])
    envio = spec["paths"]["/api/v1/envios"]["post"]
    assert envio["tags"] == ["envios"] and envio["summary"]
    assert {"202", "400", "401", "403", "409", "422"} <= set(envio["responses"])
    assert not {"201", "503"} & set(envio["responses"])
    assert envio["responses"]["202"]["content"]["application/json"]["schema"]["$ref"].endswith("/EnvioAceptadoOut")
    listado = spec["paths"]["/api/v1/envios"]["get"]
    assert {"200", "401", "403"} <= set(listado["responses"])
    assert {p["name"] for p in listado["parameters"]} >= {"estado", "canal", "plantilla", "user_id", "limite", "desde"}
    detalle = spec["paths"]["/api/v1/envios/{envio_id}"]["get"]
    assert {"200", "401", "403", "404"} <= set(detalle["responses"])
    assert sesion["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/SesionOut")
    estadisticas = spec["paths"]["/api/v1/estadisticas"]["get"]
    assert estadisticas["tags"] == ["estadisticas"]
    assert {"200", "401", "403"} <= set(estadisticas["responses"])
    assert estadisticas["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/EstadoServicio")


def test_openapi_documenta_las_plantillas():
    paths = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()["paths"]
    esperado = {
        ("/api/v1/plantillas", "get"): {"200", "401", "403"},
        ("/api/v1/plantillas", "post"): {"201", "401", "403", "409", "422"},
        ("/api/v1/plantillas/{nombre}", "get"): {"200", "401", "403", "404"},
        ("/api/v1/plantillas/{nombre}", "put"): {"200", "401", "403", "404", "409", "422"},
        ("/api/v1/plantillas/{nombre}", "delete"): {"204", "401", "403", "404", "409"},
        ("/api/v1/plantillas/{nombre}/vista-previa", "post"): {"200", "401", "403", "404", "422"},
    }
    for (ruta, metodo), codigos in esperado.items():
        op = paths[ruta][metodo]
        assert op["tags"] == ["plantillas"] and op["summary"], (ruta, metodo)
        assert codigos <= set(op["responses"]), (ruta, metodo)


def test_simulador_sms_solo_si_esta_habilitado():
    con = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()["paths"]
    assert {"/fake-sms/api/mensajes", "/fake-sms/api/fallas"} <= set(con)
    sin_sim = Container(
        NotificationsSettings(sms_simulador=False), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks)
    )
    tc = TestClient(create_app(sin_sim, run_lifespan=False))
    assert not any(r.startswith("/fake-sms") for r in tc.get("/openapi.json").json()["paths"])
    assert tc.post("/fake-sms/api/mensajes", json={"para": "+5492215550101", "texto": "x"}).status_code == 404


def test_swagger_ui():
    assert TestClient(create_app(container(), run_lifespan=False)).get("/docs").status_code == 200


async def test_sesion_con_token_valido():
    token = issue_token(KEYPAIR, sub="u-7", roles=["customer", "event_owner"])
    async with client(container()) as c:
        response = await c.get("/api/v1/sesion", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"user_id": "u-7", "roles": ["customer", "event_owner"]}


async def test_sesion_con_la_cookie():
    token = issue_token(KEYPAIR, sub="u-8", roles=["customer"])
    async with client(container()) as c:
        response = await c.get("/api/v1/sesion", headers={"Cookie": f"otra=1; access_token={token}"})

    assert response.status_code == 200 and response.json()["user_id"] == "u-8"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer no-es-un-jwt"},
        {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-1', roles=['customer'], ttl_seconds=-120)}"},
        {"Authorization": f"Bearer {issue_token(generate_keypair('k-ajena'), sub='u-1', roles=['customer'])}"},
    ],
    ids=["sin-token", "malformado", "vencido", "firma-ajena"],
)
async def test_sesion_sin_token_valido_da_401(headers):
    async with client(container()) as c:
        response = await c.get("/api/v1/sesion", headers=headers)

    assert response.status_code == 401


async def test_sesion_sin_claves_de_identity_da_503():
    token = issue_token(KEYPAIR, sub="u-1", roles=["customer"])
    async with client(container(SinClaves())) as c:
        response = await c.get("/api/v1/sesion", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 503


async def test_health():
    async with client(container()) as c:
        response = await c.get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


async def test_ready_sin_base_ni_redis():
    async with client(container(engine=Roto(), redis_client=Roto())) as c:
        response = await c.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": False, "redis": False}


async def test_ready_sin_base():
    async with client(container(engine=Roto(), redis_client=Ok())) as c:
        response = await c.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": False, "redis": True}
