"""API del comprador invitado y la verificación de su email contra PostgreSQL y Redis reales, con un
notifications falso (etapa2-sales-checkout-invitado, tarea 6.1).

Cada test usa su propio cliente con su IP: los límites por IP viven en el Redis compartido de la sesión.
"""

import itertools
import re
import uuid
from dataclasses import replace

import httpx
import pytest
from conftest import KEYPAIR, borrar_evento, sembrar_evento
from sqlalchemy import text
from test_api_invitado import logs  # noqa: F401 (fixture)
from test_compras_concurrencia import PagosFalsos

from sales.domain.errores import NotificacionesNoDisponibles
from sales.presentation.api.app import create_app
from ticketera_auth.testing import issue_token

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(96_000))  # ids de catalog: texto
_ips = (f"10.30.{n // 250}.{n % 250 + 1}" for n in itertools.count())
RESERVAS = "/api/v1/reservations"
ANA = {"nombre": "Ana", "apellido": "Pérez", "email": "ana@example.com", "telefono": "+5492215550101"}


class NotificadorFalso:
    def __init__(self):
        self.envios = []
        self.falla = False

    def enviar_codigo(self, envio):
        if self.falla:
            raise NotificacionesNoDisponibles("notifications no responde")
        self.envios.append(envio)

    @property
    def ultimo(self) -> str:
        return self.envios[-1].codigo


@pytest.fixture
def notificador(container):
    n = NotificadorFalso()
    container._notificador = n
    return n


@pytest.fixture
def ev(engine):
    e = sembrar_evento(engine, next(_ids))
    yield e
    borrar_evento(engine, e["id"])


def cliente(container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False), client=(next(_ips), 1234))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


@pytest.fixture
async def invitado(container):
    async with cliente(container) as c:
        yield c


@pytest.fixture
async def otro(container):
    async with cliente(container) as c:
        yield c


def clave() -> dict:
    return {"Idempotency-Key": str(uuid.uuid4())}


def sesion(roles=("customer",), sub=None) -> dict:
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub=sub or str(uuid.uuid4()), roles=list(roles))}"}


async def reservar(c, ev, i=0, headers=None) -> int:
    cuerpo = {
        "evento_id": ev["id"],
        "items": [{"sector_evento_id": ev["platea"], "asiento_evento_id": ev["asientos"][i]}],
    }
    r = await c.post(RESERVAS, json=cuerpo, headers={**clave(), **(headers or {})})
    assert r.status_code == 201, r.text
    return r.json()["reserva_id"]


def url(rid, sufijo="") -> str:
    return f"{RESERVAS}/{rid}/comprador{sufijo}"


async def guardar(c, rid, datos=ANA, **kw):
    return await c.put(url(rid), json=datos, **kw)


async def verificar(c, rid, codigo, **kw):
    return await c.post(url(rid, "/verificacion"), json={"codigo": codigo}, **kw)


def fila(engine, rid):
    with engine.connect() as conn:
        return conn.execute(text("SELECT * FROM verificacion_comprador WHERE reserva_id = :r"), {"r": rid}).one()


def mover(engine, rid, **columnas):
    """Corre al pasado los instantes de la verificación (`columna=intervalo`), en lugar de esperar."""
    sets = ", ".join(f"{col} = {col} - interval '{intervalo}'" for col, intervalo in columnas.items())
    with engine.begin() as conn:
        conn.execute(text(f"UPDATE verificacion_comprador SET {sets} WHERE reserva_id = :r"), {"r": rid})


def otro_codigo(codigo: str) -> str:
    return f"{(int(codigo) + 1) % 1_000_000:06d}"


# --- PUT /comprador ----------------------------------------------------------------------------------


async def test_guardar_manda_el_codigo(invitado, engine, ev, notificador):
    rid = await reservar(invitado, ev)
    r = await guardar(invitado, rid)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert {k: body[k] for k in ANA} == ANA
    assert body["verificacion"] == "PENDIENTE" and body["codigo_vence_en"] and body["reenvio_desde"]
    (envio,) = notificador.envios
    assert re.fullmatch(r"\d{6}", envio.codigo) and envio.email == ANA["email"] and envio.nombre == "Ana"
    assert envio.vigencia_minutos == 10
    guardada = fila(engine, rid)
    assert guardada.hash_codigo and envio.codigo not in repr(guardada)
    assert guardada.intentos_fallidos == 0 and guardada.verificado_en is None


