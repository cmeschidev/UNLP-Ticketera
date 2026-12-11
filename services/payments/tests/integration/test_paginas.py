"""8.1-8.3 de etapa1-payments-core: checkout, resultado y saldo del owner, con los handlers reales
del State sobre un objeto que lo imita (sin Reflex), la base real y los gateways simulados."""

import asyncio
import json
import types
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import KEYPAIR
from reflex.istate.data import ReflexURL

import payments.container as container_module
from payments.application import casos as uc
from payments.presentation.pages.checkout import CheckoutBase, CheckoutState, ResultadoState
from payments.presentation.pages.owner import OwnerSaldoState
from payments.settings import FallasGateway
from ticketera_auth.testing import issue_token

pytestmark = pytest.mark.integration

UI = "http://localhost:3004"
FIN = datetime.now(UTC) + timedelta(days=10)
METODOS = ("_id_de_url", "_token_de_url", "_mostrar", "_cargar", "_entrar", "_paso")


def cookie(sub="c-42", roles=("customer",)) -> str:
    return f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}"


def estado(cls, path: str, cookie_header: str = ""):
    """Objeto con los campos del State y sus métodos auxiliares reales."""
    s = SimpleNamespace(
        estado="cargando",
        id_intento="",
        evento_nombre="",
        descripcion="",
        monto_texto="",
        intento_estado="",
        ultimo_cobro_estado="",
        volver="",
        medios=[],
        mensaje="",
        hay_disponibles=True,
        reintentar="",
        _usuario_id="",
        _token="",
        retenido="",
        disponible="",
        liquidado="",
        eventos=[],
        liquidaciones=[],
    )
    s.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie_header), url=ReflexURL(f"{UI}{path}"))
    for nombre in METODOS:
        setattr(s, nombre, types.MethodType(getattr(CheckoutBase if nombre != "_paso" else ResultadoState, nombre), s))
    return s


def redirect_a(evento) -> str:
    return json.loads(dict((k._js_expr, v._js_expr) for k, v in evento.args)["path"])


@pytest.fixture
def c(servidor, monkeypatch):
    _, container = servidor
    monkeypatch.setattr(container_module, "get_container", lambda: container)
    return container


async def crear(c, orden_id="orden-1", cliente="c-42") -> str:
    datos = uc.DatosIntento(
        orden_id=orden_id,
        cliente_id=cliente,
        monto="15000.00",
        moneda="ARS",
        evento_id="7",
        owner_id="o-42",
        evento_nombre="Recital X",
        fin_evento=FIN,
        descripcion="2 entradas",
        return_url="http://localhost:3003/compra/orden-1",
    )
    _, r = await asyncio.to_thread(c.caso(uc.CrearIntentoDePago), datos, orden_id)
    return r["intento_id"]


async def abrir(c, intento_id, cookie_header=None):
    s = estado(CheckoutState, f"/checkout/{intento_id}", cookie() if cookie_header is None else cookie_header)
    evento = await CheckoutState.on_load.fn(s)
    return s, evento


# --- 8.1: checkout ---------------------------------------------------------------------------------


async def test_cliente_abre_su_checkout(c):
    s, evento = await abrir(c, await crear(c))

    assert evento is None and s.estado == "ok"
    assert s.evento_nombre == "Recital X" and s.monto_texto == "$ 15.000,00"
    assert [m["etiqueta"] for m in s.medios] == ["Mercado Pago (simulado)", "MODO (simulado)"]
    assert all(m["disponible"] for m in s.medios) and s.hay_disponibles


