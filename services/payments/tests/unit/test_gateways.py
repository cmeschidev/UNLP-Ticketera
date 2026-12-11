"""Grupo 4 de etapa1-payments-core (sin base ni Redis): protocolo de webhooks, montos de prueba,
adaptadores HTTP y resiliencia (timeouts, reintentos y circuit breaker)."""

import json
import time
from decimal import Decimal

import httpx
import pybreaker
import pytest

from payments.domain.pago import EstadoExterno
from payments.domain.puertos import FirmaInvalida, GatewayNoDisponible, GatewayRechazoPedido, PedidoDeCobro
from payments.fake_gateways.fallas import FallasStore
from payments.fake_gateways.protocolo import FirmaNoValida, armar_webhook, verificar_webhook
from payments.fake_gateways.servicio import estado_automatico
from payments.infrastructure.gateways import GatewayResiliente, HttpGateway, crear_breaker
from payments.infrastructure.redis_client import crear_cliente_redis
from payments.settings import FallasGateway

SECRETO = "secreto-de-webhooks-123"
PEDIDO = PedidoDeCobro(
    "cobro-1", Decimal("15000.00"), "ARS", "Recital X", "http://localhost:3004/checkout/i-1/resultado"
)


# --- Protocolo y firmas (4.2) -------------------------------------------------------------------------


@pytest.mark.parametrize("gateway", ["mercadopago", "modo"])
def test_webhook_firmado_se_verifica(gateway):
    cuerpo, headers = armar_webhook(gateway, "ref-1", "aprobado", SECRETO)

    assert verificar_webhook(gateway, headers, cuerpo, SECRETO) == "ref-1"


def test_formatos_de_cada_variante():
    cuerpo_mp, headers_mp = armar_webhook("mercadopago", "fmp_1", "aprobado", SECRETO)
    cuerpo_modo, headers_modo = armar_webhook("modo", "fmo_1", "aprobado", SECRETO)

    assert json.loads(cuerpo_mp) == {"type": "payment", "data": {"id": "fmp_1"}} and "X-Signature" in headers_mp
    assert json.loads(cuerpo_modo) == {"referencia": "fmo_1", "estado": "aprobado"} and "X-Modo-Firma" in headers_modo


@pytest.mark.parametrize("gateway", ["mercadopago", "modo"])
def test_firma_con_otro_secreto(gateway):
    cuerpo, headers = armar_webhook(gateway, "ref-1", "aprobado", "otro-secreto-123456")

    with pytest.raises(FirmaNoValida):
        verificar_webhook(gateway, headers, cuerpo, SECRETO)


@pytest.mark.parametrize("gateway", ["mercadopago", "modo"])
def test_cuerpo_alterado(gateway):
    cuerpo, headers = armar_webhook(gateway, "ref-1", "rechazado", SECRETO)

    with pytest.raises(FirmaNoValida):
        verificar_webhook(gateway, headers, cuerpo.replace(b"ref-1", b"ref-2"), SECRETO)


@pytest.mark.parametrize("headers", [{}, {"X-Signature": "basura"}, {"X-Modo-Firma": ""}])
def test_firma_ausente_o_mal_formada(headers):
    for gateway in ("mercadopago", "modo"):
        with pytest.raises(FirmaNoValida):
            verificar_webhook(gateway, headers, b"{}", SECRETO)


def test_firma_vencida_de_mercadopago():
    cuerpo, headers = armar_webhook("mercadopago", "ref-1", "aprobado", SECRETO, ahora=time.time() - 3600)

    with pytest.raises(FirmaNoValida):
        verificar_webhook("mercadopago", headers, cuerpo, SECRETO)


@pytest.mark.parametrize(
    ("monto", "estado"),
    [("1000.13", "rechazado"), ("1000.99", "pendiente"), ("1000.00", "aprobado"), ("0.13", "rechazado")],
)
def test_montos_de_prueba(monto, estado):
    assert estado_automatico(Decimal(monto)) == estado


def test_fallas_con_redis_caido_no_fallan():
    store = FallasStore(crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2))

    assert store.obtener("mercadopago") == FallasGateway()
    store.inicializar({"mercadopago": FallasGateway(caido=True)})  # no lanza


# --- Adaptador HTTP y resiliencia (4.5) -----------------------------------------------------------------


class Gateway:
    """API de gateway simulada: responde según una lista de comportamientos y cuenta los requests."""

    def __init__(self, *comportamientos):
        self.comportamientos = list(comportamientos)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        c = self.comportamientos.pop(0) if len(self.comportamientos) > 1 else self.comportamientos[0]
        if isinstance(c, Exception):
            raise c
        if c == "ok":
            if request.method == "POST":
                return httpx.Response(
                    201,
                    json={
                        "referencia": "fmp_1",
                        "estado": "iniciado",
                        "monto": "15000.00",
                        "url_pago": "http://p/fmp_1",
                    },
                )
            return httpx.Response(
                200,
                json={"referencia": "fmp_1", "estado": "aprobado", "monto": "15000.00", "url_pago": "http://p/fmp_1"},
            )
        return httpx.Response(c, json={"detail": "x"})


