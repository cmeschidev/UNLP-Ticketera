"""Dependencias FastAPI: `optional_user`, `current_user`, `require_roles`, origen y OpenAPI."""

import httpx
import pytest
from fastapi import Depends, FastAPI

from ticketera_auth import (
    AUTH_RESPONSES,
    JwtAuthenticator,
    Principal,
    StaticKeyProvider,
    current_user,
    get_auth_config,
    load_config,
    optional_user,
    require_roles,
)
from ticketera_auth.testing import issue_token
from ticketera_logging import RequestLogMiddleware


@pytest.fixture
def app(keypair) -> FastAPI:
    app = FastAPI()
    app.state.calls = 0

    def hit(principal: Principal | None) -> dict:
        app.state.calls += 1
        if principal is None:
            return {"user_id": None}
        return {"user_id": principal.user_id, "roles": sorted(principal.roles), "jti": principal.jti}

    @app.get("/publico")
    async def publico(user: Principal | None = Depends(optional_user)):
        return hit(user)

    @app.get("/yo", responses=AUTH_RESPONSES)
    async def yo(user: Principal = Depends(current_user)):
        return hit(user)

    @app.post("/yo")
    async def yo_post(user: Principal = Depends(current_user)):
        return hit(user)

    @app.get("/admin", responses=AUTH_RESPONSES)
    async def admin(user: Principal = Depends(require_roles("admin"))):
        return hit(user)

    @app.post("/admin")
    async def admin_post(user: Principal = Depends(require_roles("admin"))):
        return hit(user)

    @app.get("/gestion")
    async def gestion(user: Principal = Depends(require_roles("admin", "event_owner"))):
        return hit(user)

    @app.get("/moderacion")
    async def moderacion(user: Principal = Depends(require_roles("catalog:moderator"))):
        return hit(user)

    app.dependency_overrides[get_auth_config] = lambda: load_config({"AUTH_ALLOWED_ORIGINS": "http://localhost:3002"})
    app.add_middleware(
        RequestLogMiddleware,
        authenticator=JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider(keypair.jwks)),
    )
    return app


@pytest.fixture
def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


@pytest.fixture
def bearer(keypair):
    def _bearer(*roles: str, sub: str = "u-1") -> dict[str, str]:
        return {"Authorization": f"Bearer {issue_token(keypair, sub=sub, roles=roles)}"}

    return _bearer


@pytest.fixture
def cookie(keypair):
    def _cookie(*roles: str) -> dict[str, str]:
        return {"Cookie": f"access_token={issue_token(keypair, roles=roles)}"}

    return _cookie


# --- Endpoint que requiere autenticación ------------------------------------------------------


async def test_anonimo_en_endpoint_autenticado(client, app):
    response = await client.get("/yo")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": "No autenticado"}
    assert app.state.calls == 0


async def test_autenticado_en_endpoint_autenticado(client, app, bearer):
    response = await client.get("/yo", headers=bearer("customer"))

    assert response.status_code == 200
    assert app.state.calls == 1


async def test_optional_user(client, bearer):
    assert (await client.get("/publico")).json() == {"user_id": None}
    assert (await client.get("/publico", headers=bearer(sub="u-9"))).json()["user_id"] == "u-9"


# --- Datos del usuario disponibles para el endpoint ---------------------------------------------


async def test_endpoint_lee_el_usuario_actual(client, keypair):
    token = issue_token(keypair, sub="u-7", roles=["customer", "event_owner"], jti="j-7")

    response = await client.get("/yo", headers={"Authorization": f"Bearer {token}"})

    assert response.json() == {"user_id": "u-7", "roles": ["customer", "event_owner"], "jti": "j-7"}


# --- Autorización por roles -----------------------------------------------------------------------


async def test_usuario_con_el_rol_requerido(client, app, bearer):
    response = await client.get("/admin", headers=bearer("customer", "admin"))

    assert response.status_code == 200
    assert app.state.calls == 1


async def test_usuario_sin_el_rol_requerido(client, app, bearer):
    response = await client.get("/admin", headers=bearer("customer"))

    assert response.status_code == 403
    assert response.json() == {"detail": "No tiene el rol requerido"}
    assert app.state.calls == 0


async def test_cualquiera_de_varios_roles(client, bearer):
    assert (await client.get("/gestion", headers=bearer("event_owner"))).status_code == 200
    assert (await client.get("/gestion", headers=bearer("customer"))).status_code == 403


async def test_rol_con_prefijo_de_servicio(client, bearer):
    assert (await client.get("/moderacion", headers=bearer("moderator"))).status_code == 403
    assert (await client.get("/moderacion", headers=bearer("identity:moderator"))).status_code == 403
    assert (await client.get("/moderacion", headers=bearer("catalog:moderator"))).status_code == 200


async def test_anonimo_en_endpoint_con_rol_da_401(client, app):
    response = await client.get("/admin")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert app.state.calls == 0


def test_require_roles_sin_roles():
    with pytest.raises(ValueError):
        require_roles()


async def test_sin_middleware_todo_es_anonimo():
    app = FastAPI()

    @app.get("/yo")
    async def yo(user: Principal = Depends(current_user)):
        return {}

    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    assert (await client.get("/yo", headers={"Authorization": "Bearer x"})).status_code == 401


# --- Protección de origen para requests con cookie ----------------------------------------------


async def test_origen_permitido(client, app, cookie):
    response = await client.post("/yo", headers={**cookie("customer"), "Origin": "http://localhost:3002"})

    assert response.status_code == 200
    assert app.state.calls == 1


@pytest.mark.parametrize("path", ["/yo", "/admin"])
async def test_origen_no_permitido(client, app, cookie, path):
    response = await client.post(path, headers={**cookie("admin"), "Origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json() == {"detail": "Origen no permitido"}
    assert app.state.calls == 0


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
async def test_otros_metodos_que_modifican_estado(app, keypair, method):
    @app.api_route("/recurso", methods=[method])
    async def recurso(user: Principal = Depends(current_user)):
        return {}

    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    headers = {"Cookie": f"access_token={issue_token(keypair)}", "Origin": "https://evil.example"}
    assert (await client.request(method, "/recurso", headers=headers)).status_code == 403


async def test_lectura_desde_otro_origen(client, app, cookie):
    response = await client.get("/yo", headers={**cookie("customer"), "Origin": "https://evil.example"})

    assert response.status_code == 200


async def test_token_en_el_header_desde_otro_origen(client, app, bearer):
    response = await client.post("/yo", headers={**bearer("customer"), "Origin": "https://evil.example"})

    assert response.status_code == 200
    assert app.state.calls == 1


async def test_cookie_sin_origin_no_se_controla(client, cookie):
    assert (await client.post("/yo", headers=cookie("customer"))).status_code == 200


# --- OpenAPI --------------------------------------------------------------------------------------


async def test_openapi_documenta_401_y_403(client):
    spec = (await client.get("/openapi.json")).json()

    for path in ("/yo", "/admin"):
        responses = spec["paths"][path]["get"]["responses"]
        assert {"200", "401", "403"} <= set(responses)
        assert responses["401"]["content"]["application/json"]["schema"]["$ref"].endswith("/AuthErrorDetail")
    assert "AuthErrorDetail" in spec["components"]["schemas"]
