"""Límite de login configurable: valores por defecto, lectura, validación y armado del limitador."""

import pytest

from identity.container import Container
from identity.settings import SettingsError, load_settings
from ticketera_auth import load_config

VARIABLES = (
    "LOGIN_INTENTOS_POR_IP",
    "LOGIN_VENTANA_IP_SEGUNDOS",
    "LOGIN_FALLOS_POR_EMAIL",
    "LOGIN_VENTANA_EMAIL_SEGUNDOS",
)


def test_sin_variables_quedan_los_valores_de_siempre():
    s = load_settings({})
    assert (s.login_intentos_por_ip, s.login_ventana_ip_segundos) == (30, 60)
    assert (s.login_fallos_por_email, s.login_ventana_email_segundos) == (5, 900)


def test_las_variables_se_leen():
    s = load_settings(dict(zip(VARIABLES, ("1000", "30", "2", "300"), strict=True)))
    assert (s.login_intentos_por_ip, s.login_ventana_ip_segundos) == (1000, 30)
    assert (s.login_fallos_por_email, s.login_ventana_email_segundos) == (2, 300)


@pytest.mark.parametrize("variable", VARIABLES)
@pytest.mark.parametrize("valor", ["0", "-1", "quince"])
def test_un_valor_invalido_impide_arrancar(variable, valor):
    with pytest.raises(SettingsError, match=variable) as exc:
        load_settings({variable: valor})
    assert "entero positivo" in str(exc.value)


def test_el_container_arma_el_limitador_con_la_configuracion(tmp_path):
    env = dict(zip(VARIABLES, ("1000", "30", "2", "300"), strict=True))
    c = Container(load_settings(env | {"SIGNING_KEY_PATH": str(tmp_path / "k.pem")}), load_config({}))

    limiter = c.deps.limiter

    assert (limiter.ip_limit, limiter.ip_window) == (1000, 30)
    assert (limiter.email_limit, limiter.email_window) == (2, 300)


def test_el_container_sin_variables_usa_los_valores_de_siempre(tmp_path):
    c = Container(load_settings({"SIGNING_KEY_PATH": str(tmp_path / "k.pem")}), load_config({}))

    assert (c.limiter.ip_limit, c.limiter.ip_window) == (30, 60)
    assert (c.limiter.email_limit, c.limiter.email_window) == (5, 900)
