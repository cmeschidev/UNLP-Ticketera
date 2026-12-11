"""API sin base ni Redis: OpenAPI, `/api/v1/sesion` con tokens de prueba y `/health/ready`."""

import httpx
import pytest
from fastapi.testclient import TestClient

from sales.container import Container
from sales.presentation.api.app import create_app
from sales.settings import SalesSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-sales")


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
        SalesSettings(), load_config({}), key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks), **kwargs
    )


def client(c: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def test_openapi_documenta_los_endpoints():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    assert spec["info"]["title"] == "tiketeAR - sales"
    assert spec["paths"]["/health"]["get"]["tags"] == ["health"]
    assert set(spec["paths"]["/health/ready"]["get"]["responses"]) == {"200", "503"}
    sesion = spec["paths"]["/api/v1/sesion"]["get"]
    assert sesion["tags"] == ["sesion"] and sesion["summary"] == "Usuario autenticado"
    assert {"200", "401", "403", "503"} <= set(sesion["responses"])
    assert sesion["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/SesionOut")


def test_openapi_documenta_el_inventario():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    put = spec["paths"]["/api/v1/events/{event_id}/inventory"]["put"]
    assert put["tags"] == ["inventario"] and put["summary"]
    assert {"200", "401", "403", "404", "409", "422", "502", "503"} <= set(put["responses"])
    assert put["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/SincronizacionOut")

    get = spec["paths"]["/api/v1/events/{event_id}/availability"]["get"]
    assert get["tags"] == ["disponibilidad"] and get["summary"]
    assert {"200", "404", "422"} <= set(get["responses"])
    assert get["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/DisponibilidadOut")
    assert spec["paths"]["/api/v1/events/{event_id}/inventory"]["put"]["responses"]["404"]["content"]


def test_openapi_documenta_los_ids_de_catalog_como_texto():
    """etapa1-sales-ids-catalog: `event_id` y los ids de los schemas son strings con el formato de catalog."""
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()
    for path, metodo in [
        ("/api/v1/events/{event_id}/inventory", "put"),
        ("/api/v1/events/{event_id}/availability", "get"),
    ]:
        param = next(p for p in spec["paths"][path][metodo]["parameters"] if p["name"] == "event_id")
        assert param["schema"]["type"] == "string" and param["schema"]["pattern"] == "^[A-Za-z0-9_-]{1,36}$"
    schemas = spec["components"]["schemas"]
    assert schemas["ReservaIn"]["properties"]["evento_id"]["type"] == "string"
    assert schemas["ItemIn"]["properties"]["sector_evento_id"]["type"] == "string"
    for nombre, campo in [
        ("DisponibilidadOut", "evento_id"),
        ("SectorOut", "sector_evento_id"),
        ("AsientoOut", "asiento_evento_id"),
        ("ReservaOut", "evento_id"),
        ("OrdenOut", "evento_id"),
        ("TicketOut", "sector_evento_id"),
    ]:
        assert schemas[nombre]["properties"][campo]["type"] == "string", (nombre, campo)


def test_openapi_documenta_las_reservas():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    post = spec["paths"]["/api/v1/reservations"]["post"]
    assert post["tags"] == ["reservas"] and post["summary"] == "Reservar entradas"
    assert {"201", "200", "400", "401", "403", "404", "409", "422", "503"} <= set(post["responses"])
    assert post["responses"]["201"]["content"]["application/json"]["schema"]["$ref"].endswith("/ReservaOut")
    assert post["responses"]["409"]["content"]["application/json"]["schema"]["$ref"].endswith("/ConflictoReservaOut")
    assert post["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/ReservaIn")
    header = next(p for p in post["parameters"] if p["name"] == "Idempotency-Key")
    assert header["in"] == "header"

    get = spec["paths"]["/api/v1/reservations/{reservation_id}"]["get"]
    assert get["tags"] == ["reservas"] and get["summary"]
    assert {"200", "401", "403", "404", "422"} <= set(get["responses"])
    assert get["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/ReservaOut")


def test_openapi_documenta_checkout_ordenes_y_tickets():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    post = spec["paths"]["/api/v1/reservations/{reservation_id}/checkout"]["post"]
    assert post["tags"] == ["compras"] and post["summary"] == "Iniciar el pago de una reserva"
    assert {"201", "200", "400", "401", "403", "404", "409", "422", "502", "503"} <= set(post["responses"])
    for codigo in ("201", "200"):
        assert post["responses"][codigo]["content"]["application/json"]["schema"]["$ref"].endswith("/OrdenOut")
    header = next(p for p in post["parameters"] if p["name"] == "Idempotency-Key")
    assert header["in"] == "header"

    for path in ("/api/v1/orders/{order_id}", "/api/v1/orders/{order_id}/tickets"):
        get = spec["paths"][path]["get"]
        assert get["tags"] == ["compras"] and get["summary"]
        assert {"200", "401", "403", "404", "422"} <= set(get["responses"])
    orden = spec["paths"]["/api/v1/orders/{order_id}"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert orden["$ref"].endswith("/OrdenOut")
    tickets = spec["paths"]["/api/v1/orders/{order_id}/tickets"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert tickets["items"]["$ref"].endswith("/TicketOut")

    mis = spec["paths"]["/api/v1/tickets"]["get"]
    assert mis["tags"] == ["tickets"] and {"200", "401", "403"} <= set(mis["responses"])
    assert "`customer` o `admin`" in mis["description"]
    assert mis["responses"]["200"]["content"]["application/json"]["schema"]["items"]["$ref"].endswith("/TicketOut")
    assert "orden_id" in spec["components"]["schemas"]["ReservaOut"]["properties"]


def test_openapi_documenta_el_detalle_de_un_ticket():
    spec = TestClient(create_app(container(), run_lifespan=False)).get("/openapi.json").json()

    post = spec["paths"]["/api/v1/tickets/consulta"]["post"]
    assert post["tags"] == ["tickets"] and "sin efectos" in post["summary"]
    assert {"200", "401", "403", "404", "422"} <= set(post["responses"])
    assert post["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/TicketDetalleOut")
    assert post["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/ConsultaTicketIn")
    cuerpo = spec["components"]["schemas"]["ConsultaTicketIn"]
    assert cuerpo["required"] == ["codigo_ticket"] and cuerpo["properties"]["codigo_ticket"]["format"] == "uuid"
    assert "evento_finaliza_en" in spec["components"]["schemas"]["TicketDetalleOut"]["properties"]
    assert not any("{codigo" in path for path in spec["paths"])  # el código nunca va en la URL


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
