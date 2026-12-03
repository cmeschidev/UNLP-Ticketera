"""Página `/mis-entradas`: el link de compra solo para quien tiene `customer` (etapa1-sales-historial-admin).

El `on_load` real (`Handler.fn`) corre sobre un objeto que imita al State, con los tickets simulados.
"""

import json
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.container import Container
from sales.presentation.pages import mis_entradas
from sales.presentation.pages.mis_entradas import MisEntradasState, mis_entradas_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-mis-entradas")
UI = "http://localhost:3003"


def ticket(evento_id="e-1", nombre="Recital X", numero=1):
    return SimpleNamespace(
        codigo=uuid.uuid4(),
        estado="VALIDO",
        evento_id=evento_id,
        evento_nombre=nombre,
        sector_nombre="Platea",
        asiento_evento_id=numero,
        fila="A",
        numero=numero,
        precio_pagado=Decimal("15000"),
    )


@pytest.fixture
def usar(monkeypatch):
    """Container con tickets simulados y sin el header (que consulta la base)."""

    def _usar(tickets=()):
        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.consultar_tickets = lambda: SimpleNamespace(de_usuario=lambda usuario: list(tickets))
        monkeypatch.setattr(container_module, "get_container", lambda: c)

        async def sin_header(s):
            return None

        monkeypatch.setattr(mis_entradas, "_cargar_sesion_header", sin_header)

    return _usar


def state(roles):
    token = issue_token(KEYPAIR, sub=str(uuid.uuid4()), roles=list(roles))
    s = SimpleNamespace(estado="cargando", eventos=[], puede_comprar=False, tiene_entradas=False)
    s.router = SimpleNamespace(
        headers=SimpleNamespace(cookie=f"access_token={token}"), url=ReflexURL(f"{UI}/mis-entradas")
    )
    return s


async def test_customer_sin_tickets_puede_comprar(usar):
    usar()
    s = state(["customer"])
    await MisEntradasState.on_load.fn(s)
    assert (s.estado, s.eventos, s.puede_comprar) == ("ok", [], True)


async def test_admin_sin_customer_ve_sus_tickets_y_no_puede_comprar(usar):
    usar([ticket(numero=1), ticket(numero=2), ticket(evento_id="e-2", nombre="Teatro Y", numero=3)])
    s = state(["admin"])
    await MisEntradasState.on_load.fn(s)
    assert s.estado == "ok" and s.puede_comprar is False
    assert [(e.nombre, len(e.tickets)) for e in s.eventos] == [("Recital X", 2), ("Teatro Y", 1)]


async def test_admin_con_customer_tampoco_puede_comprar(usar):
    usar([ticket()])
    s = state(["admin", "customer"])
    await MisEntradasState.on_load.fn(s)
    assert s.estado == "ok" and s.puede_comprar is False and len(s.eventos) == 1


async def test_admin_sin_tickets_no_puede_comprar(usar):
    usar()
    s = state(["admin", "event_owner"])
    await MisEntradasState.on_load.fn(s)
    assert (s.estado, s.eventos, s.puede_comprar) == ("ok", [], False)


async def test_event_owner_con_customer_no_ve_el_link_al_catalogo(usar):
    usar()
    s = state(["event_owner", "customer"])
    await MisEntradasState.on_load.fn(s)
    assert (s.estado, s.eventos, s.puede_comprar) == ("ok", [], False)


def test_el_link_al_catalogo_depende_de_puede_comprar():
    render = json.dumps(mis_entradas_page().render(), default=str, ensure_ascii=False)
    assert "puede_comprar" in render and "Ver el cat" in render
