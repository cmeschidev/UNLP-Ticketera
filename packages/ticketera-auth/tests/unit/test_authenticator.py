"""`JwtAuthenticator` con `RequestLogMiddleware`: entradas de la bitácora y tokens fuera de los logs."""

import logging
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from ticketera_auth import JwksKeyProvider, JwtAuthenticator, StaticKeyProvider, load_config
from ticketera_auth.testing import issue_token
from ticketera_logging import RequestLogMiddleware, configure_logging


def make_app(authenticator) -> FastAPI:
    app = FastAPI()
    app.state.calls = 0

    @app.get("/api/v1/eventos")
    async def eventos():
        app.state.calls += 1
        return []

    app.add_middleware(RequestLogMiddleware, authenticator=authenticator)
    return app


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


@pytest.fixture(autouse=True)
def _logging(monkeypatch):
    configure_logging("catalog")
    monkeypatch.setattr(logging.getLogger("httpx"), "disabled", True)


@pytest.fixture
def authenticator(keypair):
    return JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider(keypair.jwks))


@pytest.fixture
def identity_down_authenticator():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("identity caído", request=request)

    async def no_sleep(_):
        return None

    provider = JwksKeyProvider(
        "http://identity:8001/api/v1/auth/jwks", transport=httpx.MockTransport(down), sleep=no_sleep
    )
    return JwtAuthenticator(load_config({}), key_provider=provider)


@pytest.fixture
def http_entries(stdout_events):
    def _read() -> tuple[list[dict], list[dict]]:
        events = stdout_events()
        return [e for e in events if e["event"] == "http_request"], events

    return _read


def assert_token_not_logged(token: str, text: str) -> None:
    assert token not in text
    for fragment in token.split("."):
        assert fragment not in text


# --- Resultado de la autenticación en la bitácora ----------------------------------------------


async def test_request_autenticado_registrado(authenticator, keypair, http_entries):
    app = make_app(authenticator)
    token = issue_token(keypair, sub="u-123")

    response = await client_for(app).get("/api/v1/eventos", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    [entry], _ = http_entries()
    assert entry["auth"] == "authenticated"
    assert entry["user_id"] == "u-123"
    assert entry["status_code"] == 200


async def test_request_autenticado_con_cookie(authenticator, keypair, http_entries):
    token = issue_token(keypair, sub="u-cookie")

    response = await client_for(make_app(authenticator)).get(
        "/api/v1/eventos", headers={"Cookie": f"access_token={token}"}
    )

    assert response.status_code == 200
    [entry], _ = http_entries()
    assert entry["user_id"] == "u-cookie"


async def test_token_vencido_rechazado_y_registrado(authenticator, keypair, http_entries, capsys):
    app = make_app(authenticator)
    token = issue_token(keypair, ttl_seconds=-120)

    response = await client_for(app).get("/api/v1/eventos", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": "Token vencido"}
    assert app.state.calls == 0
    [entry], events = http_entries()
    assert entry["auth"] == "rejected"
    assert entry["status_code"] == 401
    assert "user_id" not in entry
    [rejection] = [e for e in events if e["event"] == "auth_rechazada"]
    assert rejection["reason"] == "expired"


async def test_token_invalido_rechazado(authenticator, other_keypair, http_entries):
    app = make_app(authenticator)

    response = await client_for(app).get(
        "/api/v1/eventos", headers={"Authorization": f"Bearer {issue_token(other_keypair)}"}
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Credenciales inválidas"}
    assert app.state.calls == 0
    [entry], events = http_entries()
    assert entry["auth"] == "rejected"
    assert [e["reason"] for e in events if e["event"] == "auth_rechazada"] == ["invalid"]


async def test_header_con_formato_invalido(authenticator, http_entries):
    response = await client_for(make_app(authenticator)).get("/api/v1/eventos", headers={"Authorization": "Basic abc"})

    assert response.status_code == 401
    [entry], _ = http_entries()
    assert entry["auth"] == "rejected"


async def test_request_anonimo_registrado(authenticator, http_entries):
    app = make_app(authenticator)

    response = await client_for(app).get("/api/v1/eventos")

    assert response.status_code == 200
    assert app.state.calls == 1
    [entry], _ = http_entries()
    assert entry["auth"] == "anonymous"
    assert "user_id" not in entry


# --- Identity no disponible ---------------------------------------------------------------------


async def test_identity_caido_sin_claves_responde_503(identity_down_authenticator, keypair, http_entries):
    app = make_app(identity_down_authenticator)

    response = await client_for(app).get("/api/v1/eventos", headers={"Authorization": f"Bearer {issue_token(keypair)}"})

    assert response.status_code == 503
    assert "WWW-Authenticate" not in response.headers
    assert app.state.calls == 0
    [entry], events = http_entries()
    assert entry["auth"] == "rejected"
    assert entry["status_code"] == 503
    assert [e["reason"] for e in events if e["event"] == "auth_rechazada"] == ["keys_unavailable"]


async def test_anonimo_con_identity_caido(identity_down_authenticator, http_entries):
    app = make_app(identity_down_authenticator)

    response = await client_for(app).get("/api/v1/eventos")

    assert response.status_code == 200
    assert app.state.calls == 1
    [entry], _ = http_entries()
    assert entry["auth"] == "anonymous"


# --- El token no se registra ----------------------------------------------------------------------


@pytest.mark.parametrize("ttl_seconds", [-120, 900])
@pytest.mark.parametrize("where", ["header", "cookie"])
async def test_ningun_log_contiene_el_token(authenticator, keypair, capsys, ttl_seconds, where):
    token = issue_token(keypair, ttl_seconds=ttl_seconds)
    headers = {"Authorization": f"Bearer {token}"} if where == "header" else {"Cookie": f"access_token={token}"}

    await client_for(make_app(authenticator)).get(f"/api/v1/eventos?access_token={token}", headers=headers)

    assert_token_not_logged(token, capsys.readouterr().out)
    assert_token_not_logged(token, Path("logs/catalog.log").read_text(encoding="utf-8"))
