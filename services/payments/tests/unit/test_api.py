"""API sin base ni Redis: OpenAPI, `/api/v1/sesion` con tokens de prueba y `/health/ready`."""

import httpx
import pytest
from fastapi.testclient import TestClient

from payments.container import Container
from payments.presentation.api.app import create_app
from payments.settings import PaymentsSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-payments")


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
        PaymentsSettings(), load_config({}), key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks), **kwargs
    )


def client(c: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def test_openapi_documenta_los_endpoints():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    assert spec["info"]["title"] == "tiketeAR - payments"
    assert spec["paths"]["/health"]["get"]["tags"] == ["health"]
    assert set(spec["paths"]["/health/ready"]["get"]["responses"]) == {"200", "503"}
    sesion = spec["paths"]["/api/v1/sesion"]["get"]
    assert sesion["tags"] == ["sesion"] and sesion["summary"] == "Usuario autenticado"
    assert {"200", "401", "403", "503"} <= set(sesion["responses"])
    assert sesion["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/SesionOut")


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


# --- 6.4: endpoints de pagos documentados (etapa1-payments-core) ---------------------------------

# (método, path, tag, modelo de la respuesta OK o None, códigos de error documentados)
ENDPOINTS_PAGOS = [
    ("post", "/api/v1/intentos-de-pago", "intentos", "IntentoOut", {"400", "401", "403", "409", "422"}),
    ("get", "/api/v1/intentos-de-pago/{intento_id}", "intentos", "IntentoOut", {"401", "403", "404"}),
    ("post", "/api/v1/webhooks/{gateway}", "webhooks", "WebhookOut", {"401", "404", "503"}),
    ("get", "/api/v1/retenciones", "retenciones", None, {"401", "403"}),
    ("post", "/api/v1/retenciones/{evento_id}/bloqueo", "retenciones", "RetencionOut", {"401", "403", "404", "409"}),
    ("delete", "/api/v1/retenciones/{evento_id}/bloqueo", "retenciones", "RetencionOut", {"401", "403", "404", "409"}),
    ("patch", "/api/v1/retenciones/{evento_id}", "retenciones", "RetencionOut", {"401", "403", "404", "409", "422"}),
    ("post", "/api/v1/liquidaciones", "liquidaciones", None, {"400", "401", "403"}),
    ("get", "/api/v1/liquidaciones", "liquidaciones", None, {"401", "403"}),
    ("get", "/api/v1/owners/me/saldo", "owners", "SaldoOwnerOut", {"401", "403"}),
    ("post", "/fake-gw/{gateway}/api/cobros", "fake-gateways", "CobroOut", {"400", "404", "500", "503"}),
    ("get", "/fake-gw/{gateway}/api/cobros/{referencia}", "fake-gateways", "CobroOut", {"404", "500", "503"}),
    (
        "post",
        "/fake-gw/{gateway}/api/cobros/{referencia}/resolver-automatico",
        "fake-gateways",
        "CobroOut",
        {"404", "500", "503"},
    ),
]


@pytest.fixture(scope="module")
def spec():
    return TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()


@pytest.mark.parametrize(("method", "path", "tag", "model", "errors"), ENDPOINTS_PAGOS, ids=lambda v: str(v))
def test_endpoint_de_pagos_documentado(spec, method, path, tag, model, errors):
    operation = spec["paths"][path][method]

    assert operation["tags"] == [tag] and operation.get("summary")
    assert errors <= set(operation["responses"])
    ok = next(code for code in operation["responses"] if code.startswith("2"))
    assert "application/json" in operation["responses"][ok]["content"]
    if model:
        assert operation["responses"][ok]["content"]["application/json"]["schema"]["$ref"].endswith(f"/{model}")


def test_no_hay_endpoints_sin_documentar(spec):
    documentados = {(m, p) for m, p, *_ in ENDPOINTS_PAGOS} | {
        ("get", "/health"),
        ("get", "/health/ready"),
        ("get", "/api/v1/sesion"),
    }
    publicados = {(m, p) for p, ops in spec["paths"].items() for m in ops}
    assert publicados == documentados
