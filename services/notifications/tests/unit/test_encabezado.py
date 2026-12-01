"""Header de notifications: logo y, al final, el menú de usuario compartido, sin links de sesión propios."""

from notifications.presentation.pages.encabezado import encabezado
from ticketera_ui import ETIQUETA_ICONO


def test_header_con_logo_y_menu():
    render = str(encabezado())

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert "menu_usuario_state.entrada_url" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("tk-menu-usuario-raiz")


def test_sin_links_de_sesion_propios():
    render = str(encabezado())

    assert "Mi cuenta" not in render
    assert "Ingresar" not in render and "Registrarse" not in render


def test_envios_muestra_el_menu():
    from notifications.presentation.pages.envios import envios_page

    assert "tk-menu-usuario-raiz" in str(envios_page())