async def test_mismos_datos_no_mandan_otro_codigo(invitado, ev, notificador):
    rid = await reservar(invitado, ev)
    await guardar(invitado, rid)
    r = await guardar(invitado, rid)
    assert r.status_code == 200 and len(notificador.envios) == 1


async def test_datos_nuevos_antes_de_tiempo(invitado, engine, ev, notificador):
    rid = await reservar(invitado, ev)
    await guardar(invitado, rid)
    r = await guardar(invitado, rid, {**ANA, "email": "otra@example.com"})
    assert (r.status_code, r.json()["code"]) == (429, "VERIFICATION_RESEND_TOO_SOON")
    assert 0 < int(r.headers["retry-after"]) <= 60
    mover(engine, rid, enviado_en="61 seconds")
    r = await guardar(invitado, rid, {**ANA, "email": "otra@example.com"})
    assert r.status_code == 200 and r.json()["email"] == "otra@example.com"
    assert [e.email for e in notificador.envios] == [ANA["email"], "otra@example.com"]


@pytest.mark.parametrize(
    "cambio",
    [{"email": "sin-arroba"}, {"telefono": "221-555"}, {"nombre": ""}, {"apellido": None}],
)
async def test_datos_invalidos(invitado, ev, notificador, cambio):
    rid = await reservar(invitado, ev)
    r = await guardar(invitado, rid, {**ANA, **cambio})
    assert r.status_code == 422 and notificador.envios == []


async def test_sin_telefono(invitado, ev, notificador):
    rid = await reservar(invitado, ev)
    datos = {k: v for k, v in ANA.items() if k != "telefono"}
    r = await guardar(invitado, rid, datos)
    assert r.status_code == 200 and r.json()["telefono"] is None


async def test_notifications_no_disponible(invitado, ev, notificador):
    rid = await reservar(invitado, ev)
    notificador.falla = True
    r = await guardar(invitado, rid)
    assert (r.status_code, r.json()["code"]) == (503, "NOTIFICATIONS_UNAVAILABLE")
    assert r.headers["retry-after"] == "5" and r.json()["detail"] == "No pudimos enviar el código, probá de nuevo"
    # El envío fallido no consume el turno: se puede reintentar enseguida.
    notificador.falla = False
    r = await invitado.post(url(rid, "/codigo"))
    assert r.status_code == 202 and len(notificador.envios) == 1


async def test_verificacion_desactivada(container, invitado, ev, notificador):
    container.settings = replace(container.settings, verificacion_email=False)
    rid = await reservar(invitado, ev)
    r = await guardar(invitado, rid)
    assert r.status_code == 200 and r.json()["verificacion"] == "VERIFICADA"
    assert r.json()["codigo_vence_en"] is None and notificador.envios == []


# --- autorización ------------------------------------------------------------------------------------


async def test_sin_token_otro_token_y_sesion(container, invitado, otro, ev, notificador):
    rid = await reservar(invitado, ev)
    await reservar(otro, ev, 1)  # el otro cliente ya tiene su propio token
    async with cliente(container) as sin_nada:
        for r in (
            await guardar(sin_nada, rid),
            await sin_nada.post(url(rid, "/codigo")),
            await verificar(sin_nada, rid, "123456"),
        ):
            assert (r.status_code, r.json()["code"]) == (401, "UNAUTHENTICATED")
            assert r.headers["www-authenticate"] == "Bearer"
        # Una sesión sin token de invitado no alcanza: los datos son del comprador de la reserva.
        assert (await guardar(sin_nada, rid, headers=sesion())).status_code == 401
    ajena = await guardar(otro, rid)
    inexistente = await guardar(invitado, 999_999_999)
    assert ajena.status_code == inexistente.status_code == 404
    assert ajena.json()["code"] == inexistente.json()["code"] == "RESERVATION_NOT_FOUND"
    assert notificador.envios == []


async def test_reserva_de_usuario(invitado, ev, notificador):
    await reservar(invitado, ev, 1)  # el cliente obtiene su token de invitado
    rid = await reservar(invitado, ev, headers=sesion())
    r = await guardar(invitado, rid)  # trae su token de invitado, pero la reserva es de un usuario
    assert (r.status_code, r.json()["code"]) == (404, "RESERVATION_NOT_FOUND")


