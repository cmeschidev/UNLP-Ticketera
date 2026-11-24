from catalog.settings import CatalogSettings, load_settings


def test_valores_por_defecto_para_el_compose():
    assert load_settings({}) == CatalogSettings()
    assert load_settings({}).database_url == "postgresql+psycopg://catalog:catalog@db:5432/ticketera"
    assert load_settings({}).sales_ui_url == "http://localhost:3003"
    assert load_settings({}).sales_api_url == "http://sales:8003"


def test_variables_de_entorno():
    s = load_settings(
        {
            "DATABASE_URL": "postgresql+psycopg://x:y@h:1/d",
            "REDIS_URL": " redis://r:6379/1 ",
            "SALES_UI_URL": "http://ventas:3003/",
            "SALES_API_URL": "http://sales:8003/",
        }
    )
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.redis_url == "redis://r:6379/1"
    assert s.sales_ui_url == "http://ventas:3003"
    assert s.sales_api_url == "http://sales:8003"
