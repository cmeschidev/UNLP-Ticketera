"""Headers de sales: logo al catálogo, navegación del customer y el menú de usuario al final, sin "Inicio"."""

from dataclasses import replace

import pytest

import sales.container as container_module
from sales.container import Container
from sales.presentation.pages import inicio
from sales.presentation.pages.compra import CompraState
from sales.presentation.pages.entrada import EntradaState
from sales.presentation.pages.evento import EventoDisponibilidadState, encabezado, evento_page
from sales.presentation.pages.mis_entradas import MisEntradasState
from sales.presentation.pages.mis_reservas import MisReservasState
from sales.presentation.pages.reserva import ReservaState
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_ui import ETIQUETA_ICONO

LOGO = "/shared/brand/logo.svg"
MENU = "tk-menu-usuario-raiz"


def test_customer_con_reservas_y_entradas():
    render = str(encabezado(True, ["customer"], 2, True))

    assert "tk-encabezado" in render and f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert "Inicio" not in render
    assert render.index(LOGO) < render.index("Mis reservas") < render.index("Mis entradas") < render.index(MENU)


def test_visitante_solo_logo_y_menu():
    render = str(encabezado())

    assert LOGO in render and MENU in render
    assert "Inicio" not in render and "Mis reservas" not in render and "Mis entradas" not in render


def test_customer_sin_reservas_ni_entradas():
    render = str(encabezado(True, ["customer"], 0, False))

    assert LOGO in render and MENU in render
    assert "Inicio" not in render and "Mis reservas" not in render and "Mis entradas" not in render


@pytest.mark.parametrize("roles", [["event_owner"], ["admin"], ["admin", "event_owner"]])
def test_sin_rol_customer_no_ve_navegacion_de_compras(roles):
    render = str(encabezado(True, roles, 3, True))

    assert LOGO in render and MENU in render
    assert "Inicio" not in render and "Mis reservas" not in render and "Mis entradas" not in render


def test_logo_lleva_al_catalogo_de_los_settings(monkeypatch):
    c = Container(
        replace(SalesSettings(), catalog_ui_url="https://catalogo.example/"),
        load_config({}),
        key_provider=StaticKeyProvider(generate_keypair("k-enc").jwks),
    )
    monkeypatch.setattr(container_module, "get_container", lambda: c)

    render = str(encabezado())

    assert "https://catalogo.example/events" in render
    assert render.index("https://catalogo.example/events") < render.index(LOGO)


def test_header_dinamico_de_las_paginas():
    render = str(evento_page())

    assert "Mis reservas" in render and "Mis entradas" in render  # condicionados por el estado
    assert "Inicio" not in render
    assert MENU in render


@pytest.mark.parametrize(
    "state",
    [EventoDisponibilidadState, ReservaState, CompraState, EntradaState, MisEntradasState, MisReservasState],
)
def test_los_states_no_guardan_siguiente(state):
    assert "siguiente" not in state.base_vars


def test_header_del_inicio():
    render = str(inicio.encabezado())

    assert LOGO in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render


@pytest.mark.parametrize("header", [lambda: encabezado(True, ["customer"], 1, True), inicio.encabezado, evento_page])
def test_sin_links_de_sesion_propios(header):
    render = str(header())

    assert "Mi cuenta" not in render
    assert render.count("Iniciar sesi") == 2  # nombre y título del ícono del menú
    assert "Ingresar" not in render and "Registrarse" not in render
