"""Página `/compra/{id}`: carga, botón "Actualizar" y consulta periódica (el State real con `.fn`)."""

import json
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
import sales.presentation.pages.compra as compra_module
from sales.container import Container
from sales.domain.errores import OrdenNoEncontrada
from sales.presentation.pages.compra import CompraState
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-compra")
DUENO = "99999999-9999-4999-8999-999999999999"


def vista(estado="PENDIENTE", *, tickets=()):
    orden = SimpleNamespace(
        id=77,
        evento_id=900001,
        estado=SimpleNamespace(value=estado),
        monto_total=SimpleNamespace(valor=Decimal("15000.00")),
        pendiente=estado == "PENDIENTE",
    )
    return SimpleNamespace(orden=orden, reserva=SimpleNamespace(id=5), evento_nombre="Recital", tickets=list(tickets))


def ticket():
    return SimpleNamespace(
        codigo=uuid.uuid4(),
        estado="VALIDO",
        sector_nombre="Platea",
        fila="A",
        numero=1,
        asiento_evento_id=9001001,
        precio_pagado="15000.00",
    )


class Compras:
    """`ActualizarCompra` simulado: responde en orden y registra con qué usuario y rol se llamó."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas: list[tuple] = []

    def ejecutar(self, orden_id, usuario, es_admin, pagos):
        self.llamadas.append((orden_id, usuario, es_admin))
        r = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def usar(monkeypatch):
    def _usar(*respuestas) -> Compras:
        compras = Compras(*respuestas)
        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.actualizar_compra = lambda: compras

        async def sin_pagos():
            return None

        c.pagos = sin_pagos
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return compras

    return _usar


def state(orden_id=77, *, sub: str | None = DUENO, roles=("customer",)):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if sub else ""
    s = SimpleNamespace(
        estado="cargando",
        orden_id=0,
        reserva_id=0,
        evento_id=0,
        evento="",
        estado_orden="",
        monto="",
        tickets=[],
    )
    s.router = SimpleNamespace(url=ReflexURL(f"{UI}/compra/{orden_id}"), headers=SimpleNamespace(cookie=cookie))
    return s


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


class ProxyDeFondo:
    """Imita el StateProxy de una tarea en segundo plano: solo se modifica dentro de `async with`."""

    def __init__(self, base):
        object.__setattr__(self, "_base", base)
        object.__setattr__(self, "_mutable", False)

    def __getattr__(self, nombre):
        return getattr(self._base, nombre)

    def __setattr__(self, nombre, valor):
        if not self._mutable:
            raise RuntimeError(f"se modificó {nombre} fuera de async with self")
        setattr(self._base, nombre, valor)

    async def __aenter__(self):
        object.__setattr__(self, "_mutable", True)
        return self

    async def __aexit__(self, *exc):
        object.__setattr__(self, "_mutable", False)


async def test_carga_de_una_compra_pendiente(usar):
    compras = usar(vista("PENDIENTE"))
    s = state()
    siguiente = await CompraState.on_load.fn(s)
    assert (s.estado, s.estado_orden, s.orden_id, s.evento, s.monto) == (
        "ok",
        "PENDIENTE",
        77,
        "Recital",
        "$ 15.000,00",
    )
    assert siguiente is CompraState.consultar_periodicamente
    assert compras.llamadas == [(77, uuid.UUID(DUENO), False)]


@pytest.mark.parametrize(
    ("respuesta", "estado"), [(OrdenNoEncontrada("x"), "no_encontrada"), (ConnectionError("x"), "no_disponible")]
)
async def test_carga_ajena_o_sin_base(usar, respuesta, estado):
    usar(respuesta)
    s = state()
    assert await CompraState.on_load.fn(s) is None
    assert s.estado == estado


async def test_actualizar_del_dueno(usar):
    compras = usar(vista("PAGADA", tickets=[ticket()]))
    s = state()
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    assert await CompraState.actualizar.fn(s) is None
    assert s.estado_orden == "PAGADA"
    assert [(t.sector, t.lugar, t.precio) for t in s.tickets] == [("Platea", "Fila A, asiento 1", "$ 15.000,00")]
    assert compras.llamadas == [(77, uuid.UUID(DUENO), False)]


async def test_actualizar_como_admin_ve_la_compra_ajena(usar):
    admin = str(uuid.uuid4())
    compras = usar(vista("PAGADA"))
    s = state(sub=admin, roles=("admin",))
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    await CompraState.actualizar.fn(s)
    assert s.estado_orden == "PAGADA"
    assert compras.llamadas == [(77, uuid.UUID(admin), True)]


async def test_actualizar_con_la_sesion_vencida_va_al_login(usar):
    compras = usar(vista("PAGADA"))
    s = state(sub=None)
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    evento = await CompraState.actualizar.fn(s)
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert s.estado_orden == "PENDIENTE" and compras.llamadas == []


async def test_actualizar_sin_base_conserva_lo_que_mostraba(usar):
    usar(ConnectionError("base caída"))
    s = state()
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    assert await CompraState.actualizar.fn(s) is None
    assert s.estado_orden == "PENDIENTE"


async def test_la_consulta_periodica_aplica_el_pago_dentro_de_async_with(usar, monkeypatch):
    monkeypatch.setattr(compra_module, "INTERVALO_CONSULTA_SEGUNDOS", 0)
    compras = usar(vista("PENDIENTE"), vista("PAGADA", tickets=[ticket()]))
    base = state()
    base.orden_id, base.estado_orden = 77, "PENDIENTE"
    assert await CompraState.consultar_periodicamente.fn(ProxyDeFondo(base)) is None
    assert base.estado_orden == "PAGADA" and len(base.tickets) == 1
    assert len(compras.llamadas) == 2


async def test_la_consulta_periodica_se_corta_si_la_compra_ya_no_esta_pendiente(usar, monkeypatch):
    monkeypatch.setattr(compra_module, "INTERVALO_CONSULTA_SEGUNDOS", 0)
    compras = usar(vista("PAGADA"))
    base = state()
    base.orden_id, base.estado_orden = 77, "PAGADA"
    assert await CompraState.consultar_periodicamente.fn(ProxyDeFondo(base)) is None
    assert compras.llamadas == []
