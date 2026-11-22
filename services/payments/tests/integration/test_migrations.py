"""`reflex db migrate` crea las tablas y `alembic_version` dentro del schema `payments`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration

TABLAS_PAGOS = {
    "intento_pago",
    "cobro",
    "idempotencia",
    "notificacion_gateway",
    "bitacora_intento",
    "outbox",
    "transaccion",
    "asiento",
    "retencion_evento",
    "liquidacion",
    "liquidacion_linea",
    "fake_gw_cobro",
}


def test_migracion_en_el_schema_propio(engine):
    inspector = inspect(engine)

    assert {"log_entry", "alembic_version", *TABLAS_PAGOS} <= set(inspector.get_table_names(schema="payments"))
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "payments"
        assert conn.execute(text("SELECT count(*) FROM payments.alembic_version")).scalar() == 1


def test_migrar_dos_veces_no_hace_nada(database_url):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr


def test_restricciones_del_ledger(engine):
    inspector = inspect(engine)

    unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints("transaccion")}
    assert ("origen_tipo", "origen_id") in unique
    assert {tuple(u["column_names"]) for u in inspector.get_unique_constraints("intento_pago")} >= {("orden_id",)}
    checks = {c["name"] for c in inspector.get_check_constraints("asiento")}
    assert "ck_asiento_debe_o_haber" in checks


def test_el_trigger_rechaza_una_transaccion_desbalanceada(db):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError, match="desbalanceada"):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO transaccion VALUES ('t1', 'x', '1', 'mal', now())"))
            conn.execute(
                text(
                    "INSERT INTO asiento (transaccion_id, cuenta, debe, haber) VALUES ('t1', 'a', 10, 0), ('t1', 'b', 0, 9.99)"
                )
            )
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM transaccion")).scalar() == 0


def test_el_ledger_es_inmutable(db):
    from sqlalchemy.exc import DBAPIError

    with db.begin() as conn:
        conn.execute(text("INSERT INTO transaccion VALUES ('t1', 'x', '1', 'ok', now())"))
        conn.execute(
            text(
                "INSERT INTO asiento (transaccion_id, cuenta, debe, haber) VALUES ('t1', 'a', 10, 0), ('t1', 'b', 0, 10)"
            )
        )
    for sql in ("UPDATE asiento SET debe = 1", "DELETE FROM asiento", "UPDATE transaccion SET descripcion = 'x'"):
        with pytest.raises(DBAPIError, match="inmutable"), db.begin() as conn:
            conn.execute(text(sql))


def test_downgrade_y_vuelta(engine, database_url):
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", "-1")
    assert result.returncode == 0, result.stderr
    try:
        tablas = set(inspect(engine).get_table_names(schema="payments"))
        assert not tablas & TABLAS_PAGOS and "log_entry" in tablas
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert set(inspect(engine).get_table_names(schema="payments")) >= TABLAS_PAGOS
