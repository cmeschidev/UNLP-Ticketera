"""API de reservas contra PostgreSQL y Redis reales."""

import itertools
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import KEYPAIR, borrar_evento, sembrar_evento
from sqlalchemy import text

from sales.domain.valores import EstadoVenta
from sales.infrastructure.reservas_sql import UnidadDeTrabajoReservasSql
from sales.infrastructure.sql import UnidadDeTrabajoSql
from sales.presentation.api.app import create_app
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(96_000))  # ids de catalog: texto
U1, U2 = str(uuid.uuid4()), str(uuid.uuid4())


def headers(sub=U1, roles=("customer",), clave: str | None = "nueva") -> dict:
    h = {"Authorization": f"Bearer {issue_token(KEYPAIR, sub=sub, roles=list(roles))}"}
    if clave == "nueva":
        h["Idempotency-Key"] = str(uuid.uuid4())
    elif clave is not None:
        h["Idempotency-Key"] = clave
    return h


@pytest.fixture
def ev(engine):
    e = sembrar_evento(engine, next(_ids))
    yield e
    borrar_evento(engine, e["id"])


def cuerpo(ev, asientos=(0, 1), campo=3):
    items = [{"sector_evento_id": ev["platea"], "asiento_evento_id": ev["asientos"][i]} for i in asientos]
    if campo:
        items.append({"sector_evento_id": ev["campo"], "cantidad": campo})
    return {"evento_id": ev["id"], "items": items}


async def disponibilidad(client, ev):
    d = (await client.get(f"/api/v1/events/{ev['id']}/availability")).json()
    platea, campo = d["sectores"]
    return {a["asiento_evento_id"]: a["estado"] for a in platea["asientos"]}, campo["disponibles"]


# --- POST /api/v1/reservations -----------------------------------------------------------------


async def test_reserva_creada(client, ev):
    r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers())
    assert r.status_code == 201, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["estado"] == "PENDIENTE" and body["total"] == "54000.00" and body["moneda"] == "ARS"
    assert [(i["fila"], i["numero"], i["cantidad"], i["precio_unitario"], i["subtotal"]) for i in body["items"]] == [
        ("A", 1, 1, "15000.00", "15000.00"),
        ("A", 2, 1, "15000.00", "15000.00"),
        (None, None, 3, "8000.00", "24000.00"),
    ]
    asientos, campo = await disponibilidad(client, ev)
    assert asientos[ev["asientos"][0]] == asientos[ev["asientos"][1]] == "RESERVADO"
    assert campo == 197


async def test_reintento_y_clave_reutilizada(client, ev):
    h = headers()
    r1 = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=h)
    r2 = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=h)
    assert (r1.status_code, r2.status_code) == (201, 200)
    assert r1.json() == r2.json()
    r3 = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(2,), campo=0), headers=h)
    assert r3.status_code == 409 and r3.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    asientos, _ = await disponibilidad(client, ev)
    assert asientos[ev["asientos"][2]] == "DISPONIBLE"


async def test_misma_clave_en_otro_usuario(client, ev):
    clave = str(uuid.uuid4())
    r1 = await client.post(
        "/api/v1/reservations", json=cuerpo(ev, asientos=(0,), campo=0), headers=headers(U1, clave=clave)
    )
    r2 = await client.post(
        "/api/v1/reservations", json=cuerpo(ev, asientos=(1,), campo=0), headers=headers(U2, clave=clave)
    )
    assert (r1.status_code, r2.status_code) == (201, 201)
    assert r1.json()["reserva_id"] != r2.json()["reserva_id"]


@pytest.mark.parametrize(("clave", "codigo"), [(None, "IDEMPOTENCY_KEY_REQUIRED"), ("abc", "IDEMPOTENCY_KEY_INVALID")])
async def test_clave_ausente_o_invalida(client, ev, clave, codigo):
    r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(clave=clave))
    assert r.status_code == 400 and r.json()["code"] == codigo


async def test_sin_token_reserva_como_invitado(client, ev):
    """Sin access token reserva un comprador invitado (etapa2-sales-reserva-invitado; más casos en
    `test_api_invitado.py`)."""
    r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 201 and r.headers["x-guest-token"]


