"""4.1-4.5 de etapa1-payments-core con PostgreSQL y Redis: gateways simulados, fallas, webhooks,
página de pago y circuit breaker compartido."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import KEYPAIR
from reflex.istate.data import ReflexURL

import payments.container as container_module
from payments.container import Container
from payments.domain.puertos import GatewayNoDisponible
from payments.fake_gateways import webhooks as webhooks_module
from payments.fake_gateways.protocolo import verificar_webhook
from payments.infrastructure.gateways import GatewayResiliente, HttpGateway, crear_breaker
from payments.infrastructure.redis_client import crear_cliente_redis
from payments.presentation.api.app import create_app
from payments.presentation.pages.fake_gateway import FakeGatewayState
from payments.settings import FallasGateway, PaymentsSettings
from ticketera_auth import StaticKeyProvider, load_config

pytestmark = pytest.mark.integration

RESULTADO = "http://localhost:3004/checkout/i-1/resultado"


class Receptor:
    """`POST /api/v1/webhooks/<gw>` simulado: guarda lo recibido y responde los códigos indicados."""

    def __init__(self, *codigos: int) -> None:
        self.codigos = list(codigos or (200,))
        self.recibidos: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.recibidos.append(request)
        return httpx.Response(self.codigos.pop(0) if len(self.codigos) > 1 else self.codigos[0])


@pytest.fixture
def receptor():
    return Receptor()


@pytest.fixture
def c(db, database_url, redis_url, redis_client, receptor) -> Container:
    container = Container(
        PaymentsSettings(database_url=database_url, redis_url=redis_url),
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        webhook_transport=httpx.MockTransport(receptor),
    )
    container.enviador_webhooks.espera_inicial = 0
    return container


@pytest.fixture
async def api(c):
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def crear(api, gateway="mercadopago", clave="k1", monto="15000.00"):
    return await api.post(
        f"/fake-gw/{gateway}/api/cobros",
        json={"monto": monto, "moneda": "ARS", "descripcion": "Recital X", "return_url": RESULTADO},
        headers={"X-Idempotency-Key": clave},
    )


async def esperar_webhooks():
    await asyncio.gather(*list(webhooks_module._pendientes))


# --- 4.1: API del gateway simulado ----------------------------------------------------------------


async def test_creacion_idempotente_y_consulta(api):
    primero, segundo = await crear(api), await crear(api)

    assert primero.status_code == segundo.status_code == 201
    body = primero.json()
    assert body["referencia"].startswith("fmp_") and body["estado"] == "iniciado"
    assert body["url_pago"] == f"http://localhost:3004/fake-gw/mercadopago/pagar/{body['referencia']}"
    assert segundo.json()["referencia"] == body["referencia"]  # misma clave, mismo cobro
    assert (await crear(api, "modo")).json()["referencia"].startswith("fmo_")

    consulta = await api.get(f"/fake-gw/mercadopago/api/cobros/{body['referencia']}")
    assert consulta.json()["estado"] == "iniciado"
    assert (await api.get("/fake-gw/mercadopago/api/cobros/no-existe")).status_code == 404
    assert (await api.get("/fake-gw/otro/api/cobros/x")).status_code == 404


async def test_creacion_sin_clave(api):
    response = await api.post(
        "/fake-gw/modo/api/cobros", json={"monto": "1", "moneda": "ARS", "descripcion": "x", "return_url": "u"}
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("monto", "estado"), [("1000.13", "rechazado"), ("1000.99", "pendiente"), ("1000.00", "aprobado")]
)
async def test_resolucion_automatica_con_montos_de_prueba(api, receptor, monto, estado):
    ref = (await crear(api, monto=monto)).json()["referencia"]

    response = await api.post(f"/fake-gw/mercadopago/api/cobros/{ref}/resolver-automatico")
    await esperar_webhooks()

    assert response.json()["estado"] == estado
    assert len(receptor.recibidos) == 1


# --- 4.2: webhooks firmados -------------------------------------------------------------------------


@pytest.mark.parametrize("gateway", ["mercadopago", "modo"])
async def test_webhook_firmado_de_cada_variante(c, receptor, gateway):
    assert await c.enviador_webhooks.enviar(gateway, "ref-1", "aprobado")

    [request] = receptor.recibidos
    assert request.url.path == f"/api/v1/webhooks/{gateway}"
    assert verificar_webhook(gateway, request.headers, request.content, c.settings.webhook_secrets[gateway]) == "ref-1"


async def test_webhook_se_reintenta_ante_503(c):
    receptor = Receptor(503, 503, 200)
    c.enviador_webhooks.transport = httpx.MockTransport(receptor)

    assert await c.enviador_webhooks.enviar("modo", "ref-1", "aprobado")
    assert len(receptor.recibidos) == 3


# --- 4.3: fallas inyectables -------------------------------------------------------------------------


def test_inicializacion_desde_env_no_pisa(c):
    c.fallas.inicializar({"mercadopago": FallasGateway(caido=True)})
    c.fallas.guardar("mercadopago", FallasGateway(latencia_ms=10))

    c.fallas.inicializar({"mercadopago": FallasGateway(caido=True)})  # reinicio de payments

    assert c.fallas.obtener("mercadopago") == FallasGateway(latencia_ms=10)


def test_clave_de_las_fallas(c, redis_client):
    c.fallas.guardar("modo", FallasGateway(latencia_ms=500))

    assert redis_client.hget("payments:simulador_de_pagos:modo:fallas", "latencia_ms") == "500"
    assert not redis_client.keys("payments:fakegw:*")


async def test_gateway_caido_responde_503(c, api):
    c.fallas.guardar("mercadopago", FallasGateway(caido=True))

    assert (await crear(api)).status_code == 503
    assert (await crear(api, "modo")).status_code == 201


async def test_latencia_inyectada(c, api):
    c.fallas.guardar("modo", FallasGateway(latencia_ms=300))
    inicio = asyncio.get_running_loop().time()

    await crear(api, "modo")

    assert asyncio.get_running_loop().time() - inicio >= 0.3


async def test_tasa_de_error(c, api):
    c.fallas.guardar("modo", FallasGateway(tasa_error=1.0))

    assert (await crear(api, "modo")).status_code == 500


async def test_webhooks_perdidos(c, receptor):
    c.fallas.guardar("modo", FallasGateway(perder_webhooks=True))

    assert not await c.enviador_webhooks.enviar("modo", "ref-1", "aprobado")
    assert receptor.recibidos == []


# --- 4.4: página de pago ------------------------------------------------------------------------------


def estado_pagina(gateway: str, ref: str):
    s = SimpleNamespace(
        estado="cargando",
        gw="",
        ref_cobro="",
        etiqueta="",
        monto_texto="",
        descripcion="",
        cobro_estado="",
        return_url="",
    )
    s.router = SimpleNamespace(url=ReflexURL(f"http://localhost:3004/fake-gw/{gateway}/pagar/{ref}"))
    s._cargar = lambda: FakeGatewayState._cargar(s)
    return s


def redirect_a(evento) -> str:
    return json.loads(dict((k._js_expr, v._js_expr) for k, v in evento.args)["path"])


@pytest.fixture
def usar(c, monkeypatch):
    monkeypatch.setattr(container_module, "get_container", lambda: c)


async def test_pagina_muestra_el_cobro(api, usar):
    ref = (await crear(api, "modo")).json()["referencia"]
    s = estado_pagina("modo", ref)

    await FakeGatewayState.on_load.fn(s)

    assert s.estado == "ok" and s.etiqueta == "MODO (simulado)" and s.monto_texto == "$ 15.000,00"


async def test_pagina_de_cobro_inexistente(usar):
    s = estado_pagina("modo", "no-existe")
    await FakeGatewayState.on_load.fn(s)
    assert s.estado == "no_encontrado"


@pytest.mark.parametrize("accion", ["aprobar", "rechazar", "pendiente"])
async def test_accion_manda_webhook_y_vuelve_al_resultado(api, usar, receptor, accion):
    ref = (await crear(api)).json()["referencia"]
    s = estado_pagina("mercadopago", ref)

    evento = await FakeGatewayState.accion.fn(s, accion)
    await esperar_webhooks()

    assert redirect_a(evento) == RESULTADO
    assert len(receptor.recibidos) == 1
    assert s.cobro_estado == {"aprobar": "aprobado", "rechazar": "rechazado", "pendiente": "pendiente"}[accion]


async def test_abandonar_vuelve_al_checkout_sin_webhook(api, usar, receptor):
    ref = (await crear(api)).json()["referencia"]
    s = estado_pagina("mercadopago", ref)

    evento = await FakeGatewayState.accion.fn(s, "abandonar")

    assert redirect_a(evento) == "http://localhost:3004/checkout/i-1"
    assert receptor.recibidos == []
    assert (await api.get(f"/fake-gw/mercadopago/api/cobros/{ref}")).json()["estado"] == "abandonado"


async def test_accion_repetida_no_cambia_nada(api, usar, receptor):
    ref = (await crear(api)).json()["referencia"]
    s = estado_pagina("mercadopago", ref)
    await FakeGatewayState.accion.fn(s, "aprobar")
    await esperar_webhooks()

    for accion in ("rechazar", "aprobar", "abandonar"):
        assert await FakeGatewayState.accion.fn(estado_pagina("mercadopago", ref), accion) is None
    await esperar_webhooks()
    assert len(receptor.recibidos) == 1


async def test_pendiente_que_despues_se_aprueba(api, usar, receptor):
    ref = (await crear(api, "modo")).json()["referencia"]
    await FakeGatewayState.accion.fn(estado_pagina("modo", ref), "pendiente")

    await FakeGatewayState.accion.fn(estado_pagina("modo", ref), "aprobar")
    await esperar_webhooks()

    assert (await api.get(f"/fake-gw/modo/api/cobros/{ref}")).json()["estado"] == "aprobado"
    assert len(receptor.recibidos) == 2


# --- 4.5: circuito compartido en Redis ------------------------------------------------------------------


def test_el_estado_del_circuito_se_comparte_entre_procesos(redis_url, redis_client):
    def gateway():
        client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
        breaker = crear_breaker("mercadopago", crear_cliente_redis(redis_url, decode_responses=False))
        return GatewayResiliente(
            HttpGateway("mercadopago", "http://p", "s" * 16, client=client), breaker, esperar=False, intentos=1
        )

    proceso_a, proceso_b = gateway(), gateway()
    for _ in range(5):
        with pytest.raises(GatewayNoDisponible):
            proceso_a.consultar("x")

    assert proceso_b.estado_circuito() == "abierto"
    assert any("payments:breaker:mercadopago" in k for k in redis_client.keys("*"))
