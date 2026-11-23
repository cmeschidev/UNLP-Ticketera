"""Página inicial: el State real (`Handler.fn`) sobre un objeto que imita al State, sin Reflex."""

import json
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.container import Container
from sales.presentation.pages.compra import compra_page
from sales.presentation.pages.inicio import InicioState
from sales.presentation.pages.mis_entradas import mis_entradas_page
from sales.settings import SalesSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-ui")
UI = "http://localhost:3003"


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


@pytest.fixture
def usar_container(monkeypatch):
    def _usar(key_provider=None):
        c = Container(SalesSettings(), load_config({}), key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks))
        monkeypatch.setattr(container_module, "get_container", lambda: c)

    return _usar


def state(cookie="", url=f"{UI}/"):
    s = SimpleNamespace(estado="cargando", usuario_id="", roles=[])
    s.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(url))
    return s


def redirect_url(event) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in event.args)
    return json.loads(args["path"])


async def test_con_sesion_muestra_el_usuario(usar_container):
    usar_container()
    token = issue_token(KEYPAIR, sub="u-1", roles=["event_owner", "customer"])
    s = state(cookie=f"theme=dark; access_token={token}")

    assert await InicioState.on_load.fn(s) is None

    assert s.estado == "ok" and s.usuario_id == "u-1" and s.roles == ["customer", "event_owner"]
    assert InicioState.computed_vars["roles_texto"]._fget(s) == "customer, event_owner"


async def test_sin_sesion_redirige_a_renovarla(usar_container):
    usar_container()

    evento = await InicioState.on_load.fn(state())

    assert redirect_url(evento) == "http://localhost:8001/api/v1/auth/refresh?next=http%3A%2F%2Flocalhost%3A3003%2F"


async def test_sin_sesion_despues_de_renovar_redirige_al_login(usar_container):
    usar_container()

    evento = await InicioState.on_load.fn(state(url=f"{UI}/?auth_refreshed=1"))

    assert redirect_url(evento) == "http://localhost:3001/login?next=http%3A%2F%2Flocalhost%3A3003%2F"


async def test_identity_no_disponible(usar_container):
    usar_container(SinClaves())
    token = issue_token(KEYPAIR, sub="u-1", roles=["customer"])
    s = state(cookie=f"access_token={token}")

    assert await InicioState.on_load.fn(s) is None
    assert s.estado == "no_disponible" and s.usuario_id == ""


def test_paginas_de_compra_y_mis_entradas_se_construyen():
    compra = json.dumps(compra_page().render(), default=str, ensure_ascii=False)
    entradas = json.dumps(mis_entradas_page().render(), default=str, ensure_ascii=False)
    assert "Compra no encontrada" in compra
    assert "Todav" in entradas and "entradas" in entradas
    assert "Ver el cat" in entradas and "catalogo_url" in entradas and "900001" not in entradas


@pytest.mark.parametrize("pagina", [compra_page, mis_entradas_page])
def test_cada_ticket_abre_su_detalle_sin_el_codigo_en_la_url(pagina):
    """etapa1-sales-tickets 5.3: el acceso al detalle es el evento `EntradaState.abrir`, no un link con
    el código en la URL."""
    render = json.dumps(pagina().render(), default=str, ensure_ascii=False)
    assert "entrada_state.abrir" in render
    assert "/entradas/" not in render


async def test_mis_entradas_toma_la_url_del_catalogo_de_los_settings(monkeypatch):
    """etapa1-sales-eventos-catalog 4.2: sin tickets, "Mis entradas" enlaza al catálogo (CATALOG_UI_URL)."""
    from dataclasses import replace

    from sales.presentation.pages.mis_entradas import MisEntradasState

    c = Container(
        replace(SalesSettings(), catalog_ui_url="https://catalogo.example"),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    monkeypatch.setattr(container_module, "get_container", lambda: c)
    s = state(url=f"{UI}/mis-entradas")
    s.eventos, s.catalogo_url = [], ""
    await MisEntradasState.on_load.fn(s)  # sin sesión redirige al login, pero ya completó la URL
    assert s.catalogo_url == "https://catalogo.example/events"