async def test_sin_rol_customer_y_token_de_servicio(client, ev):
    r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(roles=("event_owner",)))
    assert r.status_code == 403
    # ni un admin (D1 de admin-sin-customer) ni un event owner compran, aunque tengan `customer`
    for roles in (("admin",), ("admin", "customer"), ("event_owner", "customer")):
        r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(roles=roles))
        assert r.status_code == 403
        if "customer" in roles:
            assert r.json()["detail"] == "Tu usuario no puede comprar entradas"
    servicio = {
        "Authorization": f"Bearer {issue_service_token(KEYPAIR, 'catalog', roles=['customer'])}",
        "Idempotency-Key": str(uuid.uuid4()),
    }
    r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=servicio)
    assert r.status_code == 403
    _, campo = await disponibilidad(client, ev)
    assert campo == 200


async def test_evento_inexistente(client):
    r = await client.post(
        "/api/v1/reservations",
        json={"evento_id": "999999999", "items": [{"sector_evento_id": "1", "cantidad": 1}]},
        headers=headers(),
    )
    assert r.status_code == 404 and r.json()["code"] == "EVENT_NOT_FOUND"


async def test_conflictos(client, ev, engine):
    await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(1,), campo=0), headers=headers(U2))
    r = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers())
    assert r.status_code == 409
    assert r.json()["code"] == "SEATS_NOT_AVAILABLE" and r.json()["asientos_evento_id"] == [ev["asientos"][1]]

    r = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(), campo=10), headers=headers())
    assert r.status_code == 201
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE inventario_sector SET cantidad_vendida = capacidad - cantidad_reservada - 2"
                " WHERE sector_evento_id = :s"
            ),
            {"s": ev["campo"]},
        )
    r = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(0,), campo=3), headers=headers())
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_CAPACITY"
    assert r.json()["sectores_evento_id"] == [ev["campo"]]

    with UnidadDeTrabajoSql(engine)() as repo:
        repo.actualizar(replace(ev["config"], estado=EstadoVenta.CANCELADO), ev["config"].ventas.desde)
    r = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(4,), campo=0), headers=headers())
    assert r.status_code == 409 and r.json()["code"] == "EVENT_NOT_ON_SALE"
    asientos, _ = await disponibilidad(client, ev)
    assert asientos[ev["asientos"][0]] == "DISPONIBLE"


async def test_reserva_rechazada_en_la_ultima_hora(client, ev, engine):
    """Cierre fijo: a 30 minutos del inicio ya no se reserva, aunque la ventana persistida siga abierta."""
    inicia = datetime.now(UTC) + timedelta(minutes=30)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE estado_venta_evento SET inicia_en = :i, ventas_hasta = :i,"
                " finaliza_en = :i + interval '3 hours' WHERE evento_id = :e"
            ),
            {"i": inicia, "e": ev["id"]},
        )

    r = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(4,), campo=0), headers=headers())

    assert r.status_code == 409 and r.json()["code"] == "EVENT_NOT_ON_SALE"
    asientos, campo = await disponibilidad(client, ev)
    assert asientos[ev["asientos"][4]] == "DISPONIBLE" and campo == 200


@pytest.mark.parametrize(
    ("items", "codigo"),
    [
        ([], "INVALID_ITEMS"),
        ("asiento_repetido", "INVALID_ITEMS"),
        ("asiento_ajeno", "INVALID_ITEMS"),
        ("cantidad_en_numerado", "INVALID_ITEMS"),
        ("cantidad_cero", "INVALID_ITEMS"),
        ("once", "TOO_MANY_TICKETS"),
    ],
)
async def test_solicitudes_invalidas(client, ev, items, codigo):
    a0 = {"sector_evento_id": ev["platea"], "asiento_evento_id": ev["asientos"][0]}
    casos = {
        "asiento_repetido": [a0, a0],
        "asiento_ajeno": [{"sector_evento_id": ev["platea"], "asiento_evento_id": "123"}],
        "cantidad_en_numerado": [{"sector_evento_id": ev["platea"], "cantidad": 2}],
        "cantidad_cero": [{"sector_evento_id": ev["campo"], "cantidad": 0}],
        "once": [a0, {"sector_evento_id": ev["campo"], "cantidad": 10}],
    }
    body = {"evento_id": ev["id"], "items": casos.get(items, items) if isinstance(items, str) else items}
    r = await client.post("/api/v1/reservations", json=body, headers=headers())
    assert r.status_code == 422 and r.json()["code"] == codigo, r.text


@pytest.mark.parametrize(
    "body",
    [
        {"evento_id": "abc", "items": []},
        {"evento_id": "1"},
        {"items": []},
        {"evento_id": "x" * 37, "items": [{"sector_evento_id": "1", "cantidad": 1}]},
        {"evento_id": "e 1", "items": [{"sector_evento_id": "1", "cantidad": 1}]},
    ],
)
async def test_cuerpo_mal_formado(client, body):
    r = await client.post("/api/v1/reservations", json=body, headers=headers())
    assert r.status_code == 422


