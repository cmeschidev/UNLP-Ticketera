"""`reflex db migrate` crea las tablas y `alembic_version` dentro del schema `sales`."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration

INVENTARIO = {"estado_venta_evento", "inventario_sector", "inventario_asiento"}
RESERVAS = {"reserva", "item_reserva", "intento_reserva", "outbox"}
COMPRAS = {"orden", "ticket"}
INVITADOS = {"token_invitado"}
VERIFICACION = {"verificacion_comprador"}
CONFIRMACIONES = {"envio_confirmacion"}
REVISION_INICIAL = "6cf94c69c60d"
REVISION_RESERVAS = "2560b5bb9475"
REVISION_COMPRAS = "b7d1c4e9a2f0"
REVISION_IDS_TEXTO = "c3e8a5f1d6b2"
REVISION_INVITADO = "d4f2a7c9e1b3"
REVISION_CHECKOUT_INVITADO = "e7b3c1d9a5f2"
REVISION_COMPRA_CONFIRMADA = "f2a6c8e4b1d7"
DESCRIPTIVOS = {"lugar", "imagen_hero", "imagen_tile"}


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

    assert {
        "log_entry",
        "alembic_version",
    } | INVENTARIO | RESERVAS | COMPRAS | INVITADOS | VERIFICACION | CONFIRMACIONES == set(
        inspector.get_table_names(schema="sales")
    )
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "sales"
        assert conn.execute(text("SELECT count(*) FROM sales.alembic_version")).scalar() == 1


def test_modelos_y_migraciones_coinciden(engine, database_url):
    """`alembic check` (tablas, columnas e índices) y, como el `env.py` de Reflex no compara tipos
    (`compare_type=False`), los tipos de los ids de catalog de los modelos contra la base."""
    from sqlmodel import SQLModel

    import sales.infrastructure.models  # noqa: F401 - registra las tablas en SQLModel.metadata

    result = alembic(database_url, "check")
    assert result.returncode == 0, result.stdout + result.stderr
    tipos = _tipos(engine)
    for tabla, columna in [*COLUMNAS_ID, ("estado_venta_evento", "owner_id")]:
        largo = SQLModel.metadata.tables[tabla].c[columna].type.length
        assert tipos[(tabla, columna)] == f"character varying({largo})", (tabla, columna)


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
        if conn.execute(text("SELECT to_regclass('token_invitado')")).scalar() is not None:
            conn.execute(text("DELETE FROM token_invitado"))


def test_bajar_la_migracion_de_compras(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_RESERVAS)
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


# --- etapa1-sales-ids-catalog: ids de catalog como texto ------------------------------------------

OUTBOX_NUMERICO = (
    '{"reserva_id": 902, "evento_id": 4242, "items": ['
    '{"sector_evento_id": 42421, "asiento_evento_id": 424201, "cantidad": 1}, '
    '{"sector_evento_id": 42422, "asiento_evento_id": null, "cantidad": 2}]}'
)

DATOS_NUMERICOS = [
    "INSERT INTO estado_venta_evento VALUES (4242, 'Ids', '11111111-1111-4111-8111-111111111111', 'HABILITADO',"
    " now() + interval '10 day', now() + interval '11 day', now() - interval '1 day', now() + interval '9 day',"
    " now(), now())",
    "INSERT INTO inventario_sector (id, evento_id, sector_evento_id, nombre, tipo_sector, capacidad, precio,"
    " cantidad_vendida, creado_en, actualizado_en) VALUES (900, 4242, 42421, 'Platea', 'NUMERADO', 1, 100, 1, now(),"
    " now())",
    "INSERT INTO inventario_asiento (id, inventario_sector_id, asiento_evento_id, fila, numero, estado, creado_en,"
    " actualizado_en) VALUES (901, 900, 424201, 'A', 1, 'VENDIDO', now(), now())",
    "INSERT INTO reserva (id, evento_id, usuario_id, estado, vence_en, clave_idempotencia, hash_solicitud, confirmada_en, creado_en,"
    " actualizado_en) VALUES (902, 4242, '44444444-4444-4444-8444-444444444444', 'CONFIRMADA', now() + interval '10 minute',"
    " '55555555-5555-4555-8555-555555555555', 'h', now(), now(), now())",
    "INSERT INTO item_reserva (id, reserva_id, inventario_sector_id, inventario_asiento_id, cantidad, precio_unitario,"
    " creado_en) VALUES (903, 902, 900, 901, 1, 100, now())",
    "INSERT INTO intento_reserva (clave_idempotencia, evento_id, usuario_id, resultado, creado_en)"
    " VALUES ('55555555-5555-4555-8555-555555555555', 4242, '44444444-4444-4444-8444-444444444444', 'EXITO', now())",
    "INSERT INTO orden (id, reserva_id, usuario_id, estado, monto_total, moneda, clave_idempotencia, hash_solicitud,"
    " creado_en, actualizado_en, pagada_en) VALUES (904, 902, '44444444-4444-4444-8444-444444444444', 'PAGADA', 100,"
    " 'ARS', '66666666-6666-4666-8666-666666666666', 'h', now(), now(), now())",
    "INSERT INTO ticket (orden_id, item_reserva_id, evento_id, sector_evento_id, asiento_evento_id, usuario_id,"
    " codigo_ticket, estado, precio_pagado, creado_en, actualizado_en) VALUES (904, 903, 4242, 42421, 424201,"
    " '44444444-4444-4444-8444-444444444444', '77777777-7777-4777-8777-777777777777', 'VALIDO', 100, now(), now())",
]

COLUMNAS_ID = {
    ("estado_venta_evento", "evento_id"),
    ("inventario_sector", "evento_id"),
    ("inventario_sector", "sector_evento_id"),
    ("inventario_asiento", "asiento_evento_id"),
    ("reserva", "evento_id"),
    ("intento_reserva", "evento_id"),
    ("ticket", "evento_id"),
    ("ticket", "sector_evento_id"),
    ("ticket", "asiento_evento_id"),
}


def _tipos(engine) -> dict[tuple[str, str], str]:
    with engine.connect() as conn:
        filas = conn.execute(
            text(
                "SELECT table_name, column_name, data_type, character_maximum_length FROM information_schema.columns"
                " WHERE table_schema = 'sales' AND (column_name LIKE '%evento_id' OR column_name = 'owner_id')"
            )
        ).all()
    return {(t, c): f"{d}({n})" if n else d for t, c, d, n in filas}


def test_ids_de_catalog_migrados_a_texto(engine, database_url):
    """Datos con ids numéricos: la migración los pasa a texto sin perder relaciones, y el downgrade vuelve."""
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_COMPRAS)
        assert result.returncode == 0, result.stdout + result.stderr
        assert _tipos(engine)[("estado_venta_evento", "evento_id")] == "bigint"
        with engine.begin() as conn:
            for sql in DATOS_NUMERICOS:
                conn.execute(text(sql))
            conn.execute(
                text(
                    "INSERT INTO outbox (id, tipo, version, ocurrido_en, datos, creado_en) VALUES"
                    " ('88888888-8888-4888-8888-888888888888', 'ReservaCreada', 1, now(), CAST(:d AS jsonb), now())"
                ),
                {"d": OUTBOX_NUMERICO},
            )

        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
        tipos = _tipos(engine)
        assert {tipos[c] for c in COLUMNAS_ID} == {"character varying(36)"}
        assert tipos[("estado_venta_evento", "owner_id")] == "character varying(64)"
        with engine.connect() as conn:
            owner = conn.execute(text("SELECT owner_id FROM estado_venta_evento")).scalar()
            assert owner == "11111111-1111-4111-8111-111111111111"
            ticket = conn.execute(
                text("SELECT evento_id, sector_evento_id, asiento_evento_id FROM ticket WHERE orden_id = 904")
            ).one()
            assert tuple(ticket) == ("4242", "42421", "424201")
            # Las relaciones siguen: el join por evento_id encuentra la reserva y el sector.
            unidos = conn.execute(
                text(
                    "SELECT count(*) FROM reserva r JOIN inventario_sector s ON s.evento_id = r.evento_id"
                    " WHERE r.evento_id = '4242'"
                )
            ).scalar()
            assert unidos == 1
            datos = conn.execute(text("SELECT datos FROM outbox")).scalar()
        assert datos["evento_id"] == "4242" and datos["reserva_id"] == 902
        assert datos["items"] == [
            {"sector_evento_id": "42421", "asiento_evento_id": "424201", "cantidad": 1},
            {"sector_evento_id": "42422", "asiento_evento_id": None, "cantidad": 2},
        ]
        inspector = inspect(engine)
        fks = {
            fk["name"] for t in ("inventario_sector", "reserva") for fk in inspector.get_foreign_keys(t, schema="sales")
        }
        assert {"inventario_sector_evento_id_fkey", "reserva_evento_id_fkey"} <= fks
        assert "uq_sales_ticket_asiento_evento" in {i["name"] for i in inspector.get_indexes("ticket", schema="sales")}
        with pytest.raises(IntegrityError, match="uq_sales_ticket_asiento_evento"), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO ticket (orden_id, item_reserva_id, evento_id, sector_evento_id, asiento_evento_id,"
                    " usuario_id, codigo_ticket, estado, precio_pagado, creado_en, actualizado_en) VALUES (904, 903,"
                    " '4242', '42421', '424201', '44444444-4444-4444-8444-444444444444', gen_random_uuid(),"
                    " 'VALIDO', 100, now(), now())"
                )
            )
        with pytest.raises(IntegrityError, match="reserva_evento_id_fkey"), engine.begin() as conn:
            conn.execute(text("UPDATE reserva SET evento_id = 'no-existe' WHERE id = 902"))

        # Con ids numéricos, el downgrade vuelve a BIGINT y UUID.
        result = alembic(database_url, "downgrade", REVISION_COMPRAS)
        assert result.returncode == 0, result.stdout + result.stderr
        assert _tipos(engine)[("ticket", "asiento_evento_id")] == "bigint"
        assert _tipos(engine)[("estado_venta_evento", "owner_id")] == "uuid"
        with engine.connect() as conn:
            assert conn.execute(text("SELECT datos->'evento_id' FROM outbox")).scalar() == 4242
    finally:
        _vaciar(engine)
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert _tipos(engine)[("ticket", "evento_id")] == "character varying(36)"


def test_downgrade_rechaza_ids_de_texto(engine, database_url):
    """Con un evento `e-1`, el downgrade falla, no cambia nada y nombra el valor que lo impide."""
    _vaciar(engine)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO estado_venta_evento VALUES ('e-1', 'Texto', 'o-1', 'HABILITADO',"
                    " now() + interval '10 day', now() + interval '11 day', now() - interval '1 day',"
                    " now() + interval '9 day', now(), now())"
                )
            )
        result = alembic(database_url, "downgrade", REVISION_COMPRAS)
        assert result.returncode != 0
        assert "estado_venta_evento.evento_id" in result.stderr and "'e-1'" in result.stderr
        assert _tipos(engine)[("estado_venta_evento", "evento_id")] == "character varying(36)"
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM estado_venta_evento WHERE evento_id = 'e-1'")).scalar() == 1
    finally:
        _vaciar(engine)


# --- etapa2-sales-reserva-invitado: comprador invitado --------------------------------------------


def test_restricciones_e_indices_del_invitado(engine):
    inspector = inspect(engine)
    checks = {c["name"] for c in inspector.get_check_constraints("reserva", schema="sales")}
    assert "ck_reserva_un_dueno" in checks
    uniques = {
        u["name"] for t in ("reserva", "token_invitado") for u in inspector.get_unique_constraints(t, schema="sales")
    }
    assert {"uq_reserva_usuario_clave", "uq_reserva_invitado_clave", "uq_token_invitado_hash"} <= uniques
    fks = {fk["name"] for fk in inspector.get_foreign_keys("reserva", schema="sales")}
    assert "fk_reserva_invitado" in fks
    columnas = {
        (t, c["name"]): c["nullable"]
        for t in ("reserva", "intento_reserva")
        for c in inspector.get_columns(t, schema="sales")
    }
    assert columnas[("reserva", "usuario_id")] and columnas[("reserva", "invitado_id")]
    assert columnas[("intento_reserva", "usuario_id")] and columnas[("intento_reserva", "invitado_id")]
    with engine.connect() as conn:
        definicion = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_sales_reserva_invitado_activas'")
        ).scalar()
    assert "PENDIENTE" in definicion and "PROCESANDO_PAGO" in definicion


def test_bajar_la_migracion_del_invitado_sin_invitados(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO token_invitado VALUES (gen_random_uuid(), repeat('a', 64), now(), now() + interval '1 day')"
                )
            )
        result = alembic(database_url, "downgrade", REVISION_IDS_TEXTO)
        assert result.returncode == 0, result.stdout + result.stderr
        inspector = inspect(engine)
        assert "token_invitado" not in inspector.get_table_names(schema="sales")
        columnas = {c["name"]: c["nullable"] for c in inspector.get_columns("reserva", schema="sales")}
        assert "invitado_id" not in columnas and columnas["usuario_id"] is False
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert "token_invitado" in inspect(engine).get_table_names(schema="sales")


def test_downgrade_rechaza_reservas_de_invitados(engine, database_url):
    _vaciar(engine)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO intento_reserva (clave_idempotencia, evento_id, resultado, creado_en)"
                    " VALUES (gen_random_uuid(), 'e-1', 'RECHAZADO', now())"
                )
            )
        result = alembic(database_url, "downgrade", REVISION_IDS_TEXTO)
        assert result.returncode != 0
        assert "intento_reserva" in result.stderr and "invitados" in result.stderr
        assert "token_invitado" in inspect(engine).get_table_names(schema="sales")
    finally:
        _vaciar(engine)


# --- etapa2-sales-checkout-invitado: orden y ticket de invitados, verificación del comprador -------


def test_restricciones_e_indices_del_checkout_invitado(engine):
    inspector = inspect(engine)
    checks = {
        c["name"]
        for t in ("orden", "ticket", "verificacion_comprador")
        for c in inspector.get_check_constraints(t, schema="sales")
    }
    assert {
        "ck_orden_un_dueno",
        "ck_orden_comprador_invitado",
        "ck_ticket_un_dueno",
        "ck_verificacion_comprador_intentos",
        "ck_verificacion_comprador_codigo",
    } <= checks
    uniques = {u["name"] for u in inspector.get_unique_constraints("orden", schema="sales")}
    assert {"uq_orden_usuario_clave", "uq_orden_invitado_clave"} <= uniques
    fks = {fk["name"] for t in ("orden", "ticket") for fk in inspector.get_foreign_keys(t, schema="sales")}
    assert {"fk_orden_invitado", "fk_ticket_invitado"} <= fks
    indices = {i["name"] for t in ("orden", "ticket") for i in inspector.get_indexes(t, schema="sales")}
    assert {"ix_sales_orden_invitado", "ix_sales_ticket_invitado"} <= indices
    columnas = {
        (t, c["name"]): c["nullable"] for t in ("orden", "ticket") for c in inspector.get_columns(t, schema="sales")
    }
    assert columnas[("orden", "usuario_id")] and columnas[("ticket", "usuario_id")]
    assert all(columnas[("orden", f"comprador_{c}")] for c in ("nombre", "apellido", "email", "telefono"))


def test_bajar_la_migracion_del_checkout_invitado_sin_invitados(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_INVITADO)
        assert result.returncode == 0, result.stdout + result.stderr
        inspector = inspect(engine)
        assert "verificacion_comprador" not in inspector.get_table_names(schema="sales")
        for tabla in ("orden", "ticket"):
            columnas = {c["name"]: c["nullable"] for c in inspector.get_columns(tabla, schema="sales")}
            assert "invitado_id" not in columnas and columnas["usuario_id"] is False
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert "verificacion_comprador" in inspect(engine).get_table_names(schema="sales")


def test_downgrade_rechaza_ordenes_de_invitados(engine, database_url):
    _vaciar(engine)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO estado_venta_evento VALUES ('e-9', 'Test', 'o', 'HABILITADO', now() + interval '10 day',"
                    " now() + interval '11 day', now() - interval '1 day', now() + interval '9 day', now(), now())"
                )
            )
            token = conn.execute(
                text(
                    "INSERT INTO token_invitado VALUES (gen_random_uuid(), repeat('b', 64), now(),"
                    " now() + interval '1 day') RETURNING id"
                )
            ).scalar()
            reserva = conn.execute(
                text(
                    "INSERT INTO reserva (evento_id, invitado_id, estado, vence_en, clave_idempotencia, hash_solicitud,"
                    " creado_en, actualizado_en) VALUES ('e-9', :t, 'PROCESANDO_PAGO', now() + interval '10 minute',"
                    " gen_random_uuid(), 'h', now(), now()) RETURNING id"
                ),
                {"t": token},
            ).scalar()
            conn.execute(
                text(
                    "INSERT INTO orden (reserva_id, invitado_id, comprador_nombre, comprador_apellido, comprador_email,"
                    " estado, monto_total, moneda, clave_idempotencia, hash_solicitud, creado_en, actualizado_en)"
                    " VALUES (:r, :t, 'Ana', 'Pérez', 'ana@example.com', 'PENDIENTE', 100, 'ARS', gen_random_uuid(),"
                    " 'h', now(), now())"
                ),
                {"r": reserva, "t": token},
            )
        result = alembic(database_url, "downgrade", REVISION_INVITADO)
        assert result.returncode != 0
        assert "orden" in result.stderr and "invitados" in result.stderr
        assert "verificacion_comprador" in inspect(engine).get_table_names(schema="sales")
    finally:
        _vaciar(engine)


# --- compra confirmada (etapa2-sales-compra-confirmada, design D9) --------------------------------


def test_restricciones_e_indices_de_la_compra_confirmada(engine):
    inspector = inspect(engine)
    assert "envio_confirmacion" in inspector.get_table_names(schema="sales")
    uniques = {u["name"] for u in inspector.get_unique_constraints("orden", schema="sales")}
    assert "uq_orden_codigo_compra" in uniques
    checks = {
        c["name"] for t in ("orden", "envio_confirmacion") for c in inspector.get_check_constraints(t, schema="sales")
    }
    assert {
        "ck_orden_codigo_compra_invitado",
        "ck_envio_confirmacion_canal",
        "ck_envio_confirmacion_estado",
        "ck_envio_confirmacion_intentos",
        "ck_envio_confirmacion_enviado",
    } <= checks
    pk = inspector.get_pk_constraint("envio_confirmacion", schema="sales")
    assert pk["constrained_columns"] == ["orden_id", "canal"]
    indices = {i["name"] for i in inspector.get_indexes("envio_confirmacion", schema="sales")}
    assert "ix_sales_envio_confirmacion_pendientes" in indices


def test_bajar_la_migracion_de_la_compra_confirmada(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_CHECKOUT_INVITADO)
        assert result.returncode == 0, result.stdout + result.stderr
        inspector = inspect(engine)
        assert "envio_confirmacion" not in inspector.get_table_names(schema="sales")
        assert "codigo_compra_hash" not in {c["name"] for c in inspector.get_columns("orden", schema="sales")}
        assert "verificacion_comprador" in inspector.get_table_names(schema="sales")
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    assert "envio_confirmacion" in inspect(engine).get_table_names(schema="sales")


def test_descriptivos_del_evento_nulos_de_200(engine):
    columnas = {c["name"]: c for c in inspect(engine).get_columns("estado_venta_evento", schema="sales")}
    for nombre in DESCRIPTIVOS:
        assert columnas[nombre]["nullable"] is True
        assert columnas[nombre]["type"].length == 200


def test_bajar_la_migracion_de_los_descriptivos(engine, database_url):
    from conftest import run_migrations

    _vaciar(engine)
    try:
        result = alembic(database_url, "downgrade", REVISION_COMPRA_CONFIRMADA)
        assert result.returncode == 0, result.stdout + result.stderr
        columnas = {c["name"] for c in inspect(engine).get_columns("estado_venta_evento", schema="sales")}
        assert not columnas & DESCRIPTIVOS
        assert "envio_confirmacion" in inspect(engine).get_table_names(schema="sales")
    finally:
        result = run_migrations(database_url)
        assert result.returncode == 0, result.stdout + result.stderr
    columnas = {c["name"] for c in inspect(engine).get_columns("estado_venta_evento", schema="sales")}
    assert columnas >= DESCRIPTIVOS
