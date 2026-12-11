"""6.1-6.3 de etapa1-payments-core: la API real servida por HTTP, con gateways simulados,
webhooks y adaptadores reales."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import KEYPAIR
from sqlalchemy import func, select

from payments.application import casos as uc
from payments.fake_gateways import webhooks as webhooks_module
from payments.fake_gateways.protocolo import armar_webhook
from payments.infrastructure.models import IntentoPagoRow, OutboxRow
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

INTENTOS = "/api/v1/intentos-de-pago"
FIN = (datetime.now(UTC) + timedelta(days=10)).replace(microsecond=0)


def cuerpo(orden_id="orden-123", monto="15000.00", **kw) -> dict:
    return {
        "orden_id": orden_id,
        "cliente_id": "c-42",
        "monto": monto,
        "moneda": "ARS",
        "evento_id": "7",
        "owner_id": "o-42",
        "evento_nombre": "Recital X",
        "fin_evento": FIN.isoformat(),
        "descripcion": "2 entradas",
        "return_url": "http://localhost:3003/compra/orden-123",
        **kw,
    }


def servicio(roles=("payments:client",)) -> dict:
    return {"Authorization": f"Bearer {issue_service_token(KEYPAIR, 'sales', list(roles))}"}


def usuario(*roles, sub="u-1") -> dict:
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub=sub, roles=list(roles))}"}


@pytest.fixture
async def api(servidor):
    base, _ = servidor
    async with httpx.AsyncClient(base_url=base, timeout=10) as client:
        yield client


@pytest.fixture
def c(servidor):
    return servidor[1]


async def crear(api, clave="k1", **kw):
    return await api.post(INTENTOS, json=cuerpo(**kw), headers={**servicio(), "Idempotency-Key": clave})


def count(engine, model, *where) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(model).where(*where)).scalar_one()


async def esperar(condicion, segundos=5.0):
    for _ in range(int(segundos / 0.05)):
        if await asyncio.to_thread(condicion):
            return True
        await asyncio.sleep(0.05)
    return False


# --- 6.1: intentos ---------------------------------------------------------------------------------


async def test_crear_y_consultar(api):
    creado = await crear(api)

    assert creado.status_code == 201
    body = creado.json()
    assert body["estado"] == "pendiente" and body["checkout_url"].endswith(f"/checkout/{body['intento_id']}")
    consulta = await api.get(f"{INTENTOS}/{body['intento_id']}", headers=servicio())
    assert consulta.status_code == 200 and consulta.json()["orden_id"] == "orden-123"
    assert (await api.get(f"{INTENTOS}/no-existe", headers=servicio())).status_code == 404


@pytest.mark.parametrize(
    ("headers", "codigo"),
    [("anonimo", 401), ("usuario", 403), ("servicio_sin_rol", 403), ("sin_clave", 400)],
)
async def test_autenticacion_y_clave(api, headers, codigo):
    h = {
        "anonimo": {"Idempotency-Key": "k1"},
        "usuario": {**usuario("admin"), "Idempotency-Key": "k1"},
        "servicio_sin_rol": {**servicio(("catalog:reader",)), "Idempotency-Key": "k1"},
        "sin_clave": servicio(),
    }[headers]

    assert (await api.post(INTENTOS, json=cuerpo(), headers=h)).status_code == codigo


async def test_idempotencia_y_conflictos(api, c):
    primero = await crear(api)
    repetido = await crear(api)
    otro_cuerpo = await crear(api, monto="9000.00")
    otra_clave = await crear(api, clave="k2")

    assert repetido.status_code == 201 and repetido.json() == primero.json()
    assert otro_cuerpo.status_code == 409 and otra_clave.status_code == 409
    assert count(c.engine, IntentoPagoRow) == 1


@pytest.mark.parametrize(
    "cambio",
    [
        {"monto": "0"},
        {"monto": "1.005"},
        {"moneda": "USD"},
        {"return_url": "https://evil.example/ok"},
        {"fin_evento": "2026-12-01T23:00:00"},
    ],
)
async def test_datos_invalidos(api, c, cambio):
    response = await api.post(INTENTOS, json=cuerpo(**cambio), headers={**servicio(), "Idempotency-Key": "k1"})

    assert response.status_code == 422 and count(c.engine, IntentoPagoRow) == 0


async def test_cinco_pedidos_simultaneos_con_la_misma_clave(api, c):
    responses = await asyncio.gather(*(crear(api) for _ in range(5)))

    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["intento_id"] for r in responses}) == 1
    assert count(c.engine, IntentoPagoRow) == 1


# --- etapa2-payments-checkout-invitado: intento de un comprador invitado ---------------------------

INVITADO = "invitado:orden-123"


def _volcado(engine) -> str:
    with engine.connect() as conn:
        filas = []
        for tabla in ("intento_pago", "idempotencia", "bitacora_intento", "outbox"):
            filas += conn.exec_driver_sql(f"SELECT row_to_json(t) FROM {tabla} t").all()
    return str(filas)


async def test_intento_de_invitado_con_token(api, c):
    r = await crear(api, clave="inv-1", cliente_id=INVITADO)

    assert r.status_code == 201, r.text
    intento_id = r.json()["intento_id"]
    url = r.json()["checkout_url"]
    assert url.startswith(f"http://localhost:3004/checkout/{intento_id}?token=")
    token = url.split("?token=", 1)[1]
    assert len(token) == 32

    consulta = await api.get(f"{INTENTOS}/{intento_id}", headers=servicio())
    assert consulta.json()["checkout_url"] == url
    assert token not in _volcado(c.engine)


async def test_intento_de_usuario_sin_token(api):
    r = await crear(api, clave="usr-1")
    assert r.status_code == 201 and "token" not in r.json()["checkout_url"]


async def test_invitado_sin_orden_es_422(api, c):
    r = await crear(api, clave="inv-vacio", cliente_id="invitado:")

    assert r.status_code == 422 and "cliente_id" in r.text
    assert count(c.engine, IntentoPagoRow) == 0


async def test_cinco_pedidos_simultaneos_de_un_invitado(api, c):
    responses = await asyncio.gather(*(crear(api, clave="inv-5", cliente_id=INVITADO) for _ in range(5)))

    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["intento_id"] for r in responses}) == 1
    assert len({r.json()["checkout_url"] for r in responses}) == 1
    assert count(c.engine, IntentoPagoRow) == 1
    assert "token=" not in _volcado(c.engine)


# --- 6.2: webhooks ---------------------------------------------------------------------------------


async def intento_con_cobro(api, c, gateway="mercadopago", **kw) -> tuple[str, str]:
    intento_id = (await crear(api, **kw)).json()["intento_id"]
    await asyncio.to_thread(c.caso(uc.IniciarCobro), intento_id, gateway, "c-42")

    def referencia() -> str:
        with c.deps.uow() as uow:
            return uow.intentos.por_id(intento_id).cobro_activo.referencia

    return intento_id, await asyncio.to_thread(referencia)


def estado(c, intento_id) -> str:
    return c.caso(uc.ConsultarIntento)(intento_id)["estado"]


async def test_flujo_completo_por_webhook(api, c):
    intento_id, ref = await intento_con_cobro(api, c)

    await api.post(f"/fake-gw/mercadopago/api/cobros/{ref}/resolver-automatico")

    assert await esperar(lambda: estado(c, intento_id) == "aprobado")
    assert count(c.engine, OutboxRow, OutboxRow.event_type == "payments.pago.aprobado") == 1


async def test_webhook_con_firma_invalida(api, c):
    intento_id, ref = await intento_con_cobro(api, c)
    cuerpo_wh, headers = armar_webhook("mercadopago", ref, "aprobado", "otro-secreto-123456")

    response = await api.post("/api/v1/webhooks/mercadopago", content=cuerpo_wh, headers=headers)

    assert response.status_code == 401 and estado(c, intento_id) == "en_gateway"


async def test_webhook_de_gateway_desconocido(api):
    assert (await api.post("/api/v1/webhooks/otro", content=b"{}")).status_code == 404


async def test_webhook_repetido_y_simultaneos(api, c):
    intento_id, ref = await intento_con_cobro(api, c, gateway="modo")
    await asyncio.to_thread(c.fake_gateways.resolver, "modo", ref, "aprobar")
    secreto = c.settings.webhook_secrets["modo"]

    def enviar():
        cuerpo_wh, headers = armar_webhook("modo", ref, "aprobado", secreto)
        return api.post("/api/v1/webhooks/modo", content=cuerpo_wh, headers=headers)

    responses = await asyncio.gather(*(enviar() for _ in range(3)))
    repetido = await enviar()

    assert {r.status_code for r in responses} | {repetido.status_code} == {200}
    assert sorted(r.json()["resultado"] for r in responses).count("aprobado") == 1
    assert repetido.json()["resultado"] == "sin_cambios"
    assert estado(c, intento_id) == "aprobado"
    assert count(c.engine, OutboxRow, OutboxRow.event_type == "payments.pago.aprobado") == 1


async def test_webhook_de_cobro_desconocido(api, c):
    cuerpo_wh, headers = armar_webhook("modo", "fmo_no_existe", "aprobado", c.settings.webhook_secrets["modo"])

    response = await api.post("/api/v1/webhooks/modo", content=cuerpo_wh, headers=headers)

    assert response.status_code == 200 and response.json() == {"resultado": "desconocido"}


# --- 6.3: retenciones, liquidaciones y saldo ---------------------------------------------------------


async def aprobado(api, c, orden_id="orden-123", clave="k1"):
    intento_id, ref = await intento_con_cobro(api, c, orden_id=orden_id, clave=clave)
    await asyncio.to_thread(c.fake_gateways.resolver, "mercadopago", ref, "aprobar")
    cuerpo_wh, headers = armar_webhook("mercadopago", ref, "aprobado", c.settings.webhook_secrets["mercadopago"])
    assert (await api.post("/api/v1/webhooks/mercadopago", content=cuerpo_wh, headers=headers)).json()[
        "resultado"
    ] == "aprobado"
    return intento_id


async def test_retenciones_por_api(api, c):
    await aprobado(api, c)
    admin = usuario("admin")

    [r] = (await api.get("/api/v1/retenciones", headers=admin)).json()
    assert r["evento_id"] == "7" and r["estado"] == "retenida" and r["monto_retenido"] == "13500.00"

    assert (await api.post("/api/v1/retenciones/7/bloqueo", headers=admin)).json()["estado"] == "bloqueada"
    assert (await api.delete("/api/v1/retenciones/7/bloqueo", headers=admin)).json()["estado"] == "retenida"
    nueva = (FIN + timedelta(days=14)).isoformat()
    cambio = await api.patch("/api/v1/retenciones/7", json={"fin_evento": nueva}, headers=admin)
    assert datetime.fromisoformat(cambio.json()["libera_en"]) == FIN + timedelta(days=21)

    assert (await api.post("/api/v1/retenciones/7/bloqueo", headers=usuario("event_owner"))).status_code == 403
    assert (await api.post("/api/v1/retenciones/99/bloqueo", headers=admin)).status_code == 404

    await asyncio.to_thread(c.caso(uc.AdministrarRetencion).forzar_liberacion, "7")
    await asyncio.to_thread(c.caso(uc.LiberarFondos))
    assert (await api.post("/api/v1/retenciones/7/bloqueo", headers=admin)).status_code == 409


async def test_liquidaciones_simultaneas_liquidan_una_vez(api, c):
    await aprobado(api, c)
    await asyncio.to_thread(c.caso(uc.AdministrarRetencion).forzar_liberacion, "7")
    await asyncio.to_thread(c.caso(uc.LiberarFondos))
    admin = usuario("admin")

    responses = await asyncio.gather(
        *(api.post("/api/v1/liquidaciones", headers={**admin, "Idempotency-Key": f"l{i}"}) for i in range(2))
    )

    assert {r.status_code for r in responses} == {200}
    assert sorted(len(r.json()) for r in responses) == [0, 1]
    [liq] = (await api.get("/api/v1/liquidaciones", headers=admin)).json()
    assert liq["monto"] == "13500.00" and liq["owner_id"] == "o-42"
    assert (await api.post("/api/v1/liquidaciones", headers=admin)).status_code == 400
    assert (await api.get("/api/v1/liquidaciones", headers=usuario("customer"))).status_code == 403


async def test_saldo_del_owner(api, c):
    await aprobado(api, c)

    saldo = await api.get("/api/v1/owners/me/saldo", headers=usuario("event_owner", sub="o-42"))

    assert saldo.status_code == 200
    body = saldo.json()
    assert (body["retenido"], body["disponible"], body["liquidado"]) == ("13500.00", "0.00", "0.00")
    assert [e["evento_id"] for e in body["eventos"]] == ["7"]
    assert (await api.get("/api/v1/owners/me/saldo", headers=usuario("customer"))).status_code == 403
    assert (await api.get("/api/v1/owners/me/saldo", headers=usuario("event_owner", sub="otro"))).json()[
        "eventos"
    ] == []


async def test_relay_publica_lo_aprobado(api, c, redis_client):
    from payments.infrastructure.outbox import OutboxRelay

    await aprobado(api, c)
    await asyncio.to_thread(OutboxRelay(c.engine, redis_client).publicar_pendientes)

    [(_, campos)] = redis_client.xrange("payments.pago")
    data = json.loads(campos["data"])
    assert (
        campos["event_type"] == "payments.pago.aprobado"
        and data["orden_id"] == "orden-123"
        and data["monto"] == "15000.00"
    )
    await asyncio.gather(*list(webhooks_module._pendientes))