@pytest.mark.parametrize("campo", ["evento_id", "sector_evento_id", "asiento_evento_id"])
async def test_ids_enviados_como_numeros(client, ev, engine, campo):
    """Los ids de catalog son strings JSON: un número responde 422 sin tocar el inventario."""
    body = {
        "evento_id": ev["id"],
        "items": [{"sector_evento_id": ev["platea"], "asiento_evento_id": ev["asientos"][0]}],
    }
    if campo == "evento_id":
        body["evento_id"] = int(ev["id"])
    else:
        body["items"][0][campo] = int(body["items"][0][campo])
    r = await client.post("/api/v1/reservations", json=body, headers=headers())
    assert r.status_code == 422, r.text
    asientos, _ = await disponibilidad(client, ev)
    assert asientos[ev["asientos"][0]] == "DISPONIBLE"


async def test_ids_de_catalog_como_strings_en_la_respuesta(client, ev):
    r = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(0,), campo=2), headers=headers())
    assert r.status_code == 201, r.text
    reserva = r.json()
    assert reserva["evento_id"] == ev["id"] and isinstance(reserva["evento_id"], str)
    assert {i["sector_evento_id"] for i in reserva["items"]} == {ev["platea"], ev["campo"]}
    assert [i["asiento_evento_id"] for i in reserva["items"] if i["asiento_evento_id"]] == [ev["asientos"][0]]


async def test_lock_timeout_responde_503(container, ev, engine):
    """Otra transacción retiene la fila del asiento: con `lock_timeout` corto, 503 con `Retry-After`."""
    container.__dict__["uow_reservas"] = UnidadDeTrabajoReservasSql(engine, lock_timeout_ms=200)
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False))
    with engine.connect() as otra:
        otra.begin()
        otra.execute(
            text("SELECT 1 FROM inventario_asiento WHERE asiento_evento_id = :a FOR UPDATE"), {"a": ev["asientos"][0]}
        )
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            r = await c.post("/api/v1/reservations", json=cuerpo(ev, asientos=(0,), campo=0), headers=headers())
        otra.rollback()
    assert r.status_code == 503 and r.json()["code"] == "RESERVATION_BUSY", r.text
    assert r.headers["retry-after"] == "2"
    assert contar(engine, "SELECT count(*) FROM reserva WHERE evento_id = :e", e=ev["id"]) == 0


# --- GET /api/v1/reservations/{id} -------------------------------------------------------------


async def test_consultar_reserva(client, ev, engine):
    creada = (await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(U1))).json()
    rid = creada["reserva_id"]
    r = await client.get(f"/api/v1/reservations/{rid}", headers=headers(U1, clave=None))
    assert r.status_code == 200 and r.json() == creada and r.headers["cache-control"] == "no-store"
    r = await client.get(
        f"/api/v1/reservations/{rid}", headers=headers(str(uuid.uuid4()), roles=("admin",), clave=None)
    )
    assert r.status_code == 200

    ajena = await client.get(f"/api/v1/reservations/{rid}", headers=headers(U2, clave=None))
    inexistente = await client.get("/api/v1/reservations/999999999", headers=headers(U2, clave=None))
    assert ajena.status_code == inexistente.status_code == 404
    assert ajena.json()["code"] == inexistente.json()["code"] == "RESERVATION_NOT_FOUND"

    assert (await client.get(f"/api/v1/reservations/{rid}")).status_code == 401
    servicio = {"Authorization": f"Bearer {issue_service_token(KEYPAIR, 'catalog', roles=['admin'])}"}
    assert (await client.get(f"/api/v1/reservations/{rid}", headers=servicio)).status_code == 403
    assert (await client.get("/api/v1/reservations/abc", headers=headers(clave=None))).status_code == 422

    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE reserva SET creado_en = creado_en - interval '11 minute',"
                " vence_en = vence_en - interval '11 minute' WHERE id = :r"
            ),
            {"r": rid},
        )
    r = await client.get(f"/api/v1/reservations/{rid}", headers=headers(U1, clave=None))
    assert r.json()["estado"] == "VENCIDA"


# --- GET /api/v1/reservations/mine (reservas pendientes) ----------------------------------------------------


