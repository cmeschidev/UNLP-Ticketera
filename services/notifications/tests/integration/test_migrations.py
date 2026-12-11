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


def test_tabla_plantilla_y_columnas_nuevas(engine):
    inspector = inspect(engine)
    columnas = {c["name"]: c for c in inspector.get_columns("notificacion", schema="notifications")}
    assert {"canal", "destino", "plantilla_version", "secretos_cifrados"} <= set(columnas)
    assert columnas["user_id"]["nullable"] and not columnas["canal"]["nullable"]
    assert inspector.get_pk_constraint("plantilla", schema="notifications")["constrained_columns"] == ["nombre"]


def test_migrar_de_nuevo_no_pisa_las_plantillas_editadas(db, database_url):
    from conftest import run_migrations

    with db.begin() as conn:
        conn.execute(
            text("UPDATE plantilla SET descripcion = 'editada', version = 2 WHERE nombre = 'cortesia-emitida'")
        )
    assert run_migrations(database_url).returncode == 0
    with db.connect() as conn:
        fila = conn.execute(text("SELECT descripcion, version FROM plantilla WHERE nombre = 'cortesia-emitida'")).one()
    assert tuple(fila) == ("editada", 2)


def _alembic(database_url: str, *args: str):
    import os
    import subprocess
    import sys

    from conftest import SERVICE_DIR

    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=SERVICE_DIR,
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_los_modelos_coinciden_con_las_migraciones(database_url):
    r = _alembic(database_url, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_downgrade_y_upgrade_en_una_base_aparte(postgres):
    from conftest import run_migrations
    from sqlalchemy import create_engine

    from ticketera_dbtools import build_database_url, provision
    from ticketera_dbtools.provision import connect_admin

    admin_url = postgres.get_connection_url().replace("postgresql+psycopg://", "postgresql://")
    with connect_admin(admin_url) as conn:
        provision(conn, "notif_mig", "notif_mig")
    url = build_database_url(admin_url, "notif_mig", "notif_mig")
    assert run_migrations(url).returncode == 0
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO notificacion (id, origen, plantilla, parametros, estado, intentos, creada_en, canal)"
                    " VALUES ('sin-usuario', 'directo', 'completar-registro', '{}', 'pendiente', 0, now(), 'sms')"
                )
            )
        r = _alembic(url, "downgrade", "4f2c8a1d9b7e")
        assert r.returncode == 0, r.stdout + r.stderr
        tablas = set(inspect(engine).get_table_names(schema="notif_mig"))
        assert "plantilla" not in tablas
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM notificacion")).scalar() == 0
        assert run_migrations(url).returncode == 0
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM plantilla WHERE sistema")).scalar() == 2
    finally:
        engine.dispose()
