"""API del comprador invitado contra PostgreSQL y Redis reales (etapa2-sales-reserva-invitado).

Cada test usa su propia IP de cliente: los límites por IP viven en el Redis compartido de la sesión.
"""

import itertools
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import KEYPAIR, borrar_evento, sembrar_evento
from sqlalchemy import text

from sales.domain.invitados import emitir_token, hash_token
from sales.infrastructure.reservas_sql import UnidadDeTrabajoReservasSql
from sales.presentation.api.app import create_app
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(97_000))  # ids de catalog: texto
_ips = (f"10.20.{n // 250}.{n % 250 + 1}" for n in itertools.count())
U1 = str(uuid.uuid4())
RESERVAS = "/api/v1/reservations"


@pytest.fixture
def ev(engine):
    e = sembrar_evento(engine, next(_ids))
    yield e
    borrar_evento(engine, e["id"])


def cliente(container, ip: str | None = None) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False), client=(ip or next(_ips), 1234))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


@pytest.fixture
def logs(monkeypatch, tmp_path, capsys):
    """Configura el logging del servicio (stdout en JSON) y devuelve lo que se escribió."""
    import logging

    import structlog

    from ticketera_logging import configure_logging, core

    for var in ("LOG_FILE_PATH", "LOG_TO_DB"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    configure_logging("sales")
    capsys.readouterr()
    # Sin las líneas del logger `httpx`: son del cliente de los tests (en producción el pedido lo hace
    # el navegador), no de sales.
    yield lambda: "".join(
        linea for linea in "".join(capsys.readouterr()).splitlines(keepends=True) if '"logger": "httpx"' not in linea
    )
    core._uninstall()
    structlog.reset_defaults()
    logging.getLogger().setLevel(logging.WARNING)


@pytest.fixture
async def anonimo(container):
    async with cliente(container) as c:
        yield c


def clave() -> dict:
    return {"Idempotency-Key": str(uuid.uuid4())}


def sesion(roles=("customer",), sub=U1) -> dict:
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub=sub, roles=list(roles))}"}


def asiento(ev, i) -> dict:
    return {
        "evento_id": ev["id"],
        "items": [{"sector_evento_id": ev["platea"], "asiento_evento_id": ev["asientos"][i]}],
    }


def fila(engine, reserva_id):
    with engine.connect() as conn:
        return conn.execute(text("SELECT usuario_id, invitado_id FROM reserva WHERE id = :r"), {"r": reserva_id}).one()


# --- POST sin sesión ------------------------------------------------------------------------------


async def test_reserva_sin_sesion_emite_un_token(anonimo, engine, ev, logs):
    r = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=clave())
    assert r.status_code == 201, r.text
    token = r.headers["x-guest-token"]
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"tiketear_invitado={token};")
    for atributo in ("HttpOnly", "SameSite=lax", "Path=/", "Max-Age=86400"):
        assert atributo in cookie
    assert "Secure" not in cookie and "Domain" not in cookie
    usuario, invitado = fila(engine, r.json()["reserva_id"])
    assert usuario is None and invitado is not None
    with engine.connect() as conn:
        guardado = conn.execute(text("SELECT hash_token FROM token_invitado WHERE id = :i"), {"i": invitado}).scalar()
        intentos = conn.execute(text("SELECT * FROM intento_reserva WHERE invitado_id = :i"), {"i": invitado}).all()
    assert guardado == hash_token(token) and guardado != token
    assert len(intentos) == 1 and token not in repr(intentos)
    salida = logs()
    assert '"path": "/api/v1/reservations"' in salida  # el registro del pedido está...
    assert token not in salida  # ...y no tiene el token


async def test_invitado_no_reserva_en_la_ultima_hora(anonimo, engine, ev):
    """El cierre fijo de una hora antes del inicio también aplica al comprador invitado."""
    inicia = datetime.now(UTC) + timedelta(minutes=30)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE estado_venta_evento SET inicia_en = :i, ventas_hasta = :i,"
                " finaliza_en = :i + interval '3 hours' WHERE evento_id = :e"
            ),
            {"i": inicia, "e": ev["id"]},
        )

    r = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=clave())

    assert r.status_code == 409 and r.json()["code"] == "EVENT_NOT_ON_SALE"
    assert "x-guest-token" not in r.headers
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM reserva WHERE evento_id = :e"), {"e": ev["id"]}).scalar() == 0


