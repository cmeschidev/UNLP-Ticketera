"""Página `/entradas`: el State real (`Handler.fn`) sobre un objeto que imita al State (tarea 5.2)."""

import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.application.compras import ConsultarTickets
from sales.container import Container
from sales.domain.invitados import emitir_token
from sales.domain.puertos import TicketVista
from sales.presentation.pages.entrada import EntradaState, entrada_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-entrada")
DUENO = "99999999-9999-4999-8999-999999999999"
INICIO = datetime(2026, 12, 21, 0, 0, tzinfo=UTC)  # 20/12/2026 21:00 en Argentina


def ticket(*, numerado=True, estado="VALIDO") -> TicketVista:
    return TicketVista(
        codigo=uuid.uuid4(),
        estado=estado,
        orden_id=77,
        evento_id=900001,
        evento_nombre="Recital demo tiketeAR",
        evento_inicia_en=INICIO,
        sector_evento_id=900101 if numerado else 900102,
        sector_nombre="Platea" if numerado else "Campo",
        asiento_evento_id=9001001 if numerado else None,
        fila="A" if numerado else None,
        numero=1 if numerado else None,
        precio_pagado="15000.00" if numerado else "8000.00",
        creado_en=INICIO - timedelta(days=1),
        usuario_id=uuid.UUID(DUENO),
        evento_finaliza_en=INICIO + timedelta(hours=3),
    )


@pytest.fixture
def usar(monkeypatch):
    def _usar(*tickets: TicketVista, falla: Exception | None = None, tokens=()):
        por_hash = {e.fila.hash: e.fila for e in tokens}

        @contextmanager
        def lectura():
            if falla:
                raise falla
            yield SimpleNamespace(
                ticket_por_codigo=lambda c: next((t for t in tickets if t.codigo == c), None),
                token_por_hash=por_hash.get,
            )

        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.consultar_tickets = lambda: ConsultarTickets(lectura)
        monkeypatch.setattr(container_module, "get_container", lambda: c)

    return _usar


def state(codigo: str = "", sub: str | None = DUENO, roles=("customer",), invitado: str | None = None):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if sub else ""
    if invitado:
        cookie = f"{cookie}; tiketear_invitado={invitado}" if cookie else f"tiketear_invitado={invitado}"
    s = SimpleNamespace(
        codigo=codigo,
        estado="cargando",
        evento="",
        evento_fecha="",
        evento_fin="",
        sector="",
        lugar="",
        estado_texto="",
        estado_color="gray",
        precio="",
        codigo_mostrado="",
        orden_id=0,
        es_invitado=False,
    )
    s.router = SimpleNamespace(url=ReflexURL(f"{UI}/entradas"), headers=SimpleNamespace(cookie=cookie))
    return s


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


def test_la_pagina_se_construye():
    render = json.dumps(entrada_page().render(), default=str, ensure_ascii=False)
    assert "Entrada no encontrada" in render and "Ver la compra" in render and "Mis entradas" in render


def test_abrir_guarda_el_codigo_y_no_lo_pone_en_la_url():
    codigo = str(uuid.uuid4())
    s = state()
    evento = EntradaState.abrir.fn(s, codigo)
    assert s.codigo == codigo
    assert redirect_url(evento) == "/entradas" and codigo not in redirect_url(evento)


async def test_entrada_numerada(usar):
    t = ticket()
    usar(t)
    s = state(str(t.codigo))
    assert await EntradaState.on_load.fn(s) is None
    assert s.estado == "ok"
    assert (s.evento, s.sector, s.lugar, s.estado_texto, s.precio) == (
        "Recital demo tiketeAR",
        "Platea",
        "Fila A, asiento 1",
        "Válida",
        "$ 15.000,00",
    )
    assert (s.evento_fecha, s.evento_fin, s.codigo_mostrado, s.orden_id) == (
        "20/12/2026, 21:00",
        "00:00",
        str(t.codigo),
        77,
    )


