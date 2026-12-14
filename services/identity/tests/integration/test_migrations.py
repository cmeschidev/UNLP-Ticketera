"""4.1: `reflex db migrate` crea las tablas y `alembic_version` dentro del schema `identity`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def test_migracion_crea_las_tablas_en_el_schema_identity(engine):
    inspector = inspect(engine)

    tablas = set(inspector.get_table_names(schema="identity"))
    assert {
        "usuario",
        "usuario_rol",
        "sesion_refresh",
        "refresh_token",
        "outbox",
        "log_entry",
        "alembic_version",
        "cliente_servicio",
        "cliente_servicio_rol",
        "solicitud_rol",
        "token_recuperacion",
    } <= tablas
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "identity"
        assert conn.execute(text("SELECT count(*) FROM identity.alembic_version")).scalar() == 1


def test_restricciones(engine):
    inspector = inspect(engine)

    assert inspector.get_pk_constraint("usuario_rol")["constrained_columns"] == ["usuario_id", "rol"]
    assert inspector.get_pk_constraint("cliente_servicio")["constrained_columns"] == ["client_id"]
    assert inspector.get_pk_constraint("cliente_servicio_rol")["constrained_columns"] == ["client_id", "rol"]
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


def test_downgrade_de_clientes_de_servicio_y_vuelta(engine, database_url):
    """La migración de clientes de servicio se revierte borrando sus tablas y se vuelve a aplicar."""
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", "6d1bab757700")
    assert result.returncode == 0, result.stderr
    try:
        tablas = set(inspect(engine).get_table_names(schema="identity"))
        assert "cliente_servicio" not in tablas and "cliente_servicio_rol" not in tablas
        assert "usuario" in tablas
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert "cliente_servicio" in set(inspect(engine).get_table_names(schema="identity"))


def test_solicitud_rol_indices_y_restricciones(engine):
    inspector = inspect(engine)

    indices = {i["name"]: i for i in inspector.get_indexes("solicitud_rol")}
    pendiente = indices["uq_solicitud_rol_pendiente"]
    assert pendiente["unique"] and pendiente["column_names"] == ["usuario_id", "rol"]
    assert "pendiente" in pendiente["dialect_options"]["postgresql_where"]
    assert indices["ix_solicitud_rol_estado_creada"]["column_names"] == ["estado", "creada_en", "id"]
    assert indices["ix_solicitud_rol_servicio_creada"]["column_names"] == ["servicio", "creada_en", "id"]
    assert [c["name"] for c in inspector.get_check_constraints("solicitud_rol")] == ["ck_solicitud_rol_estado"]


def test_downgrade_de_solicitudes_de_rol_y_vuelta(engine, database_url):
    """Se revierte borrando solo su tabla, sin tocar usuarios ni roles, y se vuelve a aplicar."""
    from conftest import run_migrations

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM usuario WHERE id = 'u-mig'"))
        conn.execute(
            text(
                "INSERT INTO usuario (id, email, nombre, password_hash, activo, creado_en, version)"
                " VALUES ('u-mig', 'mig@x.com', 'm', 'h', true, now(), 0)"
            )
        )
        conn.execute(text("INSERT INTO usuario_rol (usuario_id, rol) VALUES ('u-mig', 'event_owner')"))
    result = run_migrations(database_url, "downgrade", "3afef2dbf93c")
    assert result.returncode == 0, result.stderr
    try:
        tablas = set(inspect(engine).get_table_names(schema="identity"))
        assert "solicitud_rol" not in tablas and "cliente_servicio" in tablas
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT rol FROM usuario_rol WHERE usuario_id = 'u-mig'")).scalar() == "event_owner"
            )
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert "solicitud_rol" in set(inspect(engine).get_table_names(schema="identity"))


def test_roles_excluyentes_normaliza_las_cuentas_y_es_idempotente(engine, database_url):
    """La migración de roles excluyentes quita `customer` a admin y owner, y no toca a los clientes."""
    from conftest import run_migrations

    cuentas = {"u-adm": ("admin", "customer"), "u-own": ("customer", "event_owner"), "u-cli": ("customer",)}
    result = run_migrations(database_url, "downgrade", "9b41e7c05a2d")
    assert result.returncode == 0, result.stderr
    with engine.begin() as conn:
        for uid, roles in cuentas.items():
            conn.execute(text("DELETE FROM usuario WHERE id = :id"), {"id": uid})
            conn.execute(
                text(
                    "INSERT INTO usuario (id, email, nombre, password_hash, activo, creado_en, version)"
                    " VALUES (:id, :email, 'm', 'h', true, now(), 0)"
                ),
                {"id": uid, "email": f"{uid}@x.com"},
            )
            for rol in roles:
                conn.execute(
                    text("INSERT INTO usuario_rol (usuario_id, rol) VALUES (:id, :rol)"), {"id": uid, "rol": rol}
                )

    def roles_de(uid):
        with engine.connect() as conn:
            filas = conn.execute(text("SELECT rol FROM usuario_rol WHERE usuario_id = :id ORDER BY rol"), {"id": uid})
            return [r for (r,) in filas]

    for _ in range(2):  # la segunda vez no cambia nada
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert roles_de("u-adm") == ["admin"] and roles_de("u-own") == ["event_owner"]
        assert roles_de("u-cli") == ["customer"]
        run_migrations(database_url, "downgrade", "9b41e7c05a2d")
    result = run_migrations(database_url, "upgrade", "head")
    assert result.returncode == 0, result.stderr


def test_customer_minimo_repara_las_cuentas_sin_rol_de_negocio(engine, database_url):
    """La migración asigna `customer` a toda cuenta sin rol de negocio, activa o no, sin publicar eventos."""
    from conftest import run_migrations

    cuentas = {"u-sin": (True, ()), "u-inactiva": (False, ()), "u-mod": (True, ("catalog:moderator",))}
    result = run_migrations(database_url, "downgrade", "c4e1a7d2f905")
    assert result.returncode == 0, result.stderr
    with engine.begin() as conn:
        for uid, (activo, roles) in cuentas.items():
            conn.execute(text("DELETE FROM usuario WHERE id = :id"), {"id": uid})
            conn.execute(
                text(
                    "INSERT INTO usuario (id, email, nombre, password_hash, activo, creado_en, version)"
                    " VALUES (:id, :email, 'm', 'h', :activo, now(), 0)"
                ),
                {"id": uid, "email": f"{uid}@x.com", "activo": activo},
            )
            for rol in roles:
                conn.execute(
                    text("INSERT INTO usuario_rol (usuario_id, rol) VALUES (:id, :rol)"), {"id": uid, "rol": rol}
                )

    def roles_de(uid):
        with engine.connect() as conn:
            filas = conn.execute(text("SELECT rol FROM usuario_rol WHERE usuario_id = :id ORDER BY rol"), {"id": uid})
            return [r for (r,) in filas]

    def eventos():
        with engine.connect() as conn:
            return conn.execute(text("SELECT count(*) FROM outbox")).scalar_one()

    antes = eventos()
    for _ in range(2):  # la segunda vez no cambia nada
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert roles_de("u-sin") == ["customer"] and roles_de("u-inactiva") == ["customer"]
        assert roles_de("u-mod") == ["catalog:moderator", "customer"]
        assert eventos() == antes
        run_migrations(database_url, "downgrade", "c4e1a7d2f905")
    result = run_migrations(database_url, "upgrade", "head")
    assert result.returncode == 0, result.stderr


def test_streams_con_punto_renombra_el_outbox_y_vuelve(engine, database_url):
    """La migración pasa las filas del outbox a `identity.<agregado>` y el downgrade las devuelve."""
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", "673363b0e71b")
    assert result.returncode == 0, result.stderr
    try:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM outbox WHERE event_id LIKE 'ev-mig-%'"))
            for i, stream in enumerate(("identity:events:usuario", "identity:events:solicitud_rol")):
                conn.execute(
                    text(
                        "INSERT INTO outbox (event_id, event_type, version, stream, payload, occurred_at)"
                        " VALUES (:id, 'X', 1, :stream, '{}', now())"
                    ),
                    {"id": f"ev-mig-{i}", "stream": stream},
                )
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr

    def streams():
        with engine.connect() as conn:
            filas = conn.execute(text("SELECT stream FROM outbox WHERE event_id LIKE 'ev-mig-%' ORDER BY event_id"))
            return [s for (s,) in filas]

    try:
        assert streams() == ["identity.usuario", "identity.solicitud_rol"]
        result = run_migrations(database_url, "downgrade", "673363b0e71b")
        assert result.returncode == 0, result.stderr
        assert streams() == ["identity:events:usuario", "identity:events:solicitud_rol"]
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM outbox WHERE event_id LIKE 'ev-mig-%'"))


def test_downgrade_de_token_recuperacion_y_vuelta(engine, database_url):
    """El downgrade borra solo la tabla de tokens de recuperación y se vuelve a aplicar."""
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", "e5b2c8d1f047")
    assert result.returncode == 0, result.stderr
    try:
        tablas = set(inspect(engine).get_table_names(schema="identity"))
        assert "token_recuperacion" not in tablas and "usuario" in tablas
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    inspector = inspect(engine)
    assert inspector.get_pk_constraint("token_recuperacion")["constrained_columns"] == ["usuario_id"]
    assert [tuple(c["column_names"]) for c in inspector.get_unique_constraints("token_recuperacion")] == [
        ("token_hash",)
    ]


def test_el_modelo_coincide_con_las_migraciones(database_url):
    from conftest import run_migrations

    result = run_migrations(database_url, "check")
    assert result.returncode == 0, result.stdout + result.stderr
