import pytest

from simulador.config import ConfigError, leer

URLS = {
    "SIM_IDENTITY_API": "http://identity:8001",
    "SIM_CATALOG_API": "http://catalog:8002/",
    "SIM_SALES_API": "http://sales:8003",
}


def test_valores_por_defecto():
    c = leer(URLS)
    assert (c.identity_api, c.catalog_api, c.sales_api) == (
        "http://identity:8001",
        "http://catalog:8002",
        "http://sales:8003",
    )
    assert (c.p95_ms, c.max_errores, c.busquedas_sin_resultado, c.timeout_s) == (1000.0, 0.01, 0.1, 10.0)
    assert (c.peso_visitante, c.peso_cliente) == (9, 1)


@pytest.mark.parametrize("falta", list(URLS))
def test_falta_una_url(falta):
    env = {k: v for k, v in URLS.items() if k != falta}
    with pytest.raises(ConfigError, match=falta):
        leer(env)


def test_url_que_no_es_http():
    with pytest.raises(ConfigError, match="SIM_SALES_API"):
        leer({**URLS, "SIM_SALES_API": "sales:8003"})


def test_lee_los_opcionales():
    c = leer(
        {
            **URLS,
            "SIM_P95_MS": "500",
            "SIM_MAX_ERRORES": "0,05",
            "SIM_BUSQUEDAS_SIN_RESULTADO": "0.3",
            "SIM_TIMEOUT_S": "2.5",
            "SIM_PESO_VISITANTE": "3",
            "SIM_PESO_CLIENTE": "0",
        }
    )
    assert (c.p95_ms, c.max_errores, c.busquedas_sin_resultado, c.timeout_s) == (500.0, 0.05, 0.3, 2.5)
    assert (c.peso_visitante, c.peso_cliente) == (3, 0)


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("SIM_P95_MS", "rapido"),
        ("SIM_P95_MS", "0"),
        ("SIM_P95_MS", "-1"),
        ("SIM_MAX_ERRORES", "2"),
        ("SIM_MAX_ERRORES", "-0.1"),
        ("SIM_BUSQUEDAS_SIN_RESULTADO", "1.5"),
        ("SIM_TIMEOUT_S", "0"),
        ("SIM_PESO_VISITANTE", "1.5"),
        ("SIM_PESO_CLIENTE", "-1"),
        ("SIM_CORRIDA", "Con Espacios"),
        ("SIM_CORRIDA", "-guion"),
        ("SIM_CORRIDA", "x" * 21),
    ],
)
def test_valores_invalidos(variable, valor):
    with pytest.raises(ConfigError, match=variable):
        leer({**URLS, variable: valor})


def test_pesos_en_cero_los_dos():
    with pytest.raises(ConfigError, match="SIM_PESO_VISITANTE"):
        leer({**URLS, "SIM_PESO_VISITANTE": "0", "SIM_PESO_CLIENTE": "0"})


def test_corrida_fija():
    assert leer({**URLS, "SIM_CORRIDA": "prueba1"}).corrida == "prueba1"


def test_corrida_generada():
    a, b = leer(URLS).corrida, leer(URLS).corrida
    assert len(a) == 8 and a != b