async def test_entrada_general(usar):
    t = ticket(numerado=False)
    usar(t)
    s = state(str(t.codigo))
    await EntradaState.on_load.fn(s)
    assert (s.sector, s.lugar, s.precio) == ("Campo", "General", "$ 8.000,00")


async def test_admin_ve_la_entrada(usar):
    t = ticket()
    usar(t)
    s = state(str(t.codigo), sub=str(uuid.uuid4()), roles=("admin",))
    await EntradaState.on_load.fn(s)
    assert s.estado == "ok"


@pytest.mark.parametrize("caso", ["ajena", "inexistente", "invalida"])
async def test_ajena_inexistente_o_invalida(usar, caso):
    t = ticket()
    usar(t)
    codigo = {"ajena": str(t.codigo), "inexistente": str(uuid.uuid4()), "invalida": "abc"}[caso]
    sub = str(uuid.uuid4()) if caso == "ajena" else DUENO
    s = state(codigo, sub=sub)
    assert await EntradaState.on_load.fn(s) is None
    assert s.estado == "no_encontrada" and s.codigo_mostrado == ""


async def test_sin_entrada_elegida_vuelve_a_mis_entradas(usar):
    usar(ticket())
    evento = await EntradaState.on_load.fn(state(""))
    assert redirect_url(evento) == "/mis-entradas"


async def test_sin_sesion_va_al_login(usar):
    t = ticket()
    usar(t)
    evento = await EntradaState.on_load.fn(state(str(t.codigo), sub=None))
    destino = redirect_url(evento)
    assert destino.startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert str(t.codigo) not in destino


async def test_base_no_disponible(usar):
    t = ticket()
    usar(t, falla=ConnectionError("base caída"))
    s = state(str(t.codigo))
    assert await EntradaState.on_load.fn(s) is None
    assert s.estado == "no_disponible"


# --- comprador invitado (etapa2-sales-checkout-invitado, design D9) ----------------------------------


def de_invitado():
    emitido = emitir_token(datetime.now(UTC), timedelta(hours=24))
    t = ticket()
    t = t.__class__(**{**t.__dict__, "usuario_id": None, "invitado_id": emitido.fila.id})
    return t, emitido


async def test_el_invitado_ve_su_entrada_con_la_cookie(usar):
    t, emitido = de_invitado()
    usar(t, tokens=[emitido])
    s = state(str(t.codigo), sub=None, invitado=emitido.token)
    assert await EntradaState.on_load.fn(s) is None
    assert s.estado == "ok" and s.es_invitado is True and s.codigo_mostrado == str(t.codigo)


async def test_otra_cookie_con_sesion_no_encuentra_la_entrada(usar):
    t, emitido = de_invitado()
    otro = emitir_token(datetime.now(UTC), timedelta(hours=24))
    usar(t, tokens=[emitido, otro])
    s = state(str(t.codigo), invitado=otro.token)
    assert await EntradaState.on_load.fn(s) is None
    assert s.estado == "no_encontrada" and s.es_invitado is False


async def test_otra_cookie_sin_sesion_va_al_login(usar):
    t, emitido = de_invitado()
    otro = emitir_token(datetime.now(UTC), timedelta(hours=24))
    usar(t, tokens=[emitido, otro])
    evento = await EntradaState.on_load.fn(state(str(t.codigo), sub=None, invitado=otro.token))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")


async def test_el_usuario_con_sesion_sigue_viendo_la_suya_con_una_cookie_ajena(usar):
    t = ticket()
    _, emitido = de_invitado()
    usar(t, tokens=[emitido])
    s = state(str(t.codigo), invitado=emitido.token)
    await EntradaState.on_load.fn(s)
    assert s.estado == "ok" and s.es_invitado is False


def test_la_entrada_oculta_mis_entradas_al_invitado():
    render = json.dumps(entrada_page().render(), default=str, ensure_ascii=False)
    assert "es_invitado" in render
