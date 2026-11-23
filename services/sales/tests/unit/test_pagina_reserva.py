"""Página `/reservas/[reserva_id]`: el State real (`Handler.fn`) sobre un objeto que imita al State."""

import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fabricas import config, sector_general, sector_numerado
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.application.reservas import ConsultarReserva
from sales.container import Container
from sales.domain.inventario import InventarioDeEvento
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado, Reserva, SolicitudDeReserva, ValidadorDeSolicitud
from sales.presentation.pages.reserva import ReservaState, formatear_restante, reserva_id_de_url, reserva_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-reserva")
DUENO = "99999999-9999-4999-8999-999999999999"


def reserva(creada: datetime) -> Reserva:
    inv = InventarioDeEvento.desde_configuracion(config(101, sectores=(sector_numerado(11), sector_general(12))))
    inv = inv.__class__(
        **{**inv.__dict__, "ventas": inv.ventas.__class__(creada - timedelta(days=1), inv.ventas.hasta)}
    )
    sol = SolicitudDeReserva.desde_items(
        "101", [ItemSolicitado("11", asiento_evento_id="11000"), ItemSolicitado("12", cantidad=2)]
    )
    plan = ValidadorDeSolicitud(10).planificar(inv, sol, creada)
    r = Reserva.nueva(plan, uuid.UUID(DUENO), ClaveIdempotencia(uuid.uuid4()), sol.hash, creada, timedelta(minutes=10))
    return r.__class__(**{**r.__dict__, "id": 7}), inv


@pytest.fixture
def usar(monkeypatch):
    def _usar(r: Reserva | None, inv: InventarioDeEvento | None = None):
        @contextmanager
        def uow():
            yield SimpleNamespace(
                obtener=lambda rid: r if r and rid == r.id else None, orden_de_reserva=lambda rid: None
            )

        @contextmanager
        def lectura():
            yield SimpleNamespace(obtener=lambda eid: inv if inv and eid == inv.evento_id else None)

        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.__dict__["lectura"] = lectura
        c.consultar_reserva = lambda: ConsultarReserva(uow)
        monkeypatch.setattr(container_module, "get_container", lambda: c)

    return _usar


def state(url: str, sub: str | None = DUENO, roles=("customer",)):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if sub else ""
    s = SimpleNamespace(
        estado="cargando",
        reserva_id=0,
        evento_id=0,
        evento="",
        evento_fecha="",
        items=[],
        total="",
        estado_reserva="",
        estado_texto="",
        estado_color="gray",
        vence_hora="",
        vence_en_iso="",
        restante="",
    )
    s.router = SimpleNamespace(url=ReflexURL(url), headers=SimpleNamespace(cookie=cookie))
    return s


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


def test_la_pagina_se_construye_con_el_pago_habilitado():
    render = json.dumps(reserva_page().render(), default=str, ensure_ascii=False)
    assert "Pagar" in render and "Reserva no encontrada" in render


@pytest.mark.parametrize(
    ("url", "esperado"),
    [(f"{UI}/reservas/7", 7), (f"{UI}/reservas/abc", None), (f"{UI}/reservas/0", None), (f"{UI}/otra/7", None)],
)
def test_reserva_id_de_url(url, esperado):
    assert reserva_id_de_url(url) == esperado


def test_formatear_restante():
    t = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
    assert formatear_restante(t + timedelta(minutes=9, seconds=12), t) == "09:12"
    assert formatear_restante(t, t + timedelta(seconds=5)) == "00:00"


async def test_reserva_vigente(usar):
    r, inv = reserva(datetime.now(UTC) - timedelta(minutes=1))
    usar(r, inv)
    s = state(f"{UI}/reservas/7")
    evento = await ReservaState.on_load.fn(s)
    assert evento is ReservaState.cuenta_regresiva  # arranca la cuenta regresiva
    assert s.estado == "ok" and s.reserva_id == 7 and s.evento == "Recital X"
    assert (s.estado_reserva, s.estado_texto) == ("PENDIENTE", "Pendiente de pago")
    assert s.total == "$ 31.000,00"
    assert [(i.sector, i.lugar, i.precio, i.cantidad, i.subtotal) for i in s.items] == [
        ("Platea", "Fila A, asiento 1", "$ 15.000,00", 1, "$ 15.000,00"),
        ("Campo", "General", "$ 8.000,00", 2, "$ 16.000,00"),
    ]
    minutos, segundos = map(int, s.restante.split(":"))
    assert 8 <= minutos <= 9 and 0 <= segundos < 60


async def test_reserva_vencida(usar):
    r, inv = reserva(datetime.now(UTC) - timedelta(minutes=11))
    usar(r, inv)
    s = state(f"{UI}/reservas/7")
    assert await ReservaState.on_load.fn(s) is None
    assert (s.estado_reserva, s.estado_texto, s.estado_color) == ("VENCIDA", "Vencida", "red")
    assert s.evento_id == "101"  # para el link "Volver al evento"


async def test_admin_ve_la_reserva(usar):
    r, inv = reserva(datetime.now(UTC))
    usar(r, inv)
    s = state(f"{UI}/reservas/7", sub=str(uuid.uuid4()), roles=("admin",))
    await ReservaState.on_load.fn(s)
    assert s.estado == "ok"


@pytest.mark.parametrize("url", [f"{UI}/reservas/7", f"{UI}/reservas/999", f"{UI}/reservas/abc"])
async def test_ajena_inexistente_o_invalida(usar, url):
    r, inv = reserva(datetime.now(UTC))
    usar(r, inv)
    s = state(url, sub=str(uuid.uuid4()))
    assert await ReservaState.on_load.fn(s) is None
    assert s.estado == "no_encontrada" and s.items == []


async def test_sin_sesion_va_al_login(usar):
    r, inv = reserva(datetime.now(UTC))
    usar(r, inv)
    evento = await ReservaState.on_load.fn(state(f"{UI}/reservas/7", sub=None))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")
