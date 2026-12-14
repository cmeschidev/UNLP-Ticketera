"""API "Ver mi compra" y checkout con sesión con los datos de la cuenta, contra PostgreSQL y Redis
reales (etapa2-sales-compra-confirmada, tarea 5.1)."""

import itertools

import pytest
from conftest import borrar_evento, sembrar_evento
from test_api_compras import (
    LoggerQueCaptura,
    checkout,
    pagada,
    pagada_por_invitado,
    reserva_de_invitado,
    reservar,
)

from sales.domain.codigo_compra import CodigosDeCompra, formatear
from sales.infrastructure.limitador_redis import PREFIJO_MI_COMPRA

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(99_500))
URL = "/api/v1/orders/consulta"
EMAIL = "ana@example.com"
MENSAJE = "No encontramos una compra con esos datos"


@pytest.fixture
def ev(engine):
    e = sembrar_evento(engine, next(_ids))
    yield e
    borrar_evento(engine, e["id"])


@pytest.fixture(autouse=True)
def limites_limpios(container):
    """Las claves de "Ver mi compra" viven en el Redis de la sesión: cada test arranca sin intentos."""
    cliente = container.limitador_mi_compra.client
    for clave in cliente.scan_iter(f"{PREFIJO_MI_COMPRA}:*"):
        cliente.delete(clave)


@pytest.fixture
def pagos(container):
    from test_compras_concurrencia import PagosFalsos

    p = PagosFalsos()
    container._pagos = p
    return p


@pytest.fixture
def notificador(container):
    from test_api_verificacion import NotificadorFalso

    n = NotificadorFalso()
    container._notificador = n
    return n


@pytest.fixture
async def invitado(container):
    from test_api_verificacion import cliente

    async with cliente(container) as c:
        yield c


def codigo_de(container, orden_id: int) -> str:
    return formatear(CodigosDeCompra(container.settings.compra_secret).codigo(orden_id))


async def test_email_y_codigo(client, container, invitado, ev, pagos, notificador):
    orden = await pagada_por_invitado(invitado, container, ev, pagos, notificador)
    r = await client.post(URL, json={"email": EMAIL, "codigo": codigo_de(container, orden["orden_id"])})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["orden"]["orden_id"], cuerpo["orden"]["estado"]) == (orden["orden_id"], "PAGADA")
    assert len(cuerpo["tickets"]) == 1 and cuerpo["evento_nombre"]
    assert r.headers["cache-control"] == "no-store"


async def test_orden_y_codigo_sin_guiones_ni_mayusculas(client, container, invitado, ev, pagos, notificador):
    orden = await pagada_por_invitado(invitado, container, ev, pagos, notificador)
    codigo = codigo_de(container, orden["orden_id"]).replace("-", "").lower()
    r = await client.post(URL, json={"orden_id": orden["orden_id"], "codigo": codigo})
    assert r.status_code == 200 and r.json()["orden"]["orden_id"] == orden["orden_id"]
    r = await client.post(URL, json={"email": "Ana@Example.COM", "codigo": codigo})
    assert r.status_code == 200


async def test_consultas_repetidas(client, container, invitado, ev, pagos, notificador):
    orden = await pagada_por_invitado(invitado, container, ev, pagos, notificador)
    cuerpo = {"orden_id": orden["orden_id"], "codigo": codigo_de(container, orden["orden_id"])}
    respuestas = [await client.post(URL, json=cuerpo) for _ in range(8)]
    assert {r.status_code for r in respuestas} == {200}  # los aciertos no cuentan para el límite


async def test_datos_incorrectos_con_el_mismo_mensaje(client, container, invitado, ev, pagos, notificador):
    orden = await pagada_por_invitado(invitado, container, ev, pagos, notificador)
    oid = orden["orden_id"]
    casos = [
        {"email": EMAIL, "codigo": codigo_de(container, oid + 1)},
        {"email": "otro@example.com", "codigo": codigo_de(container, oid)},
        {"orden_id": oid, "codigo": codigo_de(container, oid + 1)},
    ]
    for cuerpo in casos:
        r = await client.post(URL, json=cuerpo)
        assert (r.status_code, r.json()) == (404, {"detail": MENSAJE, "code": "PURCHASE_NOT_FOUND"})


