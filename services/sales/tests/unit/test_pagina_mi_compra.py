"""Página `/mi-compra` (etapa2-sales-compra-confirmada, tarea 5.2): el State real con `.fn`."""

import json
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.container import Container
from sales.domain.errores import CompraNoEncontrada, DemasiadosIntentos
from sales.presentation.pages.mi_compra import (
    MENSAJE_LIMITE,
    MENSAJE_NO_ENCONTRADA,
    MiCompraState,
    mi_compra_page,
    parametros_del_link,
)
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-mi-compra")
CODIGO = "K7QF-M2XP-9R"


def compra():
    orden = SimpleNamespace(
        id=55,
        evento_id="e-1",
        estado=SimpleNamespace(value="PAGADA"),
        monto_total=SimpleNamespace(valor=Decimal("15000.00")),
    )
    ticket = SimpleNamespace(
        codigo=uuid.uuid4(),
        estado="VALIDO",
        sector_nombre="Platea",
        fila="A",
        numero=1,
        asiento_evento_id="as-1",
        precio_pagado="15000.00",
    )
    return SimpleNamespace(orden=orden, tickets=[ticket], evento_nombre="Recital")


class Consultas:
    def __init__(self, respuesta):
        self.respuesta = respuesta
        self.llamadas = []

    def ejecutar(self, codigo, *, email=None, orden_id=None, ip=None):
        self.llamadas.append((codigo, email, orden_id, ip))
        if isinstance(self.respuesta, Exception):
            raise self.respuesta
        return self.respuesta


@pytest.fixture
def usar(monkeypatch):
    def _usar(respuesta) -> Consultas:
        consultas = Consultas(respuesta)
        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.consultar_compra_por_codigo = lambda: consultas
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return consultas

    return _usar


def state(url=f"{UI}/mi-compra", **campos):
    valores = dict(
        estado="formulario",
        email="",
        codigo="",
        mensaje="",
        enviando=False,
        orden_id=0,
        evento="",
        estado_orden="",
        monto="",
        tickets=[],
    )
    s = SimpleNamespace(**{**valores, **campos})
    s.router = SimpleNamespace(
        url=ReflexURL(url), headers=SimpleNamespace(cookie=""), session=SimpleNamespace(client_ip="9.9.9.9")
    )
    return s


def redirect(evento) -> tuple[str, bool]:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"]), json.loads(args["replace"])


@pytest.mark.parametrize(
    ("url", "esperado"),
    [
        (f"{UI}/mi-compra?orden=55&codigo={CODIGO}", (55, CODIGO)),
        (f"{UI}/mi-compra", (None, "")),
        (f"{UI}/mi-compra?orden=abc&codigo=X", (None, "X")),
        (f"{UI}/mi-compra?orden=0&codigo=X", (None, "X")),
    ],
)
def test_parametros_del_link(url, esperado):
    assert parametros_del_link(url) == esperado


async def test_el_link_del_mail_muestra_la_compra_y_saca_el_codigo_de_la_url(usar):
    consultas = usar(compra())
    s = state(f"{UI}/mi-compra?orden=55&codigo={CODIGO}")
    assert redirect(await MiCompraState.on_load.fn(s)) == ("/mi-compra", True)
    assert consultas.llamadas == [(CODIGO, None, 55, "9.9.9.9")]
    assert (s.estado, s.orden_id, s.evento, s.estado_orden) == ("ok", 55, "Recital", "PAGADA")
    assert [(t.sector, t.lugar) for t in s.tickets] == [("Platea", "Fila A, asiento 1")]


async def test_despues_de_la_redireccion_conserva_la_compra(usar):
    consultas = usar(compra())
    s = state(estado="ok", orden_id=55)
    assert await MiCompraState.on_load.fn(s) is None
    assert consultas.llamadas == [] and s.estado == "ok"


async def test_link_con_datos_incorrectos_muestra_el_formulario_con_el_mensaje(usar):
    usar(CompraNoEncontrada("x"))
    s = state(f"{UI}/mi-compra?orden=55&codigo=MAL")
    assert redirect(await MiCompraState.on_load.fn(s)) == ("/mi-compra", True)
    assert (s.estado, s.mensaje) == ("formulario", MENSAJE_NO_ENCONTRADA)


async def test_email_y_codigo_a_mano(usar):
    consultas = usar(compra())
    s = state(email=" ana@example.com ", codigo=CODIGO)
    await MiCompraState.ver.fn(s)
    assert consultas.llamadas == [(CODIGO, "ana@example.com", None, "9.9.9.9")]
    assert s.estado == "ok" and s.codigo == "" and not s.enviando


@pytest.mark.parametrize(
    ("error", "mensaje"),
    [(CompraNoEncontrada("x"), MENSAJE_NO_ENCONTRADA), (DemasiadosIntentos(900), MENSAJE_LIMITE)],
)
async def test_errores_de_la_consulta(usar, error, mensaje):
    usar(error)
    s = state(email="ana@example.com", codigo="OTRO-CODIGO")
    await MiCompraState.ver.fn(s)
    assert (s.estado, s.mensaje) == ("formulario", mensaje)


async def test_sin_base_avisa_sin_romper(usar):
    usar(RuntimeError("db"))
    s = state(email="ana@example.com", codigo=CODIGO)
    await MiCompraState.ver.fn(s)
    assert s.estado == "formulario" and "No pudimos consultar" in s.mensaje


async def test_formulario_incompleto_no_consulta(usar):
    consultas = usar(compra())
    s = state(email="ana@example.com")
    await MiCompraState.ver.fn(s)
    assert consultas.llamadas == [] and s.mensaje


def test_la_pagina_se_construye():
    render = json.dumps(mi_compra_page().render(), default=str, ensure_ascii=False)
    assert "Ver mi compra" in render and "XXXX-XXXX-XX" in render and "Consultar otra compra" in render
