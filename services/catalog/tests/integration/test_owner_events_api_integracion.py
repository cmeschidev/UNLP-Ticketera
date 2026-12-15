"""Integración HTTP de la gestión de eventos con tokens reales (tarea 4.3)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import KEYPAIR
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, select, text, update

from catalog.domain.evento import ZONA_REFERENCIA
from catalog.infrastructure.models import EventoRow, SectorRow
from catalog.presentation.api.app import create_app
from ticketera_auth import get_auth_config, load_config
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

OWNER = "u-int-owner"
ADMIN = "u-int-admin"
OTRO_OWNER = "u-int-otro"
AHORA = datetime(2026, 11, 24, 12, 0, tzinfo=ZONA_REFERENCIA)
INSTANTE_INICIO = datetime(2026, 11, 24, 17, 0, tzinfo=UTC)
ID_PROPIO = "21111111-1111-4111-8111-111111111111"
ID_AJENO = "22222222-2222-4222-8222-222222222222"
ID_PUBLICADO = "23333333-3333-4333-8333-333333333333"
CUERPO = {
    "nombre": "Concierto de primavera",
    "descripcion": "Una descripción",
    "lugar": "Teatro Argentino",
    "direccion": "Av. Colón 1234",
    "fecha_inicio": "2026-12-15",
    "hora_inicio": "20:00:00",
    "inicio_venta": "2026-11-01T00:00:00Z",
    "tipo": "concierto",
}
SECTOR = {
    "nombre": "Platea",
    "es_numerado": True,
    "capacidad": 25,
    "precio": "1500.00",
    "asientos_por_fila": 10,
}
CUERPO_CON_SECTORES = {**CUERPO, "sectores": [SECTOR]}


def token(sub, roles):
    return issue_token(KEYPAIR, sub=sub, roles=roles)


def bearer(valor):
    return {"Authorization": f"Bearer {valor}"}


def cliente(app) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


@pytest.fixture(autouse=True)
def sin_fugas_de_eventos(engine):
    """Borra los eventos que cada test crea por HTTP, sin tocar la semilla ni los fixtures."""

    def ids_actuales():
        with engine.begin() as conn:
            return set(conn.execute(select(EventoRow.id)).scalars().all())

    antes = ids_actuales()
    yield
    nuevos = ids_actuales() - antes
    if nuevos:
        with engine.begin() as conn:
            conn.execute(delete(EventoRow).where(EventoRow.id.in_(nuevos)))


@pytest.fixture
def eventos_gestion(engine):
    filas = [
        (ID_PROPIO, "Borrador propio", date(2026, 12, 15), False, OWNER),
        (ID_AJENO, "Borrador ajeno", date(2026, 12, 16), False, OTRO_OWNER),
        (ID_PUBLICADO, "Publicado propio", date(2026, 12, 17), True, OWNER),
    ]
    with engine.begin() as conn:
        for n, (id_evento, nombre, fecha, publicado, owner_id) in enumerate(filas, start=1):
            conn.execute(
                insert(EventoRow).values(
                    id=id_evento,
                    nombre=nombre,
                    descripcion=None,
                    fecha_inicio=fecha,
                    hora_inicio=time(20, 0),
                    lugar="Sala de integración",
                    direccion=None,
                    inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
                    owner_id=owner_id,
                    publicado=publicado,
                    tipo="concierto",
                )
            )
            conn.execute(
                insert(SectorRow).values(
                    id=f"s-int-{n}",
                    evento_id=id_evento,
                    nombre="Platea",
                    es_numerado=True,
                    capacidad=25,
                    precio=Decimal("1500.00"),
                    asientos_por_fila=10,
                    orden=0,
                )
            )
    try:
        yield SimpleNamespace(propio=ID_PROPIO, ajeno=ID_AJENO, publicado=ID_PUBLICADO, ids=[fila[0] for fila in filas])
    finally:
        with engine.begin() as conn:
            conn.execute(delete(EventoRow).where(EventoRow.id.in_([fila[0] for fila in filas])))


class NotificadorSalesEspia:
    """Doble del notificador de sales: registra los eventos publicados sin hacer HTTP."""

    def __init__(self) -> None:
        self.eventos: list[str] = []

    async def notificar_publicacion(self, evento_id: str) -> bool:
        self.eventos.append(evento_id)
        return True


def app_con_reloj(fabrica_contenedor_api, *, reloj=None, allowed_origins=None, notificador=None):
    app_container = fabrica_contenedor_api()
    if reloj is not None:
        app_container.reloj_publicacion = reloj
    app_container.__dict__["notificador_sales"] = notificador or NotificadorSalesEspia()
    app = create_app(app_container, run_lifespan=False)
    if allowed_origins is not None:
        app.dependency_overrides[get_auth_config] = lambda: load_config({"AUTH_ALLOWED_ORIGINS": allowed_origins})
    return app


async def test_owner_crea_y_lista_sus_eventos(fabrica_contenedor_api, eventos_gestion):
    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        creado = await c.post("/api/v1/owner/events", json=CUERPO, headers=bearer(token(OWNER, ["event_owner"])))
        listado = await c.get(
            "/api/v1/owner/events",
            params={"page": 1, "size": 20},
            headers=bearer(token(OWNER, ["event_owner"])),
        )
        ajeno = await c.get(
            "/api/v1/owner/events",
            params={"page": 1, "size": 20},
            headers=bearer(token(OTRO_OWNER, ["event_owner"])),
        )

    assert creado.status_code == 201
    assert creado.json()["owner_id"] == OWNER
    assert creado.json()["estado"] == "borrador"
    assert listado.status_code == 200
    assert {item["estado"] for item in listado.json()["items"]} == {"borrador", "publicado"}
    assert {item["id"] for item in listado.json()["items"]} == {ID_PROPIO, ID_PUBLICADO, creado.json()["id"]}
    assert [item["id"] for item in ajeno.json()["items"]] == [ID_AJENO]


@pytest.mark.parametrize("metodo", ["GET", "POST"])
async def test_admin_sin_event_owner_no_puede_usar_la_coleccion(fabrica_contenedor_api, eventos_gestion, metodo):
    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.request(
            metodo, "/api/v1/owner/events", json=CUERPO, headers=bearer(token(ADMIN, ["admin"]))
        )

    assert respuesta.status_code == 403


async def test_alta_guarda_el_fin_y_rechaza_un_fin_invalido(fabrica_contenedor_api):
    encabezado = bearer(token(OWNER, ["event_owner"]))
    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        creado = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "fecha_fin": "2026-12-15", "hora_fin": "23:00:00"},
            headers=encabezado,
        )
        incompleto = await c.post(
            "/api/v1/owner/events", json={**CUERPO, "fecha_fin": "2026-12-15"}, headers=encabezado
        )
        no_posterior = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "fecha_fin": "2026-12-15", "hora_fin": "20:00:00"},
            headers=encabezado,
        )
        # Un cliente anterior a `fecha_fin`/`hora_fin` edita sin esos campos: el fin se conserva.
        editado_antiguo = await c.put(
            f"/api/v1/owner/events/{creado.json()['id']}",
            json={**CUERPO, "nombre": "Editado por un cliente antiguo"},
            headers=encabezado,
        )
        quita_fin = await c.put(
            f"/api/v1/owner/events/{creado.json()['id']}",
            json={**CUERPO, "fecha_fin": None, "hora_fin": None},
            headers=encabezado,
        )

    assert creado.status_code == 201
    assert (creado.json()["fecha_fin"], creado.json()["hora_fin"]) == ("2026-12-15", "23:00:00")
    assert incompleto.status_code == 422 and incompleto.json()["campo"] == "fecha_fin"
    assert no_posterior.status_code == 422 and no_posterior.json()["campo"] == "hora_fin"
    assert editado_antiguo.status_code == 200
    assert (editado_antiguo.json()["fecha_fin"], editado_antiguo.json()["hora_fin"]) == ("2026-12-15", "23:00:00")
    assert quita_fin.status_code == 200
    assert (quita_fin.json()["fecha_fin"], quita_fin.json()["hora_fin"]) == (None, None)


@pytest.mark.parametrize(
    "metodo,sufijo",
    [("GET", ""), ("PUT", ""), ("POST", "/publish")],
)
async def test_admin_sin_event_owner_gestiona_un_evento_ajeno(fabrica_contenedor_api, eventos_gestion, metodo, sufijo):
    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        respuesta = await c.request(
            metodo,
            f"/api/v1/owner/events/{ID_AJENO}{sufijo}",
            json=CUERPO,
            headers=bearer(token(ADMIN, ["admin"])),
        )

    assert respuesta.status_code == 200
    assert respuesta.json()["owner_id"] == OTRO_OWNER

    with fabrica_contenedor_api().engine.begin() as conn:
        fila = conn.execute(select(EventoRow).where(EventoRow.id == ID_AJENO)).one()
        assert fila.owner_id == OTRO_OWNER
        if sufijo:
            assert fila.publicado is True


@pytest.mark.parametrize(
    "metodo,sufijo",
    [("GET", ""), ("PUT", ""), ("POST", "/publish")],
)
async def test_owner_ajeno_recibe_404(fabrica_contenedor_api, eventos_gestion, metodo, sufijo):
    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        respuesta = await c.request(
            metodo,
            f"/api/v1/owner/events/{ID_AJENO}{sufijo}",
            json=CUERPO,
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 404


async def test_borrador_es_privado_y_publicado_aparece_en_el_catalogo(fabrica_contenedor_api, eventos_gestion):
    notificador = NotificadorSalesEspia()
    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA, notificador=notificador)) as c:
        publico = await c.get("/api/v1/events")
        publicado = await c.post(
            f"/api/v1/owner/events/{ID_PROPIO}/publish",
            headers=bearer(token(OWNER, ["event_owner"])),
        )
        despues = await c.get("/api/v1/events")

    ids_publicos_antes = {item["id"] for item in publico.json()["items"]}
    assert ID_PUBLICADO in ids_publicos_antes
    assert ID_PROPIO not in ids_publicos_antes
    assert publicado.status_code == 200
    assert publicado.json()["estado"] == "publicado"
    assert publicado.json()["precio_desde"] == "1500.00"
    assert ID_PROPIO in {item["id"] for item in despues.json()["items"]}
    assert notificador.eventos == [ID_PROPIO]


@pytest.mark.parametrize(
    "metodo,ruta",
    [
        ("POST", "/api/v1/owner/events"),
        ("GET", "/api/v1/owner/events"),
        ("GET", f"/api/v1/owner/events/{ID_PROPIO}"),
        ("PUT", f"/api/v1/owner/events/{ID_PROPIO}"),
        ("POST", f"/api/v1/owner/events/{ID_PROPIO}/publish"),
    ],
)
async def test_token_de_service_nunca_puede_gestionar(fabrica_contenedor_api, eventos_gestion, metodo, ruta):
    servicio = issue_service_token(
        KEYPAIR, "catalog", ["event_owner", "admin", "identity:role_manager", "sales:inventario"]
    )

    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        respuesta = await c.request(metodo, ruta, json=CUERPO, headers=bearer(servicio))

    assert respuesta.status_code == 403


@pytest.mark.parametrize(
    "metodo,ruta", [("POST", "/api/v1/owner/events"), ("PUT", f"/api/v1/owner/events/{ID_PROPIO}")]
)
async def test_cookie_con_origin_invalido_no_muta(fabrica_contenedor_api, eventos_gestion, metodo, ruta):
    app = app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA, allowed_origins="http://localhost:3002")
    valor = token(OWNER, ["event_owner"])
    with fabrica_contenedor_api().engine.begin() as conn:
        total_antes = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()

    async with cliente(app) as c:
        respuesta = await c.request(
            metodo,
            ruta,
            json=CUERPO,
            headers={"Cookie": f"access_token={valor}", "Origin": "https://malicioso.example"},
        )

    assert respuesta.status_code == 403

    with fabrica_contenedor_api().engine.begin() as conn:
        total = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()
    assert total == total_antes


async def test_reintento_idempotente_de_edicion_no_crea_otro_evento(fabrica_contenedor_api, eventos_gestion):
    auth = bearer(token(OWNER, ["event_owner"]))
    with fabrica_contenedor_api().engine.begin() as conn:
        total_antes = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        primera = await c.put(f"/api/v1/owner/events/{ID_PROPIO}", json=CUERPO, headers=auth)
        segunda = await c.put(f"/api/v1/owner/events/{ID_PROPIO}", json=CUERPO, headers=auth)

    assert primera.status_code == segunda.status_code == 200
    assert primera.json() == segunda.json()
    assert segunda.json()["id"] == ID_PROPIO
    assert segunda.json()["owner_id"] == OWNER

    with fabrica_contenedor_api().engine.begin() as conn:
        total = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()
    assert total == total_antes


def test_doble_publicacion_simultanea_da_200_y_409(fabrica_contenedor_api, eventos_gestion):
    apps = [
        app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA),
        app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA),
    ]
    valor = token(OWNER, ["event_owner"])

    def publicar(app):
        with TestClient(app, raise_server_exceptions=False) as c:
            return c.post(f"/api/v1/owner/events/{ID_PROPIO}/publish", headers=bearer(valor)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        estados = sorted(futuro.result() for futuro in [pool.submit(publicar, app) for app in apps])

    assert estados == [200, 409]

    with fabrica_contenedor_api().engine.begin() as conn:
        publicados = conn.execute(
            select(func.count()).select_from(EventoRow).where(EventoRow.id == ID_PROPIO, EventoRow.publicado.is_(True))
        ).scalar_one()
    assert publicados == 1


async def test_publicacion_repetida_da_409_con_campo(fabrica_contenedor_api, eventos_gestion):
    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        respuesta = await c.post(
            f"/api/v1/owner/events/{ID_PUBLICADO}/publish",
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "publicado"


@pytest.mark.parametrize(
    "cuerpo,ahora,campo",
    [
        (
            {**CUERPO, "fecha_inicio": "2026-11-23", "inicio_venta": "2026-11-01T00:00:00Z"},
            AHORA,
            "fecha_inicio",
        ),
        (
            {**CUERPO, "fecha_inicio": "2026-11-24", "hora_inicio": "10:00:00", "inicio_venta": "2026-11-24T01:00:00Z"},
            AHORA,
            "hora_inicio",
        ),
        (
            {**CUERPO, "fecha_inicio": "2026-11-24", "hora_inicio": "14:00:00", "inicio_venta": "2026-11-24T01:00:00Z"},
            INSTANTE_INICIO,
            "hora_inicio",
        ),
    ],
)
async def test_limites_temporales_con_reloj_fijo(fabrica_contenedor_api, cuerpo, ahora, campo):
    auth = bearer(token(OWNER, ["event_owner"]))
    cuerpo = {**cuerpo, "sectores": [SECTOR]}

    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: ahora)) as c:
        creado = await c.post("/api/v1/owner/events", json=cuerpo, headers=auth)
        assert creado.status_code == 201
        respuesta = await c.post(f"/api/v1/owner/events/{creado.json()['id']}/publish", headers=auth)

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == campo

    with fabrica_contenedor_api().engine.begin() as conn:
        publicado = conn.execute(select(EventoRow.publicado).where(EventoRow.id == creado.json()["id"])).scalar_one()
    assert publicado is False


async def test_venta_anterior_al_inicio_se_publica(fabrica_contenedor_api):
    cuerpo = {
        **CUERPO,
        "fecha_inicio": "2026-11-24",
        "hora_inicio": "14:00:00",
        "inicio_venta": "2026-11-24T16:59:59Z",
        "sectores": [SECTOR],
    }
    auth = bearer(token(OWNER, ["event_owner"]))

    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        creado = await c.post("/api/v1/owner/events", json=cuerpo, headers=auth)
        respuesta = await c.post(f"/api/v1/owner/events/{creado.json()['id']}/publish", headers=auth)

    assert creado.status_code == 201
    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "publicado"


@pytest.mark.parametrize("inicio_venta", ["2026-11-24T17:00:00Z", "2026-11-24T18:00:00Z"])
async def test_alta_rechaza_venta_igual_o_posterior_al_inicio(fabrica_contenedor_api, inicio_venta):
    cuerpo = {
        **CUERPO,
        "fecha_inicio": "2026-11-24",
        "hora_inicio": "14:00:00",
        "inicio_venta": inicio_venta,
    }

    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        respuesta = await c.post("/api/v1/owner/events", json=cuerpo, headers=bearer(token(OWNER, ["event_owner"])))

    assert respuesta.status_code == 422
    assert respuesta.json()["campo"] == "inicio_venta"


@pytest.mark.parametrize("inicio_venta", ["2026-11-24T17:00:00Z", "2026-11-24T18:00:00Z"])
async def test_publicacion_rechaza_venta_igual_o_posterior_al_inicio(fabrica_contenedor_api, inicio_venta):
    """La fila se corrompe a propósito: alta y edición ya impiden este valor."""
    auth = bearer(token(OWNER, ["event_owner"]))
    cuerpo = {
        **CUERPO,
        "fecha_inicio": "2026-11-24",
        "hora_inicio": "14:00:00",
        "inicio_venta": "2026-11-24T16:59:59Z",
        "sectores": [SECTOR],
    }

    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: AHORA)) as c:
        creado = await c.post("/api/v1/owner/events", json=cuerpo, headers=auth)
        id_evento = creado.json()["id"]
        with fabrica_contenedor_api().engine.begin() as conn:
            conn.execute(
                update(EventoRow)
                .where(EventoRow.id == id_evento)
                .values(inicio_venta=datetime.fromisoformat(inicio_venta.replace("Z", "+00:00")))
            )
        respuesta = await c.post(f"/api/v1/owner/events/{id_evento}/publish", headers=auth)

    assert creado.status_code == 201
    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "inicio_venta"


async def test_hora_local_inexistente_da_409(fabrica_contenedor_api, monkeypatch):
    monkeypatch.setattr("catalog.domain.evento.ZONA_REFERENCIA", ZoneInfo("America/New_York"))
    ahora = datetime(2026, 3, 8, 5, 0, tzinfo=UTC)
    cuerpo = {
        **CUERPO,
        "fecha_inicio": "2026-03-08",
        "hora_inicio": "02:30:00",
        "inicio_venta": "2026-03-08T07:00:00Z",
        "sectores": [SECTOR],
    }
    auth = bearer(token(OWNER, ["event_owner"]))

    async with cliente(app_con_reloj(fabrica_contenedor_api, reloj=lambda: ahora)) as c:
        creado = await c.post("/api/v1/owner/events", json=cuerpo, headers=auth)
        respuesta = await c.post(f"/api/v1/owner/events/{creado.json()['id']}/publish", headers=auth)

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "hora_inicio"


@pytest.mark.parametrize(
    "cuerpo",
    [
        {**CUERPO, "inicio_venta": "2026-11-01T00:00:00"},
        {**CUERPO, "nombre": "   "},
        {**CUERPO, "lugar": ""},
    ],
)
async def test_datos_invalidos_no_se_guardan(fabrica_contenedor_api, cuerpo):
    with fabrica_contenedor_api().engine.begin() as conn:
        total = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.post("/api/v1/owner/events", json=cuerpo, headers=bearer(token(OWNER, ["event_owner"])))

    assert respuesta.status_code == 422

    with fabrica_contenedor_api().engine.begin() as conn:
        assert conn.execute(select(func.count()).select_from(EventoRow)).scalar_one() == total


async def test_inyeccion_en_evento_id_responde_404_sin_tocar_la_tabla(fabrica_contenedor_api, eventos_gestion):
    with fabrica_contenedor_api().engine.begin() as conn:
        total_antes = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.get(
            "/api/v1/owner/events/x'; DROP TABLE evento; --",
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 404

    with fabrica_contenedor_api().engine.begin() as conn:
        total = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()
    assert total == total_antes


async def test_openapi_y_swagger_en_integracion(fabrica_contenedor_api):
    app = app_con_reloj(fabrica_contenedor_api)

    async with cliente(app) as c:
        spec = (await c.get("/openapi.json")).json()
        docs = await c.get("/docs")

    assert docs.status_code == 200
    assert {
        "/api/v1/owner/events",
        "/api/v1/owner/events/{evento_id}",
        "/api/v1/owner/events/{evento_id}/publish",
    } <= set(spec["paths"])
    esquema = spec["components"]["schemas"]["EventoGestionIn"]
    assert "sectores" in esquema["properties"]
    sector = spec["components"]["schemas"]["SectorGestionIn"]
    assert {"nombre", "es_numerado", "capacidad", "precio", "asientos_por_fila", "id"} <= set(sector["properties"])


# ---------------------------------------------------------------------------
# Seguridad y preservación: BOLA/IDOR, autorización, inmutabilidad e inyección.
# ---------------------------------------------------------------------------


def ids_de_sectores(engine, evento_id):
    with engine.connect() as conn:
        return list(
            conn.execute(select(SectorRow.id).where(SectorRow.evento_id == evento_id).order_by(SectorRow.id)).scalars()
        )


async def test_sector_ajeno_en_borrador_propio_da_422_y_no_muta(fabrica_contenedor_api, eventos_gestion):
    antes = ids_de_sectores(fabrica_contenedor_api().engine, ID_PROPIO)

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_PROPIO}",
            json={**CUERPO, "sectores": [{**SECTOR, "id": "s-int-2"}]},
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 422
    assert respuesta.json()["campo"] == "sectores"
    assert ids_de_sectores(fabrica_contenedor_api().engine, ID_PROPIO) == antes


async def test_admin_con_sectores_da_403_y_no_muta(fabrica_contenedor_api, eventos_gestion):
    antes = ids_de_sectores(fabrica_contenedor_api().engine, ID_AJENO)

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_AJENO}",
            json=CUERPO_CON_SECTORES,
            headers=bearer(token(ADMIN, ["admin"])),
        )

    assert respuesta.status_code == 403
    assert ids_de_sectores(fabrica_contenedor_api().engine, ID_AJENO) == antes


async def test_alta_con_layout_variable_persiste_y_genera_asientos(fabrica_contenedor_api):
    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        creado = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "sectores": [{**SECTOR, "asientos_por_fila": 5}]},
            headers=bearer(token(OWNER, ["event_owner"])),
        )
        detalle = await c.get(
            f"/api/v1/owner/events/{creado.json()['id']}",
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert creado.status_code == 201
    sector = detalle.json()["sectores"][0]
    assert sector["asientos_por_fila"] == 5
    assert sector["cantidad_filas"] == 5
    assert sector["cantidad_asientos"] == 25
    with fabrica_contenedor_api().engine.begin() as conn:
        filas = conn.execute(
            text("SELECT fila, numero FROM catalog.asiento WHERE sector_id = :id ORDER BY fila, numero"),
            {"id": sector["id"]},
        ).all()
    assert len(filas) == 25
    assert filas[0] == ("A", 1) and filas[-1] == ("E", 5)


async def test_evento_publicado_no_permite_cambiar_sectores(fabrica_contenedor_api, eventos_gestion):
    antes = ids_de_sectores(fabrica_contenedor_api().engine, ID_PUBLICADO)

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_PUBLICADO}",
            json=CUERPO_CON_SECTORES,
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "publicado"
    assert ids_de_sectores(fabrica_contenedor_api().engine, ID_PUBLICADO) == antes


@pytest.mark.parametrize(
    "sectores",
    [
        [{"id": "s-int-1", **SECTOR}, {"id": "s-int-1", **SECTOR}],
        [{"id": "s-inexistente", **SECTOR}],
    ],
)
async def test_ids_duplicados_o_inexistentes_dan_422_sin_mutar(fabrica_contenedor_api, eventos_gestion, sectores):
    antes = ids_de_sectores(fabrica_contenedor_api().engine, ID_PROPIO)

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_PROPIO}",
            json={**CUERPO, "sectores": sectores},
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 422
    assert respuesta.json()["campo"] == "sectores"
    assert ids_de_sectores(fabrica_contenedor_api().engine, ID_PROPIO) == antes


@pytest.mark.parametrize(
    "cambio",
    [
        {"nombre": "   "},
        {"nombre": "x" * 101},
        {"capacidad": 0},
        {"capacidad": -1},
        {"precio": "-1"},
        {"precio": "NaN"},
        {"precio": "Infinity"},
        {"asientos_por_fila": 0},
        {"id": "s-1'; DROP TABLE catalog.asiento; --"},
    ],
)
async def test_entrada_maliciosa_en_sector_da_422_y_no_crea_nada(fabrica_contenedor_api, cambio):
    with fabrica_contenedor_api().engine.begin() as conn:
        total_eventos = conn.execute(select(func.count()).select_from(EventoRow)).scalar_one()
        total_asientos = conn.execute(select(func.count()).select_from(SectorRow)).scalar_one()

    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.post(
            "/api/v1/owner/events",
            json={**CUERPO, "sectores": [{**SECTOR, **cambio}]},
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 422
    with fabrica_contenedor_api().engine.begin() as conn:
        assert conn.execute(select(func.count()).select_from(EventoRow)).scalar_one() == total_eventos
        assert conn.execute(select(func.count()).select_from(SectorRow)).scalar_one() == total_asientos


async def test_nombre_con_sql_se_guarda_como_texto_literal(fabrica_contenedor_api, eventos_gestion):
    nombre = "Platea'); DROP TABLE catalog.asiento; --"
    async with cliente(app_con_reloj(fabrica_contenedor_api)) as c:
        respuesta = await c.put(
            f"/api/v1/owner/events/{ID_PROPIO}",
            json={**CUERPO, "sectores": [{**SECTOR, "nombre": nombre}]},
            headers=bearer(token(OWNER, ["event_owner"])),
        )

    assert respuesta.status_code == 200
    assert respuesta.json()["sectores"][0]["nombre"] == nombre
    with fabrica_contenedor_api().engine.begin() as conn:
        guardado = conn.execute(select(SectorRow.nombre).where(SectorRow.evento_id == ID_PROPIO)).scalar_one()
        assert guardado == nombre
        assert conn.execute(text("SELECT to_regclass('catalog.asiento')")).scalar_one() is not None
