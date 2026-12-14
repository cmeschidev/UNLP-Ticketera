"""`/api/v1/plantillas` con PostgreSQL real: CRUD, versión, protección del sistema, vista previa y uso."""

import httpx
import pytest
from conftest import KEYPAIR
from fakes import DirectorioFake, canales_fake

from notifications.application import casos as uc
from notifications.container import Container
from notifications.domain.canales import Canal
from notifications.domain.plantillas import PLANTILLAS_SISTEMA
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

ADMIN = {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-admin', roles=['admin'])}"}
SERVICIO = {"Authorization": f"Bearer {issue_service_token(KEYPAIR, 'identity', ['notifications:send'])}"}
NUEVA = {
    "nombre": "recordatorio-evento",
    "descripcion": "Recordatorio del día anterior",
    "variables": [{"nombre": "evento"}, {"nombre": "entradas", "requerida": False}],
    "variantes": {
        "email": {
            "asunto": "Mañana es {{ evento }}",
            "html": "<p>{{ evento }}</p><ul>{% for e in entradas %}<li>{{ e.sector }}</li>{% endfor %}</ul>",
            "texto": "Mañana es {{ evento }}",
        },
        "sms": {"texto": "Mañana es {{ evento }}"},
    },
}


@pytest.fixture
def canales():
    return canales_fake()


@pytest.fixture
def contenedor(db, database_url, redis_url, redis_client, canales):
    return Container(
        NotificationsSettings(database_url=database_url, redis_url=redis_url),
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        canales=canales,
        directorio=DirectorioFake(),
    )


@pytest.fixture
async def api(contenedor):
    transport = httpx.ASGITransport(app=create_app(contenedor, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def cambio(p: dict, **campos) -> dict:
    return {
        "version": p["version"],
        "descripcion": p["descripcion"],
        "variables": p["variables"],
        "variantes": p["variantes"],
        "activa": p["activa"],
        **campos,
    }


async def test_listar_y_ver_las_del_sistema(api):
    items = (await api.get("/api/v1/plantillas", headers=ADMIN)).json()["items"]
    assert [(p["nombre"], p["canales"], p["sistema"]) for p in items] == sorted(
        (p.nombre, [c.value for c in p.canales], True) for p in PLANTILLAS_SISTEMA
    )
    sms = (await api.get("/api/v1/plantillas?canal=sms", headers=ADMIN)).json()["items"]
    assert [p["nombre"] for p in sms] == ["completar-registro", "compra-confirmada"]
    p = (await api.get("/api/v1/plantillas/completar-registro", headers=ADMIN)).json()
    assert p["variables"][0] == {
        "nombre": "link",
        "requerida": True,
        "secreta": True,
        "descripcion": p["variables"][0]["descripcion"],
    }
    assert "{{ link }}" in p["variantes"]["sms"]["texto"] and p["version"] == 1
    assert (await api.get("/api/v1/plantillas/no-existe", headers=ADMIN)).status_code == 404


async def test_crear_y_usar_en_un_envio(api, contenedor, canales):
    r = await api.post("/api/v1/plantillas", json=NUEVA, headers=ADMIN)
    assert r.status_code == 201, r.text
    assert r.json()["version"] == 1 and r.json()["actualizada_por"] == "u-admin" and not r.json()["sistema"]
    assert (await api.post("/api/v1/plantillas", json=NUEVA, headers=ADMIN)).status_code == 409
    pedido = {
        "plantilla": "recordatorio-evento",
        "canal": "email",
        "destinatario": {"email": "a@x.com"},
        "parametros": {"evento": "Recital X", "entradas": [{"sector": "Pista"}, {"sector": "VIP"}]},
    }
    r = await api.post("/api/v1/envios", json=pedido, headers={**SERVICIO, "Idempotency-Key": "k-1"})
    assert r.status_code == 202, r.text
    contenedor.caso(uc.EntregarPendientes)()
    [enviado] = canales[Canal.EMAIL].enviados
    assert enviado.mensaje.html.count("<li>") == 2 and enviado.mensaje.asunto == "Mañana es Recital X"


@pytest.mark.parametrize(
    ("cuerpo", "loc"),
    [
        ({**NUEVA, "nombre": "Con Espacios"}, ["body", "nombre"]),
        ({**NUEVA, "variantes": {}}, ["body", "variantes"]),
        ({**NUEVA, "variantes": {"sms": {"texto": "{{ apellido }}"}}}, ["body", "variantes", "sms", "texto"]),
        ({**NUEVA, "variantes": {"sms": {"texto": "{% if evento %}"}}}, ["body", "variantes", "sms", "texto"]),
        ({**NUEVA, "variantes": {"sms": {"texto": "{{ evento.__class__ }}"}}}, ["body", "variantes", "sms", "texto"]),
    ],
)
async def test_crear_invalida_nombra_el_campo(api, cuerpo, loc):
    r = await api.post("/api/v1/plantillas", json=cuerpo, headers=ADMIN)
    assert r.status_code == 422, r.text
    assert loc in [e["loc"] for e in r.json()["detail"]]


async def test_modificar_con_version(api):
    p = (await api.post("/api/v1/plantillas", json=NUEVA, headers=ADMIN)).json()
    r = await api.put("/api/v1/plantillas/recordatorio-evento", json=cambio(p, descripcion="nueva"), headers=ADMIN)
    assert r.status_code == 200 and r.json()["version"] == 2 and r.json()["descripcion"] == "nueva"
    viejo = await api.put("/api/v1/plantillas/recordatorio-evento", json=cambio(p, descripcion="otra"), headers=ADMIN)
    assert viejo.status_code == 409 and "cambió" in viejo.json()["detail"]
    assert (await api.put("/api/v1/plantillas/no-existe", json=cambio(p), headers=ADMIN)).status_code == 404


async def test_proteccion_de_las_del_sistema(api):
    p = (await api.get("/api/v1/plantillas/cortesia-emitida", headers=ADMIN)).json()
    sin_email = cambio(p, variantes={"sms": {"texto": "{{ evento_nombre }}"}})
    r = await api.put("/api/v1/plantillas/cortesia-emitida", json=sin_email, headers=ADMIN)
    assert r.status_code == 409 and "variante email" in r.json()["detail"]
    r = await api.delete("/api/v1/plantillas/completar-registro", headers=ADMIN)
    assert r.status_code == 409 and "del sistema" in r.json()["detail"]
    nuevo_asunto = {**p["variantes"], "email": {**p["variantes"]["email"], "asunto": "¡Regalo! {{ evento_nombre }}"}}
    r = await api.put("/api/v1/plantillas/cortesia-emitida", json=cambio(p, variantes=nuevo_asunto), headers=ADMIN)
    assert r.status_code == 200 and r.json()["version"] == 2


async def test_desactivar_y_reactivar(api):
    await api.post("/api/v1/plantillas", json=NUEVA, headers=ADMIN)
    assert (await api.delete("/api/v1/plantillas/recordatorio-evento", headers=ADMIN)).status_code == 204
    pedido = {
        "plantilla": "recordatorio-evento",
        "canal": "sms",
        "destinatario": {"telefono": "+5492215550101"},
        "parametros": {"evento": "X"},
    }
    r = await api.post("/api/v1/envios", json=pedido, headers={**SERVICIO, "Idempotency-Key": "k-1"})
    assert r.status_code == 422 and "inactiva" in r.text
    p = (await api.get("/api/v1/plantillas/recordatorio-evento", headers=ADMIN)).json()
    assert not p["activa"] and p["version"] == 2
    r = await api.put("/api/v1/plantillas/recordatorio-evento", json=cambio(p, activa=True), headers=ADMIN)
    assert r.status_code == 200 and r.json()["activa"]
    assert (await api.delete("/api/v1/plantillas/no-existe", headers=ADMIN)).status_code == 404


async def test_vista_previa(api):
    r = await api.post(
        "/api/v1/plantillas/cortesia-emitida/vista-previa",
        json={
            "canal": "email",
            "parametros": {"evento_nombre": "Recital X", "inicio_evento": "1/12", "link_registro": "http://x"},
        },
        headers=ADMIN,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["asunto"] == "Tenés una entrada de cortesía para Recital X"
    assert 'src="data:image/png;base64,' in body["html"] and "cid:" not in body["html"]
    r = await api.post(
        "/api/v1/plantillas/completar-registro/vista-previa",
        json={"canal": "sms", "parametros": {"link": "http://x"}},
        headers=ADMIN,
    )
    assert r.json() == {
        "canal": "sms",
        "asunto": None,
        "html": None,
        "texto": "tiketeAR: Completá tu registro con este link de un solo uso: http://x",
    }
    r = await api.post(
        "/api/v1/plantillas/completar-registro/vista-previa", json={"canal": "email", "parametros": {}}, headers=ADMIN
    )
    assert r.status_code == 422 and ["body", "parametros"] in [e["loc"] for e in r.json()["detail"]]
    r = await api.post("/api/v1/plantillas/no-existe/vista-previa", json={"canal": "sms"}, headers=ADMIN)
    assert r.status_code == 404


@pytest.mark.parametrize(
    ("headers", "codigo"),
    [
        ({}, 401),
        ({"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u', roles=['customer'])}"}, 403),
        (SERVICIO, 403),
    ],
)
async def test_solo_admin(api, headers, codigo):
    assert (await api.get("/api/v1/plantillas", headers=headers)).status_code == codigo
    assert (await api.post("/api/v1/plantillas", json=NUEVA, headers=headers)).status_code == codigo
    assert (await api.delete("/api/v1/plantillas/cortesia-emitida", headers=headers)).status_code == codigo


async def test_un_aviso_del_sistema_se_desactiva_y_reactiva(api):
    r = await api.delete("/api/v1/plantillas/bienvenida", headers=ADMIN)
    assert r.status_code == 204
    p = (await api.get("/api/v1/plantillas/bienvenida", headers=ADMIN)).json()
    assert p["activa"] is False and p["sistema"] is True
    r = await api.put("/api/v1/plantillas/bienvenida", json=cambio(p, activa=True), headers=ADMIN)
    assert r.status_code == 200 and r.json()["activa"] is True
    r = await api.delete("/api/v1/plantillas/recuperar-contrasena", headers=ADMIN)
    assert r.status_code == 409 and "la piden otros servicios" in r.json()["detail"]
