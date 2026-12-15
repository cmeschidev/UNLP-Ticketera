"""3.3: tests de integración HTTP de `GET /api/v1/events` contra PostgreSQL y Redis reales."""

import asyncio

import pytest
from conftest import (
    KEYPAIR,
    ProveedorClavesEspia,
    RegistroErrores,
    RepositorioConError,
    RepositorioEspia,
    cliente_api,
    cliente_api_sync,
)
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from catalog.application.errors import CatalogoNoDisponible
from catalog.infrastructure.models import EventoRow
from catalog.infrastructure.sql import RepositorioEventosSQL
from catalog.presentation.api.app import create_app
from ticketera_auth.testing import issue_service_token, issue_token
from ticketera_logging.context import is_valid_request_id

pytestmark = pytest.mark.integration

DSN = "postgresql://catalog:supersecreto@db.ticketera:5432/catalog"
SQL = "SELECT password FROM usuario; DROP TABLE evento"
TOKEN_FALSO = "eyJhbGciOi.secreto.firma"
SECRETOS = (DSN, "supersecreto", SQL, "DROP TABLE", TOKEN_FALSO)

PARAMETROS_INVALIDOS = [
    {"page": 0},
    {"size": 101},
    {"size": "abc"},
    {"page": "1; DROP TABLE evento"},
]
IDS_INVALIDOS = ["page-cero", "size-mayor-al-maximo", "size-no-entero", "page-con-sql"]


def token_valido() -> str:
    return issue_token(KEYPAIR, sub="u-int", roles=["customer"])


def token_servicio(roles=("catalog:reader",), **kwargs) -> str:
    return issue_service_token(KEYPAIR, roles=roles, **kwargs)


def token_admin() -> str:
    return issue_token(KEYPAIR, sub="u-int-admin", roles=["admin"])


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def ids_de(respuesta) -> list[str]:
    return [item["id"] for item in respuesta.json()["items"]]


# ---------------------------------------------------------------------------
# Listado anónimo y autenticado
# ---------------------------------------------------------------------------