async def test_token_reusado_por_cookie_y_por_header(anonimo, engine, ev):
    r1 = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=clave())
    token = r1.headers["x-guest-token"]
    # El cliente guardó la cookie: la segunda reserva es del mismo invitado y no emite otro token.
    r2 = await anonimo.post(RESERVAS, json=asiento(ev, 1), headers=clave())
    assert r2.status_code == 201 and "x-guest-token" not in r2.headers and "set-cookie" not in r2.headers
    assert fila(engine, r2.json()["reserva_id"])[1] == fila(engine, r1.json()["reserva_id"])[1]
    # Sin la cookie, el header alcanza; y el header manda sobre una cookie de otro token.
    anonimo.cookies.clear()
    r3 = await anonimo.get(f"{RESERVAS}/{r1.json()['reserva_id']}", headers={"X-Guest-Token": token})
    assert r3.status_code == 200
    anonimo.cookies.set("tiketear_invitado", "otro-token")
    r4 = await anonimo.get(f"{RESERVAS}/{r1.json()['reserva_id']}", headers={"X-Guest-Token": token})
    assert r4.status_code == 200


async def test_token_desconocido_emite_uno_nuevo(anonimo, ev):
    r = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers={**clave(), "X-Guest-Token": "nunca-emitido"})
    assert r.status_code == 201 and r.headers["x-guest-token"] != "nunca-emitido"


async def test_token_de_sesion_invalido_no_pasa_a_invitado(anonimo, engine, ev):
    vencido = issue_token(KEYPAIR, sub=U1, roles=["customer"], ttl_seconds=-60)
    r = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers={**clave(), "Authorization": f"Bearer {vencido}"})
    assert r.status_code == 401
    assert "x-guest-token" not in r.headers and "set-cookie" not in r.headers
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM reserva WHERE evento_id = :e"), {"e": ev["id"]}).scalar() == 0


async def test_con_sesion_manda_la_sesion(anonimo, engine, ev):
    r1 = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=clave())
    assert r1.status_code == 201
    # El mismo navegador inicia sesión: con la cookie de invitado, la reserva es del usuario.
    r2 = await anonimo.post(RESERVAS, json=asiento(ev, 1), headers={**clave(), **sesion()})
    assert r2.status_code == 201 and "x-guest-token" not in r2.headers
    assert fila(engine, r2.json()["reserva_id"]) == (uuid.UUID(U1), None)
    # Sigue viendo la reserva que hizo como invitado.
    r3 = await anonimo.get(f"{RESERVAS}/{r1.json()['reserva_id']}", headers=sesion())
    assert r3.status_code == 200


@pytest.mark.parametrize("roles", [("admin",), ("admin", "customer"), ("event_owner", "customer")])
async def test_admin_o_event_owner_no_reservan_aunque_traigan_token(anonimo, ev, roles):
    r1 = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=clave())
    r = await anonimo.post(
        RESERVAS,
        json=asiento(ev, 1),
        headers={**clave(), **sesion(roles), "X-Guest-Token": r1.headers["x-guest-token"]},
    )
    assert r.status_code == 403 and r.json()["detail"] == "Tu usuario no puede comprar entradas"


async def test_tercera_reserva_activa(anonimo, ev):
    for i in (0, 1):
        assert (await anonimo.post(RESERVAS, json=asiento(ev, i), headers=clave())).status_code == 201
    k = clave()
    r = await anonimo.post(RESERVAS, json=asiento(ev, 2), headers=k)
    assert r.status_code == 409 and r.json()["code"] == "TOO_MANY_ACTIVE_RESERVATIONS"
    disponibles = (await anonimo.get(f"/api/v1/events/{ev['id']}/availability")).json()
    estado = {a["asiento_evento_id"]: a["estado"] for a in disponibles["sectores"][0]["asientos"]}
    assert estado[ev["asientos"][2]] == "DISPONIBLE"


async def test_reintento_idempotente_al_limite(anonimo, ev):
    k = clave()
    r1 = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=k)
    await anonimo.post(RESERVAS, json=asiento(ev, 1), headers=clave())
    r = await anonimo.post(RESERVAS, json=asiento(ev, 0), headers=k)
    assert r.status_code == 200 and r.json()["reserva_id"] == r1.json()["reserva_id"]


async def test_cookie_secure_y_dominio_segun_la_configuracion(container, ev):
    container.settings = replace(container.settings, cookie_secure=True, cookie_domain="tiketear.example")
    async with cliente(container) as c:
        r = await c.post(RESERVAS, json=asiento(ev, 0), headers=clave())
    assert r.status_code == 201
    cookie = r.headers["set-cookie"]
    assert "Secure" in cookie and "Domain=tiketear.example" in cookie


# --- límites por IP --------------------------------------------------------------------------------


@pytest.fixture
def con_limites_bajos(container):
    s = container.settings
    container.settings = replace(s, invitado_reservas_por_ip=2, invitado_tokens_por_ip=1)
    container.__dict__.pop("limitador_invitados", None)  # se vuelve a armar con estos límites
    return container


async def test_429_por_reservas_desde_una_ip(con_limites_bajos, ev):
    async with cliente(con_limites_bajos) as c:
        for i in (0, 1):
            assert (await c.post(RESERVAS, json=asiento(ev, i), headers=clave())).status_code == 201
        # La tercera supera el límite de la IP antes de llegar al de reservas activas.
        r = await c.post(RESERVAS, json=asiento(ev, 2), headers=clave())
    assert r.status_code == 429 and r.json()["code"] == "TOO_MANY_REQUESTS"
    assert 0 < int(r.headers["retry-after"]) <= 600


