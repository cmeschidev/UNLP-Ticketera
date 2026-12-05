"""etapa1-platform-service-tokens 2.2-2.4: configuración, `ServiceTokenProvider` y `ServiceAuth`."""

import asyncio

import httpx
import pytest

from ticketera_auth import (
    AuthConfigError,
    ServiceAuth,
    ServiceClientConfig,
    ServiceTokenProvider,
    ServiceTokenUnavailable,
    load_service_client_config,
)
from ticketera_auth.testing import fake_token_endpoint
from ticketera_logging import configure_logging

SECRETO = "secreto-de-sales-123"
CONFIG = ServiceClientConfig(
    client_id="sales", client_secret=SECRETO, token_url="http://identity:8001/api/v1/oauth/token"
)


class Reloj:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def identity(keypair):
    return fake_token_endpoint(keypair, {"sales": (SECRETO, ["payments:client"])})


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def provider(identity, reloj):
    return ServiceTokenProvider(CONFIG, transport=identity, clock=reloj)


# --- 2.2: configuración ---------------------------------------------------------------------------


def test_defaults():
    cfg = load_service_client_config({})

    assert cfg.client_id is None and cfg.client_secret is None
    assert cfg.token_url == "http://identity:8001/api/v1/oauth/token"
    assert cfg.timeout_seconds == 5


def test_variables():
    cfg = load_service_client_config(
        {"SERVICE_CLIENT_ID": "sales", "SERVICE_CLIENT_SECRET": SECRETO, "AUTH_TOKEN_URL": "http://otro:9000/token/"}
    )

    assert cfg.client_id == "sales" and cfg.client_secret == SECRETO and cfg.token_url == "http://otro:9000/token"
    assert SECRETO not in repr(cfg)


@pytest.mark.parametrize(
    ("env", "variable"),
    [
        ({"AUTH_TOKEN_URL": "identity:8001"}, "AUTH_TOKEN_URL"),
        ({"AUTH_TOKEN_TIMEOUT_SECONDS": "x"}, "AUTH_TOKEN_TIMEOUT_SECONDS"),
    ],
)
def test_valores_invalidos(env, variable):
    with pytest.raises(AuthConfigError, match=variable):
        load_service_client_config(env)


@pytest.mark.parametrize(
    ("cfg", "variable"),
    [(ServiceClientConfig(), "SERVICE_CLIENT_ID"), (ServiceClientConfig(client_id="sales"), "SERVICE_CLIENT_SECRET")],
)
async def test_sin_credenciales_no_llama_a_identity(identity, cfg, variable):
    provider = ServiceTokenProvider(cfg, transport=identity)

    with pytest.raises(AuthConfigError, match=variable):
        await provider.get_token()
    assert identity.requests == []


# --- 2.3: ServiceTokenProvider ----------------------------------------------------------------------


async def test_primer_pedido_por_http_basic(provider, identity):
    token = await provider.get_token()

    assert token == identity.issued[0]
    [request] = identity.requests
    assert request.headers["authorization"].startswith("Basic ")
    assert SECRETO not in request.content.decode()  # el secreto no va en el cuerpo


async def test_token_vigente_se_reutiliza(provider, identity, reloj):
    primero = await provider.get_token()
    reloj.t += 60

    assert [await provider.get_token() for _ in range(10)] == [primero] * 10
    assert len(identity.requests) == 1


async def test_token_por_vencer_se_renueva(provider, identity, reloj):
    primero = await provider.get_token()
    reloj.t += 270  # quedan 30 s de 300: menos del 20%

    segundo = await provider.get_token()

    assert segundo != primero and len(identity.requests) == 2


async def test_llamadas_simultaneas_hacen_un_solo_pedido(keypair):
    identity = fake_token_endpoint(keypair, {"sales": (SECRETO, ["payments:client"])}, delay=0.05)
    provider = ServiceTokenProvider(CONFIG, transport=identity)

    tokens = await asyncio.gather(*(provider.get_token() for _ in range(20)))

    assert len(set(tokens)) == 1 and len(identity.requests) == 1


async def test_identity_caido(provider, identity):
    identity.down = True

    with pytest.raises(ServiceTokenUnavailable):
        await provider.get_token()


