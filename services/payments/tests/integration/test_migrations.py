"""`reflex db migrate` crea las tablas y `alembic_version` dentro del schema `payments`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def test_migracion_en_el_schema_propio(engine):
    inspector = inspect(engine)

    assert {"log_entry", "alembic_version"} <= set(inspector.get_table_names(schema="payments"))
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "payments"
        assert conn.execute(text("SELECT count(*) FROM payments.alembic_version")).scalar() == 1


def test_migrar_dos_veces_no_hace_nada(database_url):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr
