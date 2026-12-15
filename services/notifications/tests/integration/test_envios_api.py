"""`/api/v1/envios` con PostgreSQL y Redis reales; canales e identity simulados."""

import asyncio

import httpx
import pytest
from conftest import KEYPAIR
from fakes import DirectorioFake, canales_fake

from notifications.application import casos as uc
from notifications.container import Container
from notifications.domain.canales import Canal
from notifications.domain.puertos import FallaTransitoria
from notifications.infrastructure.cola import STREAM_COLA
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

LINK = "http://localhost:3001/completar-registro/token-super-secreto"
CUERPO = {
    "plantilla": "completar-registro",
    "canal": "email",
    "destinatario": {"user_id": "u-1", "email": "persona@x.com"},
    "parametros": {"link": LINK, "nombre": "Ana"},
}
SMS = {**CUERPO, "canal": "sms", "destinatario": {"telefono": "+5492215550101"}, "parametros": {"link": LINK}}


def servicio(roles=("notifications:send",), client_id="identity") -> dict:
    return {"Authorization": f"Bearer {issue_service_token(KEYPAIR, client_id, list(roles))}"}


def usuario(*roles) -> dict:
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-admin', roles=list(roles))}"}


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
        directorio=DirectorioFake({"u-1": "persona@x.com"}),
    )


