"""etapa1-platform-service-tokens 1.3 y 1.4: tokens de servicio en las dependencias de FastAPI."""

import httpx
import pytest
from fastapi import Depends, FastAPI

from ticketera_auth import (
    JwtAuthenticator,
    Principal,
    StaticKeyProvider,
    current_principal,
    current_user,
    load_config,
    require_roles,
    require_service,
)
from ticketera_auth.testing import issue_token
from ticketera_logging import RequestLogMiddleware, configure_logging


@pytest.fixture
def app(keypair) -> FastAPI:
    app = FastAPI()
    app.state.calls = 0

    def hit(p: Principal) -> dict:
        app.state.calls += 1
        return {"user_id": p.user_id, "kind": p.kind.value}

    @app.get("/yo")
    async def yo(p: Principal = Depends(current_user)):
        return hit(p)

    @app.get("/quien")
    async def quien(p: Principal = Depends(current_principal)):
        return hit(p)

    @app.get("/usuario-pagos")
    async def usuario_pagos(p: Principal = Depends(require_roles("payments:client"))):
        return hit(p)

    @app.get("/lector")
    async def lector(p: Principal = Depends(require_roles("admin", "catalog:reader", servicios=True))):
        return hit(p)

    @app.get("/interno")
    async def interno(p: Principal = Depends(require_service("payments:client"))):
        return hit(p)

    app.add_middleware(
        RequestLogMiddleware,
        authenticator=JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider(keypair.jwks)),
    )
    return app


@pytest.fixture
def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


@pytest.fixture
def usuario(keypair):
    def _h(*roles: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {issue_token(keypair, sub='u-1', roles=roles)}"}

    return _h


@pytest.fixture
def servicio(keypair):
    def _h(*roles: str, client_id: str = "sales") -> dict[str, str]:
        token = issue_token(keypair, sub=f"svc:{client_id}", roles=roles, token_use="service")
        return {"Authorization": f"Bearer {token}"}

    return _h


# --- Token de servicio en un endpoint de usuario --------------------------------------------------


async def test_servicio_en_endpoint_autenticado(client, app, servicio):
    response = await client.get("/yo", headers=servicio("payments:client"))

    assert response.status_code == 403
    assert response.json() == {"detail": "Los tokens de servicio no pueden usar este endpoint"}
    assert app.state.calls == 0


async def test_servicio_con_el_rol_en_endpoint_de_usuario(client, app, servicio):
    assert (await client.get("/usuario-pagos", headers=servicio("payments:client"))).status_code == 403
    assert app.state.calls == 0


async def test_usuario_sigue_entrando_a_endpoints_de_usuario(client, usuario):
    assert (await client.get("/yo", headers=usuario("customer"))).json() == {"user_id": "u-1", "kind": "usuario"}
    assert (await client.get("/usuario-pagos", headers=usuario("payments:client"))).status_code == 200


# --- Endpoint exclusivo de servicios -------------------------------------------------------------


async def test_servicio_con_el_rol_requerido(client, servicio):
    response = await client.get("/interno", headers=servicio("payments:client"))

    assert response.status_code == 200
    assert response.json() == {"user_id": "svc:sales", "kind": "servicio"}


async def test_usuario_con_el_mismo_rol_en_endpoint_de_servicios(client, app, usuario):
    response = await client.get("/interno", headers=usuario("payments:client", "admin"))

    assert response.status_code == 403
    assert response.json() == {"detail": "Este endpoint es solo para servicios"}
    assert app.state.calls == 0


async def test_servicio_sin_el_rol(client, servicio):
    response = await client.get("/interno", headers=servicio("catalog:reader"))

    assert response.status_code == 403 and response.json() == {"detail": "No tiene el rol requerido"}


async def test_anonimo_en_endpoint_de_servicios(client):
    response = await client.get("/interno")

    assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"


# --- Endpoint para usuarios y servicios ----------------------------------------------------------


async def test_admin_o_servicio_lector(client, usuario, servicio):
    assert (await client.get("/lector", headers=usuario("admin"))).json()["kind"] == "usuario"
    assert (await client.get("/lector", headers=servicio("catalog:reader"))).json()["kind"] == "servicio"


async def test_usuario_sin_rol_en_endpoint_mixto(client, usuario):
    assert (await client.get("/lector", headers=usuario("customer"))).status_code == 403


async def test_anonimo_en_endpoint_mixto(client):
    assert (await client.get("/lector")).status_code == 401


async def test_current_principal_acepta_los_dos(client, usuario, servicio):
    assert (await client.get("/quien", headers=usuario())).json()["kind"] == "usuario"
    assert (await client.get("/quien", headers=servicio())).json()["kind"] == "servicio"
    assert (await client.get("/quien")).status_code == 401


# --- Token de servicio en la cookie ---------------------------------------------------------------


async def test_cookie_de_servicio_en_endpoint_autenticado(client, app, keypair):
    token = issue_token(keypair, sub="svc:sales", roles=["payments:client"], token_use="service")

    for path in ("/yo", "/interno", "/quien"):
        assert (await client.get(path, headers={"Cookie": f"access_token={token}"})).status_code == 401
    assert app.state.calls == 0


# --- 1.4: log del rechazo por tipo de token ------------------------------------------------------


async def test_log_del_rechazo_por_tipo_de_token(client, servicio, stdout_events):
    configure_logging("svc-test")
    headers = servicio("payments:client")
    token = headers["Authorization"].removeprefix("Bearer ")
    stdout_events()

    await client.get("/yo", headers=headers)

    eventos = stdout_events()
    rechazo = next(e for e in eventos if e["event"] == "auth_rechazada")
    assert rechazo["reason"] == "token_type_not_allowed" and rechazo["kind"] == "servicio"
    assert rechazo["user_id"] == "svc:sales"
    assert token not in str(eventos) and token.split(".")[2] not in str(eventos)


def test_require_service_sin_roles():
    with pytest.raises(ValueError):
        require_service()
