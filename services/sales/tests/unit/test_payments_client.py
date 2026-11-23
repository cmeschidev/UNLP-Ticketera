"""Cliente de payments: contrato `payments/payment-intents`, token, reintentos y circuit breaker."""

import asyncio
import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pybreaker
import pytest
from fabricas import AHORA, OWNER
from structlog.contextvars import bound_contextvars

from sales.domain.compras import EstadoIntento, PedidoDeIntento
from sales.domain.errores import PagosNoDisponible, PagosRechazo, TokenRechazado
from sales.infrastructure.payments_client import PagosHttp, PagosResiliente, TokenDeServicio, crear_breaker

BASE = "http://payments:8004"
CLAVE = uuid.UUID("44444444-4444-4444-8444-444444444444")
PEDIDO = PedidoDeIntento(
    orden_id="900",
    cliente_id="22222222-2222-4222-8222-222222222222",
    monto="39000.00",
    moneda="ARS",
    evento_id="101",
    owner_id=str(OWNER),
    evento_nombre="Recital X",
    fin_evento=AHORA + timedelta(days=30),
    descripcion="1 Platea, 3 Campo",
    return_url="http://localhost:3003/compra/900",
    vence_en=AHORA + timedelta(minutes=10),
)


def intento(estado="pendiente", **kw) -> dict:
    base = {
        "intento_id": "int-1",
        "orden_id": "900",
        "estado": estado,
        "monto": "39000.00",
        "moneda": "ARS",
        "gateway": None,
        "checkout_url": "http://localhost:3004/checkout/int-1",
        "vence_en": (AHORA + timedelta(minutes=10)).isoformat(),
        "aprobado_en": None,
    }
    return {**base, **kw}


