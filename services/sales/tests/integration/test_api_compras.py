"""API de checkout, órdenes y tickets contra PostgreSQL real y un payments falso (tareas 7.1 y 7.2)."""

import itertools
import uuid

import pytest
from conftest import KEYPAIR, borrar_evento, sembrar_evento
from sqlalchemy import text
from test_compras_concurrencia import PagosFalsos

from sales.domain.errores import PagosNoDisponible, PagosRechazo
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(99_000))  # ids de catalog: texto
U1, U2 = str(uuid.uuid4()), str(uuid.uuid4())


def headers(sub=U1, roles=("customer",), clave: str | None = "nueva") -> dict:
    h = {"Authorization": f"Bearer {issue_token(KEYPAIR, sub=sub, roles=list(roles))}"}
    if clave == "nueva":
        h["Idempotency-Key"] = str(uuid.uuid4())
    elif clave is not None:
        h["Idempotency-Key"] = clave
    return h


def servicio(roles=("customer", "admin")) -> dict:
    return {
        "Authorization": f"Bearer {issue_service_token(KEYPAIR, 'catalog', roles=list(roles))}",
        "Idempotency-Key": str(uuid.uuid4()),
    }


class PagosQueFallan(PagosFalsos):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def crear_intento(self, pedido, clave):
        raise self.error


@pytest.fixture
def pagos(container):
    p = PagosFalsos()
    container._pagos = p
    return p


@pytest.fixture
def ev(engine):
    e = sembrar_evento(engine, next(_ids))
    yield e
    borrar_evento(engine, e["id"])


async def reservar(client, ev, *, sub=U1, asiento=0, campo=3) -> int:
    items = [{"sector_evento_id": ev["platea"], "asiento_evento_id": ev["asientos"][asiento]}]
    if campo:
        items.append({"sector_evento_id": ev["campo"], "cantidad": campo})
    r = await client.post("/api/v1/reservations", json={"evento_id": ev["id"], "items": items}, headers=headers(sub))
    assert r.status_code == 201, r.text
    return r.json()["reserva_id"]


async def checkout(client, rid, **kw):
    return await client.post(f"/api/v1/reservations/{rid}/checkout", headers=headers(**kw))


def reserva_estado(engine, rid):
    with engine.connect() as conn:
        return conn.execute(text("SELECT estado FROM reserva WHERE id = :r"), {"r": rid}).scalar()


# --- 7.1 checkout ----------------------------------------------------------------------------


async def test_checkout_crea_la_orden(client, ev, pagos, engine):
    rid = await reservar(client, ev)
    r = await checkout(client, rid)
    assert r.status_code == 201, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert (body["reserva_id"], body["evento_id"], body["estado"]) == (rid, ev["id"], "PENDIENTE")
    assert (body["monto_total"], body["moneda"]) == ("39000.00", "ARS")
    assert body["checkout_url"].startswith("http://localhost:3004/checkout/") and body["pagada_en"] is None
    assert "intento_pago_id" not in body and "clave_idempotencia" not in body
    assert reserva_estado(engine, rid) == "PROCESANDO_PAGO"
    (pedido_clave,) = set(pagos.llamadas)
    assert str(pedido_clave) not in r.text


async def test_checkout_repetido(client, ev, pagos):
    rid = await reservar(client, ev)
    h = headers()
    r1 = await client.post(f"/api/v1/reservations/{rid}/checkout", headers=h)
    r2 = await client.post(f"/api/v1/reservations/{rid}/checkout", headers=h)
    r3 = await checkout(client, rid)
    assert (r1.status_code, r2.status_code, r3.status_code) == (201, 200, 200)
    assert r1.json() == r2.json() == r3.json()
    assert len(pagos.intentos) == 1


async def test_clave_requerida_e_invalida(client, ev, pagos, engine):
    rid = await reservar(client, ev)
    sin = await checkout(client, rid, clave=None)
    mala = await checkout(client, rid, clave="abc")
    assert (sin.status_code, sin.json()["code"]) == (400, "IDEMPOTENCY_KEY_REQUIRED")
    assert (mala.status_code, mala.json()["code"]) == (400, "IDEMPOTENCY_KEY_INVALID")
    assert reserva_estado(engine, rid) == "PENDIENTE"


