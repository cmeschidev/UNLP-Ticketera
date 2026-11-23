import uuid

import pytest

from sales.settings import DEMO_OWNER_ID, SalesSettings, SettingsError, load_settings


def test_valores_por_defecto_para_el_compose():
    s = load_settings({})
    assert s == SalesSettings()
    assert s.database_url == "postgresql+psycopg://sales:sales@db:5432/ticketera"
    assert s.catalog_api_url == "http://catalog:8002"
    assert s.catalog_timeout_seconds == 5.0
    assert s.demo_seed is True
    assert s.demo_owner_id == DEMO_OWNER_ID
    assert s.reserva_ttl_minutos == 10
    assert s.reserva_job_intervalo_segundos == 60
    assert s.reserva_max_entradas == 10
    assert s.reserva_lock_espera_ms == 1000


def test_variables_de_entorno():
    owner = uuid.uuid4()
    s = load_settings(
        {
            "DATABASE_URL": "postgresql+psycopg://x:y@h:1/d",
            "REDIS_URL": " redis://r:6379/1 ",
            "CATALOG_API_URL": "http://cat:9000/",
            "CATALOG_TIMEOUT_SECONDS": "2.5",
            "SALES_DEMO_SEED": "false",
            "SALES_DEMO_OWNER_ID": str(owner),
            "RESERVA_TTL_MINUTOS": "1",
            "RESERVA_JOB_INTERVALO_SEGUNDOS": " 15 ",
            "RESERVA_MAX_ENTRADAS": "4",
            "RESERVA_LOCK_ESPERA_MS": "250",
        }
    )
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.redis_url == "redis://r:6379/1"
    assert s.catalog_api_url == "http://cat:9000"
    assert s.catalog_timeout_seconds == 2.5
    assert s.demo_seed is False
    assert s.demo_owner_id == owner
    assert (s.reserva_ttl_minutos, s.reserva_job_intervalo_segundos) == (1, 15)
    assert (s.reserva_max_entradas, s.reserva_lock_espera_ms) == (4, 250)


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("CATALOG_API_URL", "catalog:8002"),
        ("CATALOG_TIMEOUT_SECONDS", "abc"),
        ("CATALOG_TIMEOUT_SECONDS", "0"),
        ("CATALOG_TIMEOUT_SECONDS", "-1"),
        ("SALES_DEMO_SEED", "quizas"),
        ("SALES_DEMO_OWNER_ID", "no-es-uuid"),
        ("RESERVA_TTL_MINUTOS", "0"),
        ("RESERVA_TTL_MINUTOS", "1.5"),
        ("RESERVA_JOB_INTERVALO_SEGUNDOS", "-60"),
        ("RESERVA_MAX_ENTRADAS", "diez"),
        ("RESERVA_LOCK_ESPERA_MS", "0"),
    ],
)
def test_valor_invalido_nombra_la_variable(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})