async def test_reserva_con_orden(container, invitado, ev, notificador):
    container._pagos = PagosFalsos()
    rid = await reservar(invitado, ev)
    await guardar(invitado, rid)
    await verificar(invitado, rid, notificador.ultimo)
    assert (await invitado.post(f"{RESERVAS}/{rid}/checkout", headers=clave())).status_code == 201
    for r in (await guardar(invitado, rid, {**ANA, "nombre": "Otra"}), await invitado.post(url(rid, "/codigo"))):
        assert (r.status_code, r.json()["code"]) == (409, "RESERVATION_NOT_PAYABLE")


# --- POST /comprador/codigo --------------------------------------------------------------------------


async def test_reenvio(invitado, engine, ev, notificador):
    rid = await reservar(invitado, ev)
    sin_datos = await invitado.post(url(rid, "/codigo"))
    assert (sin_datos.status_code, sin_datos.json()["code"]) == (409, "BUYER_DATA_REQUIRED")
    await guardar(invitado, rid)
    primero = notificador.ultimo
    pronto = await invitado.post(url(rid, "/codigo"))
    assert (pronto.status_code, pronto.json()["code"]) == (429, "VERIFICATION_RESEND_TOO_SOON")
    assert "retry-after" in pronto.headers
    await verificar(invitado, rid, otro_codigo(primero))  # un intento fallido
    mover(engine, rid, enviado_en="61 seconds")
    r = await invitado.post(url(rid, "/codigo"))
    assert r.status_code == 202 and r.json()["verificacion"] == "PENDIENTE"
    assert len(notificador.envios) == 2 and notificador.envios[0].clave != notificador.envios[1].clave
    assert fila(engine, rid).intentos_fallidos == 0
    if primero != notificador.ultimo:  # el código anterior dejó de valer
        assert (await verificar(invitado, rid, primero)).status_code == 422


# --- POST /comprador/verificacion --------------------------------------------------------------------


async def test_verificar(invitado, engine, ev, notificador):
    rid = await reservar(invitado, ev)
    await guardar(invitado, rid)
    mal = await verificar(invitado, rid, otro_codigo(notificador.ultimo))
    assert (mal.status_code, mal.json()["code"], mal.json()["intentos_restantes"]) == (
        422,
        "VERIFICATION_CODE_INVALID",
        4,
    )
    ok = await verificar(invitado, rid, notificador.ultimo)
    assert ok.status_code == 200 and ok.json()["verificacion"] == "VERIFICADA"
    assert ok.json()["codigo_vence_en"] is None and ok.json()["reenvio_desde"] is None
    assert fila(engine, rid).verificado_en is not None
    assert (await verificar(invitado, rid, notificador.ultimo)).status_code == 200  # repetir es inocuo


async def test_intentos_agotados(invitado, ev, notificador):
    rid = await reservar(invitado, ev)
    await guardar(invitado, rid)
    malo = otro_codigo(notificador.ultimo)
    restantes = [(await verificar(invitado, rid, malo)).json()["intentos_restantes"] for _ in range(5)]
    assert restantes == [4, 3, 2, 1, 0]
    r = await verificar(invitado, rid, notificador.ultimo)  # ni el código correcto vale
    assert (r.status_code, r.json()["code"]) == (409, "VERIFICATION_ATTEMPTS_EXCEEDED")


async def test_codigo_vencido(invitado, engine, ev, notificador):
    rid = await reservar(invitado, ev)
    await guardar(invitado, rid)
    mover(engine, rid, codigo_vence_en="11 minutes")
    r = await verificar(invitado, rid, notificador.ultimo)
    assert (r.status_code, r.json()["code"]) == (409, "VERIFICATION_CODE_EXPIRED")


async def test_verificar_sin_datos_o_con_formato_invalido(invitado, ev, notificador):
    rid = await reservar(invitado, ev)
    r = await verificar(invitado, rid, "123456")
    assert (r.status_code, r.json()["code"]) == (409, "BUYER_DATA_REQUIRED")
    for codigo in ("12345", "1234567", "12ab56"):
        assert (await verificar(invitado, rid, codigo)).status_code == 422


async def test_la_bitacora_no_registra_codigo_ni_token(invitado, ev, notificador, logs):  # noqa: F811
    rid = await reservar(invitado, ev)
    token = invitado.cookies["tiketear_invitado"]
    await guardar(invitado, rid)
    codigo = notificador.ultimo
    await verificar(invitado, rid, otro_codigo(codigo))
    await verificar(invitado, rid, codigo)
    salida = logs()
    assert "/comprador/verificacion" in salida
    assert codigo not in salida and token not in salida
