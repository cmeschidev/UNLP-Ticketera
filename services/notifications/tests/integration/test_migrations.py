"""`reflex db migrate` crea las tablas, sus restricciones y `alembic_version` dentro del schema `notifications`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def test_migracion_en_el_schema_propio(engine):
    inspector = inspect(engine)

    assert {"log_entry", "notificacion", "idempotencia_envio", "alembic_version"} <= set(
        inspector.get_table_names(schema="notifications")
    )
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "notifications"
        assert conn.execute(text("SELECT count(*) FROM notifications.alembic_version")).scalar() == 1


def test_migrar_dos_veces_no_hace_nada(database_url):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr


def test_restricciones_de_la_notificacion(engine):
    inspector = inspect(engine)
    unicas = {
        u["name"]: u["column_names"] for u in inspector.get_unique_constraints("notificacion", schema="notifications")
    }
    assert unicas["uq_notificacion_evento"] == ["event_id", "plantilla"]
    indices = {i["name"]: i["column_names"] for i in inspector.get_indexes("notificacion", schema="notifications")}
    assert indices["ix_notificacion_entrega"] == ["estado", "proximo_intento_en"]
    pk = inspector.get_pk_constraint("idempotencia_envio", schema="notifications")["constrained_columns"]
    assert pk == ["cliente", "clave"]