async def test_sin_sesion_redirige_al_login(c):
    intento_id = await crear(c)
    s, evento = await abrir(c, intento_id, cookie_header="")

    assert redirect_a(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert intento_id in redirect_a(evento)


async def test_otro_cliente_no_ve_el_checkout(c):
    s, _ = await abrir(c, await crear(c), cookie("c-77"))

    assert s.estado == "sin_permiso" and s.monto_texto == ""


async def test_pago_inexistente(c):
    s, _ = await abrir(c, "no-existe")
    assert s.estado == "no_encontrado"


async def test_elegir_medio_redirige_al_gateway_y_doble_clic(c):
    intento_id = await crear(c)
    s, _ = await abrir(c, intento_id)

    primero = await CheckoutState.elegir.fn(s, "mercadopago")
    segundo = await CheckoutState.elegir.fn(s, "mercadopago")

    assert redirect_a(primero) == redirect_a(segundo)
    assert redirect_a(primero).startswith(f"{UI}/fake-gw/mercadopago/pagar/fmp_")
    assert (await asyncio.to_thread(c.caso(uc.ConsultarIntento), intento_id))["estado"] == "en_gateway"


async def test_medio_con_circuito_abierto_aparece_deshabilitado(c):
    gw = c.gateways.obtener("mercadopago")
    for _ in range(5):
        gw.breaker._state_storage.increment_counter()
    gw.breaker.open()
    s, _ = await abrir(c, await crear(c))

    assert {m["nombre"]: m["disponible"] for m in s.medios} == {"mercadopago": False, "modo": True}
    assert s.hay_disponibles
    c.gateways.obtener("modo").breaker.open()
    s, _ = await abrir(c, s.id_intento)
    assert not s.hay_disponibles


async def test_falla_al_iniciar_el_cobro(c):
    await asyncio.to_thread(c.fallas.guardar, "modo", FallasGateway(caido=True))
    intento_id = await crear(c)
    s, _ = await abrir(c, intento_id)

    assert await CheckoutState.elegir.fn(s, "modo") is None

    assert s.mensaje == "No pudimos conectar con el medio de pago, probá otro"
    assert s.intento_estado == "pendiente"


async def test_checkout_de_un_pago_aprobado_o_vencido(c):
    aprobado = await crear(c)
    s, _ = await abrir(c, aprobado)
    url = redirect_a(await CheckoutState.elegir.fn(s, "modo"))
    await asyncio.to_thread(c.fake_gateways.resolver, "modo", url.rsplit("/", 1)[1], "aprobar")

    s, _ = await abrir(c, aprobado)  # el checkout consulta el cobro abierto y ve la aprobación
    assert s.intento_estado == "aprobado"
    assert s.volver == f"http://localhost:3003/compra/orden-1?intento_id={aprobado}&estado=aprobado"

    vencido = await crear(c, "orden-2")
    await asyncio.to_thread(_vencer, c, vencido)
    s, _ = await abrir(c, vencido)
    assert s.intento_estado == "vencido"


def _vencer(c, intento_id):
    with c.deps.uow() as uow:
        i = uow.intentos.por_id(intento_id, bloquear=True)
        i.vencer(ahora=i.vence_en + timedelta(seconds=1), gracia=timedelta(0))
        uow.intentos.guardar(i)
        uow.commit()


# --- 8.2: resultado -------------------------------------------------------------------------------


async def pagar_y_volver(c, accion: str, gateway="mercadopago"):
    intento_id = await crear(c)
    s, _ = await abrir(c, intento_id)
    ref = redirect_a(await CheckoutState.elegir.fn(s, gateway)).rsplit("/", 1)[1]
    if accion:
        await asyncio.to_thread(c.fake_gateways.resolver, gateway, ref, accion)
    r = estado(ResultadoState, f"/checkout/{intento_id}/resultado", cookie())
    evento = await ResultadoState.on_load.fn(r)
    return intento_id, ref, r, evento


async def test_resultado_aprobado_sigue_para_volver(c):
    _, _, r, evento = await pagar_y_volver(c, "aprobar")

    assert r.intento_estado == "aprobado" and evento is ResultadoState.seguir


async def test_resultado_rechazado_ofrece_otro_medio(c):
    _, _, r, evento = await pagar_y_volver(c, "rechazar")

    assert r.intento_estado == "pendiente" and r.ultimo_cobro_estado == "rechazado" and evento is None


async def test_pendiente_que_se_aprueba_sin_recargar(c):
    _, ref, r, evento = await pagar_y_volver(c, "pendiente", gateway="modo")
    assert r.intento_estado == "en_gateway" and evento is ResultadoState.seguir

    await asyncio.to_thread(c.fake_gateways.resolver, "modo", ref, "aprobar")
    seguir = await r._paso()

    assert not seguir and r.intento_estado == "aprobado"


# --- etapa2-payments-checkout-invitado: comprador invitado -----------------------------------------


async def crear_invitado(c, orden_id="orden-inv") -> tuple[str, str]:
    """Crea un intento de invitado y devuelve su id y el token de su `checkout_url`."""
    intento_id = await crear(c, orden_id, cliente=f"invitado:{orden_id}")
    url = (await asyncio.to_thread(c.caso(uc.ConsultarIntento), intento_id))["checkout_url"]
    return intento_id, url.split("?token=", 1)[1]


async def abrir_invitado(c, intento_id, token, cookie_header=""):
    query = f"?token={token}" if token is not None else ""
    s = estado(CheckoutState, f"/checkout/{intento_id}{query}", cookie_header)
    return s, await CheckoutState.on_load.fn(s)


async def test_invitado_sin_sesion_ve_su_checkout(c):
    intento_id, token = await crear_invitado(c)
    s, evento = await abrir_invitado(c, intento_id, token)

    assert evento is None and s.estado == "ok"
    assert s.evento_nombre == "Recital X" and s.monto_texto == "$ 15.000,00" and s.hay_disponibles
    assert s.reintentar == f"/checkout/{intento_id}?token={token}"


@pytest.mark.parametrize("token", [None, "", "token-falso"])
async def test_invitado_sin_token_valido_no_encuentra_el_pago(c, token):
    intento_id, _ = await crear_invitado(c)
    s, evento = await abrir_invitado(c, intento_id, token)

    assert evento is None  # no manda al login
    assert s.estado == "no_encontrado" and s.monto_texto == ""
    assert await CheckoutState.elegir.fn(s, "mercadopago") is None
    assert (await asyncio.to_thread(c.caso(uc.ConsultarIntento), intento_id))["estado"] == "pendiente"


async def test_token_de_otro_intento(c):
    a, _ = await crear_invitado(c, "orden-a")
    _, token_b = await crear_invitado(c, "orden-b")
    s, _ = await abrir_invitado(c, a, token_b)

    assert s.estado == "no_encontrado"


async def test_cliente_con_sesion_puede_pagar_el_link_de_un_invitado(c):
    intento_id, token = await crear_invitado(c)
    s, _ = await abrir_invitado(c, intento_id, token, cookie("c-77"))

    assert s.estado == "ok"
    assert redirect_a(await CheckoutState.elegir.fn(s, "modo")).startswith(f"{UI}/fake-gw/modo/pagar/")


async def test_intento_de_usuario_sigue_pidiendo_sesion_aunque_traiga_token(c):
    intento_id = await crear(c, "orden-u")
    s = estado(CheckoutState, f"/checkout/{intento_id}?token=cualquiera", "")
    evento = await CheckoutState.on_load.fn(s)

    assert redirect_a(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")


async def test_invitado_paga_vuelve_del_gateway_y_reintenta(c):
    intento_id, token = await crear_invitado(c)
    s, _ = await abrir_invitado(c, intento_id, token)
    primero = await CheckoutState.elegir.fn(s, "mercadopago")
    segundo = await CheckoutState.elegir.fn(s, "mercadopago")
    assert redirect_a(primero) == redirect_a(segundo)  # doble clic: un solo cobro
    ref = redirect_a(primero).rsplit("/", 1)[1]

    cobro, _ = await asyncio.to_thread(c.fake_gateways.resolver, "mercadopago", ref, "rechazar")
    assert cobro.return_url == f"{UI}/checkout/{intento_id}/resultado?token={token}"

    r = estado(ResultadoState, f"/checkout/{intento_id}/resultado?token={token}")
    assert await ResultadoState.on_load.fn(r) is None
    assert r.ultimo_cobro_estado == "rechazado" and r.reintentar == f"/checkout/{intento_id}?token={token}"

    s, _ = await abrir_invitado(c, intento_id, token)
    ref = redirect_a(await CheckoutState.elegir.fn(s, "modo")).rsplit("/", 1)[1]
    await asyncio.to_thread(c.fake_gateways.resolver, "modo", ref, "aprobar")
    r = estado(ResultadoState, f"/checkout/{intento_id}/resultado?token={token}")
    evento = await ResultadoState.on_load.fn(r)
    assert r.intento_estado == "aprobado" and evento is ResultadoState.seguir
    assert r.volver == f"http://localhost:3003/compra/orden-1?intento_id={intento_id}&estado=aprobado"


async def test_resultado_del_invitado_sin_token(c):
    intento_id, token = await crear_invitado(c)
    s, _ = await abrir_invitado(c, intento_id, token)
    await CheckoutState.elegir.fn(s, "mercadopago")

    r = estado(ResultadoState, f"/checkout/{intento_id}/resultado")
    assert await ResultadoState.on_load.fn(r) is None
    assert r.estado == "no_encontrado"


# --- 8.3: saldo del owner -------------------------------------------------------------------------


async def test_saldo_del_owner_y_acceso_sin_rol(c):
    intento_id, ref, _, _ = await pagar_y_volver(c, "aprobar")

    s = estado(OwnerSaldoState, "/owner/saldo", cookie("o-42", ("customer", "event_owner")))
    await OwnerSaldoState.on_load.fn(s)
    assert s.estado == "ok" and s.retenido == "$ 13.500,00" and s.disponible == "$ 0,00"
    assert s.eventos[0]["evento"] == "Recital X" and s.liquidaciones == []

    cliente = estado(OwnerSaldoState, "/owner/saldo", cookie("c-42"))
    await OwnerSaldoState.on_load.fn(cliente)
    assert cliente.estado == "sin_permiso"
