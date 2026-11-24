"""Headers de sales: conservan su navegación propia y terminan con el menú de usuario."""

import pytest

from sales.presentation.pages import inicio
from sales.presentation.pages.evento import encabezado, evento_page
from ticketera_ui import ETIQUETA_ICONO


def test_customer_con_reservas_y_entradas():
    render = str(encabezado(True, ["customer"], 2, True))

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert "Inicio" in render and "Mis reservas" in render and "Mis entradas" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("Mis entradas") < render.index("tk-menu-usuario-raiz")


def test_visitante_solo_inicio_y_menu():
    render = str(encabezado())

    assert "Inicio" in render and "Mis reservas" not in render and "Mis entradas" not in render
    assert "tk-menu-usuario-raiz" in render


def test_header_dinamico_de_las_paginas():
    render = str(evento_page())

    assert "Mis reservas" in render and "Mis entradas" in render  # condicionados por el estado
    assert "tk-menu-usuario-raiz" in render


def test_header_del_inicio():
    render = str(inicio.encabezado())

    assert "/shared/brand/logo.svg" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render


@pytest.mark.parametrize("header", [lambda: encabezado(True, ["customer"], 1, True), inicio.encabezado, evento_page])
def test_sin_links_de_sesion_propios(header):
    render = str(header())

    assert "Mi cuenta" not in render
    assert render.count("Iniciar sesi") == 2  # nombre y título del ícono del menú
    assert "Ingresar" not in render and "Registrarse" not in render