async def test_timeout_de_identity(keypair):
    identity = fake_token_endpoint(keypair, {"sales": (SECRETO, ["payments:client"])}, delay=1)
    cfg = ServiceClientConfig(client_id="sales", client_secret=SECRETO, timeout_seconds=0.1)
    provider = ServiceTokenProvider(cfg, transport=identity)
    inicio = asyncio.get_running_loop().time()

    with pytest.raises(ServiceTokenUnavailable):
        await provider.get_token()
    assert asyncio.get_running_loop().time() - inicio < 0.9


async def test_credenciales_rechazadas_sin_secreto_en_el_log(identity, reloj, stdout_events):
    configure_logging("svc-test")
    stdout_events()
    cfg = ServiceClientConfig(client_id="sales", client_secret="secreto-incorrecto-999")
    provider = ServiceTokenProvider(cfg, transport=identity, clock=reloj)

    with pytest.raises(ServiceTokenUnavailable):
        await provider.get_token()

    eventos = stdout_events()
    fallo = next(e for e in eventos if e["event"] == "token_servicio_no_disponible")
    assert fallo["error"] == "invalid_client" and fallo["status_code"] == 401 and fallo["client_id"] == "sales"
    assert "secreto-incorrecto-999" not in str(eventos)


async def test_fallos_seguidos_no_vuelven_a_pedir(provider, identity, reloj):
    identity.down = True
    with pytest.raises(ServiceTokenUnavailable):
        await provider.get_token()

    identity.down = False
    reloj.t += 2
    for _ in range(5):
        with pytest.raises(ServiceTokenUnavailable):
            await provider.get_token()
    assert len(identity.requests) == 1

    reloj.t += 5  # pasó el intervalo tras la falla
    assert await provider.get_token()
    assert len(identity.requests) == 2


async def test_invalidate_condicional(provider, identity):
    viejo = await provider.get_token()
    provider.invalidate(viejo)
    nuevo = await provider.get_token()

    provider.invalidate(viejo)  # un 401 tardío con el token viejo no descarta el nuevo

    assert await provider.get_token() == nuevo and len(identity.requests) == 2


# --- 2.4: ServiceAuth ----------------------------------------------------------------------------


def destino(*respuestas: int):
    """Servicio destino simulado: responde los códigos en orden y guarda los headers recibidos."""
    vistos: list[str | None] = []
    codigos = list(respuestas)

    def handler(request: httpx.Request) -> httpx.Response:
        vistos.append(request.headers.get("authorization"))
        return httpx.Response(codigos.pop(0) if len(codigos) > 1 else codigos[0], json={"ok": True})

    return httpx.MockTransport(handler), vistos


async def test_adjunta_el_token(provider, identity):
    transport, vistos = destino(200)

    async with httpx.AsyncClient(transport=transport, auth=ServiceAuth(provider)) as client:
        response = await client.post("http://payments:8004/api/v1/x", json={"a": 1})

    assert response.status_code == 200
    assert vistos == [f"Bearer {identity.issued[0]}"]


async def test_401_renueva_y_reintenta_una_vez(provider, identity):
    transport, vistos = destino(401, 200)

    async with httpx.AsyncClient(transport=transport, auth=ServiceAuth(provider)) as client:
        response = await client.post("http://payments:8004/api/v1/x", json={"a": 1})

    assert response.status_code == 200
    assert vistos == [f"Bearer {identity.issued[0]}", f"Bearer {identity.issued[1]}"]


async def test_401_persistente_reintenta_una_sola_vez(provider, identity):
    transport, vistos = destino(401)

    async with httpx.AsyncClient(transport=transport, auth=ServiceAuth(provider)) as client:
        response = await client.get("http://payments:8004/api/v1/x")

    assert response.status_code == 401
    assert len(vistos) == 2 and len(identity.requests) == 2


async def test_sin_token_el_request_no_sale(provider, identity):
    identity.down = True
    transport, vistos = destino(200)

    async with httpx.AsyncClient(transport=transport, auth=ServiceAuth(provider)) as client:
        with pytest.raises(ServiceTokenUnavailable):
            await client.get("http://payments:8004/api/v1/x")
    assert vistos == []


def test_cliente_sincronico_no_soportado(provider):
    transport, _ = destino(200)

    with httpx.Client(transport=transport, auth=ServiceAuth(provider)) as client, pytest.raises(RuntimeError):
        client.get("http://payments:8004/api/v1/x")
