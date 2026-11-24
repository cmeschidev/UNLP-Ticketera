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
    assert not c.mis_eventos_disponible and not c.dashboard_disponible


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


@pytest.mark.parametrize("valor", ["true", "1", "TRUE", "sí", "yes"])
def test_marcas_verdaderas(valor):
    c = MenuConfig.from_env({"TICKETERA_MENU_MIS_EVENTOS": valor, "TICKETERA_MENU_DASHBOARD": valor})
    assert c.mis_eventos_disponible and c.dashboard_disponible


@pytest.mark.parametrize("valor", ["quizas", "2"])
def test_marca_invalida(valor):
    with pytest.raises(MenuConfigError, match="TICKETERA_MENU_DASHBOARD"):
        MenuConfig.from_env({"TICKETERA_MENU_DASHBOARD": valor})
