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
    assert unicas["uq_notificacion_evento"] == ["event_id", "plantilla", "user_id"]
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
            assert conn.execute(text("SELECT count(*) FROM plantilla WHERE sistema")).scalar() == 12
    finally:
        engine.dispose()


PLANTILLAS_DE_COMPRA = ("verificacion-email", "compra-confirmada")
PLANTILLAS_DE_IDENTITY = (
    "bienvenida",
    "recuperar-contrasena",
    "contrasena-restablecida",
    "solicitud-rol-nueva",
    "solicitud-rol-aprobada",
    "solicitud-rol-rechazada",
    "rol-actualizado",
    "cuenta-estado",
)


def _base_aparte(postgres, nombre: str) -> str:
    from ticketera_dbtools import build_database_url, provision
    from ticketera_dbtools.provision import connect_admin

    admin_url = postgres.get_connection_url().replace("postgresql+psycopg://", "postgresql://")
    with connect_admin(admin_url) as conn:
        provision(conn, nombre, nombre)
    return build_database_url(admin_url, nombre, nombre)


def _plantillas(engine) -> dict[str, tuple]:
    with engine.connect() as conn:
        filas = conn.execute(text("SELECT nombre, sistema, version, descripcion FROM plantilla")).all()
    return {f.nombre: (f.sistema, f.version, f.descripcion) for f in filas}


def test_base_nueva_con_las_doce_plantillas_del_sistema(db):
    plantillas = _plantillas(db)
    assert set(plantillas) == {"cortesia-emitida", "completar-registro", *PLANTILLAS_DE_COMPRA, *PLANTILLAS_DE_IDENTITY}
    assert all(sistema and version == 1 for sistema, version, _ in plantillas.values())


def test_base_migrada_antes_suma_las_plantillas_de_compra(postgres):
    from sqlalchemy import create_engine

    url = _base_aparte(postgres, "notif_compra")
    engine = create_engine(url)
    try:
        assert _alembic(url, "upgrade", "9c3e5b7a2d41").returncode == 0
        with engine.begin() as conn:
            conn.execute(text("UPDATE plantilla SET version = 3 WHERE nombre = 'cortesia-emitida'"))
        assert set(_plantillas(engine)) == {"cortesia-emitida", "completar-registro"}

        r = _alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stdout + r.stderr
        plantillas = _plantillas(engine)
        assert {n: plantillas[n][:2] for n in PLANTILLAS_DE_COMPRA} == {n: (True, 1) for n in PLANTILLAS_DE_COMPRA}
        assert plantillas["cortesia-emitida"][1] == 3
    finally:
        engine.dispose()


def test_no_pisa_una_plantilla_de_compra_creada_por_un_admin(postgres):
    from sqlalchemy import create_engine

    url = _base_aparte(postgres, "notif_admin")
    engine = create_engine(url)
    try:
        assert _alembic(url, "upgrade", "9c3e5b7a2d41").returncode == 0
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO plantilla (nombre, descripcion, variables, variantes, activa, sistema, version,"
                    " creada_en, actualizada_en) VALUES ('compra-confirmada', 'del admin', '[]',"
                    ' \'{"sms": {"texto": "hola"}}\', true, false, 2, now(), now())'
                )
            )
        assert _alembic(url, "upgrade", "head").returncode == 0
        assert _plantillas(engine)["compra-confirmada"] == (False, 2, "del admin")

        r = _alembic(url, "downgrade", "9c3e5b7a2d41")
        assert r.returncode == 0, r.stdout + r.stderr
        plantillas = _plantillas(engine)
        assert plantillas["compra-confirmada"] == (False, 2, "del admin")
        assert "verificacion-email" not in plantillas
    finally:
        engine.dispose()


def test_downgrade_conserva_las_plantillas_de_compra_editadas(postgres):
    from sqlalchemy import create_engine

    url = _base_aparte(postgres, "notif_down")
    engine = create_engine(url)
    try:
        assert _alembic(url, "upgrade", "head").returncode == 0
        with engine.begin() as conn:
            conn.execute(text("UPDATE plantilla SET version = 2 WHERE nombre = 'verificacion-email'"))

        r = _alembic(url, "downgrade", "9c3e5b7a2d41")
        assert r.returncode == 0, r.stdout + r.stderr
        plantillas = _plantillas(engine)
        assert plantillas["verificacion-email"][1] == 2
        assert "compra-confirmada" not in plantillas
        assert {"cortesia-emitida", "completar-registro"} <= set(plantillas)

        assert _alembic(url, "upgrade", "head").returncode == 0
        assert set(PLANTILLAS_DE_COMPRA) <= set(_plantillas(engine))
    finally:
        engine.dispose()


def test_base_migrada_antes_suma_las_plantillas_de_identity(postgres):
    from sqlalchemy import create_engine

    url = _base_aparte(postgres, "notif_ident")
    engine = create_engine(url)
    try:
        assert _alembic(url, "upgrade", "c8f2b6e1a374").returncode == 0
        with engine.begin() as conn:
            conn.execute(text("UPDATE plantilla SET version = 3 WHERE nombre = 'compra-confirmada'"))
            conn.execute(
                text(
                    "INSERT INTO plantilla (nombre, descripcion, variables, variantes, activa, sistema, version,"
                    " creada_en, actualizada_en) VALUES ('recuperar-contrasena', 'creada a mano', '[]',"
                    ' \'{"email": {"asunto": "a", "html": "h", "texto": "t"}}\', true, false, 1, now(), now())'
                )
            )
        r = _alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stdout + r.stderr
        plantillas = _plantillas(engine)
        nuevas = [n for n in PLANTILLAS_DE_IDENTITY if n != "recuperar-contrasena"]
        assert {n: plantillas[n][:2] for n in nuevas} == {n: (True, 1) for n in nuevas}
        assert plantillas["recuperar-contrasena"] == (False, 1, "creada a mano")  # no se pisa
        assert plantillas["compra-confirmada"][1] == 3

        assert _alembic(url, "upgrade", "head").returncode == 0  # dos veces: sin cambios
        assert _plantillas(engine) == plantillas

        with engine.begin() as conn:
            conn.execute(text("UPDATE plantilla SET version = 2 WHERE nombre = 'bienvenida'"))
        r = _alembic(url, "downgrade", "c8f2b6e1a374")
        assert r.returncode == 0, r.stdout + r.stderr
        plantillas = _plantillas(engine)
        assert plantillas["bienvenida"][1] == 2  # editada: se conserva
        assert plantillas["recuperar-contrasena"] == (False, 1, "creada a mano")
        assert (set(nuevas) - {"bienvenida"}).isdisjoint(plantillas)  # las no editadas se borran
    finally:
        engine.dispose()


def test_downgrade_de_la_restriccion_por_destinatario(postgres):
    from sqlalchemy import create_engine

    url = _base_aparte(postgres, "notif_uq")
    engine = create_engine(url)
    try:
        assert _alembic(url, "upgrade", "head").returncode == 0
        r = _alembic(url, "downgrade", "b7e4d2a9c513")
        assert r.returncode == 0, r.stdout + r.stderr
        unicas = {
            u["name"]: u["column_names"]
            for u in inspect(engine).get_unique_constraints("notificacion", schema="notif_uq")
        }
        assert unicas["uq_notificacion_evento"] == ["event_id", "plantilla"]
        assert _alembic(url, "upgrade", "head").returncode == 0
    finally:
        engine.dispose()
