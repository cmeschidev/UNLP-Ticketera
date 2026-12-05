"""Logo con link a la entrada y página raíz, compilados."""

import json

from ticketera_ui import ETIQUETA_LOGO, TEXTO_ENTRADA, logo_inicio, pagina_raiz


def test_el_logo_es_un_link_accesible_a_la_entrada():
    r = str(logo_inicio())

    assert "Link" in r.split(",", 1)[0]
    assert "menu_usuario_state.entrada_url" in r
    assert f'"aria-label":{json.dumps(ETIQUETA_LOGO)}' in r
    assert 'alt:"tiketeAR"' in r and 'src:"/shared/brand/logo.svg"' in r and 'className:"tk-logo"' in r


def test_la_raiz_tiene_el_link_de_respaldo():
    r = str(pagina_raiz())

    assert json.dumps(TEXTO_ENTRADA) in r
    assert "menu_usuario_state.entrada_url" in r and "Spinner" in r


def test_la_raiz_no_muestra_la_sesion():
    r = str(pagina_raiz())

    assert "con_sesion" not in r and "roles" not in r and "tk-menu-usuario" not in r