class Payments:
    """Payments simulado: responde en orden las respuestas dadas y registra los pedidos."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.pedidos: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        r = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(r, Exception):
            raise r
        return r


def http(p: Payments, token: TokenDeServicio | None = None) -> PagosHttp:
    return PagosHttp(
        BASE, token=token or TokenDeServicio("tok-1"), client=httpx.Client(transport=httpx.MockTransport(p))
    )


def resiliente(p: Payments, *, breaker=None, token=None) -> PagosResiliente:
    return PagosResiliente(http(p, token), breaker or crear_breaker(None), esperar=False)


# --- 4.1 contrato ----------------------------------------------------------------------------


def test_crear_intento_envia_el_contrato():
    p = Payments(httpx.Response(201, json=intento()))
    with bound_contextvars(request_id="req-42"):
        r = http(p).crear_intento(PEDIDO, CLAVE)
    pedido = p.pedidos[0]
    assert (pedido.method, str(pedido.url)) == ("POST", f"{BASE}/api/v1/intentos-de-pago")
    assert pedido.headers["Idempotency-Key"] == str(CLAVE)
    assert pedido.headers["Authorization"] == "Bearer tok-1"
    assert pedido.headers["X-Request-ID"] == "req-42"
    cuerpo = json.loads(pedido.content)
    assert cuerpo == {
        "orden_id": "900",
        "cliente_id": PEDIDO.cliente_id,
        "monto": "39000.00",
        "moneda": "ARS",
        "evento_id": "101",
        "owner_id": str(OWNER),
        "evento_nombre": "Recital X",
        "fin_evento": PEDIDO.fin_evento.isoformat(),
        "descripcion": "1 Platea, 3 Campo",
        "return_url": "http://localhost:3003/compra/900",
        "vence_en": PEDIDO.vence_en.isoformat(),
    }
    assert (r.intento_id, r.estado, r.checkout_url) == (
        "int-1",
        EstadoIntento.PENDIENTE,
        "http://localhost:3004/checkout/int-1",
    )
    assert str(r.monto) == "39000.00"


def test_consultar_intento_aprobado():
    aprobado = datetime(2026, 11, 22, 12, 5, tzinfo=UTC)
    p = Payments(httpx.Response(200, json=intento("aprobado", gateway="mercadopago", aprobado_en=aprobado.isoformat())))
    r = http(p).consultar_intento("int-1")
    assert (p.pedidos[0].method, p.pedidos[0].url.path) == ("GET", "/api/v1/intentos-de-pago/int-1")
    assert (r.estado, r.gateway, r.aprobado_en) == (EstadoIntento.APROBADO, "mercadopago", aprobado)


@pytest.mark.parametrize("status", [404, 409, 422])
def test_4xx_es_rechazo(status):
    with pytest.raises(PagosRechazo) as exc:
        http(Payments(httpx.Response(status, json={"detail": "x"}))).crear_intento(PEDIDO, CLAVE)
    assert exc.value.status_code == status and not isinstance(exc.value, TokenRechazado)


@pytest.mark.parametrize(
    "cuerpo",
    [
        {k: v for k, v in intento().items() if k != "checkout_url"},
        intento(estado="raro"),
        intento(monto="no-es-numero"),
        intento(vence_en="2026-11-22T12:00:00"),
        intento(orden_id="otra"),
    ],
)
def test_respuesta_fuera_de_contrato(cuerpo):
    with pytest.raises(PagosRechazo):
        http(Payments(httpx.Response(201, json=cuerpo))).crear_intento(PEDIDO, CLAVE)


def test_cuerpo_que_no_es_json():
    with pytest.raises(PagosRechazo):
        http(Payments(httpx.Response(200, text="<html>"))).consultar_intento("int-1")


def test_otro_intento_en_la_consulta():
    with pytest.raises(PagosRechazo):
        http(Payments(httpx.Response(200, json=intento(intento_id="int-9")))).consultar_intento("int-1")


@pytest.mark.parametrize(
    "falla", [httpx.Response(503), httpx.Response(500), httpx.ConnectError("x"), httpx.ReadTimeout("x")]
)
def test_red_o_5xx_es_no_disponible(falla):
    with pytest.raises(PagosNoDisponible):
        http(Payments(falla)).crear_intento(PEDIDO, CLAVE)


# --- 4.1 reintentos y breaker -----------------------------------------------------------------


def test_503_seguido_de_201_reintenta():
    p = Payments(httpx.Response(503), httpx.Response(201, json=intento()))
    assert resiliente(p).crear_intento(PEDIDO, CLAVE).intento_id == "int-1"
    assert len(p.pedidos) == 2
    assert {r.headers["Idempotency-Key"] for r in p.pedidos} == {str(CLAVE)}


def test_timeout_agota_los_reintentos():
    p = Payments(httpx.ReadTimeout("x"))
    with pytest.raises(PagosNoDisponible):
        resiliente(p).consultar_intento("int-1")
    assert len(p.pedidos) == 3


def test_4xx_no_se_reintenta_ni_abre_el_circuito():
    breaker = crear_breaker(None)
    p = Payments(httpx.Response(422, json={}))
    for _ in range(6):
        with pytest.raises(PagosRechazo):
            resiliente(p, breaker=breaker).crear_intento(PEDIDO, CLAVE)
    assert len(p.pedidos) == 6 and breaker.current_state == pybreaker.STATE_CLOSED


def test_circuito_abierto_no_llama_a_payments():
    breaker = crear_breaker(None)
    p = Payments(httpx.Response(503))
    cliente = resiliente(p, breaker=breaker)
    for _ in range(5):
        with pytest.raises(PagosNoDisponible):
            cliente.consultar_intento("int-1")
    assert breaker.current_state == pybreaker.STATE_OPEN and cliente.circuito_abierto
    llamadas = len(p.pedidos)
    with pytest.raises(PagosNoDisponible):
        cliente.consultar_intento("int-1")
    assert len(p.pedidos) == llamadas


# --- 4.2 token de servicio --------------------------------------------------------------------


def _en_hilo_con_loop(fn):
    """Corre `fn` en un hilo mientras un event loop atiende las corrutinas de renovación."""
    loop = asyncio.new_event_loop()
    hilo_loop = threading.Thread(target=loop.run_forever, daemon=True)
    hilo_loop.start()
    try:
        return fn(loop)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        hilo_loop.join(2)
        loop.close()


def test_401_renueva_el_token_una_vez():
    renovados = []

    async def renovar(viejo):
        renovados.append(viejo)
        return "tok-2"

    p = Payments(httpx.Response(401), httpx.Response(200, json=intento()))

    def correr(loop):
        return http(p, TokenDeServicio("tok-1", renovar, loop)).consultar_intento("int-1")

    assert _en_hilo_con_loop(correr).intento_id == "int-1"
    assert renovados == ["tok-1"]
    assert [r.headers["Authorization"] for r in p.pedidos] == ["Bearer tok-1", "Bearer tok-2"]


def test_segundo_401_es_rechazo():
    async def renovar(viejo):
        return "tok-2"

    p = Payments(httpx.Response(401))

    def correr(loop):
        with pytest.raises(PagosRechazo):
            http(p, TokenDeServicio("tok-1", renovar, loop)).crear_intento(PEDIDO, CLAVE)

    _en_hilo_con_loop(correr)
    assert len(p.pedidos) == 2


def test_token_que_no_se_puede_renovar_es_no_disponible():
    async def renovar(viejo):
        raise RuntimeError("identity caído")

    p = Payments(httpx.Response(401))

    def correr(loop):
        with pytest.raises(PagosNoDisponible):
            http(p, TokenDeServicio("tok-1", renovar, loop)).consultar_intento("int-1")

    _en_hilo_con_loop(correr)
    with pytest.raises(PagosNoDisponible):
        http(Payments(httpx.Response(401))).consultar_intento("int-1")  # sin forma de renovar


def test_el_container_arma_el_cliente_con_el_token_de_servicio():
    from sales.container import Container
    from sales.settings import SalesSettings
    from ticketera_auth import load_config

    class Tokens:
        def __init__(self):
            self.invalidados = []
            self.n = 0

        async def get_token(self):
            self.n += 1
            return f"tok-{self.n}"

        def invalidate(self, token):
            self.invalidados.append(token)

    tokens = Tokens()
    c = Container(SalesSettings(redis_url="redis://127.0.0.1:1/0"), load_config({}), service_tokens=tokens)

    async def armar():
        pagos = await c.pagos()
        nuevo = await asyncio.wait_for(asyncio.to_thread(pagos.inner.token.renovar), 5)
        return pagos, nuevo

    pagos, nuevo = asyncio.run(armar())
    assert isinstance(pagos, PagosResiliente)
    assert pagos.inner.base == "http://payments:8004"
    assert (nuevo, tokens.invalidados) == ("tok-2", ["tok-1"])