@pytest.fixture
async def api(contenedor):
    transport = httpx.ASGITransport(app=create_app(contenedor, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def entregar(contenedor) -> int:
    return contenedor.caso(uc.EntregarPendientes)()


async def enviar(api, headers=None, clave="k-1", cuerpo=CUERPO):
    h = {**(headers if headers is not None else servicio()), **({"Idempotency-Key": clave} if clave else {})}
    return await api.post("/api/v1/envios", json=cuerpo, headers=h)


async def test_envio_directo_se_encola_y_avisa(api, contenedor, canales, redis_client):
    r = await enviar(api)
    assert r.status_code == 202, r.text
    body = r.json()
    assert set(body) == {"envio_id", "estado", "creada_en"} and body["estado"] == "pendiente"
    assert canales[Canal.EMAIL].enviados == []  # no espera la entrega
    [(_, campos)] = redis_client.xrange(STREAM_COLA)
    assert campos == {"envio_id": body["envio_id"]}
    assert entregar(contenedor) == 1
    [enviado] = canales[Canal.EMAIL].enviados
    assert enviado.destino == "persona@x.com" and LINK in enviado.mensaje.texto and "Ana" in enviado.mensaje.html


async def test_envio_por_sms(api, contenedor, canales):
    r = await enviar(api, cuerpo=SMS)
    assert r.status_code == 202, r.text
    entregar(contenedor)
    [enviado] = canales[Canal.SMS].enviados
    assert enviado.destino == "+5492215550101" and enviado.mensaje.texto.startswith("tiketeAR: ")
    detalle = (await api.get(f"/api/v1/envios/{r.json()['envio_id']}", headers=usuario("admin"))).json()
    assert (detalle["canal"], detalle["destino"], detalle["estado"]) == ("sms", "+5492215550101", "enviada")
    assert detalle["plantilla_version"] == 1 and detalle["user_id"] is None


async def test_secreto_cifrado_redactado_y_borrado(api, contenedor, db):
    envio_id = (await enviar(api)).json()["envio_id"]

    def volcado() -> str:
        with db.connect() as conn:
            filas = conn.exec_driver_sql("SELECT row_to_json(n) FROM notificacion n").all()
            filas += conn.exec_driver_sql("SELECT row_to_json(i) FROM idempotencia_envio i").all()
            cifrado = conn.exec_driver_sql("SELECT secretos_cifrados FROM notificacion").scalar()
        return str(filas), cifrado

    texto, cifrado = volcado()
    assert "token-super-secreto" not in texto and cifrado is not None  # pendiente: cifrado
    detalle = (await api.get(f"/api/v1/envios/{envio_id}", headers=usuario("admin"))).json()
    assert detalle["parametros"] == {"link": "[redactado]", "nombre": "Ana"}
    assert detalle["origen"] == "directo" and detalle["cliente"] == "identity"
    entregar(contenedor)
    texto, cifrado = volcado()
    assert "token-super-secreto" not in texto and cifrado is None  # enviada: borrado


@pytest.mark.parametrize(
    ("headers", "codigo"),
    [("sin_token", 401), ("usuario_admin", 403), ("servicio_sin_rol", 403)],
)
async def test_autorizacion(api, contenedor, headers, codigo):
    h = {
        "sin_token": {},
        "usuario_admin": usuario("admin"),
        "servicio_sin_rol": servicio(["payments:client"], "sales"),
    }[headers]
    assert (await enviar(api, headers=h)).status_code == codigo
    assert entregar(contenedor) == 0


async def test_falta_idempotency_key(api, contenedor):
    assert (await enviar(api, clave=None)).status_code == 400
    assert entregar(contenedor) == 0


@pytest.mark.parametrize(
    ("cuerpo", "loc"),
    [
        ({**CUERPO, "plantilla": "no-existe"}, ["body", "plantilla"]),
        (
            {**CUERPO, "plantilla": "cortesia-emitida", "canal": "sms", "destinatario": {"telefono": "+5492215550101"}},
            None,
        ),
        ({**CUERPO, "parametros": {}}, ["body", "parametros"]),
        ({**CUERPO, "destinatario": {"user_id": "u-1", "email": "no-es-un-email"}}, ["body", "destinatario", "email"]),
        ({**SMS, "destinatario": {"telefono": "221-555-0101"}}, ["body", "destinatario", "telefono"]),
        ({**SMS, "destinatario": {"email": "a@x.com"}}, ["body", "destinatario", "telefono"]),
        ({**CUERPO, "canal": "fax"}, None),
    ],
)
async def test_datos_invalidos(api, contenedor, cuerpo, loc):
    r = await enviar(api, cuerpo=cuerpo)
    assert r.status_code == 422, r.text
    if loc:
        assert loc in [e["loc"] for e in r.json()["detail"]]
    assert entregar(contenedor) == 0


async def test_reintento_con_la_misma_clave(api, contenedor, canales):
    primera = (await enviar(api)).json()
    segunda = await enviar(api)
    assert segunda.status_code == 202 and segunda.json() == primera
    entregar(contenedor)
    assert len(canales[Canal.EMAIL].enviados) == 1


async def test_misma_clave_otro_cuerpo(api):
    await enviar(api)
    otro = {**CUERPO, "destinatario": {"user_id": "u-2", "email": "otra@x.com"}}
    assert (await enviar(api, cuerpo=otro)).status_code == 409


async def test_la_clave_es_por_cliente(api, contenedor, canales):
    await enviar(api)
    assert (await enviar(api, headers=servicio(client_id="otro-servicio"))).status_code == 202
    entregar(contenedor)
    assert len(canales[Canal.EMAIL].enviados) == 2


async def test_canal_caido_responde_202_y_queda_pendiente(api, contenedor, canales):
    canales[Canal.EMAIL].siempre_falla = FallaTransitoria("smtp: ConnectionRefusedError")
    r = await enviar(api)
    assert r.status_code == 202
    entregar(contenedor)
    [pendiente] = (await api.get("/api/v1/envios?estado=pendiente", headers=usuario("admin"))).json()["items"]
    assert pendiente["intentos"] == 1 and "ConnectionRefusedError" in pendiente["ultimo_error"]


async def test_pedidos_simultaneos(api, contenedor, canales):
    respuestas = await asyncio.gather(enviar(api, clave="k-sim"), enviar(api, clave="k-sim"))
    assert {r.status_code for r in respuestas} == {202}
    assert respuestas[0].json()["envio_id"] == respuestas[1].json()["envio_id"]
    entregar(contenedor)
    assert len(canales[Canal.EMAIL].enviados) == 1


async def test_consulta_con_filtros_y_paginado(api, contenedor):
    for i in range(3):
        await enviar(api, clave=f"k-{i}", cuerpo={**CUERPO, "destinatario": {"user_id": f"u-{i}", "email": "a@x.com"}})
    await enviar(api, clave="k-sms", cuerpo=SMS)
    entregar(contenedor)
    admin = usuario("admin")
    pagina = (await api.get("/api/v1/envios?limite=2&canal=email", headers=admin)).json()
    assert [e["user_id"] for e in pagina["items"]] == ["u-2", "u-1"] and pagina["siguiente"]
    resto = (await api.get(f"/api/v1/envios?limite=2&canal=email&desde={pagina['siguiente']}", headers=admin)).json()
    assert [e["user_id"] for e in resto["items"]] == ["u-0"] and resto["siguiente"] is None
    filtrado = (await api.get("/api/v1/envios?user_id=u-1&estado=enviada", headers=admin)).json()
    assert [e["user_id"] for e in filtrado["items"]] == ["u-1"]
    sms = (await api.get("/api/v1/envios?canal=sms", headers=admin)).json()["items"]
    assert [e["destino"] for e in sms] == ["+5492215550101"]
    assert (await api.get("/api/v1/envios?estado=otro", headers=admin)).status_code == 422
    assert (await api.get("/api/v1/envios?canal=fax", headers=admin)).status_code == 422


async def test_consulta_requiere_admin(api):
    assert (await api.get("/api/v1/envios", headers=usuario("customer"))).status_code == 403
    assert (await api.get("/api/v1/envios")).status_code == 401
    assert (await api.get("/api/v1/envios", headers=servicio())).status_code == 403


async def test_envio_inexistente(api):
    assert (await api.get("/api/v1/envios/no-existe", headers=usuario("admin"))).status_code == 404


# --- plantillas de compra (etapa2-notifications-plantillas-compra) ---

CODIGO_VERIFICACION = "482913"
CODIGO_COMPRA = "K7QF-M2XP-9R"
LINK_COMPRA = f"http://localhost:3003/mi-compra?orden=o-1&codigo={CODIGO_COMPRA}"
VERIFICACION = {
    "plantilla": "verificacion-email",
    "canal": "email",
    "destinatario": {"email": "ana@example.com"},
    "parametros": {"codigo": CODIGO_VERIFICACION, "vigencia_minutos": 10, "nombre": "Ana"},
}
COMPRA = {
    "plantilla": "compra-confirmada",
    "canal": "email",
    "destinatario": {"email": "ana@example.com"},
    "parametros": {
        "evento_nombre": "Recital X",
        "inicio_evento": "sáb 21/12 21:00",
        "cantidad_entradas": 2,
        "entradas": [{"sector": "Platea", "asiento": "F12"}, {"sector": "Campo"}],
        "link": LINK_COMPRA,
        "codigo_compra": CODIGO_COMPRA,
    },
}
COMPRA_SMS = {**COMPRA, "canal": "sms", "destinatario": {"telefono": "+5492215550101"}}


def _volcado(db) -> str:
    with db.connect() as conn:
        filas = conn.exec_driver_sql("SELECT row_to_json(n) FROM notificacion n").all()
        filas += conn.exec_driver_sql("SELECT row_to_json(i) FROM idempotencia_envio i").all()
    return str(filas)


async def test_verificacion_email_se_entrega_y_no_guarda_el_codigo(api, contenedor, canales, db):
    r = await enviar(api, servicio(client_id="sales"), clave="v-1", cuerpo=VERIFICACION)
    assert r.status_code == 202, r.text
    assert CODIGO_VERIFICACION not in _volcado(db)
    detalle = (await api.get(f"/api/v1/envios/{r.json()['envio_id']}", headers=usuario("admin"))).json()
    assert detalle["parametros"]["codigo"] == "[redactado]"
    assert entregar(contenedor) == 1
    [enviado] = canales[Canal.EMAIL].enviados
    assert enviado.destino == "ana@example.com" and CODIGO_VERIFICACION in enviado.mensaje.texto
    assert "10 minutos" in enviado.mensaje.html
    assert CODIGO_VERIFICACION not in _volcado(db)


async def test_compra_confirmada_por_email_y_sms(api, contenedor, canales, db):
    r_email = await enviar(api, servicio(client_id="sales"), clave="o-1-email", cuerpo=COMPRA)
    r_sms = await enviar(api, servicio(client_id="sales"), clave="o-1-sms", cuerpo=COMPRA_SMS)
    assert (r_email.status_code, r_sms.status_code) == (202, 202), r_email.text + r_sms.text
    texto = _volcado(db)
    assert CODIGO_COMPRA not in texto and "mi-compra" not in texto
    detalle = (await api.get(f"/api/v1/envios/{r_email.json()['envio_id']}", headers=usuario("admin"))).json()
    assert detalle["parametros"]["link"] == "[redactado]" and detalle["parametros"]["codigo_compra"] == "[redactado]"
    assert entregar(contenedor) == 2
    [mail] = canales[Canal.EMAIL].enviados
    assert "Recital X" in mail.mensaje.asunto and CODIGO_COMPRA in mail.mensaje.html and "Platea" in mail.mensaje.html
    [sms] = canales[Canal.SMS].enviados
    assert sms.mensaje.texto.startswith("tiketeAR: ") and CODIGO_COMPRA in sms.mensaje.texto
    assert LINK_COMPRA in sms.mensaje.texto


@pytest.mark.parametrize(
    ("cuerpo", "falta"),
    [
        ({**VERIFICACION, "parametros": {"vigencia_minutos": 10}}, "codigo"),
        ({**COMPRA, "parametros": {k: v for k, v in COMPRA["parametros"].items() if k != "link"}}, "link"),
    ],
)
async def test_plantillas_de_compra_sin_un_parametro_requerido(api, contenedor, canales, cuerpo, falta):
    r = await enviar(api, servicio(client_id="sales"), clave="falta-1", cuerpo=cuerpo)
    assert r.status_code == 422 and falta in r.text
    assert entregar(contenedor) == 0


async def test_verificacion_email_por_sms_se_rechaza(api, contenedor):
    sms = {**VERIFICACION, "canal": "sms", "destinatario": {"telefono": "+5492215550101"}}
    r = await enviar(api, servicio(client_id="sales"), clave="v-sms", cuerpo=sms)
    assert r.status_code == 422 and "sms" in r.text
    assert entregar(contenedor) == 0


async def test_compra_confirmada_reintento_con_la_misma_clave(api, contenedor, canales):
    primero = await enviar(api, servicio(client_id="sales"), clave="o-2-email", cuerpo=COMPRA)
    segundo = await enviar(api, servicio(client_id="sales"), clave="o-2-email", cuerpo=COMPRA)
    assert primero.status_code == segundo.status_code == 202
    assert primero.json()["envio_id"] == segundo.json()["envio_id"]
    assert entregar(contenedor) == 1 and len(canales[Canal.EMAIL].enviados) == 1
