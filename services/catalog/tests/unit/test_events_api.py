"""Tests unitarios de `GET /api/v1/events` (tarea 3.1)."""

import asyncio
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
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token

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
        CatalogSettings(cache_habilitada=False),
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
                "ciudad": None,
                "provincia": None,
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


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def token_servicio(roles=("catalog:reader",), **kwargs):
    return issue_service_token(KEYPAIR, roles=roles, **kwargs)


def token_admin(**kwargs):
    return issue_token(KEYPAIR, sub="u-admin", roles=["admin"], **kwargs)


def test_openapi_documenta_owner_y_moneda():
    spec = TestClient(create_app(contenedor(), run_lifespan=False)).get("/openapi.json").json()

    evento_out = spec["components"]["schemas"]["EventoOut"]
    assert "owner_id" in evento_out["required"]
    assert evento_out["properties"]["moneda"]["const"] == "ARS"
    assert "pesos" in evento_out["properties"]["moneda"]["description"]


# ---------------------------------------------------------------------------
# Consulta por id del contrato entre servicios: `GET /api/v1/events/{evento_id}`
# ---------------------------------------------------------------------------

OWNER_CONTRATO = "00000000-0000-4000-8000-000000000101"


async def test_listado_filtra_por_provincia_ciudad_y_tipo():
    repositorio = RepositorioEventosEnMemoria(
        [
            evento(id="e-1", ciudad="La Plata", provincia="Buenos Aires", tipo="folk"),
            evento(id="e-2", nombre="Rock en el sur", ciudad="Rosario", provincia="Santa Fe", tipo="concierto"),
            evento(id="e-3", nombre="Otra fecha", ciudad="rosario", provincia="santa fe", tipo="folk"),
        ]
    )

    async with client(contenedor(repositorio)) as c:
        por_provincia = await c.get("/api/v1/events", params={"provincia": " santa fe "})
        por_ciudad_y_tipo = await c.get("/api/v1/events", params={"ciudad": "ROSARIO", "tipo": "folk"})
        tipo_invalido = await c.get("/api/v1/events", params={"tipo": "sinfonia"})

    assert [e["id"] for e in por_provincia.json()["items"]] == ["e-2", "e-3"]
    assert por_provincia.json()["total"] == 2
    assert [e["id"] for e in por_ciudad_y_tipo.json()["items"]] == ["e-3"]
    assert por_ciudad_y_tipo.json()["items"][0]["ciudad"] == "rosario"
    assert tipo_invalido.status_code == 422


async def test_consulta_publicado_con_fin_devuelve_el_contrato_en_utc():
    repositorio = RepositorioEventosEnMemoria(
        [
            evento(
                id="7",
                nombre="Recital X",
                fecha_inicio=date(2026, 12, 1),
                hora_inicio=time(18, 0),
                fecha_fin=date(2026, 12, 1),
                hora_fin=time(22, 0),
                owner_id=OWNER_CONTRATO,
                imagen_tile="eventos/recital-tile.webp",
            )
        ]
    )

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events/7", headers=bearer(token_servicio()))

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "evento_id": "7",
        "owner_id": OWNER_CONTRATO,
        "nombre": "Recital X",
        "estado": "publicado",
        "inicio": "2026-12-01T21:00:00Z",
        "fin": "2026-12-02T01:00:00Z",
        "ciudad": None,
        "provincia": None,
        "version_evento": 1,
        "inicio_venta": "2026-11-01T00:00:00Z",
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
        "lugar": "Teatro Argentino",
        "imagen_hero": None,
        "imagen_tile": "eventos/recital-tile.webp",
    }
    assert repositorio.lecturas_publicadas == ["7"]


async def test_consulta_publicado_sin_fin_devuelve_fin_null():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events/e-1", headers=bearer(token_servicio()))

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["fin"] is None
    assert cuerpo["inicio"] == "2026-12-15T23:00:00Z"
    assert set(cuerpo) == {
        "evento_id",
        "owner_id",
        "nombre",
        "estado",
        "inicio",
        "fin",
        "ciudad",
        "provincia",
        "version_evento",
        "inicio_venta",
        "moneda",
        "sectores",
        "lugar",
        "imagen_hero",
        "imagen_tile",
    }


