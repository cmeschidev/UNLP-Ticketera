"""Header de payments: logo, "Mi saldo" para el owner y, al final, el menú de usuario compartido."""

from payments.presentation.pages.encabezado import encabezado
from ticketera_ui import ETIQUETA_ICONO


def test_header_con_logo_y_menu():
    render = str(encabezado())

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert "menu_usuario_state.entrada_url" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("tk-menu-usuario-raiz")


def test_mi_saldo_solo_para_el_event_owner():
    render = str(encabezado())

    i = render.index("Mi saldo")
    condicion = render[:i]
    assert "menu_usuario_state.roles" in condicion and '"event_owner"' in condicion
    assert "/owner/saldo" in render and i < render.index("tk-menu-usuario-raiz")


def test_sin_links_de_sesion_propios():
    render = str(encabezado())

    assert "Mi cuenta" not in render
    assert "Ingresar" not in render and "Registrarse" not in render


def test_paginas_con_header_comparten_el_menu():
    from payments.presentation.pages.checkout import checkout_page
    from payments.presentation.pages.owner import owner_saldo_page
    from payments.presentation.pages.simulador import simulador_page

    for pagina in (checkout_page, owner_saldo_page, simulador_page):
        assert "tk-menu-usuario-raiz" in str(pagina()), pagina.__name__