async def test_misma_clave_para_otra_reserva(client, ev, pagos, engine):
    r1, r2 = await reservar(client, ev, asiento=0, campo=0), await reservar(client, ev, asiento=1, campo=0)
    k = str(uuid.uuid4())
    assert (await checkout(client, r1, clave=k)).status_code == 201
    r = await checkout(client, r2, clave=k)
    assert (r.status_code, r.json()["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert reserva_estado(engine, r2) == "PENDIENTE"


async def test_autenticacion_y_autorizacion(client, ev, pagos, engine):
    rid = await reservar(client, ev)
    assert (await client.post(f"/api/v1/reservations/{rid}/checkout")).status_code == 401
    assert (await checkout(client, rid, roles=("event_owner",))).status_code == 403
    assert (await checkout(client, rid, roles=("admin",))).status_code == 403  # un admin no paga (D1)
    assert (await checkout(client, rid, roles=("admin", "customer"))).status_code == 403
    assert (await checkout(client, rid, roles=("event_owner", "customer"))).status_code == 403  # un owner no paga
    assert (await client.post(f"/api/v1/reservations/{rid}/checkout", headers=servicio())).status_code == 403
    ajena = await checkout(client, rid, sub=U2)
    inexistente = await checkout(client, 999_999_999)
    assert ajena.status_code == inexistente.status_code == 404
    assert ajena.json()["code"] == inexistente.json()["code"] == "RESERVATION_NOT_FOUND"
    assert (await checkout(client, "abc")).status_code == 422
    assert reserva_estado(engine, rid) == "PENDIENTE"


async def test_reserva_no_pagable(client, ev, pagos, engine):
    rid = await reservar(client, ev)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE reserva SET creado_en = creado_en - interval '11 minute',"
                " vence_en = vence_en - interval '11 minute' WHERE id = :r"
            ),
            {"r": rid},
        )
    r = await checkout(client, rid)
    assert (r.status_code, r.json()["code"]) == (409, "RESERVATION_NOT_PAYABLE")


async def test_evento_cancelado(client, ev, pagos, engine):
    rid = await reservar(client, ev)
    with engine.begin() as conn:
        conn.execute(text("UPDATE estado_venta_evento SET estado = 'CANCELADO' WHERE evento_id = :e"), {"e": ev["id"]})
    r = await checkout(client, rid)
    assert (r.status_code, r.json()["code"]) == (409, "EVENT_NOT_ON_SALE")
    assert reserva_estado(engine, rid) == "PENDIENTE"


async def test_payments_no_disponible_y_reintento(client, container, ev, engine):
    rid = await reservar(client, ev)
    container._pagos = PagosQueFallan(PagosNoDisponible("caído"))
    r = await checkout(client, rid)
    assert (r.status_code, r.json()["code"]) == (503, "PAYMENTS_UNAVAILABLE")
    assert r.headers["retry-after"] == "5"
    assert reserva_estado(engine, rid) == "PROCESANDO_PAGO"
    container._pagos = PagosFalsos()
    r2 = await checkout(client, rid)
    assert r2.status_code == 200 and r2.json()["checkout_url"]


async def test_payments_rechaza(client, container, ev):
    rid = await reservar(client, ev)
    container._pagos = PagosQueFallan(PagosRechazo("payments respondió 422 con datos internos", 422))
    r = await checkout(client, rid)
    assert (r.status_code, r.json()["code"]) == (502, "PAYMENTS_REJECTED")
    assert "datos internos" not in r.text


async def test_sin_token_de_servicio(client, container, ev, engine):
    """Sin pasarela inyectada, el container pide el token a identity (inalcanzable en el test): 503."""
    rid = await reservar(client, ev)
    container._pagos = None

    class SinIdentity:
        async def get_token(self):
            from ticketera_auth import ServiceTokenUnavailable

            raise ServiceTokenUnavailable("identity caído")

        def invalidate(self, token):
            pass

    container._service_tokens = SinIdentity()
    container.__dict__.pop("service_tokens", None)
    r = await checkout(client, rid)
    assert (r.status_code, r.json()["code"]) == (503, "PAYMENTS_UNAVAILABLE")


# --- 7.2 órdenes y tickets -----------------------------------------------------------------


async def pagada(client, container, ev, pagos, *, sub=U1, asiento=0, campo=3) -> dict:
    from sales.application.compras import AplicarResultadoDePago

    rid = await reservar(client, ev, sub=sub, asiento=asiento, campo=campo)
    orden = (await checkout(client, rid, sub=sub)).json()
    o = container.consultar_orden().ejecutar(orden["orden_id"], None, True)
    pagos.aprobar(o.intento_pago_id)
    AplicarResultadoDePago(container.uow_compras).ejecutar(o, pagos.consultar_intento(o.intento_pago_id))
    return orden


