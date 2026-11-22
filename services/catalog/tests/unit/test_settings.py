from catalog.settings import CatalogSettings, load_settings


def test_valores_por_defecto_para_el_compose():
    assert load_settings({}) == CatalogSettings()
    assert load_settings({}).database_url == "postgresql+psycopg://catalog:catalog@db:5432/ticketera"


def test_variables_de_entorno():
    s = load_settings({"DATABASE_URL": "postgresql+psycopg://x:y@h:1/d", "REDIS_URL": " redis://r:6379/1 "})
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.redis_url == "redis://r:6379/1"
