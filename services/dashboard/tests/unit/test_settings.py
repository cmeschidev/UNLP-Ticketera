import pytest

from dashboard.settings import ServicioConfigurado, SettingsError, load_settings


def test_valores_por_defecto():
    s = load_settings({})
    nombres = [x.nombre for x in s.servicios]
    assert nombres == ["identity", "catalog", "sales", "payments", "notifications", "recommendations"]
    assert s.servicios[5] == ServicioConfigurado("recommendations", "http://recommendations:8006")
    assert s.servicios[2] == ServicioConfigurado("sales", "http://sales:8003")
    assert (s.mailpit_url, s.timeout_segundos, s.cache_segundos) == ("http://mailpit:8025", 6.0, 25.0)
    assert s.token_timeout_segundos == 10.0


def test_servicio_agregado_por_configuracion():
    s = load_settings({"DASHBOARD_SERVICIOS": "sales=http://sales:8003/, recommendations=http://recommendations:8006"})
    assert s.servicios == (
        ServicioConfigurado("sales", "http://sales:8003"),
        ServicioConfigurado("recommendations", "http://recommendations:8006"),
    )


@pytest.mark.parametrize(
    "valor", ["sales", "=http://sales:8003", "Sales=http://x", "sales=sales:8003", "a=http://a,a=http://b", "a=http://"]
)
def test_servicios_mal_formados(valor):
    with pytest.raises(SettingsError, match="DASHBOARD_SERVICIOS"):
        load_settings({"DASHBOARD_SERVICIOS": valor})


@pytest.mark.parametrize(
    "variable", ["DASHBOARD_TIMEOUT_SEGUNDOS", "DASHBOARD_CACHE_SEGUNDOS", "DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS"]
)
@pytest.mark.parametrize("valor", ["0", "-1", "rapido"])
def test_plazos_invalidos(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})


def test_plazos_configurados():
    s = load_settings(
        {"DASHBOARD_TIMEOUT_SEGUNDOS": "1.5", "DASHBOARD_CACHE_SEGUNDOS": "10", "DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS": "4"}
    )
    assert (s.timeout_segundos, s.cache_segundos, s.token_timeout_segundos) == (1.5, 10.0, 4.0)


def test_mailpit_vacio_deshabilita_el_chequeo():
    assert load_settings({"DASHBOARD_MAILPIT_URL": ""}).mailpit_url is None


def test_mailpit_invalido():
    with pytest.raises(SettingsError, match="DASHBOARD_MAILPIT_URL"):
        load_settings({"DASHBOARD_MAILPIT_URL": "mailpit:8025"})
