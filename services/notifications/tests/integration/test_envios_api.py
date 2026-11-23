"""`/api/v1/envios` con PostgreSQL y Redis reales, canal de email e identity simulados."""

import asyncio

import httpx
import pytest
from conftest import KEYPAIR
from fakes import CanalFake, DirectorioFake

from notifications.container import Container
from notifications.domain.puertos import FallaTransitoria
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

LINK = "http://localhost:3001/completar-registro/token-super-secreto"
CUERPO = {
    "plantilla": "completar-registro",
    "destinatario": {"user_id": "u-1", "email": "persona@x.com"},
    "parametros": {"link": LINK, "nombre": "Ana"},
}


def servicio(roles=("notifications:send",), client_id="identity") -> dict:
    return {"Authorization": f"Bearer {issue_service_token(KEYPAIR, client_id, list(roles))}"}


def usuario(*roles) -> dict:
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-admin', roles=list(roles))}"}


@pytest.fixture
def canal():
    return CanalFake()


@pytest.fixture
async def api(db, database_url, redis_url, canal):
    c = Container(
        NotificationsSettings(database_url=database_url, redis_url=redis_url),
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        canal=canal,
        directorio=DirectorioFake({"u-1": "persona@x.com"}),
    )
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def enviar(api, headers=None, clave="k-1", cuerpo=CUERPO):
    h = {**(headers if headers is not None else servicio()), **({"Idempotency-Key": clave} if clave else {})}
    return await api.post("/api/v1/envios", json=cuerpo, headers=h)


async def test_envio_directo(api, canal):
    r = await enviar(api)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["estado"] == "enviada" and body["plantilla"] == "completar-registro" and body["user_id"] == "u-1"
    [enviado] = canal.enviados
    assert enviado.destinatario == "persona@x.com" and LINK in enviado.mail.texto


async def test_link_redactado_en_el_registro(api, db):
    envio_id = (await enviar(api)).json()["envio_id"]
    detalle = (await api.get(f"/api/v1/envios/{envio_id}", headers=usuario("admin"))).json()
    assert detalle["parametros"] == {"link": "[redactado]", "nombre": "Ana"}
    assert detalle["origen"] == "directo" and detalle["cliente"] == "identity"
    with db.connect() as conn:
        volcado = str(conn.exec_driver_sql("SELECT row_to_json(n) FROM notificacion n").all())
        volcado += str(conn.exec_driver_sql("SELECT row_to_json(i) FROM idempotencia_envio i").all())
    assert "token-super-secreto" not in volcado


@pytest.mark.parametrize(
    ("headers", "codigo"),
    [
        ("sin_token", 401),
        ("usuario_admin", 403),
        ("servicio_sin_rol", 403),
    ],
)
async def test_autorizacion(api, canal, headers, codigo):
    h = {
        "sin_token": {},
        "usuario_admin": usuario("admin"),
        "servicio_sin_rol": servicio(["payments:client"], "sales"),
    }[headers]
    assert (await enviar(api, headers=h)).status_code == codigo
    assert canal.enviados == []


async def test_falta_idempotency_key(api, canal):
    assert (await enviar(api, clave=None)).status_code == 400
    assert canal.enviados == []


@pytest.mark.parametrize(
    "cuerpo",
    [
        {**CUERPO, "plantilla": "cortesia-emitida"},
        {**CUERPO, "parametros": {}},
        {**CUERPO, "destinatario": {"user_id": "u-1", "email": "no-es-un-email"}},
    ],
)
async def test_datos_invalidos(api, canal, cuerpo):
    assert (await enviar(api, cuerpo=cuerpo)).status_code == 422
    assert canal.enviados == []


async def test_reintento_con_la_misma_clave(api, canal):
    primera = (await enviar(api)).json()
    segunda = await enviar(api)
    assert segunda.status_code == 201 and segunda.json() == primera
    assert len(canal.enviados) == 1


async def test_misma_clave_otro_cuerpo(api):
    await enviar(api)
    otro = {**CUERPO, "destinatario": {"user_id": "u-2", "email": "otra@x.com"}}
    assert (await enviar(api, cuerpo=otro)).status_code == 409


async def test_la_clave_es_por_cliente(api, canal):
    await enviar(api)
    otro_cliente = servicio(client_id="otro-servicio")
    assert (await enviar(api, headers=otro_cliente)).status_code == 201
    assert len(canal.enviados) == 2


async def test_servidor_de_mail_caido_es_503(api, canal):
    canal.siempre_falla = FallaTransitoria("smtp: ConnectionRefusedError")
    r = await enviar(api)
    assert r.status_code == 503
    fallidas = (await api.get("/api/v1/envios?estado=fallida", headers=usuario("admin"))).json()["items"]
    assert len(fallidas) == 1 and "ConnectionRefusedError" in fallidas[0]["ultimo_error"]


async def test_pedidos_simultaneos(api, canal):
    respuestas = await asyncio.gather(enviar(api, clave="k-sim"), enviar(api, clave="k-sim"))
    assert {r.status_code for r in respuestas} == {201}
    assert respuestas[0].json()["envio_id"] == respuestas[1].json()["envio_id"]
    assert len(canal.enviados) == 1


async def test_consulta_con_filtros_y_paginado(api):
    for i in range(3):
        await enviar(api, clave=f"k-{i}", cuerpo={**CUERPO, "destinatario": {"user_id": f"u-{i}", "email": "a@x.com"}})
    admin = usuario("admin")
    pagina = (await api.get("/api/v1/envios?limite=2", headers=admin)).json()
    assert [e["user_id"] for e in pagina["items"]] == ["u-2", "u-1"] and pagina["siguiente"]
    resto = (await api.get(f"/api/v1/envios?limite=2&desde={pagina['siguiente']}", headers=admin)).json()
    assert [e["user_id"] for e in resto["items"]] == ["u-0"] and resto["siguiente"] is None
    filtrado = (await api.get("/api/v1/envios?user_id=u-1&estado=enviada", headers=admin)).json()
    assert [e["user_id"] for e in filtrado["items"]] == ["u-1"]
    assert (await api.get("/api/v1/envios?estado=otro", headers=admin)).status_code == 422


async def test_consulta_requiere_admin(api):
    assert (await api.get("/api/v1/envios", headers=usuario("customer"))).status_code == 403
    assert (await api.get("/api/v1/envios")).status_code == 401
    assert (await api.get("/api/v1/envios", headers=servicio())).status_code == 403


async def test_envio_inexistente(api):
    assert (await api.get("/api/v1/envios/no-existe", headers=usuario("admin"))).status_code == 404
