"""Componente del menú compilado: link al login sin sesión, menú y logout nativo con sesión."""

import json

from ticketera_ui import ETIQUETA_ICONO, ETIQUETA_LOGIN, menu_usuario
from ticketera_ui.componente import FORM_LOGOUT_ID


def render():
    return str(menu_usuario())


def test_icono_accesible_en_los_dos_estados():
    r = render()

    assert r.count(f'"aria-label":"{ETIQUETA_ICONO}"') == 1  # con sesión
    assert r.count(f'"aria-label":{json.dumps(ETIQUETA_LOGIN)}') == 1  # visitante
    assert r.count("LucideCircleUser") == 2
    assert "LucideCircleUser" in r
    assert "var(--tk-color-primario)" in r and "var(--tk-color-texto-suave)" in r


def test_carga_la_sesion_al_montarse():
    assert "on_mount" in menu_usuario().event_triggers


def test_sin_sesion_el_icono_es_un_link_al_login():
    r = render()

    assert "menu_usuario_state.login_url" in r
    assert "Popover" not in r and 'name:"password"' not in r and 'name:"email"' not in r


def test_menu_con_sesion_y_logout_nativo():
    r = render()

    assert "RadixThemesDropdownMenu.Root" in r and "RadixThemesDropdownMenu.Separator" in r
    assert f'form:"{FORM_LOGOUT_ID}",type:"submit"' in r
    assert f'hidden:true,id:"{FORM_LOGOUT_ID}",method:"post"' in r
    assert "logout_action" in r


def test_items_del_menu_son_los_propios_links():
    r = render()

    assert r.count("RadixThemesDropdownMenu.Item,{asChild:true}") == 2  # link y logout