async def test_consultas_repetidas_son_iguales_y_no_mutan_el_evento():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        primera = await c.get("/api/v1/events/e-1", headers=bearer(token_servicio()))
        segunda = await c.get("/api/v1/events/e-1", headers=bearer(token_admin()))

    assert primera.status_code == segunda.status_code == 200
    assert primera.json() == segunda.json()
    assert primera.json()["version_evento"] == segunda.json()["version_evento"] == 1
    assert repositorio.lecturas_publicadas == ["e-1", "e-1"]


async def test_consultas_concurrentes_de_sales_y_admin_devuelven_lo_mismo():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        sales, admin = await asyncio.gather(
            c.get("/api/v1/events/e-1", headers=bearer(token_servicio())),
            c.get("/api/v1/events/e-1", headers=bearer(token_admin())),
        )

    assert sales.status_code == admin.status_code == 200
    assert sales.json() == admin.json()
    assert sales.json()["version_evento"] == 1
    assert sorted(repositorio.lecturas_publicadas) == ["e-1", "e-1"]


@pytest.mark.parametrize(
    "eventos,evento_id",
    [
        pytest.param([], "inexistente", id="inexistente"),
        pytest.param([evento(publicado=False)], "e-1", id="borrador"),
    ],
)
async def test_consulta_inexistente_o_borrador_responde_404(eventos, evento_id):
    repositorio = RepositorioEventosEnMemoria(eventos)

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get(f"/api/v1/events/{evento_id}", headers=bearer(token_servicio()))

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Evento no encontrado"}
    assert repositorio.lecturas_publicadas == [evento_id]


@pytest.mark.parametrize(
    "cabeceras,esperado",
    [
        pytest.param({}, 401, id="sin-token"),
        pytest.param(None, 401, id="token-vencido"),
        pytest.param(bearer(issue_token(KEYPAIR, sub="u-customer", roles=["customer"])), 403, id="customer"),
        pytest.param(bearer(issue_token(KEYPAIR, sub="u-owner", roles=["event_owner"])), 403, id="event-owner"),
        pytest.param(bearer(token_servicio(roles=("payments:client",))), 403, id="servicio-sin-rol"),
        pytest.param(bearer(token_servicio()), 200, id="servicio-catalog-reader"),
        pytest.param(bearer(token_admin()), 200, id="admin"),
    ],
)
async def test_matriz_de_autorizacion_de_la_consulta(cabeceras, esperado):
    token = cabeceras
    if token is None:
        token = bearer(token_servicio(ttl_seconds=-120))
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="otro-owner")])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events/e-1", headers=token)

    assert respuesta.status_code == esperado
    if esperado == 200:
        assert respuesta.json()["owner_id"] == "otro-owner"
        assert repositorio.lecturas_publicadas == ["e-1"]
    else:
        assert repositorio.lecturas_publicadas == []


async def test_la_consulta_expone_solo_lo_que_usa_sales():
    """Inventario (`sectores`, `inicio_venta`) y lo descriptivo de mis entradas; el resto, no."""
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events/e-1", headers=bearer(token_servicio()))

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert not set(cuerpo) & {"publicado", "precio_desde", "direccion", "descripcion", "tipo", "id"}
    assert cuerpo["sectores"][0]["asientos_por_fila"] == 10
    assert cuerpo["inicio_venta"] == "2026-11-01T00:00:00Z"


def test_openapi_documenta_la_consulta_por_id():
    spec = TestClient(create_app(contenedor(), run_lifespan=False)).get("/openapi.json").json()

    endpoint = spec["paths"]["/api/v1/events/{evento_id}"]["get"]
    assert endpoint["tags"] == ["events"]
    assert endpoint["summary"] == "Consultar un evento publicado por id"
    assert {"200", "401", "403", "404", "503", "500"} <= set(endpoint["responses"])
    assert endpoint["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/EventoPublicadoOut")
    assert endpoint["responses"]["404"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorOut")

    parametros = {parametro["name"]: parametro for parametro in endpoint["parameters"]}
    assert parametros["evento_id"]["in"] == "path"
    assert parametros["evento_id"]["required"] is True

    publicado_out = spec["components"]["schemas"]["EventoPublicadoOut"]
    assert set(publicado_out["required"]) == {
        "evento_id",
        "owner_id",
        "nombre",
        "estado",
        "inicio",
        "fin",
        "version_evento",
        "inicio_venta",
        "sectores",
        "lugar",
        "imagen_hero",
        "imagen_tile",
    }
    assert publicado_out["properties"]["moneda"]["const"] == "ARS"
    assert publicado_out["properties"]["version_evento"]["examples"] == [1]
