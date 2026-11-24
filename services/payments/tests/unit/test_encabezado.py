"""Header de payments: logo y, al final, el menú de usuario compartido, sin links de sesión propios."""

from payments.presentation.pages.inicio import encabezado
from ticketera_ui import ETIQUETA_ICONO


def test_header_con_logo_y_menu():
    render = str(encabezado())

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("tk-menu-usuario-raiz")


def test_sin_links_de_sesion_propios():
    render = str(encabezado())

    assert "Mi cuenta" not in render
    assert render.count("Ingresar") == 1 and render.count("Registrarse") == 1  # solo los del menú


def test_paginas_con_header_comparten_el_menu():
    from payments.presentation.pages.checkout import checkout_page
    from payments.presentation.pages.owner import owner_saldo_page
    from payments.presentation.pages.simulador import simulador_page

    for pagina in (checkout_page, owner_saldo_page, simulador_page):
        assert "tk-menu-usuario-raiz" in str(pagina()), pagina.__name__
