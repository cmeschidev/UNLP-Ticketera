"""4.1: `reflex db migrate` crea las tablas y `alembic_version` dentro del schema `identity`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def test_migracion_crea_las_tablas_en_el_schema_identity(engine):
    inspector = inspect(engine)

    tablas = set(inspector.get_table_names(schema="identity"))
    assert {"usuario", "usuario_rol", "sesion_refresh", "refresh_token", "outbox", "log_entry", "alembic_version"} <= tablas
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "identity"
        assert conn.execute(text("SELECT count(*) FROM identity.alembic_version")).scalar() == 1


def test_restricciones(engine):
    inspector = inspect(engine)

    assert inspector.get_pk_constraint("usuario_rol")["constrained_columns"] == ["usuario_id", "rol"]
    unique = {
        table: [tuple(c["column_names"]) for c in inspector.get_unique_constraints(table)]
        for table in ("usuario", "refresh_token", "outbox")
    }
    assert ("email",) in unique["usuario"]
    assert ("token_hash",) in unique["refresh_token"]
    assert ("event_id",) in unique["outbox"]


def test_migrar_dos_veces_no_hace_nada(database_url):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr
