import asyncio
import logging
import re

import httpx
import pytest
from fastapi import FastAPI

from ticketera_logging import (
    AuthResult,
    RequestLogMiddleware,
    bind_user,
    configure_logging,
    get_auth_result,
    get_logger,
    outgoing_headers,
)

VALID_TOKEN = "Bearer token-u-123"


class FakeAuthenticator:
    """Acepta `VALID_TOKEN` como el usuario `u-123`, rechaza cualquier otro y puede demorar."""

    def __init__(self, delay_s: float = 0) -> None:
        self.delay_s = delay_s

    async def __call__(self, headers: dict[str, str]) -> AuthResult:
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        authorization = headers.get("authorization")
        if authorization is None:
            return AuthResult.anonymous()
        if authorization == VALID_TOKEN:
            return AuthResult.authenticated("u-123")
        return AuthResult.rejected()


def make_app(**middleware_kwargs) -> FastAPI:
    app = FastAPI()
    app.state.calls = 0
    log = get_logger("app.endpoints")

    @app.get("/api/v1/ping")
    async def ping():
        app.state.calls += 1
        log.info("ping_recibido")
        return {"ok": True}

    @app.get("/api/v1/eventos/{evento_id}")
    async def evento(evento_id: int):
        return {"id": evento_id}

    @app.get("/api/v1/marca/{marca}")
    async def marca(marca: str):
        log.info("antes", marca=marca)
        await asyncio.sleep(0.05)
        log.info("despues", marca=marca, headers=outgoing_headers())
        return {"marca": marca}

    @app.get("/api/v1/boom")
    async def boom():
        raise RuntimeError("falla")

    @app.get("/api/v1/bind")
    async def bind():
        bind_user("u-999")
        log.info("con_usuario")
        return {}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready():
        return {"status": "ok"}

    app.add_middleware(RequestLogMiddleware, **middleware_kwargs)
    return app


@pytest.fixture
def client_for():
    def _client(app) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False, client=("10.0.0.7", 51000))
        return httpx.AsyncClient(transport=transport, base_url="http://testserver")

    return _client


@pytest.fixture
def http_entries(stdout_events):
    def _read() -> tuple[list[dict], list[dict]]:
        events = stdout_events()
        entries = [e for e in events if e["event"] == "http_request"]
        return entries, [e for e in events if e["logger"] == "app.endpoints"]

    return _read


@pytest.fixture(autouse=True)
def _logging(capsys, monkeypatch):
    configure_logging("identity")
    # El cliente httpx del test loguea cada request (con su URL completa): no es parte de la app.
    monkeypatch.setattr(logging.getLogger("httpx"), "disabled", True)


# --- 6.1: timer, request_id, outgoing_headers y bind_user ---------------------------------


async def test_request_exitoso(client_for, http_entries):
    response = await client_for(make_app()).get("/api/v1/ping")

    assert response.status_code == 200
    [entry], _ = http_entries()
    assert entry["method"] == "GET"
    assert entry["path"] == "/api/v1/ping"
    assert entry["status_code"] == 200
    assert entry["duration_ms"] > 0
    assert entry["request_id"] == response.headers["X-Request-ID"]
    assert entry["level"] == "info"
    assert entry["client_ip"] == "10.0.0.7"
    assert "timestamp" in entry


async def test_request_con_header_valido(client_for, http_entries):
    response = await client_for(make_app()).get("/api/v1/ping", headers={"X-Request-ID": "7f3c-abc.1_2"})

    assert response.headers["X-Request-ID"] == "7f3c-abc.1_2"
    [entry], [endpoint_log] = http_entries()
    assert entry["request_id"] == "7f3c-abc.1_2"
    assert endpoint_log["event"] == "ping_recibido"
    assert endpoint_log["request_id"] == "7f3c-abc.1_2"


async def test_request_sin_header_genera_uno(client_for, http_entries):
    response = await client_for(make_app()).get("/api/v1/ping")

    request_id = response.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    [entry], [endpoint_log] = http_entries()
    assert entry["request_id"] == endpoint_log["request_id"] == request_id


@pytest.mark.parametrize("invalid", ["con espacios", "a" * 129, "x;DROP", "ñ"])
async def test_request_con_header_invalido_genera_uno(client_for, http_entries, invalid):
    response = await client_for(make_app()).get("/api/v1/ping", headers={"X-Request-ID": invalid.encode("utf-8")})

    assert response.headers["X-Request-ID"] != invalid
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