async def test_consultar_orden(client, container, ev, pagos):
    orden = await pagada(client, container, ev, pagos)
    oid = orden["orden_id"]
    r = await client.get(f"/api/v1/orders/{oid}", headers=headers())
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json()["estado"] == "PAGADA" and r.json()["pagada_en"]
    assert (
        await client.get(f"/api/v1/orders/{oid}", headers=headers(sub=str(uuid.uuid4()), roles=("admin",)))
    ).status_code == 200
    ajena = await client.get(f"/api/v1/orders/{oid}", headers=headers(sub=U2))
    inexistente = await client.get("/api/v1/orders/999999999", headers=headers())
    assert ajena.status_code == inexistente.status_code == 404
    assert ajena.json() == inexistente.json() and ajena.json()["code"] == "ORDER_NOT_FOUND"
    assert (await client.get(f"/api/v1/orders/{oid}")).status_code == 401
    assert (await client.get(f"/api/v1/orders/{oid}", headers=servicio())).status_code == 403
    assert (await client.get("/api/v1/orders/abc", headers=headers())).status_code == 422


async def test_consultar_orden_no_llama_a_payments(client, container, ev, pagos):
    rid = await reservar(client, ev)
    orden = (await checkout(client, rid)).json()
    o = container.consultar_orden().ejecutar(orden["orden_id"], None, True)
    pagos.aprobar(o.intento_pago_id)
    container._pagos = PagosQueFallan(AssertionError("no debería llamarse"))
    r = await client.get(f"/api/v1/orders/{orden['orden_id']}", headers=headers())
    assert r.json()["estado"] == "PENDIENTE"


async def test_tickets_de_una_orden(client, container, ev, pagos):
    rid = await reservar(client, ev, asiento=1)
    pendiente = (await checkout(client, rid)).json()
    r = await client.get(f"/api/v1/orders/{pendiente['orden_id']}/tickets", headers=headers())
    assert r.status_code == 200 and r.json() == []

    orden = await pagada(client, container, ev, pagos)
    r = await client.get(f"/api/v1/orders/{orden['orden_id']}/tickets", headers=headers())
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    tickets = r.json()
    assert len(tickets) == 4
    numerado = next(t for t in tickets if t["asiento_evento_id"])
    assert (numerado["fila"], numerado["numero"], numerado["sector_nombre"], numerado["precio_pagado"]) == (
        "A",
        1,
        "Platea",
        "15000.00",
    )
    assert all(uuid.UUID(t["codigo_ticket"]).version == 4 and t["estado"] == "VALIDO" for t in tickets)
    assert all("id" not in t for t in tickets)
    assert (await client.get(f"/api/v1/orders/{orden['orden_id']}/tickets", headers=headers(sub=U2))).status_code == 404
    admin = await client.get(
        f"/api/v1/orders/{orden['orden_id']}/tickets", headers=headers(sub=str(uuid.uuid4()), roles=("admin",))
    )
    assert admin.status_code == 200 and len(admin.json()) == 4
    assert (await client.get(f"/api/v1/orders/{orden['orden_id']}/tickets", headers=servicio())).status_code == 403


async def test_mis_tickets(client, container, ev, pagos):
    u3 = str(uuid.uuid4())
    await pagada(client, container, ev, pagos, sub=u3, asiento=0, campo=2)
    await pagada(client, container, ev, pagos, sub=u3, asiento=1, campo=0)
    await pagada(client, container, ev, pagos, sub=U2, asiento=2, campo=0)
    r = await client.get("/api/v1/tickets", headers=headers(sub=u3))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    tickets = r.json()
    assert len(tickets) == 4
    assert tickets[0]["asiento_evento_id"] == ev["asientos"][1]  # la compra más reciente primero
    assert {t["evento_nombre"] for t in tickets} == {"Recital X"}
    assert (await client.get("/api/v1/tickets", headers=headers(sub=str(uuid.uuid4())))).json() == []
    assert (await client.get("/api/v1/tickets")).status_code == 401
    assert (await client.get("/api/v1/tickets", headers=headers(roles=("event_owner",)))).status_code == 403
    assert (await client.get("/api/v1/tickets", headers=servicio())).status_code == 403


async def test_mis_tickets_de_un_admin(client, container, ev, pagos):
    """Un admin sin customer ve como historial lo que compró antes (D4 de admin-sin-customer)."""
    u4 = str(uuid.uuid4())
    await pagada(client, container, ev, pagos, sub=u4, asiento=0, campo=1)
    await pagada(client, container, ev, pagos, sub=U2, asiento=1, campo=0)
    r = await client.get("/api/v1/tickets", headers=headers(sub=u4, roles=("admin",)))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert len(r.json()) == 2  # solo los suyos, no los de U2
    sin_compras = await client.get("/api/v1/tickets", headers=headers(sub=str(uuid.uuid4()), roles=("admin",)))
    assert (sin_compras.status_code, sin_compras.json()) == (200, [])


async def test_reserva_informa_su_orden(client, ev, pagos):
    rid = await reservar(client, ev)
    antes = (await client.get(f"/api/v1/reservations/{rid}", headers=headers())).json()
    assert antes["orden_id"] is None
    orden = (await checkout(client, rid)).json()
    despues = (await client.get(f"/api/v1/reservations/{rid}", headers=headers())).json()
    assert (despues["estado"], despues["orden_id"]) == ("PROCESANDO_PAGO", orden["orden_id"])


