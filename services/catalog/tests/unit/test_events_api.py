"""Tests unitarios de `GET /api/v1/events` (tarea 3.1)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import httpx
import pytest
from fakes import RepositorioEventosEnMemoria
from fastapi.testclient import TestClient

from catalog.container import Container
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector
from catalog.presentation.api.app import create_app
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair

KEYPAIR = generate_keypair("k-catalog-events")
FECHA = date(2026, 12, 15)
HORA = time(20, 0)
VENTA = datetime(2026, 11, 1, tzinfo=UTC)


def sector(**kwargs):
    datos = {
        "id": "s-1",
        "nombre": "Platea numerada",
        "es_numerado": True,
        "capacidad": 100,
        "precio": Decimal("100.00"),
        "asientos_por_fila": 10,
    }
    datos.update(kwargs)
    return Sector(**datos)


def evento(**kwargs):
    datos = {
        "id": "e-1",
        "nombre": "Concierto de primavera",
        "descripcion": None,
        "fecha_inicio": FECHA,
        "hora_inicio": HORA,
        "lugar": "Teatro Argentino",
        "direccion": None,
        "inicio_venta": VENTA,
        "owner_id": "o-1",
        "publicado": True,
        "sectores": [sector()],
    }
    datos.update(kwargs)
    return Evento(**datos)


def contenedor(repositorio=None) -> Container:
    app_container = Container(
        CatalogSettings(),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    if repositorio is not None:
        app_container.repositorio_eventos = repositorio
    return app_container


def client(app_container: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(app_container, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def test_openapi_documenta_events():
    spec = TestClient(create_app(contenedor(), run_lifespan=False)).get("/openapi.json").json()

    endpoint = spec["paths"]["/api/v1/events"]["get"]
    assert endpoint["tags"] == ["events"]
    assert endpoint["summary"] == "Listar eventos publicados"
    assert {"200", "422", "503", "500"} <= set(endpoint["responses"])
    assert endpoint["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/PaginaEventos")
    assert endpoint["responses"]["503"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorOut")
    assert endpoint["responses"]["500"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorOut")

    parametros = {parametro["name"]: parametro for parametro in endpoint["parameters"]}
    assert parametros["page"]["schema"]["default"] == 1
    assert parametros["page"]["schema"]["minimum"] == 1
    assert parametros["size"]["schema"]["default"] == 20
    assert parametros["size"]["schema"]["minimum"] == 1
    assert parametros["size"]["schema"]["maximum"] == 100


def test_swagger_ui():
    respuesta = TestClient(create_app(contenedor(), run_lifespan=False)).get("/docs")

    assert respuesta.status_code == 200


async def test_respuesta_ejemplo_del_contrato():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events", params={"page": 1, "size": 20})

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "items": [
            {
                "id": "e-1",
                "nombre": "Concierto de primavera",
                "fecha_inicio": "2026-12-15",
                "hora_inicio": "20:00:00",
                "fecha_fin": None,
                "hora_fin": None,
                "lugar": "Teatro Argentino",
                "direccion": None,
                "inicio_venta": "2026-11-01T00:00:00Z",
                "precio_desde": "100.00",
                "tipo": None,
                "imagen_hero": None,
                "imagen_tile": None,
                "owner_id": "o-1",
                "moneda": "ARS",
                "sectores": [
                    {
                        "id": "s-1",
                        "nombre": "Platea numerada",
                        "es_numerado": True,
                        "capacidad": 100,
                        "precio": "100.00",
                        "asientos_por_fila": 10,
                    }
                ],
            }
        ],
        "page": 1,
        "size": 20,
        "total": 1,
    }
    assert repositorio.llamadas == [(1, 20)]


async def test_importes_se_serializan_con_dos_decimales():
    sectores = [
        sector(id="s-a", nombre="Campo", es_numerado=False, precio=Decimal("7.5"), asientos_por_fila=None),
        sector(id="s-b", nombre="Platea", precio=Decimal("12"), asientos_por_fila=10),
    ]
    repositorio = RepositorioEventosEnMemoria([evento(sectores=sectores)])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events")

    assert respuesta.status_code == 200
    item = respuesta.json()["items"][0]
    assert item["precio_desde"] == "7.50"
    assert [sector_devuelto["precio"] for sector_devuelto in item["sectores"]] == ["7.50", "12.00"]


async def test_evento_sin_sectores_tiene_precio_desde_null():
    repositorio = RepositorioEventosEnMemoria([evento(sectores=[])])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events")

    assert respuesta.status_code == 200
    item = respuesta.json()["items"][0]
    assert item["precio_desde"] is None
    assert item["sectores"] == []


@pytest.mark.parametrize(
    "parametros",
    [
        {"page": 0},
        {"size": 101},
        {"size": "abc"},
        {"page": "1; DROP TABLE evento"},
    ],
    ids=["page-cero", "size-mayor-al-maximo", "size-no-entero", "page-con-sql"],
)
async def test_parametros_invalidos_dan_422(parametros):
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events", params=parametros)

    assert respuesta.status_code == 422
    assert repositorio.llamadas == []


async def test_no_expone_campos_internos_del_dominio():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events")

    assert respuesta.status_code == 200
    campos = set(respuesta.json()["items"][0])
    assert "publicado" not in campos
    assert "descripcion" not in campos


async def test_expone_el_owner_y_la_moneda():
    """Sales necesita el owner para que payments le liquide la venta, y la moneda de los precios."""
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="00000000-0000-4000-8000-000000000101")])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events")

    item = respuesta.json()["items"][0]
    assert item["owner_id"] == "00000000-0000-4000-8000-000000000101"
    assert item["moneda"] == "ARS"


def test_openapi_documenta_owner_y_moneda():
    spec = TestClient(create_app(contenedor(), run_lifespan=False)).get("/openapi.json").json()

    evento_out = spec["components"]["schemas"]["EventoOut"]
    assert "owner_id" in evento_out["required"]
    assert evento_out["properties"]["moneda"]["const"] == "ARS"
    assert "pesos" in evento_out["properties"]["moneda"]["description"]
