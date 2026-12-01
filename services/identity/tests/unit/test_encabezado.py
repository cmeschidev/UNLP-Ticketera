"""Header de identity: conserva sus links propios y termina con el menú de usuario compartido."""

import pytest

from identity.presentation.pages.admin_solicitudes import admin_solicitudes_page
from identity.presentation.pages.admin_usuarios import admin_usuarios_page
from identity.presentation.pages.common import barra
from identity.presentation.pages.cuenta import cuenta_page
from identity.presentation.pages.login import login_page
from identity.presentation.pages.registro import registro_page
from ticketera_ui import ETIQUETA_ICONO


def test_barra_termina_con_el_menu():
    render = str(barra())

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert "menu_usuario_state.entrada_url" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("tk-menu-usuario-raiz")


@pytest.mark.parametrize(
    "pagina", [cuenta_page, admin_usuarios_page, admin_solicitudes_page, login_page, registro_page]
)
def test_todas_las_paginas_muestran_el_menu(pagina):
    assert "tk-menu-usuario-raiz" in str(pagina())


def test_admin_usuarios_sin_links_de_sesion_propios():
    render = str(admin_usuarios_page())

    assert "Mi cuenta" not in render
    assert 'href:"/cuenta"' not in render and 'to:"/cuenta"' not in render


def test_cuenta_conserva_su_link_de_administracion():
    render = str(cuenta_page())

    assert "Administrar usuarios" in render
    assert render.index("Administrar usuarios") < render.index("tk-menu-usuario-raiz")