async def test_orden_de_usuario_y_orden_sin_pagar(client, container, invitado, ev, pagos, notificador):
    de_usuario = await pagada(client, container, ev, pagos, asiento=1)
    r = await client.post(URL, json={"orden_id": de_usuario["orden_id"], "codigo": codigo_de(container, 1)})
    assert r.status_code == 404

    from test_api_compras import checkout_invitado, verificado

    rid = await reserva_de_invitado(invitado, ev, asiento=2)
    await verificado(invitado, rid, notificador)
    sin_pagar = (await checkout_invitado(invitado, rid)).json()
    oid = sin_pagar["orden_id"]
    r = await client.post(URL, json={"orden_id": oid, "codigo": codigo_de(container, oid)})
    assert (r.status_code, r.json()["code"]) == (404, "PURCHASE_NOT_FOUND")


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"email": EMAIL},
        {"codigo": "K7QF-M2XP-9R"},
        {"codigo": "K7QF-M2XP-9R", "email": EMAIL, "orden_id": 5},
        {"codigo": "K7Q", "email": EMAIL},
        {"codigo": "K7QF-M2XP-9R", "orden_id": 0},
    ],
)
async def test_solicitud_invalida(client, cuerpo):
    assert (await client.post(URL, json=cuerpo)).status_code == 422


async def test_limites_por_email_aunque_el_codigo_sea_correcto(client, container, invitado, ev, pagos, notificador):
    orden = await pagada_por_invitado(invitado, container, ev, pagos, notificador)
    malo = {"email": EMAIL, "codigo": codigo_de(container, orden["orden_id"] + 1)}
    estados = [(await client.post(URL, json=malo)).status_code for _ in range(5)]
    assert estados == [404] * 5
    r = await client.post(URL, json={"email": EMAIL, "codigo": codigo_de(container, orden["orden_id"])})
    assert (r.status_code, r.json()["code"]) == (429, "TOO_MANY_ATTEMPTS")
    assert 0 < int(r.headers["retry-after"]) <= container.settings.mi_compra_ventana_minutos * 60


async def test_limites_por_ip_con_distintos_emails(client):
    estados = []
    for i in range(6):
        r = await client.post(URL, json={"email": f"x{i}@example.com", "codigo": "K7QF-M2XP-9R"})
        estados.append(r.status_code)
    assert estados == [404] * 5 + [429]


async def test_el_codigo_no_aparece_en_los_logs(container, invitado, ev, pagos, notificador, monkeypatch):
    import httpx
    from structlog.testing import capture_logs

    import ticketera_logging.middleware as middleware
    from sales.presentation.api.app import create_app

    orden = await pagada_por_invitado(invitado, container, ev, pagos, notificador)
    codigo = codigo_de(container, orden["orden_id"])
    capturador = LoggerQueCaptura()
    monkeypatch.setattr(middleware, "get_logger", lambda *a, **k: capturador)
    app = create_app(container, run_lifespan=False)
    with capture_logs() as logs:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
            ok = await c.post(URL, json={"email": EMAIL, "codigo": codigo})
            mal = await c.post(URL, json={"orden_id": orden["orden_id"], "codigo": codigo.lower()[::-1]})
    assert (ok.status_code, mal.status_code) == (200, 404)
    http = [e for e in capturador.entradas if e["event"] == "http_request"]
    assert [e["path"] for e in http] == [URL, URL]
    todo = repr(capturador.entradas) + repr(logs)
    for secreto in (codigo, codigo.replace("-", ""), "mi-compra?", EMAIL):
        assert secreto not in todo


# --- checkout con sesión: los datos de la cuenta para la confirmación (design D5) -------------------


async def test_checkout_con_sesion_guarda_nombre_y_email_de_la_cuenta(client, container, ev, pagos):
    from sales.domain.comprador import DatosDeCuenta

    container._cuentas.datos = DatosDeCuenta("Juan Pérez", "juan@example.com")
    rid = await reservar(client, ev, asiento=3, campo=0)
    r = await checkout(client, rid)
    assert r.status_code == 201
    (token,) = container._cuentas.tokens
    assert token.count(".") == 2  # el access token de la sesión
    orden = container.consultar_orden().ejecutar(r.json()["orden_id"], None, True)
    assert (orden.email_comprador, orden.nombre_comprador) == ("juan@example.com", "Juan Pérez")


async def test_checkout_con_sesion_sin_identity_igual_crea_la_orden(client, container, ev, pagos):
    rid = await reservar(client, ev, asiento=4, campo=0)
    r = await checkout(client, rid)
    assert r.status_code == 201
    orden = container.consultar_orden().ejecutar(r.json()["orden_id"], None, True)
    assert orden.cuenta is None