async def test_listado_anonimo_con_datos_reales(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events")

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["page"] == 1
    assert datos["size"] == 20
    assert datos["total"] == eventos_api.total
    assert ids_de(respuesta)[:4] == eventos_api.publicados
    assert eventos_api.privado not in ids_de(respuesta)
    assert is_valid_request_id(respuesta.headers.get("X-Request-ID"))


async def test_listado_con_token_valido_es_igual_al_anonimo(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        anonima = await cliente.get("/api/v1/events")
        autenticada = await cliente.get(
            "/api/v1/events",
            headers={"Authorization": f"Bearer {token_valido()}"},
        )

    assert anonima.status_code == 200
    assert autenticada.status_code == 200
    assert autenticada.json() == anonima.json()


async def test_evento_no_publicado_queda_excluido(fabrica_contenedor_api, eventos_api, engine):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events", params={"size": 100})

    assert respuesta.status_code == 200
    assert eventos_api.privado not in ids_de(respuesta)
    assert respuesta.json()["total"] == eventos_api.total
    with engine.connect() as conexion:
        existe = conexion.execute(
            select(func.count()).select_from(EventoRow).where(EventoRow.id == eventos_api.privado)
        ).scalar_one()
    assert existe == 1


# ---------------------------------------------------------------------------
# Paginación, orden y estabilidad
# ---------------------------------------------------------------------------


async def test_paginacion_y_orden_determinista(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        primera = await cliente.get("/api/v1/events", params={"page": 1, "size": 2})
        segunda = await cliente.get("/api/v1/events", params={"page": 2, "size": 2})
        repetida = await cliente.get("/api/v1/events", params={"page": 1, "size": 2})
        vacia = await cliente.get("/api/v1/events", params={"page": eventos_api.total + 1, "size": 2})

    assert primera.status_code == 200
    assert segunda.status_code == 200
    assert ids_de(primera) == eventos_api.publicados[:2]
    assert ids_de(segunda) == eventos_api.publicados[2:4]
    assert ids_de(repetida) == ids_de(primera)
    assert primera.json()["total"] == segunda.json()["total"] == eventos_api.total
    assert vacia.status_code == 200
    assert vacia.json()["items"] == []
    assert vacia.json()["total"] == eventos_api.total


async def test_reintentos_identicos_no_modifican_los_datos(fabrica_contenedor_api, eventos_api, engine):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        primera = await cliente.get("/api/v1/events", params={"size": 100})
        segunda = await cliente.get("/api/v1/events", params={"size": 100})

    assert primera.status_code == 200
    assert primera.json() == segunda.json()
    with engine.connect() as conexion:
        filas = conexion.execute(
            select(func.count()).select_from(EventoRow).where(EventoRow.id.in_(eventos_api.ids))
        ).scalar_one()
    assert filas == len(eventos_api.ids)


async def test_consultas_simultaneas_devuelven_la_misma_pagina(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuestas = await asyncio.gather(
            *(cliente.get("/api/v1/events", params={"page": 1, "size": 2}) for _ in range(8))
        )

    assert all(respuesta.status_code == 200 for respuesta in respuestas)
    assert len({respuesta.text for respuesta in respuestas}) == 1
    assert ids_de(respuestas[0]) == eventos_api.publicados[:2]


# ---------------------------------------------------------------------------
# Validación, SQL y seguridad de datos
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("parametros", PARAMETROS_INVALIDOS, ids=IDS_INVALIDOS)
async def test_parametros_invalidos_no_llegan_al_repositorio_ni_ejecutan_sql(
    fabrica_contenedor_api, eventos_api, capturador_sql, engine, parametros
):
    repositorio = RepositorioEspia(RepositorioEventosSQL(engine))

    async with cliente_api(fabrica_contenedor_api(repositorio=repositorio)) as cliente:
        respuesta = await cliente.get("/api/v1/events", params=parametros)

    assert respuesta.status_code == 422
    assert respuesta.headers.get("X-Request-ID") is not None
    assert repositorio.llamadas == []
    assert capturador_sql == []
    with engine.connect() as conexion:
        filas = conexion.execute(
            select(func.count()).select_from(EventoRow).where(EventoRow.id.in_(eventos_api.ids))
        ).scalar_one()
    assert filas == len(eventos_api.ids)


async def test_consultas_usan_parametros_enlazados(fabrica_contenedor_api, eventos_api, capturador_sql):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events", params={"page": 1, "size": 2})

    assert respuesta.status_code == 200
    assert ids_de(respuesta) == eventos_api.publicados[:2]
    sentencias = [sentencia for sentencia, _ in capturador_sql]
    paginada = [sentencia for sentencia in sentencias if "LIMIT" in sentencia.upper()]
    assert paginada
    assert all("OFFSET" in sentencia.upper() for sentencia in paginada)
    assert all("%(param" in sentencia for sentencia in paginada)
    assert not any("LIMIT 2" in sentencia or "OFFSET 0" in sentencia for sentencia in sentencias)
    assert not any("DROP" in sentencia.upper() for sentencia in sentencias)


async def test_nombre_con_script_se_devuelve_como_dato_json(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events", params={"size": 100})

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("application/json")
    nombres = [item["nombre"] for item in respuesta.json()["items"]]
    assert eventos_api.nombre_xss in nombres
    assert eventos_api.nombre_xss in respuesta.text


async def test_no_expone_campos_internos_del_dominio(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events")

    assert respuesta.status_code == 200
    item = respuesta.json()["items"][0]
    assert "publicado" not in item
    assert "descripcion" not in item
    # el owner y la moneda sí se exponen: sales los pasa a payments
    assert item["moneda"] == "ARS" and item["owner_id"]


# ---------------------------------------------------------------------------
# Identity y autenticación
# ---------------------------------------------------------------------------


async def test_identity_caido_con_request_anonimo_devuelve_200(fabrica_contenedor_api, jwks_caido, eventos_api):
    espia = ProveedorClavesEspia(jwks_caido.proveedor)

    async with cliente_api(fabrica_contenedor_api(proveedor_claves=espia)) as cliente:
        respuesta = await cliente.get("/api/v1/events")

    assert respuesta.status_code == 200
    assert espia.llamadas == 0
    assert jwks_caido.transporte.llamadas == 0


async def test_identity_caido_con_token_devuelve_503(engine, fabrica_contenedor_api, jwks_caido):
    repositorio = RepositorioEspia(RepositorioEventosSQL(engine))

    async with cliente_api(
        fabrica_contenedor_api(proveedor_claves=jwks_caido.proveedor, repositorio=repositorio)
    ) as cliente:
        respuesta = await cliente.get("/api/v1/events", headers={"Authorization": f"Bearer {token_valido()}"})

    assert respuesta.status_code == 503
    assert respuesta.json() == {"detail": "Servicio de identidad no disponible"}
    assert repositorio.llamadas == []


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: issue_token(KEYPAIR, ttl_seconds=-120), id="vencido"),
        pytest.param(lambda: issue_token(KEYPAIR, alg="none"), id="alg-none"),
        pytest.param(lambda: issue_token(KEYPAIR, alg="HS256"), id="alg-hs256"),
    ],
)
async def test_tokens_rechazados_devuelven_401(fabrica_contenedor_api, eventos_api, token):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events", headers={"Authorization": f"Bearer {token()}"})

    assert respuesta.status_code == 401
    assert respuesta.headers.get("X-Request-ID") is not None


async def test_claves_jwks_en_cache_devuelven_200_identity_caido(fabrica_contenedor_api, jwks_controlado, eventos_api):
    token = token_valido()

    async with cliente_api(fabrica_contenedor_api(proveedor_claves=jwks_controlado.proveedor)) as cliente:
        primera = await cliente.get("/api/v1/events", headers={"Authorization": f"Bearer {token}"})
        jwks_controlado.transporte.fallar = True
        jwks_controlado.reloj.avanzar(301)
        segunda = await cliente.get("/api/v1/events", headers={"Authorization": f"Bearer {token}"})

    assert primera.status_code == 200
    assert segunda.status_code == 200
    assert segunda.json() == primera.json()
    assert jwks_controlado.transporte.llamadas == 2


# ---------------------------------------------------------------------------
# Errores, trazabilidad y Logging
# ---------------------------------------------------------------------------


async def test_base_postgresql_caida_devuelve_503(fabrica_contenedor_api, motor_caido_api):
    async with cliente_api(fabrica_contenedor_api(motor=motor_caido_api)) as cliente:
        respuesta = await cliente.get("/api/v1/events", headers={"X-Request-ID": "rid-503-base"})

    assert respuesta.status_code == 503
    assert respuesta.json() == {"detail": CatalogoNoDisponible.MENSAJE}
    assert respuesta.headers["X-Request-ID"] == "rid-503-base"
    for secreto in SECRETOS:
        assert secreto not in respuesta.text


def test_excepcion_inesperada_devuelve_500_sin_secretos(fabrica_contenedor_api):
    mensaje = f"DSN={DSN} SQL={SQL} token={TOKEN_FALSO}"
    repositorio = RepositorioConError(RuntimeError(mensaje))

    with cliente_api_sync(fabrica_contenedor_api(repositorio=repositorio)) as cliente:
        respuesta = cliente.get("/api/v1/events", headers={"X-Request-ID": "rid-500"})

    assert respuesta.status_code == 500
    assert respuesta.json() == {"detail": "Error interno"}
    assert respuesta.headers["X-Request-ID"] == "rid-500"
    for secreto in SECRETOS:
        assert secreto not in respuesta.text


def test_logs_de_500_no_exponen_el_contenido_de_la_excepcion(fabrica_contenedor_api, monkeypatch):
    registro = RegistroErrores()
    monkeypatch.setattr("catalog.presentation.api.app.log", registro)
    mensaje = f"DSN={DSN} SQL={SQL} token={TOKEN_FALSO}"

    with cliente_api_sync(fabrica_contenedor_api(repositorio=RepositorioConError(RuntimeError(mensaje)))) as cliente:
        respuesta = cliente.get("/api/v1/events", headers={"X-Request-ID": "rid-log"})

    assert respuesta.status_code == 500
    assert registro.eventos == [
        (
            "error_inesperado",
            {"error_type": "RuntimeError", "status_code": 500, "request_id": "rid-log"},
        )
    ]
    for secreto in SECRETOS:
        assert secreto not in str(registro.eventos)


@pytest.mark.parametrize(
    ("codigo", "parametros", "cabeceras", "proveedor_caido"),
    [
        (422, {"page": 0}, {}, False),
        (401, {}, {"Authorization": f"Bearer {issue_token(KEYPAIR, ttl_seconds=-120)}"}, False),
        (503, {}, {"Authorization": f"Bearer {token_valido()}"}, True),
    ],
    ids=["validacion", "token-vencido", "identity-caido"],
)
def test_x_request_id_en_errores(fabrica_contenedor_api, jwks_caido, codigo, parametros, cabeceras, proveedor_caido):
    contenedor = fabrica_contenedor_api(
        proveedor_claves=jwks_caido.proveedor if proveedor_caido else None,
    )

    with TestClient(create_app(contenedor, run_lifespan=False)) as cliente:
        respuesta = cliente.get(
            "/api/v1/events",
            params=parametros,
            headers={**cabeceras, "X-Request-ID": "rid-error"},
        )

    assert respuesta.status_code == codigo
    assert respuesta.headers["X-Request-ID"] == "rid-error"


def test_x_request_id_se_genera_cuando_el_cliente_no_lo_envia(fabrica_contenedor_api):
    with TestClient(create_app(fabrica_contenedor_api(), run_lifespan=False)) as cliente:
        respuesta = cliente.get("/api/v1/events", params={"page": 0})

    assert respuesta.status_code == 422
    identificador = respuesta.headers.get("X-Request-ID")
    assert identificador is not None
    assert is_valid_request_id(identificador)


# ---------------------------------------------------------------------------
# Contrato HTTP
# ---------------------------------------------------------------------------


async def test_openapi_y_swagger_en_integracion(fabrica_contenedor_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        especificacion = (await cliente.get("/openapi.json")).json()
        documentacion = await cliente.get("/docs")

    endpoint = especificacion["paths"]["/api/v1/events"]["get"]
    assert endpoint["tags"] == ["events"]
    assert {"200", "422", "503", "500"} <= set(endpoint["responses"])
    parametros = {parametro["name"]: parametro for parametro in endpoint["parameters"]}
    assert parametros["page"]["schema"]["minimum"] == 1
    assert parametros["size"]["schema"]["maximum"] == 100
    assert documentacion.status_code == 200


# ---------------------------------------------------------------------------
# Landing: búsqueda con datos reales y campos nuevos
# ---------------------------------------------------------------------------


async def test_busqueda_por_texto_y_fechas_con_datos_reales(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        texto = await cliente.get("/api/v1/events", params={"q": "EVENTO API-"})
        rango = await cliente.get("/api/v1/events", params={"desde": "2026-01-10", "hasta": "2026-01-20"})
        combinada = await cliente.get(
            "/api/v1/events", params={"q": "integración", "desde": "2026-01-15", "page": 1, "size": 1}
        )

    assert ids_de(texto) == ["api-a", "api-b", "api-c"]
    assert texto.json()["total"] == 3
    assert ids_de(rango) == ["api-a", "api-b", "api-c"]
    assert ids_de(combinada) == ["api-c"] and combinada.json()["total"] == 2  # api-c y api-xss


async def test_busqueda_invalida_responde_422_con_campo(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        invertida = await cliente.get("/api/v1/events", params={"desde": "2026-12-10", "hasta": "2026-12-05"})
        larga = await cliente.get("/api/v1/events", params={"q": "x" * 101})

    assert invertida.status_code == 422 and invertida.json()["campo"] == "desde"
    assert larga.status_code == 422


async def test_busqueda_simultanea_con_datos_reales(fabrica_contenedor_api, eventos_api):
    import asyncio

    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuestas = await asyncio.gather(
            *[cliente.get("/api/v1/events", params={"q": "jazz", "desde": "2026-12-01"}) for _ in range(5)]
        )

    assert {r.status_code for r in respuestas} == {200}
    assert len({r.text for r in respuestas}) == 1
    assert ids_de(respuestas[0]) == ["e-2", "e-6"]


async def test_semilla_devuelve_tipo_e_imagenes(fabrica_contenedor_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events", params={"q": "Peña folklórica"})

    item = respuesta.json()["items"][0]
    assert item["id"] == "e-8" and item["tipo"] == "folk"
    assert item["imagen_hero"] == "eventos/folk-hero.jpg"
    assert item["imagen_tile"] == "eventos/folk-tile.jpg"


# ---------------------------------------------------------------------------
# Consulta por id del contrato entre servicios: `GET /api/v1/events/{evento_id}`
# ---------------------------------------------------------------------------


async def test_consulta_con_token_de_servicio_devuelve_el_contrato(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events/api-a", headers=bearer(token_servicio()))

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "evento_id": "api-a",
        "owner_id": "o-api",
        "nombre": "Evento api-a",
        "estado": "publicado",
        "inicio": "2026-01-10T23:00:00Z",
        "fin": None,
        "ciudad": None,
        "provincia": None,
        "version_evento": 1,
        "inicio_venta": "2026-01-01T00:00:00Z",
        "moneda": "ARS",
        "sectores": [
            {
                "id": "s-api-a1",
                "nombre": "Platea numerada",
                "es_numerado": True,
                "capacidad": 50,
                "precio": "100.00",
                "asientos_por_fila": 10,
            },
            {
                "id": "s-api-a2",
                "nombre": "Platea numerada",
                "es_numerado": True,
                "capacidad": 50,
                "precio": "50.00",
                "asientos_por_fila": 10,
            },
        ],
        "lugar": "Sala de integración",
        "imagen_hero": None,
        "imagen_tile": None,
    }


async def test_consulta_con_admin_y_repetida_devuelve_lo_mismo(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        servicio = await cliente.get("/api/v1/events/api-b", headers=bearer(token_servicio()))
        admin = await cliente.get("/api/v1/events/api-b", headers=bearer(token_admin()))

    assert servicio.status_code == admin.status_code == 200
    assert servicio.json() == admin.json()


@pytest.mark.parametrize(
    "cabeceras,esperado",
    [
        pytest.param({}, 401, id="sin-token"),
        pytest.param(bearer(token_valido()), 403, id="customer"),
        pytest.param(bearer(token_servicio(roles=("payments:client",))), 403, id="servicio-sin-rol"),
        pytest.param(bearer(token_servicio(ttl_seconds=-120)), 401, id="token-vencido"),
    ],
)
async def test_consulta_rechaza_sin_token_o_sin_rol(fabrica_contenedor_api, eventos_api, cabeceras, esperado):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        respuesta = await cliente.get("/api/v1/events/api-a", headers=cabeceras)

    assert respuesta.status_code == esperado


async def test_borrador_e_inexistente_responden_el_mismo_404(fabrica_contenedor_api, eventos_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        borrador = await cliente.get("/api/v1/events/api-privado", headers=bearer(token_servicio()))
        inexistente = await cliente.get("/api/v1/events/no-existe", headers=bearer(token_servicio()))

    assert borrador.status_code == inexistente.status_code == 404
    assert borrador.json() == inexistente.json() == {"detail": "Evento no encontrado"}


async def test_consulta_no_llega_al_repositorio_sin_autorizacion(fabrica_contenedor_api, eventos_api, engine):
    espia = RepositorioEspia(RepositorioEventosSQL(engine))

    async with cliente_api(fabrica_contenedor_api(repositorio=espia)) as cliente:
        sin_token = await cliente.get("/api/v1/events/api-a")
        sin_rol = await cliente.get("/api/v1/events/api-a", headers=bearer(token_valido()))
        con_rol = await cliente.get("/api/v1/events/api-a", headers=bearer(token_servicio()))

    assert (sin_token.status_code, sin_rol.status_code, con_rol.status_code) == (401, 403, 200)
    assert espia.lecturas_publicadas == ["api-a"]


async def test_consulta_con_base_caida_devuelve_503(fabrica_contenedor_api, motor_caido_api):
    async with cliente_api(fabrica_contenedor_api(motor=motor_caido_api)) as cliente:
        respuesta = await cliente.get("/api/v1/events/api-a", headers=bearer(token_servicio()))

    assert respuesta.status_code == 503
    assert respuesta.json() == {"detail": CatalogoNoDisponible.MENSAJE}


async def test_listado_filtra_por_localidad_y_tipo(fabrica_contenedor_api, engine):
    from datetime import UTC, date, datetime, time

    from sqlalchemy import delete, insert

    with engine.begin() as conn:
        conn.execute(
            insert(EventoRow).values(
                id="api-loc",
                nombre="Evento con localidad",
                descripcion=None,
                fecha_inicio=date(2026, 2, 1),
                hora_inicio=time(20, 0),
                lugar="Sala Local",
                direccion="Calle 1, Rosario, Santa Fe",
                ciudad="Rosario",
                provincia="Santa Fe",
                inicio_venta=datetime(2026, 1, 1, tzinfo=UTC),
                owner_id="o-api",
                publicado=True,
                tipo="folk",
            )
        )
    try:
        async with cliente_api(fabrica_contenedor_api()) as cliente:
            por_provincia = await cliente.get("/api/v1/events", params={"provincia": "santa fe"})
            por_ciudad_y_tipo = await cliente.get("/api/v1/events", params={"ciudad": "ROSARIO", "tipo": "folk"})
            tipo_ausente = await cliente.get("/api/v1/events", params={"provincia": "Santa Fe", "tipo": "jazz"})
    finally:
        with engine.begin() as conn:
            conn.execute(delete(EventoRow).where(EventoRow.id == "api-loc"))

    assert "api-loc" in ids_de(por_provincia)
    assert ids_de(por_ciudad_y_tipo) == ["api-loc"]
    assert por_ciudad_y_tipo.json()["items"][0]["provincia"] == "Santa Fe"
    assert tipo_ausente.json()["total"] == 0


async def test_openapi_documenta_la_consulta_por_id_en_integracion(fabrica_contenedor_api):
    async with cliente_api(fabrica_contenedor_api()) as cliente:
        especificacion = (await cliente.get("/openapi.json")).json()

    endpoint = especificacion["paths"]["/api/v1/events/{evento_id}"]["get"]
    assert endpoint["tags"] == ["events"]
    assert {"200", "401", "403", "404", "503", "500"} <= set(endpoint["responses"])
    assert endpoint["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/EventoPublicadoOut")