async def test_429_por_tokens_desde_una_ip_sin_emitir(con_limites_bajos, engine, ev):
    ip = next(_ips)
    async with cliente(con_limites_bajos, ip) as c:
        assert (await c.post(RESERVAS, json=asiento(ev, 0), headers=clave())).status_code == 201
    with engine.connect() as conn:
        tokens_antes = conn.execute(text("SELECT count(*) FROM token_invitado")).scalar()
    async with cliente(con_limites_bajos, ip) as c:  # otro navegador, misma IP, sin token
        r = await c.post(RESERVAS, json=asiento(ev, 1), headers=clave())
    assert r.status_code == 429 and "retry-after" in r.headers and "x-guest-token" not in r.headers
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM token_invitado")).scalar() == tokens_antes
        rechazo = conn.execute(
            text(
                "SELECT usuario_id, invitado_id FROM intento_reserva WHERE evento_id = :e AND codigo_error = 'TOO_MANY_REQUESTS'"
            ),
            {"e": ev["id"]},
        ).one()
    assert tuple(rechazo) == (None, None)


async def test_los_limites_por_ip_no_aplican_con_sesion(con_limites_bajos, ev):
    async with cliente(con_limites_bajos) as c:
        for i in range(4):
            r = await c.post(RESERVAS, json=asiento(ev, i), headers={**clave(), **sesion()})
            assert r.status_code == 201


# --- GET /api/v1/reservations/{id} ------------------------------------------------------------------


async def test_consultar_como_invitado(container, ev):
    async with cliente(container) as dueño, cliente(container) as otro:
        r = await dueño.post(RESERVAS, json=asiento(ev, 0), headers=clave())
        rid = r.json()["reserva_id"]
        await otro.post(RESERVAS, json=asiento(ev, 1), headers=clave())
        assert (await dueño.get(f"{RESERVAS}/{rid}")).status_code == 200
        r = await otro.get(f"{RESERVAS}/{rid}")
        assert r.status_code == 404 and r.json()["code"] == "RESERVATION_NOT_FOUND"
    async with cliente(container) as nadie:
        assert (await nadie.get(f"{RESERVAS}/{rid}")).status_code == 401
        assert (await nadie.get(f"{RESERVAS}/{rid}", headers=sesion(sub=str(uuid.uuid4())))).status_code == 404
        assert (await nadie.get(f"{RESERVAS}/{rid}", headers=sesion(("admin",)))).status_code == 200
        servicio = {"Authorization": f"Bearer {issue_service_token(KEYPAIR, 'payments', roles=['customer'])}"}
        assert (await nadie.get(f"{RESERVAS}/{rid}", headers=servicio)).status_code == 403


# --- GET /api/v1/invitado/sesion --------------------------------------------------------------------


def guardar(engine, creado_en):
    emitido = emitir_token(creado_en, timedelta(hours=24))
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        repo.guardar_token(emitido.fila)
    return emitido.token


async def test_entrega_correcta(anonimo, container, engine, logs):
    token = guardar(engine, datetime.now(UTC) - timedelta(seconds=10))
    r = await anonimo.get("/api/v1/invitado/sesion", params={"token": token, "next": "/reservas/42"})
    assert r.status_code == 303
    assert r.headers["location"] == f"{container.settings.sales_ui_url}/reservas/42"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"tiketear_invitado={token};") and "HttpOnly" in cookie
    assert "x-guest-token" not in r.headers
    salida = logs()
    assert '"path": "/api/v1/invitado/sesion"' in salida and "token=***" in salida
    assert token not in salida  # el parámetro token se enmascara en el registro


@pytest.mark.parametrize("token", ["viejo", "desconocido", "vencido"])
async def test_entrega_sin_cookie(anonimo, container, engine, token):
    ahora = datetime.now(UTC)
    valor = {
        "viejo": lambda: guardar(engine, ahora - timedelta(minutes=5)),
        "desconocido": lambda: "nunca-emitido",
        "vencido": lambda: guardar(engine, ahora - timedelta(hours=25)),
    }[token]()
    r = await anonimo.get("/api/v1/invitado/sesion", params={"token": valor, "next": "/reservas/42"})
    assert r.status_code == 303 and r.headers["location"].endswith("/reservas/42")
    assert "set-cookie" not in r.headers


@pytest.mark.parametrize("destino", ["https://otro.sitio/", "//otro.sitio/", "/\\otro.sitio", "", "reservas/1"])
async def test_entrega_no_redirige_afuera(anonimo, container, destino):
    r = await anonimo.get("/api/v1/invitado/sesion", params={"next": destino})
    assert r.status_code == 303 and r.headers["location"] == f"{container.settings.sales_ui_url}/"
