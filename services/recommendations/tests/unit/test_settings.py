"""Settings: defaults del compose y validación de variables."""

import pytest

from recommendations.settings import RecommendationsSettings, SettingsError, load_settings


def test_defaults():
    s = load_settings({})
    assert s == RecommendationsSettings()
    assert s.database_url == "postgresql+psycopg://recommendations:recommendations@db:5432/ticketera"
    assert s.retencion_vistas_dias == 30
    assert (s.identity_url, s.catalog_url, s.sales_url) == (
        "http://identity:8001",
        "http://catalog:8002",
        "http://sales:8003",
    )


def test_variables_de_entorno():
    s = load_settings(
        {
            "DATABASE_URL": "postgresql+psycopg://x:y@h:1/d",
            "RECOMMENDATIONS_RETENCION_VISTAS_DIAS": "7",
            "RECOMMENDATIONS_CATALOG_URL": "http://catalog:9999/",
        }
    )
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.retencion_vistas_dias == 7
    assert s.catalog_url == "http://catalog:9999"


@pytest.mark.parametrize(
    "env",
    [
        {"RECOMMENDATIONS_RETENCION_VISTAS_DIAS": "0"},
        {"RECOMMENDATIONS_RETENCION_VISTAS_DIAS": "abc"},
        {"RECOMMENDATIONS_CATALOG_URL": "catalog:8002"},
    ],
)
def test_invalidas(env):
    with pytest.raises(SettingsError):
        load_settings(env)
