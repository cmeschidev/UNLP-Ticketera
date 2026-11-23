"""etapa1-identity-service-clients 5.1, 5.3 y 5.4: `POST /api/v1/oauth/token`."""

import asyncio
import base64

import jwt
import pytest

from identity.settings import ConfigClienteServicio
from ticketera_auth import Principal, StaticKeyProvider, TokenValidator

pytestmark = pytest.mark.integration

TOKEN = "/api/v1/oauth/token"
SECRETO = "secreto-de-sales-123"
SECRETO_SIM = "secreto-simulador-456"
CLIENTES = (
    ConfigClienteServicio("sales", SECRETO, frozenset({"payments:client"})),
    ConfigClienteServicio("payments-simulador", SECRETO_SIM, frozenset({"payments:client"})),
)


@pytest.fixture
def container(make_container):
    c = make_container(service_clients=CLIENTES)
    c.bootstrap()
    return c


def form(client_id="sales", secret=SECRETO, grant="client_credentials") -> dict[str, str]:
    datos = {"grant_type": grant, "client_id": client_id, "client_secret": secret}
    return {k: v for k, v in datos.items() if v is not None}


def basic(client_id="sales", secret=SECRETO) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"{client_id}:{secret}".encode()).decode()}


async def pedir(client, data=None, headers=None):
    return await client.post(TOKEN, data=data if data is not None else form(), headers=headers)


def claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


# --- Éxito --------------------------------------------------------------------------------------


async def test_credenciales_correctas(client, container):
    response = await pedir(client)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "Bearer" and body["expires_in"] == 300
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers and "refresh_token" not in body

    validator = TokenValidator(StaticKeyProvider(container.issuer.jwks), issuer="identity")
    principal = await validator.validate(body["access_token"])
    assert isinstance(principal, Principal) and principal.user_id == "svc:sales"
    c = claims(body["access_token"])
    assert c["roles"] == ["payments:client"] and c["token_use"] == "service" and c["exp"] == c["iat"] + 300


async def test_credenciales_por_http_basic(client):
    response = await pedir(client, data={"grant_type": "client_credentials"}, headers=basic())

    assert response.status_code == 200
    assert claims(response.json()["access_token"])["sub"] == "svc:sales"


async def test_cinco_pedidos_simultaneos(client):
    responses = await asyncio.gather(*(pedir(client) for _ in range(5)))

    assert [r.status_code for r in responses] == [200] * 5
    assert len({claims(r.json()["access_token"])["jti"] for r in responses}) == 5


async def test_pedido_repetido_no_invalida_el_anterior(client, container):
    primero = (await pedir(client)).json()["access_token"]
    segundo = (await pedir(client)).json()["access_token"]

    validator = TokenValidator(StaticKeyProvider(container.issuer.jwks), issuer="identity")
    assert primero != segundo
    assert isinstance(await validator.validate(primero), Principal)
    assert isinstance(await validator.validate(segundo), Principal)


# --- Credenciales rechazadas ---------------------------------------------------------------------


@pytest.mark.parametrize(("client_id", "secret"), [("sales", "incorrecto-123456"), ("desconocido", SECRETO)])
async def test_credenciales_rechazadas(client, client_id, secret):
    response = await pedir(client, form(client_id, secret))

    assert response.status_code == 401
    assert response.json() == {"error": "invalid_client"}
    assert response.headers["www-authenticate"] == 'Basic realm="identity"'


async def test_cliente_inactivo(client, container):
    from identity.application.use_cases import SincronizarClientesDeServicio

    SincronizarClientesDeServicio(container.deps)(CLIENTES[1:])  # `sales` sale de la configuración

    response = await pedir(client)
    assert response.status_code == 401 and response.json() == {"error": "invalid_client"}


# --- Pedidos mal formados ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "headers", "error"),
    [
        (form(grant="password"), None, "unsupported_grant_type"),
        (form(grant=None), None, "invalid_request"),
        (form(secret=None), None, "invalid_request"),
        (form(client_id=None), None, "invalid_request"),
        ({"grant_type": "client_credentials"}, {"Authorization": "Basic no-es-base64!"}, "invalid_request"),
        (form(), basic(), "invalid_request"),  # dos métodos de autenticación a la vez
    ],
)
async def test_pedido_mal_formado(client, data, headers, error):
    response = await pedir(client, data, headers)

    assert response.status_code == 400
    assert response.json() == {"error": error}


async def test_cuerpo_json_no_es_valido(client):
    response = await client.post(TOKEN, json=form())

    assert response.status_code == 400 and response.json() == {"error": "invalid_request"}


# --- Rate limit ----------------------------------------------------------------------------------


async def test_bloqueo_tras_10_fallos(client):
    for _ in range(10):
        assert (await pedir(client, form(secret="incorrecto-123456"))).status_code == 401

    bloqueado = await pedir(client)
    assert bloqueado.status_code == 429
    assert bloqueado.json() == {"error": "slow_down"}
    assert int(bloqueado.headers["retry-after"]) > 0

    assert (await pedir(client, form("payments-simulador", SECRETO_SIM))).status_code == 200


# --- 5.3: nada sensible en los logs ----------------------------------------------------------------


async def test_ni_el_secreto_ni_el_token_en_los_logs(client, stdout_events, capsys):
    exito = await pedir(client, data={"grant_type": "client_credentials"}, headers=basic())
    fallo = await pedir(client, form(secret="secreto-incorrecto-999"))

    eventos = stdout_events()
    texto = str(eventos)
    assert SECRETO not in texto and "secreto-incorrecto-999" not in texto
    assert exito.json()["access_token"] not in texto
    assert base64.b64encode(f"sales:{SECRETO}".encode()).decode() not in texto

    rechazado = next(e for e in eventos if e["event"] == "token_servicio_rechazado")
    assert rechazado["client_id"] == "sales" and rechazado["motivo"] == "invalid_client"
    accesos = [e for e in eventos if e.get("path") == TOKEN]
    assert [e["status_code"] for e in accesos] == [200, 401]
    assert all(e["auth"] == "anonymous" for e in accesos)  # el Basic no se toma como Bearer inválido
    assert fallo.status_code == 401


# --- 5.4: un cliente de servicio no es un usuario --------------------------------------------------


async def test_login_con_credenciales_de_cliente(client):
    response = await client.post("/api/v1/auth/login", json={"email": "sales", "password": SECRETO})

    assert response.status_code == 401


async def test_basic_en_otro_endpoint_sigue_rechazado(client):
    response = await client.get("/api/v1/users/me", headers=basic())

    assert response.status_code == 401
