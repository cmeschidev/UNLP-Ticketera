"""9.1 y 9.2 de etapa1-payments-core: endpoints y página del simulador, con la app real servida
por HTTP y el token de servicio de `payments-simulador` (identity simulado)."""

import asyncio
import types
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from conftest import KEYPAIR
from reflex.istate.data import ReflexURL

import payments.container as container_module
from payments.application import casos as uc
from payments.container import Container
from payments.domain.puertos import GatewayNoDisponible
from payments.infrastructure.outbox import OutboxRelay
from payments.infrastructure.redis_client import crear_cliente_redis
from payments.presentation.api.app import create_app
from payments.presentation.pages.simulador import SimuladorState
from payments.settings import PaymentsSettings
from ticketera_auth import ServiceClientConfig, ServiceTokenProvider, StaticKeyProvider, load_config
from ticketera_auth.testing import fake_token_endpoint, issue_token

pytestmark = pytest.mark.integration

SECRETO = "dev-simulador-secret-change-me"
ADMIN = "u-admin"


def token(*roles, sub=ADMIN) -> str:
    return issue_token(KEYPAIR, sub=sub, roles=list(roles))


@pytest.fixture
def identity():
    return fake_token_endpoint(KEYPAIR, {"payments-simulador": (SECRETO, ["payments:client"])})


@pytest.fixture
def c(servidor, monkeypatch, identity):
    _, container = servidor
    container.__dict__["service_tokens"] = ServiceTokenProvider(
        ServiceClientConfig(client_id="payments-simulador", client_secret=SECRETO), transport=identity
    )
    monkeypatch.setattr(container_module, "get_container", lambda: container)
    return container


@pytest.fixture
async def api(servidor):
    async with httpx.AsyncClient(base_url=servidor[0], timeout=10) as client:
        yield client


# --- 9.1: endpoints ------------------------------------------------------------------------------


async def test_endpoints_del_simulador(api, c):
    admin = {"Authorization": f"Bearer {token('admin')}"}

    assert (await api.get("/api/v1/simulador/fallas/modo", headers=admin)).json()["caido"] is False
    cambio = await api.put("/api/v1/simulador/fallas/modo", json={"caido": True, "latencia_ms": 100}, headers=admin)
    assert cambio.json()["caido"] is True and (await asyncio.to_thread(c.fallas.obtener, "modo")).latencia_ms == 100
    breakers = (await api.get("/api/v1/simulador/breakers", headers=admin)).json()
    assert {b["gateway"]: b["estado"] for b in breakers} == {"mercadopago": "cerrado", "modo": "cerrado"}
    assert (await api.get("/api/v1/simulador/fallas/otro", headers=admin)).status_code == 404
    assert (await api.post("/api/v1/simulador/retenciones/99/forzar-liberacion", headers=admin)).status_code == 404
    assert (await api.get("/api/v1/simulador/linea-de-tiempo/x", headers=admin)).json() == []
    assert (
        await api.get("/api/v1/simulador/breakers", headers={"Authorization": f"Bearer {token('customer')}"})
    ).status_code == 403


