"""Configuración del menú: URLs de las interfaces y marcas de páginas disponibles."""

import pytest

from ticketera_auth import load_config
from ticketera_ui import MenuConfig, MenuConfigError


def test_valores_por_defecto():
    c = MenuConfig.from_env({})

    assert c.ui_urls == {
        "identity": "http://localhost:3001",
        "catalog": "http://localhost:3002",
        "sales": "http://localhost:3003",
        "payments": "http://localhost:3004",
        "notifications": "http://localhost:3005",
        "dashboard": "http://localhost:3006",
    }
    assert c.identity_api_url == "http://localhost:8001"
    assert not c.dashboard_disponible
    assert not c.mis_eventos_disponible


def test_urls_configuradas_sin_barra_final():
    c = MenuConfig.from_env(
        {"TICKETERA_SALES_UI_URL": "https://ventas.ejemplo.test/", "AUTH_IDENTITY_PUBLIC_URL": "https://id.test/"}
    )

    assert c.ui("sales") == "https://ventas.ejemplo.test"
    assert c.identity_api_url == "https://id.test"


def test_identity_toma_por_defecto_la_url_de_auth():
    env = {"AUTH_IDENTITY_UI_URL": "https://cuentas.test"}
    assert MenuConfig.from_env(env, load_config(env)).ui("identity") == "https://cuentas.test"


def test_url_propia_de_identity_gana_sobre_la_de_auth():
    env = {"AUTH_IDENTITY_UI_URL": "https://cuentas.test", "TICKETERA_IDENTITY_UI_URL": "https://otra.test"}
    assert MenuConfig.from_env(env).ui("identity") == "https://otra.test"


MARCAS = [
    ("TICKETERA_MENU_DASHBOARD", "dashboard_disponible"),
    ("TICKETERA_MENU_MIS_EVENTOS", "mis_eventos_disponible"),
]


@pytest.mark.parametrize(("variable", "atributo"), MARCAS)
@pytest.mark.parametrize("valor", ["true", "1", "TRUE", "sí", "yes"])
def test_marcas_verdaderas(variable, atributo, valor):
    c = MenuConfig.from_env({variable: valor})

    assert [a for _, a in MARCAS if getattr(c, a)] == [atributo]


@pytest.mark.parametrize(("variable", "atributo"), MARCAS)
@pytest.mark.parametrize("valor", ["", "false", "0", "no"])
def test_marcas_falsas(variable, atributo, valor):
    assert not getattr(MenuConfig.from_env({variable: valor}), atributo)


@pytest.mark.parametrize("variable", [v for v, _ in MARCAS])
@pytest.mark.parametrize("valor", ["quizas", "2"])
def test_marca_invalida(variable, valor):
    with pytest.raises(MenuConfigError, match=variable):
        MenuConfig.from_env({variable: valor})
