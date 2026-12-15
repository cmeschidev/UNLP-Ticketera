"""Tests unitarios del router de gestión de eventos (tareas 4.2 y 4.3 en memoria)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import httpx
import pytest
from fakes import NotificadorSalesFalso, RepositorioEventosEnMemoria
from fastapi.testclient import TestClient

from catalog.application.errors import CatalogoNoDisponible
from catalog.container import Container
from catalog.domain.evento import MENSAJE_VENTA_ANTERIOR, ZONA_REFERENCIA, Evento
from catalog.domain.sector import Sector
from catalog.presentation.api.app import create_app
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, get_auth_config, load_config
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token

KEYPAIR = generate_keypair("k-catalog-owner-events")
OWNER = "u-owner"
OTRO_OWNER = "u-otro"
AHORA = datetime(2026, 11, 24, 12, 0, tzinfo=ZONA_REFERENCIA)
ID_BORRADOR = "11111111-1111-4111-8111-111111111111"

CUERPO = {
    "nombre": "Concierto de primavera",
    "descripcion": "Una descripción",
    "lugar": "Teatro Argentino",
    "direccion": "Av. Colón 1234",
    "fecha_inicio": "2026-12-15",
    "hora_inicio": "20:00:00",
    "inicio_venta": "2026-11-01T00:00:00Z",
}

RUTAS = [
    ("POST", "/api/v1/owner/events"),
    ("GET", "/api/v1/owner/events"),
    ("GET", f"/api/v1/owner/events/{ID_BORRADOR}"),
    ("PUT", f"/api/v1/owner/events/{ID_BORRADOR}"),
    ("POST", f"/api/v1/owner/events/{ID_BORRADOR}/publish"),
]


def evento(**kwargs):
    datos = {
        "id": ID_BORRADOR,
        "nombre": "Concierto de primavera",
        "descripcion": None,
        "fecha_inicio": date(2026, 11, 24),
        "hora_inicio": time(14, 0),
        "lugar": "Teatro Argentino",
        "direccion": None,
        "inicio_venta": datetime(2026, 11, 24, 1, tzinfo=UTC),
        "owner_id": OWNER,
        "publicado": False,
        "sectores": [
            Sector(
                id="s-1",
                nombre="Platea",
                es_numerado=True,
                capacidad=100,
                precio=Decimal("1500.00"),
                asientos_por_fila=10,
            )
        ],
        "tipo": "concierto",
    }
    datos.update(kwargs)
    return Evento(**datos)


def contenedor(
    repositorio=None, *, reloj=None, allowed_origins=None, notificador_sales=None
) -> tuple[Container, object]:
    app_container = Container(
        CatalogSettings(cache_habilitada=False),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    if repositorio is not None:
        app_container.repositorio_eventos = repositorio
    if reloj is not None:
        app_container.reloj_publicacion = reloj
    app_container.__dict__["notificador_sales"] = notificador_sales or NotificadorSalesFalso()
    app = create_app(app_container, run_lifespan=False)
    if allowed_origins is not None:
        app.dependency_overrides[get_auth_config] = lambda: load_config({"AUTH_ALLOWED_ORIGINS": allowed_origins})
    return app_container, app


def cliente(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


def token_owner(**kwargs):
    return issue_token(KEYPAIR, sub=OWNER, roles=["event_owner"], **kwargs)


def token_admin(**kwargs):
    return issue_token(KEYPAIR, sub="u-admin", roles=["admin"], **kwargs)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_openapi_documenta_las_cinco_rutas_de_gestion():
    spec = TestClient(contenedor()[1]).get("/openapi.json").json()

    rutas = {
        "/api/v1/owner/events": {"post", "get"},
        "/api/v1/owner/events/{evento_id}": {"get", "put"},
        "/api/v1/owner/events/{evento_id}/publish": {"post"},
    }
    assert set(spec["paths"]) >= set(rutas)
    for ruta, metodos in rutas.items():
        for metodo in metodos:
            endpoint = spec["paths"][ruta][metodo]
            assert endpoint["tags"] == ["owner-events"]
            assert endpoint["summary"]
            exitoso = "201" if metodo == "post" and ruta == "/api/v1/owner/events" else "200"
            assert {exitoso, "401", "403", "503", "500"} <= set(endpoint["responses"])
    assert spec["paths"]["/api/v1/owner/events"]["post"]["responses"]["201"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/EventoGestionOut")
    assert spec["paths"]["/api/v1/owner/events"]["get"]["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/PaginaEventosPropios")
    assert spec["paths"]["/api/v1/owner/events"]["post"]["requestBody"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/EventoGestionIn")
    assert spec["paths"]["/api/v1/owner/events"]["get"]["responses"]["403"]
    assert "404" in spec["paths"]["/api/v1/owner/events/{evento_id}"]["get"]["responses"]
    assert "409" in spec["paths"]["/api/v1/owner/events/{evento_id}/publish"]["post"]["responses"]


async def test_respuesta_ejemplo_del_contrato():
    repositorio = RepositorioEventosEnMemoria()

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post("/api/v1/owner/events", json=CUERPO, headers=bearer(token_owner()))

    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert set(cuerpo) == {
        "id",
        "nombre",
        "descripcion",
        "fecha_inicio",
        "hora_inicio",
        "fecha_fin",
        "hora_fin",
        "lugar",
        "direccion",
        "ciudad",
        "provincia",
        "inicio_venta",
        "tipo",
        "owner_id",
        "estado",
        "precio_desde",
        "sectores",
    }
    assert len(cuerpo["id"]) == 36
    assert cuerpo["owner_id"] == OWNER
    assert cuerpo["estado"] == "borrador"
    assert cuerpo["precio_desde"] is None
    assert cuerpo["sectores"] == []
    assert repositorio.agregados[0].owner_id == OWNER


@pytest.mark.parametrize("campo", ["owner_id", "publicado", "estado", "id"])
async def test_campos_internos_no_se_aceptan_por_http(campo):
    repositorio = RepositorioEventosEnMemoria()

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post(
            "/api/v1/owner/events", json={**CUERPO, campo: "inyectado"}, headers=bearer(token_owner())
        )

    assert respuesta.status_code == 422
    assert repositorio.agregados == []


@pytest.mark.parametrize("inicio_venta", ["2026-12-15T23:00:00Z", "2026-12-15T23:00:01Z"])
@pytest.mark.parametrize(
    "metodo,ruta",
    [("POST", "/api/v1/owner/events"), ("PUT", f"/api/v1/owner/events/{ID_BORRADOR}")],
)
async def test_alta_y_edicion_rechazan_venta_igual_o_posterior(metodo, ruta, inicio_venta):
    repositorio = RepositorioEventosEnMemoria([evento()])
    cuerpo = {**CUERPO, "inicio_venta": inicio_venta}

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.request(metodo, ruta, json=cuerpo, headers=bearer(token_owner()))

    assert respuesta.status_code == 422
    assert respuesta.json()["campo"] == "inicio_venta"
    assert respuesta.json()["detail"] == MENSAJE_VENTA_ANTERIOR
    assert repositorio.agregados == [] and repositorio.escrituras == []


async def test_listado_propio_pide_solo_los_eventos_del_sub():
    repositorio = RepositorioEventosEnMemoria([evento(), evento(id="otro-id", owner_id=OTRO_OWNER, nombre="Otro")])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.get("/api/v1/owner/events", params={"page": 1, "size": 20}, headers=bearer(token_owner()))

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert [item["id"] for item in cuerpo["items"]] == [ID_BORRADOR]
    assert (cuerpo["page"], cuerpo["size"], cuerpo["total"]) == (1, 20, 1)
    assert repositorio.llamadas_owner == [(OWNER, 1, 20)]


@pytest.mark.parametrize("parametros", [{"page": 0}, {"size": 101}, {"size": "abc"}])
async def test_paginacion_invalida_da_422(parametros):
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.get("/api/v1/owner/events", params=parametros, headers=bearer(token_owner()))

    assert respuesta.status_code == 422
    assert repositorio.llamadas_owner == []


async def test_admin_sin_event_owner_ve_el_detalle_ajeno_sin_cambiar_owner_id():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.get(f"/api/v1/owner/events/{ID_BORRADOR}?owner_id=", headers=bearer(token_admin()))

    assert respuesta.status_code == 200
    assert respuesta.json()["owner_id"] == OWNER
    assert repositorio.lecturas == [(ID_BORRADOR, None)]


@pytest.mark.parametrize(
    "metodo,ruta",
    [
        ("GET", f"/api/v1/owner/events/{ID_BORRADOR}"),
        ("PUT", f"/api/v1/owner/events/{ID_BORRADOR}"),
        ("POST", f"/api/v1/owner/events/{ID_BORRADOR}/publish"),
    ],
)
async def test_owner_ajeno_recibe_404(metodo, ruta):
    repositorio = RepositorioEventosEnMemoria([evento(owner_id=OTRO_OWNER)])
    token = issue_token(KEYPAIR, sub=OWNER, roles=["event_owner"])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.request(metodo, ruta, json=CUERPO, headers=bearer(token))

    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "Evento no encontrado"}


async def test_edicion_devuelve_los_datos_guardados_sin_tocar_owner_id():
    repositorio = RepositorioEventosEnMemoria([evento()])
    cuerpo = {**CUERPO, "nombre": "Nuevo nombre"}

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(f"/api/v1/owner/events/{ID_BORRADOR}", json=cuerpo, headers=bearer(token_owner()))

    assert respuesta.status_code == 200
    assert respuesta.json()["nombre"] == "Nuevo nombre"
    assert respuesta.json()["owner_id"] == OWNER
    assert respuesta.json()["estado"] == "borrador"
    assert repositorio.escrituras == [(ID_BORRADOR, OWNER)]


async def test_edicion_de_publicado_da_409_con_campo():
    repositorio = RepositorioEventosEnMemoria([evento(publicado=True)])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(f"/api/v1/owner/events/{ID_BORRADOR}", json=CUERPO, headers=bearer(token_owner()))

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "publicado"


async def test_publicacion_valida_con_reloj_fijo_y_actualiza_estado():
    repositorio = RepositorioEventosEnMemoria([evento()])
    notificador = NotificadorSalesFalso()
    _, app = contenedor(repositorio, reloj=lambda: AHORA, notificador_sales=notificador)

    async with cliente(app) as c:
        respuesta = await c.post(f"/api/v1/owner/events/{ID_BORRADOR}/publish", headers=bearer(token_owner()))
        listado = await c.get("/api/v1/events")

    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "publicado"
    assert [item["id"] for item in listado.json()["items"]] == [ID_BORRADOR]
    assert repositorio.publicaciones_atomicas == [(ID_BORRADOR, OWNER)]
    assert notificador.eventos == [ID_BORRADOR]


async def test_publicacion_notifica_a_sales_aunque_sales_no_responda():
    repositorio = RepositorioEventosEnMemoria([evento()])
    notificador = NotificadorSalesFalso(responde=False)
    _, app = contenedor(repositorio, reloj=lambda: AHORA, notificador_sales=notificador)

    async with cliente(app) as c:
        respuesta = await c.post(f"/api/v1/owner/events/{ID_BORRADOR}/publish", headers=bearer(token_owner()))

    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "publicado"
    assert notificador.eventos == [ID_BORRADOR]


async def test_publicacion_invalida_no_notifica_a_sales():
    repositorio = RepositorioEventosEnMemoria([evento(sectores=[])])
    notificador = NotificadorSalesFalso()
    _, app = contenedor(repositorio, reloj=lambda: AHORA, notificador_sales=notificador)

    async with cliente(app) as c:
        respuesta = await c.post(f"/api/v1/owner/events/{ID_BORRADOR}/publish", headers=bearer(token_owner()))

    assert respuesta.status_code == 409
    assert notificador.eventos == []


@pytest.mark.parametrize(
    "cambios,campo",
    [
        ({"hora_inicio": "10:00:00"}, "hora_inicio"),
        ({"fecha_inicio": "2026-11-23"}, "fecha_inicio"),
        ({"inicio_venta": "2026-11-24T21:00:00Z"}, "inicio_venta"),
    ],
)
async def test_publicacion_invalida_da_409_con_campo(cambios, campo):
    datos = {
        "nombre": "Concierto de primavera",
        "descripcion": None,
        "lugar": "Teatro Argentino",
        "direccion": None,
        "fecha_inicio": "2026-11-24",
        "hora_inicio": "14:00:00",
        "inicio_venta": "2026-11-24T01:00:00Z",
        **cambios,
    }
    repositorio = RepositorioEventosEnMemoria(
        [
            Evento(
                id=ID_BORRADOR,
                nombre=datos["nombre"],
                descripcion=None,
                fecha_inicio=date.fromisoformat(datos["fecha_inicio"]),
                hora_inicio=time.fromisoformat(datos["hora_inicio"]),
                lugar=datos["lugar"],
                direccion=None,
                inicio_venta=datetime.fromisoformat(datos["inicio_venta"].replace("Z", "+00:00")),
                owner_id=OWNER,
                publicado=False,
                sectores=[
                    Sector(
                        id="s-1",
                        nombre="Platea",
                        es_numerado=True,
                        capacidad=100,
                        precio=Decimal("1500.00"),
                        asientos_por_fila=10,
                    )
                ],
                tipo="concierto",
            )
        ]
    )

    async with cliente(contenedor(repositorio, reloj=lambda: AHORA)[1]) as c:
        respuesta = await c.post(f"/api/v1/owner/events/{ID_BORRADOR}/publish", headers=bearer(token_owner()))

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == campo


@pytest.mark.parametrize("metodo,ruta", RUTAS)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer no-es-un-jwt"},
        {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-1', roles=['customer'])}"},
        {
            "Authorization": "Bearer "
            + issue_service_token(KEYPAIR, "catalog", ["event_owner", "admin", "identity:role_manager"])
        },
    ],
    ids=["sin-token", "malformado", "customer", "servicio-con-todos-los-roles"],
)
async def test_matrix_de_acceso(metodo, ruta, headers):
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.request(metodo, ruta, json=CUERPO, headers=headers)

    assert respuesta.status_code in (401, 403)
    if not headers:
        assert respuesta.headers["www-authenticate"] == "Bearer"
    assert repositorio.agregados == []


@pytest.mark.parametrize("metodo,ruta", RUTAS[:2])
async def test_admin_sin_event_owner_no_puede_usar_la_coleccion(metodo, ruta):
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.request(metodo, ruta, json=CUERPO, headers=bearer(token_admin()))

    assert respuesta.status_code == 403
    assert repositorio.agregados == []


@pytest.mark.parametrize("metodo,ruta", [RUTAS[0], RUTAS[3]])
async def test_origin_no_permitido_rechaza_la_mutacion(metodo, ruta):
    repositorio = RepositorioEventosEnMemoria([evento()])
    token = token_owner()
    _, app = contenedor(repositorio, allowed_origins="http://localhost:3002")

    async with cliente(app) as c:
        respuesta = await c.request(
            metodo,
            ruta,
            json=CUERPO,
            headers={"Cookie": f"access_token={token}", "Origin": "https://malicioso.example"},
        )

    assert respuesta.status_code == 403
    assert repositorio.agregados == []
    assert repositorio.escrituras == []


async def test_503_y_500_no_filtran_secretos_en_las_rutas_nuevas():
    dsn = "postgresql://catalog:supersecreto@db.ticketera:5432/catalog"
    token = token_owner()

    async with cliente(contenedor(RepositorioEventosEnMemoria(error=CatalogoNoDisponible()))[1]) as c:
        respuesta = await c.get("/api/v1/owner/events", headers=bearer(token))
    assert respuesta.status_code == 503
    assert respuesta.json() == {"detail": "Catálogo no disponible"}
    assert "supersecreto" not in respuesta.text

    app = contenedor(RepositorioEventosEnMemoria(error=RuntimeError(dsn)))[1]
    respuesta = TestClient(app, raise_server_exceptions=False).get("/api/v1/owner/events", headers=bearer(token))
    assert respuesta.status_code == 500
    assert respuesta.json() == {"detail": "Error interno"}
    assert "supersecreto" not in respuesta.text


# --- Contrato de texto obligatorio y validación de contenido (tarea 8.3) -------------------


@pytest.mark.parametrize("campo", ["descripcion", "direccion"])
async def test_alta_exige_descripcion_y_direccion(campo):
    repositorio = RepositorioEventosEnMemoria()
    cuerpo = {clave: valor for clave, valor in CUERPO.items() if clave != campo}

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post("/api/v1/owner/events", json=cuerpo, headers=bearer(token_owner()))

    assert respuesta.status_code == 422
    assert repositorio.agregados == []


@pytest.mark.parametrize(
    "metodo,ruta", [("POST", "/api/v1/owner/events"), ("PUT", f"/api/v1/owner/events/{ID_BORRADOR}")]
)
@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("descripcion", None),
        ("descripcion", ""),
        ("descripcion", "a\x00b"),
        ("descripcion", "###"),
        ("descripcion", "x" * 1001),
        ("direccion", None),
        ("direccion", ""),
        ("direccion", "\x01"),
        ("direccion", "---"),
        ("direccion", "x" * 301),
    ],
)
async def test_alta_y_edicion_rechazan_texto_invalido(metodo, ruta, campo, valor):
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.request(metodo, ruta, json={**CUERPO, campo: valor}, headers=bearer(token_owner()))

    assert respuesta.status_code == 422
    assert repositorio.agregados == [] and repositorio.escrituras == []


async def test_alta_acepta_unicode_y_saltos_en_descripcion():
    repositorio = RepositorioEventosEnMemoria()
    cuerpo = {**CUERPO, "descripcion": "caf\u0065\u0301, jazz\nSegunda línea"}

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post("/api/v1/owner/events", json=cuerpo, headers=bearer(token_owner()))

    assert respuesta.status_code == 201
    assert respuesta.json()["descripcion"] == "caf\u00e9, jazz\nSegunda línea"
    assert repositorio.agregados[0].descripcion == "caf\u00e9, jazz\nSegunda línea"


# --- Sectores por HTTP (tareas 4.4 a 4.6 y 6.1 a 6.3) -------------------------------------


SECTOR = {
    "nombre": "VIP",
    "es_numerado": True,
    "capacidad": 25,
    "precio": "2000.00",
    "asientos_por_fila": 10,
}

SECTOR_GENERAL = {
    "nombre": "Campo",
    "es_numerado": False,
    "capacidad": 500,
    "precio": "800.00",
}


async def test_alta_con_sectores_devuelve_totales_y_preview():
    repositorio = RepositorioEventosEnMemoria()

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "sectores": [SECTOR, SECTOR_GENERAL]},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert len(cuerpo["id"]) == 36
    assert cuerpo["precio_desde"] == "800.00"
    vip, campo = cuerpo["sectores"]
    assert vip["nombre"] == "VIP" and len(vip["id"]) == 36
    assert vip["cantidad_filas"] == 3 and vip["cantidad_asientos"] == 25
    assert [fila["fila"] for fila in vip["preview"]] == ["A", "B", "C"]
    assert len(vip["preview"][0]["asientos"]) == 10
    assert vip["filas_adicionales"] == 0
    assert campo["asientos_por_fila"] is None and campo["preview"] == []
    assert [sector.nombre for sector in repositorio.agregados[0].sectores] == ["VIP", "Campo"]


async def test_alta_con_layout_variable_devuelve_preview_y_persiste_el_layout():
    repositorio = RepositorioEventosEnMemoria()
    sector = {**SECTOR, "capacidad": 50, "asientos_por_fila": 20}

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "sectores": [sector]},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 201
    vip = respuesta.json()["sectores"][0]
    assert vip["asientos_por_fila"] == 20
    assert vip["cantidad_filas"] == 3 and vip["cantidad_asientos"] == 50
    assert len(vip["preview"][0]["asientos"]) == 10  # la preview acota a 10 por fila
    assert repositorio.agregados[0].sectores[0].asientos_por_fila == 20


@pytest.mark.parametrize(
    "cambio",
    [
        {"asientos_por_fila": None},
        {"asientos_por_fila": 0},
        {"asientos_por_fila": 101},
        {"capacidad": 0},
        {"precio": "-1"},
        {"nombre": "   "},
    ],
)
async def test_alta_con_sector_invalido_da_422_sin_guardar(cambio):
    repositorio = RepositorioEventosEnMemoria()

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "sectores": [{**SECTOR, **cambio}]},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 422
    assert repositorio.agregados == []


async def test_edicion_sin_sectores_conserva_los_actuales():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "nombre": "Otro nombre"},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 200
    assert [sector["nombre"] for sector in respuesta.json()["sectores"]] == ["Platea"]


async def test_edicion_de_un_cliente_antiguo_conserva_el_fin_y_null_explicito_lo_quita():
    repositorio = RepositorioEventosEnMemoria(
        [
            evento(
                fecha_inicio=date(2026, 12, 15),
                hora_inicio=time(20, 0),
                fecha_fin=date(2026, 12, 16),
                hora_fin=time(1, 30),
            )
        ]
    )

    async with cliente(contenedor(repositorio)[1]) as c:
        antiguo = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "nombre": "Nombre editado por cliente antiguo"},
            headers=bearer(token_owner()),
        )
        quita = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "fecha_fin": None, "hora_fin": None},
            headers=bearer(token_owner()),
        )

    assert antiguo.status_code == 200
    assert antiguo.json()["nombre"] == "Nombre editado por cliente antiguo"
    assert (antiguo.json()["fecha_fin"], antiguo.json()["hora_fin"]) == ("2026-12-16", "01:30:00")
    assert quita.status_code == 200
    assert (quita.json()["fecha_fin"], quita.json()["hora_fin"]) == (None, None)


async def test_edicion_que_omite_localidad_la_conserva_y_null_explicito_la_quita():
    repositorio = RepositorioEventosEnMemoria([evento(ciudad="La Plata", provincia="Buenos Aires")])

    async with cliente(contenedor(repositorio)[1]) as c:
        omitida = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "nombre": "Editado sin localidad"},
            headers=bearer(token_owner()),
        )
        quitada = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "ciudad": None, "provincia": None},
            headers=bearer(token_owner()),
        )

    assert omitida.status_code == 200
    assert (omitida.json()["ciudad"], omitida.json()["provincia"]) == ("La Plata", "Buenos Aires")
    assert quitada.status_code == 200
    assert (quitada.json()["ciudad"], quitada.json()["provincia"]) == (None, None)


async def test_edicion_con_lista_reemplaza_y_con_id_conserva():
    repositorio = RepositorioEventosEnMemoria([evento()])
    id_actual = evento().sectores[0].id

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={
                **CUERPO,
                "sectores": [
                    {
                        "id": id_actual,
                        "nombre": "Platea renovada",
                        "es_numerado": True,
                        "capacidad": 20,
                        "precio": "1200.00",
                        "asientos_por_fila": 10,
                    }
                ],
            },
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 200
    sector = respuesta.json()["sectores"][0]
    assert (sector["id"], sector["nombre"], sector["cantidad_asientos"]) == (id_actual, "Platea renovada", 20)


async def test_edicion_con_lista_vacia_elimina_los_sectores():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "sectores": []},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 200
    assert respuesta.json()["sectores"] == []
    assert repositorio.escrituras == [(ID_BORRADOR, OWNER)]


@pytest.mark.parametrize(
    "sectores",
    [
        [{"id": "s-ajeno", **SECTOR}],
        [{"id": "s-1", **SECTOR}, {"id": "s-1", **SECTOR}],
    ],
)
async def test_edicion_rechaza_ids_ajenos_o_duplicados_sin_escribir(sectores):
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "sectores": sectores},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 422
    assert respuesta.json()["campo"] == "sectores"
    assert repositorio.escrituras == []


async def test_admin_con_sectores_recibe_403_sin_escribir():
    repositorio = RepositorioEventosEnMemoria([evento()])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "sectores": []},
            headers=bearer(token_admin()),
        )

    assert respuesta.status_code == 403
    assert repositorio.escrituras == []


async def test_publicado_no_admite_reemplazo_de_sectores():
    repositorio = RepositorioEventosEnMemoria([evento(publicado=True)])

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}",
            json={**CUERPO, "sectores": [SECTOR]},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "publicado"
    assert repositorio.escrituras == []


async def test_publicar_sin_sectores_da_409_con_campo():
    repositorio = RepositorioEventosEnMemoria([evento(sectores=[])])

    async with cliente(contenedor(repositorio, reloj=lambda: AHORA)[1]) as c:
        respuesta = await c.post(f"/api/v1/owner/events/{ID_BORRADOR}/publish", headers=bearer(token_owner()))

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "sectores"


async def test_sector_con_campos_desconocidos_no_se_acepta():
    repositorio = RepositorioEventosEnMemoria()

    async with cliente(contenedor(repositorio)[1]) as c:
        respuesta = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "sectores": [{**SECTOR, "evento_id": "e-ajeno"}]},
            headers=bearer(token_owner()),
        )

    assert respuesta.status_code == 422
    assert repositorio.agregados == []
