"""`reflex db migrate` crea las tablas y `alembic_version` dentro del schema `sales`."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration

INVENTARIO = {"estado_venta_evento", "inventario_sector", "inventario_asiento"}
RESERVAS = {"reserva", "item_reserva", "intento_reserva", "outbox"}
COMPRAS = {"orden", "ticket"}
REVISION_INICIAL = "6cf94c69c60d"
REVISION_RESERVAS = "2560b5bb9475"


def alembic(database_url: str, *args: str) -> subprocess.CompletedProcess:
    from conftest import SERVICE_DIR

    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=SERVICE_DIR,
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_migracion_en_el_schema_propio(engine):
    inspector = inspect(engine)

    assert {"log_entry", "alembic_version"} | INVENTARIO | RESERVAS | COMPRAS == set(
        inspector.get_table_names(schema="sales")
    )
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "sales"
        assert conn.execute(text("SELECT count(*) FROM sales.alembic_version")).scalar() == 1


def test_restricciones_e_indices_del_inventario(engine):
    inspector = inspect(engine)
    checks = {c["name"] for t in INVENTARIO for c in inspector.get_check_constraints(t, schema="sales")}
    assert {
        "ck_estado_venta_evento_estado",
        "ck_estado_venta_evento_fechas_evento",
        "ck_estado_venta_evento_ventana",
        "ck_estado_venta_evento_venta_antes_del_inicio",
        "ck_inventario_sector_tipo",
        "ck_inventario_sector_sin_sobreventa",
        "ck_inventario_sector_precio",
        "ck_inventario_asiento_estado",
        "ck_inventario_asiento_retencion",
    } <= checks
    indices = {i["name"] for t in INVENTARIO for i in inspector.get_indexes(t, schema="sales")}
    assert {
        "ix_sales_inventario_sector_evento",
        "ix_sales_inventario_asiento_sector",
        "ix_sales_inventario_asiento_reserva",
    } <= indices
    with engine.connect() as conn:
        definicion = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_sales_inventario_asiento_reserva'")
        ).scalar()
    assert "WHERE (reserva_id IS NOT NULL)" in definicion


def test_migrar_dos_veces_no_hace_nada(database_url):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr


def test_restricciones_e_indices_de_reservas(engine):
    inspector = inspect(engine)
    checks = {c["name"] for t in RESERVAS for c in inspector.get_check_constraints(t, schema="sales")}
    assert {
        "ck_reserva_estado",
        "ck_reserva_vencimiento",
        "ck_reserva_confirmada_en",
        "ck_item_reserva_cantidad",
        "ck_item_reserva_precio",
        "ck_item_reserva_asiento_unitario",
        "ck_intento_reserva_resultado",
        "ck_intento_reserva_duracion",
    } <= checks
    uniques = {u["name"] for t in RESERVAS for u in inspector.get_unique_constraints(t, schema="sales")}
    assert {"uq_reserva_usuario_clave", "uq_item_reserva_asiento"} <= uniques
    fks = {fk["name"] for fk in inspector.get_foreign_keys("inventario_asiento", schema="sales")}
    assert "fk_inventario_asiento_reserva" in fks
    with engine.connect() as conn:
        definiciones = dict(
            conn.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'sales'")).all()
        )
    assert "WHERE ((estado)::text = 'PENDIENTE'::text)" in definiciones["ix_sales_reserva_vencimiento"]
    assert "WHERE ((estado)::text = 'PROCESANDO_PAGO'::text)" in definiciones["ix_sales_reserva_procesando_pago"]
    assert "WHERE (publicado_en IS NULL)" in definiciones["ix_sales_outbox_pendientes"]
    assert "creado_en DESC" in definiciones["ix_sales_reserva_usuario"]
    for indice in (
        "ix_sales_item_reserva_reserva",
        "ix_sales_item_reserva_sector",
        "ix_sales_intento_evento_fecha",
        "ix_sales_intento_clave",
        "ix_sales_intento_resultado_fecha",
    ):
        assert indice in definiciones


def test_restricciones_e_indices_de_compras(engine):
    inspector = inspect(engine)
    checks = {c["name"] for t in COMPRAS for c in inspector.get_check_constraints(t, schema="sales")}
    assert {
        "ck_orden_estado",
        "ck_orden_monto",
        "ck_orden_moneda",
        "ck_orden_pagada_en",
        "ck_ticket_estado",
        "ck_ticket_precio",
    } <= checks
    uniques = {u["name"] for t in COMPRAS for u in inspector.get_unique_constraints(t, schema="sales")}
    assert {"uq_orden_reserva", "uq_orden_usuario_clave", "uq_orden_intento_pago", "uq_ticket_codigo"} <= uniques
    with engine.connect() as conn:
        definiciones = dict(
            conn.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'sales'")).all()
        )
    unico = definiciones["uq_sales_ticket_asiento_evento"]
    assert "UNIQUE" in unico and "WHERE (asiento_evento_id IS NOT NULL)" in unico
    assert "creado_en DESC" in definiciones["ix_sales_orden_usuario"]
    assert "creado_en DESC" in definiciones["ix_sales_ticket_usuario"]
    for indice in ("ix_sales_ticket_orden", "ix_sales_ticket_item_reserva"):
        assert indice in definiciones


def _vaciar(engine) -> None:
    # La base de la sesión es compartida: se vacían los datos para poder bajar y se vuelve a subir.
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE estado_venta_evento, intento_reserva, outbox CASCADE"))


def test_bajar_la_migracion_de_compras(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", "-1")
        assert result.returncode == 0, result.stdout + result.stderr
        tablas = set(inspect(engine).get_table_names(schema="sales"))
        assert tablas == {"log_entry", "alembic_version"} | INVENTARIO | RESERVAS
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert set(inspect(engine).get_table_names(schema="sales")) >= COMPRAS


def test_bajar_la_migracion_de_reservas(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_RESERVAS)
        assert result.returncode == 0, result.stdout + result.stderr
        result = alembic(database_url, "downgrade", "-1")
        assert result.returncode == 0, result.stdout + result.stderr
        tablas = set(inspect(engine).get_table_names(schema="sales"))
        assert tablas == {"log_entry", "alembic_version"} | INVENTARIO
        fks = {fk["name"] for fk in inspect(engine).get_foreign_keys("inventario_asiento", schema="sales")}
        assert "fk_inventario_asiento_reserva" not in fks
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert set(inspect(engine).get_table_names(schema="sales")) >= RESERVAS | COMPRAS


def test_bajar_hasta_antes_del_inventario(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_INICIAL)
        assert result.returncode == 0, result.stdout + result.stderr
        tablas = set(inspect(engine).get_table_names(schema="sales"))
        assert tablas == {"log_entry", "alembic_version"}
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert set(inspect(engine).get_table_names(schema="sales")) >= INVENTARIO | RESERVAS | COMPRAS
