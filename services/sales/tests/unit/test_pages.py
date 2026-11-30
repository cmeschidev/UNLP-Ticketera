"""Páginas de compra y "Mis entradas" compiladas, y su State sobre un objeto que lo imita, sin Reflex."""

import json
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.container import Container
from sales.presentation.pages.compra import compra_page
from sales.presentation.pages.mis_entradas import mis_entradas_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair

KEYPAIR = generate_keypair("k-ui")
UI = "http://localhost:3003"


def state(cookie="", url=f"{UI}/"):
    s = SimpleNamespace(estado="cargando", usuario_id="", roles=[])
    s.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(url))
    return s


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