async def test_requests_concurrentes_con_contextos_aislados(client_for, http_entries):
    client = client_for(make_app())

    await asyncio.gather(
        client.get("/api/v1/marca/a", headers={"X-Request-ID": "rid-a"}),
        client.get("/api/v1/marca/b", headers={"X-Request-ID": "rid-b"}),
    )

    entries, logs = http_entries()
    assert len(logs) == 4
    for log in logs:
        assert log["request_id"] == f"rid-{log['marca']}"
    for log in (log for log in logs if log["event"] == "despues"):
        assert log["headers"] == {"X-Request-ID": f"rid-{log['marca']}"}
    assert sorted(e["request_id"] for e in entries) == ["rid-a", "rid-b"]


async def test_bind_user_desde_el_endpoint(client_for, http_entries):
    await client_for(make_app()).get("/api/v1/bind")

    _, [log] = http_entries()
    assert log["user_id"] == "u-999"


async def test_contexto_no_se_filtra_entre_requests_sucesivos(client_for, http_entries):
    client = client_for(make_app(authenticator=FakeAuthenticator()))
    await client.get("/api/v1/ping", headers={"Authorization": VALID_TOKEN})
    http_entries()

    await client.get("/api/v1/ping")

    [entry], [log] = http_entries()
    assert "user_id" not in entry and "user_id" not in log


# --- 6.2: autenticación ----------------------------------------------------------------------


async def test_sin_credenciales_es_anonimo(client_for, http_entries):
    app = make_app(authenticator=FakeAuthenticator())

    response = await client_for(app).get("/api/v1/ping")

    assert response.status_code == 200
    assert app.state.calls == 1
    [entry], _ = http_entries()
    assert entry["auth"] == "anonymous"
    assert "user_id" not in entry


async def test_credenciales_validas(client_for, http_entries):
    app = make_app(authenticator=FakeAuthenticator())

    response = await client_for(app).get("/api/v1/ping", headers={"Authorization": VALID_TOKEN})

    assert response.status_code == 200
    assert app.state.calls == 1
    [entry], [endpoint_log] = http_entries()
    assert entry["auth"] == "authenticated"
    assert entry["user_id"] == "u-123"
    assert endpoint_log["user_id"] == "u-123"


async def test_credenciales_invalidas_responde_401_sin_ejecutar_el_endpoint(client_for, http_entries):
    app = make_app(authenticator=FakeAuthenticator())

    response = await client_for(app).get("/api/v1/ping", headers={"Authorization": "Bearer otro"})

    assert response.status_code == 401
    assert response.json() == {"detail": "Credenciales inválidas"}
    assert "X-Request-ID" in response.headers
    assert app.state.calls == 0
    [entry], logs = http_entries()
    assert logs == []
    assert entry["status_code"] == 401
    assert entry["auth"] == "rejected"
    assert entry["level"] == "warning"
    assert "user_id" not in entry


async def test_sin_autenticador_todos_son_anonimos(client_for, http_entries):
    await client_for(make_app()).get("/api/v1/ping", headers={"Authorization": VALID_TOKEN})

    [entry], _ = http_entries()
    assert entry["auth"] == "anonymous"


async def test_la_duracion_incluye_la_autenticacion(client_for, http_entries):
    app = make_app(authenticator=FakeAuthenticator(delay_s=0.05))

    await client_for(app).get("/api/v1/ping")

    [entry], _ = http_entries()
    assert entry["duration_ms"] >= 50


# --- 6.3: registro http_request -----------------------------------------------------------------


async def test_ruta_con_parametro(client_for, http_entries):
    await client_for(make_app()).get("/api/v1/eventos/42")

    [entry], _ = http_entries()
    assert entry["path"] == "/api/v1/eventos/42"
    assert entry["route"] == "/api/v1/eventos/{evento_id}"


async def test_recurso_inexistente(client_for, http_entries):
    response = await client_for(make_app()).get("/no/existe")

    assert response.status_code == 404
    [entry], _ = http_entries()
    assert entry["status_code"] == 404
    assert entry["level"] == "warning"
    assert "route" not in entry
    assert entry["path"] == "/no/existe"


async def test_excepcion_en_el_endpoint(client_for, http_entries):
    response = await client_for(make_app()).get("/api/v1/boom")

    assert response.status_code == 500
    entries, _ = http_entries()
    [entry] = entries
    assert entry["status_code"] == 500
    assert entry["level"] == "error"
    assert entry["error_type"] == "RuntimeError"
    assert entry["duration_ms"] > 0


async def test_excepcion_se_relanza():
    app = make_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        with pytest.raises(RuntimeError, match="falla"):
            await client.get("/api/v1/boom")


async def test_token_en_header_y_query_no_se_registran(client_for, capsys):
    app = make_app(authenticator=FakeAuthenticator())

    await client_for(app).get(
        "/api/v1/ping?token=xyz&page=2", headers={"Authorization": "Bearer abc", "X-Otro": "valor-header"}
    )

    out = capsys.readouterr().out
    assert "abc" not in out
    assert "xyz" not in out
    assert "valor-header" not in out
    assert "page=2" in out