async def test_mis_reservas_devuelve_solo_las_del_usuario(client, ev):
    propia = await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(U1))
    ajena = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(2,), campo=0), headers=headers(U2))
    assert (propia.status_code, ajena.status_code) == (201, 201)

    r = await client.get("/api/v1/reservations/mine", headers=headers(U1, clave=None))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    ids = [f["reserva_id"] for f in r.json()]
    assert propia.json()["reserva_id"] in ids
    assert ajena.json()["reserva_id"] not in ids
    assert all(f["evento_id"] == ev["id"] and f["estado"] == "PENDIENTE" for f in r.json())
    assert all(f["orden_id"] is None and f["checkout_url"] is None for f in r.json())
    assert all(f["vence_en"] and f["items"] and f["total"] for f in r.json())

    assert (await client.get("/api/v1/reservations/mine")).status_code == 401
    servicio = {"Authorization": f"Bearer {issue_service_token(KEYPAIR, 'catalog', roles=['admin'])}"}
    assert (await client.get("/api/v1/reservations/mine", headers=servicio)).status_code == 403
    assert (
        await client.get("/api/v1/reservations/mine", headers=headers(U1, roles=("event_owner",), clave=None))
    ).status_code == 403


async def test_mis_reservas_estan_ordenadas_y_se_paginan(client, ev):
    primera = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(0,), campo=0), headers=headers(U1))
    segunda = await client.post("/api/v1/reservations", json=cuerpo(ev, asientos=(1,), campo=0), headers=headers(U1))
    r = await client.get("/api/v1/reservations/mine", headers=headers(U1, clave=None))
    ids = [f["reserva_id"] for f in r.json()]
    assert ids == [segunda.json()["reserva_id"], primera.json()["reserva_id"]]

    uno = await client.get("/api/v1/reservations/mine?limite=1&offset=1", headers=headers(U1, clave=None))
    assert uno.status_code == 200
    assert [f["reserva_id"] for f in uno.json()] == [primera.json()["reserva_id"]]


async def test_mis_reservas_no_renueva_el_vencimiento(client, ev, engine):
    rid = (await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(U1))).json()["reserva_id"]
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE reserva SET creado_en = creado_en - interval '11 minute',"
                " vence_en = vence_en - interval '11 minute' WHERE id = :r"
            ),
            {"r": rid},
        )
        vence_antes = conn.execute(text("SELECT vence_en FROM reserva WHERE id = :r"), {"r": rid}).scalar_one()

    r = await client.get("/api/v1/reservations/mine", headers=headers(U1, clave=None))
    assert [f["reserva_id"] for f in r.json()] == [rid]
    assert r.json()[0]["estado"] == "VENCIDA"

    with engine.connect() as conn:
        vence_despues = conn.execute(text("SELECT vence_en FROM reserva WHERE id = :r"), {"r": rid}).scalar_one()
    assert vence_despues == vence_antes  # informar VENCIDA no reescribe el TTL original


# --- 7.4 outbox e intentos ---------------------------------------------------------------------


def contar(engine, sql, **p):
    with engine.connect() as conn:
        return conn.execute(text(sql), p).scalar()


async def test_outbox_e_intentos(client, ev, engine):
    h = headers(U1)
    rid = (await client.post("/api/v1/reservations", json=cuerpo(ev), headers=h)).json()["reserva_id"]
    await client.post("/api/v1/reservations", json=cuerpo(ev), headers=h)  # reintento
    await client.post("/api/v1/reservations", json=cuerpo(ev), headers=headers(U2))  # rechazo
    assert contar(engine, "SELECT count(*) FROM outbox WHERE (datos->>'evento_id')::bigint = :e", e=ev["id"]) == 1
    assert contar(engine, "SELECT publicado_en FROM outbox WHERE (datos->>'reserva_id')::bigint = :r", r=rid) is None
    assert contar(engine, "SELECT request_id FROM outbox WHERE (datos->>'reserva_id')::bigint = :r", r=rid)
    with engine.connect() as conn:
        filas = conn.execute(
            text(
                "SELECT resultado, codigo_error, detalle_error::text FROM intento_reserva"
                " WHERE evento_id = :e ORDER BY id"
            ),
            {"e": ev["id"]},
        ).all()
    assert [f.resultado for f in filas] == ["EXITO", "REPETIDA", "RECHAZADO"]
    assert filas[2].codigo_error == "SEATS_NOT_AVAILABLE"
    for f in filas:
        assert "Bearer" not in (f.detalle_error or "") and "eyJ" not in (f.detalle_error or "")
