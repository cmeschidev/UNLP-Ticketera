"""2.1/2.2: tablas, semilla demo, idempotencia y downgrade dentro del schema `catalog`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def conteos(engine):
    with engine.connect() as conn:
        eventos = conn.execute(text("SELECT count(*) FROM catalog.evento")).scalar()
        sectores = conn.execute(text("SELECT count(*) FROM catalog.sector")).scalar()
    return eventos, sectores


def test_migracion_en_el_schema_propio(engine):
    inspector = inspect(engine)

    assert {"log_entry", "alembic_version", "evento", "sector"} <= set(
        inspector.get_table_names(schema="catalog")
    )
    assert inspector.get_table_names(schema="public") == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "catalog"
        assert conn.execute(text("SELECT count(*) FROM catalog.alembic_version")).scalar() == 1


def test_semilla_demo(engine):
    with engine.connect() as conn:
        eventos = conn.execute(
            text("""
                SELECT id, nombre, owner_id, publicado
                FROM catalog.evento
                ORDER BY id
            """)
        ).all()
        sectores = conn.execute(
            text("""
                SELECT id, evento_id, nombre, es_numerado, capacidad
                FROM catalog.sector
                ORDER BY id
            """)
        ).all()

    assert [evento[0] for evento in eventos] == ["e-1", "e-2", "e-3"]
    assert all(evento[2] for evento in eventos)
    assert all(evento[3] for evento in eventos)
    assert [sector[0] for sector in sectores] == ["s-1", "s-2", "s-3", "s-4", "s-5", "s-6"]
    assert [(sector[1], sector[2]) for sector in sectores] == [
        ("e-1", "Platea numerada"),
        ("e-1", "Campo no numerado"),
        ("e-2", "Platea numerada"),
        ("e-2", "Campo no numerado"),
        ("e-3", "Platea numerada"),
        ("e-3", "Campo no numerado"),
    ]
    assert all(sector[3] == (sector[2] == "Platea numerada") for sector in sectores)
    assert all(sector[4] > 0 for sector in sectores)


def test_migrar_dos_veces_no_duplica_la_semilla(database_url, engine):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr
    assert conteos(engine) == (3, 6)


def test_downgrade_de_la_semilla_y_vuelta(engine, database_url):
    """El downgrade borra solo los datos demo y el upgrade los restaura."""
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", "-1")
    assert result.returncode == 0, result.stderr
    try:
        tablas = set(inspect(engine).get_table_names(schema="catalog"))
        assert {"evento", "sector"} <= tablas
        assert conteos(engine) == (0, 0)
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert conteos(engine) == (3, 6)
