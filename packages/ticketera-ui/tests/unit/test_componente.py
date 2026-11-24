"""Componente del menú compilado: ícono accesible, login, registro y logout nativos."""

from ticketera_ui import ETIQUETA_ICONO, menu_usuario
from ticketera_ui.componente import FORM_LOGOUT_ID


def render():
    return str(menu_usuario())


def test_icono_accesible_en_los_dos_estados():
    r = render()

    assert r.count(f'"aria-label":"{ETIQUETA_ICONO}"') == 2  # visitante y con sesión
    assert "LucideCircleUser" in r
    assert "var(--tk-color-primario)" in r and "var(--tk-color-texto-suave)" in r


def test_carga_la_sesion_al_montarse():
    assert "on_mount" in menu_usuario().event_triggers


def test_formulario_de_login_nativo_con_next():
    r = render()

    assert "RadixThemesPopover.Root" in r
    assert 'jsx("form",{action:reflex___state____state__ticketera_ui___estado____menu_usuario_state.login_action' in r
    assert 'name:"email"' in r and 'name:"password"' in r and 'type:"password"' in r
    assert 'name:"next",type:"hidden"' in r and "pagina_actual" in r
    assert 'method:"post"' in r


def test_link_de_registro():
    r = render()

    assert "Registrarse" in r and "registro_url" in r


def test_menu_con_sesion_y_logout_nativo():
    r = render()

    assert "RadixThemesDropdownMenu.Root" in r and "RadixThemesDropdownMenu.Separator" in r
    assert f'form:"{FORM_LOGOUT_ID}",type:"submit"' in r
    assert f'hidden:true,id:"{FORM_LOGOUT_ID}",method:"post"' in r
    assert "logout_action" in r


def test_items_del_menu_son_los_propios_links():
    r = render()

    assert r.count("RadixThemesDropdownMenu.Item,{asChild:true}") == 2  # link y logout