def resiliente(api: Gateway, nombre="mercadopago", intentos=3) -> GatewayResiliente:
    client = httpx.Client(transport=httpx.MockTransport(api))
    inner = HttpGateway(nombre, "http://payments:8004", SECRETO, client=client)
    return GatewayResiliente(inner, crear_breaker(nombre, None), esperar=False, intentos=intentos)


def test_crear_cobro_manda_la_clave_de_idempotencia():
    api = Gateway("ok")

    cobro = resiliente(api).crear_cobro(PEDIDO)

    assert cobro.referencia == "fmp_1" and cobro.url_pago == "http://p/fmp_1"
    [request] = api.requests
    assert request.url.path == "/fake-gw/mercadopago/api/cobros"
    assert request.headers["X-Idempotency-Key"] == "cobro-1"
    assert json.loads(request.content)["monto"] == "15000.00"


def test_error_transitorio_en_la_consulta():
    api = Gateway(503, "ok")

    assert resiliente(api).consultar("fmp_1") is EstadoExterno.APROBADO
    assert len(api.requests) == 2


def test_reintento_al_crear_usa_la_misma_clave():
    api = Gateway(httpx.ReadTimeout("perdida"), "ok")

    resiliente(api).crear_cobro(PEDIDO)

    assert [r.headers["X-Idempotency-Key"] for r in api.requests] == ["cobro-1", "cobro-1"]


def test_timeout_agota_los_reintentos():
    api = Gateway(httpx.ReadTimeout("lento"))

    with pytest.raises(GatewayNoDisponible):
        resiliente(api).consultar("fmp_1")
    assert len(api.requests) == 3


def test_4xx_no_se_reintenta_ni_abre_el_circuito():
    api = Gateway(404)
    gw = resiliente(api)

    for _ in range(7):
        with pytest.raises(GatewayRechazoPedido):
            gw.consultar("x")
    assert len(api.requests) == 7 and gw.estado_circuito() == "cerrado"


def test_circuito_se_abre_tras_5_fallas():
    api = Gateway(503)
    gw = resiliente(api, intentos=1)

    for _ in range(5):
        with pytest.raises(GatewayNoDisponible):
            gw.consultar("fmp_1")
    assert gw.estado_circuito() == "abierto" and not gw.disponible()

    with pytest.raises(GatewayNoDisponible):
        gw.consultar("fmp_1")
    assert len(api.requests) == 5  # la sexta falla sin request


def test_un_intento_agotado_cuenta_como_una_falla():
    api = Gateway(503)
    gw = resiliente(api, intentos=3)

    with pytest.raises(GatewayNoDisponible):
        gw.consultar("fmp_1")

    assert len(api.requests) == 3 and gw.breaker.fail_counter == 1


def test_llamada_de_prueba_cierra_el_circuito():
    api = Gateway(503)
    gw = resiliente(api, intentos=1)
    for _ in range(5):
        with pytest.raises(GatewayNoDisponible):
            gw.consultar("fmp_1")
    gw.breaker.reset_timeout = 0  # pasó el tiempo de espera
    assert gw.estado_circuito() == "semiabierto" and gw.disponible()
    api.comportamientos = ["ok"]

    assert gw.consultar("fmp_1") is EstadoExterno.APROBADO
    assert gw.estado_circuito() == "cerrado"


def test_otro_gateway_no_se_afecta():
    mp, modo = resiliente(Gateway(503), "mercadopago", intentos=1), resiliente(Gateway("ok"), "modo")
    for _ in range(5):
        with pytest.raises(GatewayNoDisponible):
            mp.consultar("x")

    assert not mp.disponible() and modo.disponible()
    assert modo.crear_cobro(PEDIDO).referencia == "fmp_1"


def test_verificar_notificacion_del_adaptador():
    gw = resiliente(Gateway("ok"), "modo")
    cuerpo, headers = armar_webhook("modo", "fmo_1", "aprobado", SECRETO)

    assert gw.verificar_notificacion(headers, cuerpo).referencia == "fmo_1"
    with pytest.raises(FirmaInvalida):
        gw.verificar_notificacion({}, cuerpo)


def test_breaker_sin_redis_queda_en_memoria():
    breaker = crear_breaker(
        "mercadopago", crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2, decode_responses=False)
    )

    assert isinstance(breaker._state_storage, pybreaker.CircuitMemoryStorage)


# --- etapa2-payments-checkout-invitado: la cancelación conserva el token del invitado ---------------


def test_cancelar_vuelve_al_checkout_conservando_la_query():
    from payments.presentation.pages.fake_gateway import _checkout_url

    assert _checkout_url("http://localhost:3004/checkout/i-1/resultado?token=abc") == (
        "http://localhost:3004/checkout/i-1?token=abc"
    )
    assert _checkout_url("http://localhost:3004/checkout/i-1/resultado") == "http://localhost:3004/checkout/i-1"