# --- etapa1-sales-tickets: detalle de un ticket ---------------------------------------------


async def consultar_ticket(client, codigo, **kw):
    h = headers(clave=None, **kw)
    return await client.post("/api/v1/tickets/consulta", json={"codigo_ticket": str(codigo)}, headers=h)


async def test_detalle_de_un_ticket(client, container, ev, pagos):
    orden = await pagada(client, container, ev, pagos)
    tickets = (await client.get(f"/api/v1/orders/{orden['orden_id']}/tickets", headers=headers())).json()
    numerado = next(t for t in tickets if t["asiento_evento_id"])
    general = next(t for t in tickets if not t["asiento_evento_id"])

    r = await consultar_ticket(client, numerado["codigo_ticket"])
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert (body["estado"], body["sector_nombre"], body["fila"], body["numero"], body["precio_pagado"]) == (
        "VALIDO",
        "Platea",
        "A",
        1,
        "15000.00",
    )
    assert body["orden_id"] == orden["orden_id"] and body["evento_finaliza_en"] > body["evento_inicia_en"]
    assert "id" not in body and "usuario_id" not in body
    assert (await consultar_ticket(client, numerado["codigo_ticket"])).json() == body  # repetida, igual

    g = (await consultar_ticket(client, general["codigo_ticket"])).json()
    assert (g["sector_nombre"], g["asiento_evento_id"], g["fila"], g["numero"]) == ("Campo", None, None, None)

    admin = await consultar_ticket(client, numerado["codigo_ticket"], sub=str(uuid.uuid4()), roles=("admin",))
    assert admin.status_code == 200
    assert len((await client.get("/api/v1/tickets", headers=headers())).json()) >= 4


async def test_ticket_ajeno_inexistente_o_invalido(client, container, ev, pagos):
    orden = await pagada(client, container, ev, pagos, asiento=3)
    codigo = (await client.get(f"/api/v1/orders/{orden['orden_id']}/tickets", headers=headers())).json()[0][
        "codigo_ticket"
    ]
    ajeno = await consultar_ticket(client, codigo, sub=U2)
    inexistente = await consultar_ticket(client, uuid.uuid4())
    assert ajeno.status_code == inexistente.status_code == 404
    assert ajeno.json() == inexistente.json() and ajeno.json()["code"] == "TICKET_NOT_FOUND"
    assert codigo not in ajeno.text
    h = headers(clave=None)
    assert (await client.post("/api/v1/tickets/consulta", json={"codigo_ticket": "abc"}, headers=h)).status_code == 422
    assert (await client.post("/api/v1/tickets/consulta", json={}, headers=h)).status_code == 422
    assert (await client.post("/api/v1/tickets/consulta", headers=h)).status_code == 422
    assert (await client.post("/api/v1/tickets/consulta", json={"codigo_ticket": codigo})).status_code == 401
    servicio_h = {"Authorization": servicio()["Authorization"]}
    assert (
        await client.post("/api/v1/tickets/consulta", json={"codigo_ticket": codigo}, headers=servicio_h)
    ).status_code == 403


class LoggerQueCaptura:
    def __init__(self):
        self.entradas: list[dict] = []

    def log(self, level, event, **campos):
        self.entradas.append({"level": level, "event": event, **campos})

    def __getattr__(self, nombre):  # info/warning/... que el middleware pudiera usar
        return lambda event, **campos: self.entradas.append({"event": event, **campos})


async def test_la_bitacora_no_registra_el_codigo(container, engine, ev, pagos, monkeypatch, client):
    import httpx as _httpx

    import ticketera_logging.middleware as middleware
    from sales.presentation.api.app import create_app

    orden = await pagada(client, container, ev, pagos, asiento=4)
    codigo = (await client.get(f"/api/v1/orders/{orden['orden_id']}/tickets", headers=headers())).json()[0][
        "codigo_ticket"
    ]

    capturador = LoggerQueCaptura()
    monkeypatch.setattr(middleware, "get_logger", lambda *a, **k: capturador)
    app = create_app(container, run_lifespan=False)
    async with _httpx.AsyncClient(transport=_httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        ok = await consultar_ticket(c, codigo)
        rechazada = await consultar_ticket(c, codigo, sub=U2)
    assert (ok.status_code, rechazada.status_code) == (200, 404)
    http = [e for e in capturador.entradas if e["event"] == "http_request"]
    assert [e["status_code"] for e in http] == [200, 404]
    assert all(e["path"] == "/api/v1/tickets/consulta" and "query" not in e for e in http)
    assert [e.get("user_id") for e in http] == [U1, U2]
    assert codigo not in repr(capturador.entradas)