async def test_query_sensible_enmascarada(client_for, http_entries):
    await client_for(make_app()).get("/api/v1/ping?token=xyz&page=2")

    [entry], _ = http_entries()
    assert entry["query"] == "token=***&page=2"


async def test_no_registra_cuerpos(client_for, capsys):
    await client_for(make_app()).post("/api/v1/ping", json={"password": "en-el-cuerpo", "dato": "cuerpo-visible"})

    out = capsys.readouterr().out
    assert "en-el-cuerpo" not in out and "cuerpo-visible" not in out


@pytest.mark.parametrize("path", ["/health", "/health/ready"])
async def test_healthcheck_excluido_por_defecto(client_for, http_entries, path):
    response = await client_for(make_app()).get(path)

    assert response.status_code == 200
    assert "X-Request-ID" not in response.headers
    entries, _ = http_entries()
    assert entries == []


async def test_exclusiones_configurables(client_for, http_entries):
    client = client_for(make_app(exclude_paths=["/api/v1/ping"]))

    await client.get("/api/v1/ping")
    await client.get("/health")

    entries, _ = http_entries()
    assert [e["path"] for e in entries] == ["/health"]


async def test_un_registro_por_request(client_for, http_entries):
    client = client_for(make_app())

    for _ in range(3):
        await client.get("/api/v1/ping")

    entries, _ = http_entries()
    assert len(entries) == 3
    assert len({e["request_id"] for e in entries}) == 3


# --- etapa1-platform-auth: código de rechazo y resultado disponible para el endpoint ------------


class CountingAuthenticator:
    """Devuelve siempre `result` y cuenta cuántas veces se lo llamó."""

    def __init__(self, result: AuthResult) -> None:
        self.result = result
        self.calls = 0

    async def __call__(self, headers: dict[str, str]) -> AuthResult:
        self.calls += 1
        if "authorization" not in headers:
            return AuthResult.anonymous()
        return self.result


def make_auth_app(authenticator) -> FastAPI:
    from fastapi import Request

    app = FastAPI()
    app.state.calls = 0

    @app.get("/api/v1/yo")
    async def yo(request: Request):
        app.state.calls += 1
        auth = get_auth_result(request)
        return {"outcome": auth.outcome.value, "user_id": auth.user_id, "principal": auth.principal}

    app.add_middleware(RequestLogMiddleware, authenticator=authenticator)
    return app


async def test_rechazo_con_503_sin_www_authenticate(client_for, http_entries):
    authenticator = CountingAuthenticator(AuthResult.rejected("Servicio de identidad no disponible", status_code=503))
    app = make_auth_app(authenticator)

    response = await client_for(app).get("/api/v1/yo", headers={"Authorization": "Bearer x"})

    assert response.status_code == 503
    assert "WWW-Authenticate" not in response.headers
    assert response.json() == {"detail": "Servicio de identidad no disponible"}
    assert app.state.calls == 0
    [entry], _ = http_entries()
    assert entry["status_code"] == 503
    assert entry["auth"] == "rejected"
    assert entry["level"] == "error"


async def test_rechazo_sin_codigo_da_401_con_www_authenticate(client_for, http_entries):
    app = make_auth_app(CountingAuthenticator(AuthResult.rejected()))

    response = await client_for(app).get("/api/v1/yo", headers={"Authorization": "Bearer x"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert app.state.calls == 0


async def test_endpoint_lee_el_principal_adjunto(client_for, http_entries):
    authenticator = CountingAuthenticator(AuthResult.authenticated("u-123", principal={"roles": ["customer", "admin"]}))
    app = make_auth_app(authenticator)

    response = await client_for(app).get("/api/v1/yo", headers={"Authorization": "Bearer x"})

    assert response.status_code == 200
    assert response.json() == {
        "outcome": "authenticated",
        "user_id": "u-123",
        "principal": {"roles": ["customer", "admin"]},
    }
    assert authenticator.calls == 1
    [entry], _ = http_entries()
    assert entry["user_id"] == "u-123"


async def test_endpoint_anonimo_lee_resultado_anonimo(client_for):
    app = make_auth_app(CountingAuthenticator(AuthResult.authenticated("u-123")))

    response = await client_for(app).get("/api/v1/yo")

    assert response.json() == {"outcome": "anonymous", "user_id": None, "principal": None}


def test_get_auth_result_sin_middleware_es_anonimo():
    assert get_auth_result({"type": "http"}).outcome.value == "anonymous"
    assert get_auth_result({"type": "http", "state": {}}).user_id is None