async def test_sin_la_variable_los_endpoints_no_existen(db, database_url, redis_url):
    c = Container(
        PaymentsSettings(database_url=database_url, redis_url=redis_url),
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        response = await client.get("/api/v1/simulador/breakers", headers={"Authorization": f"Bearer {token('admin')}"})
    assert response.status_code == 404


# --- 9.2: página ---------------------------------------------------------------------------------


def estado(cookie_header: str):
    s = SimpleNamespace(
        estado="cargando",
        owners=[],
        owner_id="",
        evento_id="sim-evento-1",
        evento_nombre="Recital X",
        fin_evento="",
        monto="15000.00",
        mensaje="",
        mensaje_ok=False,
        ordenes=[],
        seleccionado="",
        checkout_url="",
        linea=[],
        eventos=[],
        gateways=[],
        saldos=[],
        retenciones=[],
        _usuario_id="",
        _clave="",
        _consumidor="",
    )
    s.router = SimpleNamespace(
        headers=SimpleNamespace(cookie=cookie_header), url=ReflexURL("http://localhost:3004/simulador")
    )
    s._refrescar = types.MethodType(SimuladorState._refrescar, s)
    s._aviso = types.MethodType(SimuladorState._aviso, s)
    return s


async def abrir(cookie_roles=("admin", "customer")):
    s = estado(f"access_token={token(*cookie_roles)}")
    evento = await SimuladorState.on_load.fn(s)
    return s, evento


async def test_simulador_deshabilitado(c):
    c.settings = replace(c.settings, simulador=False)

    s, _ = await abrir()

    assert s.estado == "no_encontrado"


async def test_usuario_sin_rol_admin(c):
    s, _ = await abrir(("customer",))
    assert s.estado == "sin_permiso"


async def test_crear_una_orden_por_la_api(c, identity):
    s, evento = await abrir()
    assert s.estado == "ok" and evento is SimuladorState.auto
    assert s.owner_id == ADMIN  # identity no responde en los tests: el owner se escribe a mano
    assert {g["gateway"] for g in s.gateways} == {"mercadopago", "modo"}

    await SimuladorState.crear_orden.fn(s)

    assert s.mensaje_ok, s.mensaje
    [orden] = s.ordenes
    assert orden["estado"] == "pendiente" and s.checkout_url.endswith(f"/checkout/{orden['intento_id']}")
    assert len(identity.requests) == 1  # pidió el token de servicio
    i = await asyncio.to_thread(c.caso(uc.ConsultarIntento), orden["intento_id"])
    assert i["monto"] == "15000.00"


async def test_doble_clic_crea_un_solo_intento(c):
    s, _ = await abrir()
    clave = s._clave

    await asyncio.gather(SimuladorState.crear_orden.fn(s), SimuladorState.crear_orden.fn(estado_con_clave(s, clave)))

    with c.deps.uow() as uow:
        assert uow.intentos.por_orden(f"sim-{clave[:8]}") is not None
    assert len(s.ordenes) == 1


def estado_con_clave(s, clave):
    otro = estado(s.router.headers.cookie)
    otro.__dict__.update({k: v for k, v in s.__dict__.items() if k not in ("_refrescar", "_aviso", "router")})
    otro._clave = clave
    otro.ordenes = []
    return otro


async def test_identity_no_disponible(c, identity):
    identity.down = True
    s, _ = await abrir()

    await SimuladorState.crear_orden.fn(s)

    assert not s.mensaje_ok and "token de servicio" in s.mensaje
    assert s.ordenes == []


async def test_linea_de_tiempo_eventos_ledger_y_liquidacion(c, api, redis_client):
    s, _ = await abrir()
    await SimuladorState.crear_orden.fn(s)
    intento_id = s.seleccionado
    await asyncio.to_thread(c.caso(uc.IniciarCobro), intento_id, "modo", ADMIN)
    with c.deps.uow() as uow:
        ref = uow.intentos.por_id(intento_id).cobro_activo.referencia
    await api.post(f"/fake-gw/modo/api/cobros/{ref}/resolver-automatico")  # aprueba y manda el webhook
    for _ in range(100):
        if (await asyncio.to_thread(c.caso(uc.ConsultarIntento), intento_id))["estado"] == "aprobado":
            break
        await asyncio.sleep(0.05)
    await asyncio.to_thread(OutboxRelay(c.engine, redis_client).publicar_pendientes)

    await SimuladorState.refrescar.fn(s)

    tipos = [e["tipo"] for e in s.linea]
    for esperado in (
        "intento_creado",
        "cobro_iniciado",
        "webhook_recibido",
        "estado_aprobado",
        "evento_registrado",
        "evento_publicado",
    ):
        assert esperado in tipos
    assert (
        s.eventos[0]["event_type"] == "payments.pago.aprobado" and s.eventos[0]["orden_id"] == s.ordenes[0]["orden_id"]
    )
    assert s.ordenes[0]["estado"] == "aprobado"
    assert {r["cuenta"]: r["saldo"] for r in s.saldos}[f"owner:{ADMIN}:retenido"] == "13500.00"

    await SimuladorState.forzar_liberacion.fn(s, "sim-evento-1")
    assert s.retenciones[0]["estado"] == "liberada"
    assert {r["cuenta"]: r["saldo"] for r in s.saldos}[f"owner:{ADMIN}:disponible"] == "13500.00"

    await SimuladorState.liquidar.fn(s)
    assert "1 liquidación(es)" in s.mensaje and "$ 13.500,00" in s.mensaje
    assert f"owner:{ADMIN}:disponible" not in {r["cuenta"]: r["saldo"] for r in s.saldos if r["saldo"] != "0.00"}


async def test_fallas_en_caliente_y_circuito(c):
    s, _ = await abrir()

    await SimuladorState.cambiar_falla.fn(s, "mercadopago", "caido", True)
    assert {g["gateway"]: g["caido"] for g in s.gateways}["mercadopago"] is True

    gw = c.gateways.obtener("mercadopago")
    for _ in range(5):
        with pytest.raises(GatewayNoDisponible):
            await asyncio.to_thread(gw.consultar, "x")
    await SimuladorState.refrescar.fn(s)
    assert {g["gateway"]: g["circuito"] for g in s.gateways}["mercadopago"] == "abierto"

    await SimuladorState.cambiar_falla.fn(s, "modo", "tasa_error", "30")
    assert {g["gateway"]: g["tasa_error"] for g in s.gateways}["modo"] == 0.3
