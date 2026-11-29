"""2.1/2.2: tablas, semilla demo, idempotencia y downgrade dentro del schema `catalog`."""

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def conteos(engine):
    with engine.connect() as conn:
        eventos = conn.execute(text("SELECT count(*) FROM catalog.evento")).scalar()
        sectores = conn.execute(text("SELECT count(*) FROM catalog.sector")).scalar()
    return eventos, sectores


REVISION_TABLAS = "2f647bd02629"
REVISION_SEMILLA_ORIGINAL = "5759f691b78e"


def test_migracion_en_el_schema_propio(engine):
    inspector = inspect(engine)

    assert {"log_entry", "alembic_version", "evento", "sector"} <= set(inspector.get_table_names(schema="catalog"))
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
                ORDER BY length(id), id
            """)
        ).all()

    assert [evento[0] for evento in eventos] == ["e-1", "e-2", "e-3", "e-4", "e-5", "e-6"]
    assert all(evento[2] for evento in eventos)
    assert all(evento[3] for evento in eventos)
    assert [sector[0] for sector in sectores] == [f"s-{n}" for n in range(1, 13)]
    assert [(sector[1], sector[2], sector[3]) for sector in sectores] == [
        ("e-1", "Platea numerada", True),
        ("e-1", "Campo no numerado", False),
        ("e-2", "Platea numerada", True),
        ("e-2", "Campo no numerado", False),
        ("e-3", "Platea numerada", True),
        ("e-3", "Campo no numerado", False),
        ("e-4", "Campo general", False),
        ("e-4", "Platea preferencial", True),
        ("e-5", "Platea", True),
        ("e-5", "Pullman", True),
        ("e-6", "Platea", True),
        ("e-6", "Césped", False),
    ]
    assert all(sector[4] > 0 for sector in sectores)


def test_migrar_dos_veces_no_duplica_la_semilla(database_url, engine):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr
    assert conteos(engine) == (6, 12)


def test_downgrade_de_la_semilla_y_vuelta(engine, database_url):
    """Tres revisiones atrás borran las dos semillas demo; el upgrade las restaura."""
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", REVISION_TABLAS)
    assert result.returncode == 0, result.stderr
    try:
        tablas = set(inspect(engine).get_table_names(schema="catalog"))
        assert {"evento", "sector"} <= tablas
        assert conteos(engine) == (0, 0)
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert conteos(engine) == (6, 12)


# ---------------------------------------------------------------------------
# Migración del primer PR: solo el índice de propiedad, sin columnas nuevas.
# ---------------------------------------------------------------------------

INDICE_OWNER = "ix_evento_owner_publicado_fecha_inicio_id"
INDICE_PUBLICADOS = "ix_evento_publicado_fecha_inicio_id"


def indices_evento(engine):
    return {indice["name"]: indice for indice in inspect(engine).get_indexes("evento", schema="catalog")}


def test_indice_de_owner_y_original_publicado(engine):
    indices = indices_evento(engine)

    assert indices[INDICE_OWNER]["column_names"] == ["owner_id", "publicado", "fecha_inicio", "id"]
    assert indices[INDICE_OWNER]["unique"] is False
    assert indices[INDICE_PUBLICADOS]["column_names"] == ["publicado", "fecha_inicio", "id"]


def test_no_hay_columnas_de_estado_zona_o_version(engine):
    columnas = {columna["name"] for columna in inspect(engine).get_columns("evento", schema="catalog")}

    assert "zona_horaria" not in columnas
    assert not {"estado", "fin_evento", "version_evento"} & columnas


def test_migrar_dos_veces_no_duplica_indices(database_url, engine):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr

    nombres = [indice["name"] for indice in inspect(engine).get_indexes("evento", schema="catalog")]

    assert nombres.count(INDICE_OWNER) == 1
    assert nombres.count(INDICE_PUBLICADOS) == 1
    assert conteos(engine) == (6, 12)


def test_downgrade_del_indice_conserva_tablas_y_datos(engine, database_url):
    from conftest import run_migrations

    assert INDICE_OWNER in indices_evento(engine)

    # La semilla adicional depende del índice: al bajar a la revisión anterior
    # queda la semilla original (3 eventos, 6 sectores) y el índice removido.
    result = run_migrations(database_url, "downgrade", REVISION_SEMILLA_ORIGINAL)
    assert result.returncode == 0, result.stderr
    try:
        indices = indices_evento(engine)
        assert INDICE_OWNER not in indices
        assert INDICE_PUBLICADOS in indices
        assert {"evento", "sector"} <= set(inspect(engine).get_table_names(schema="catalog"))
        assert conteos(engine) == (3, 6)
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr

    assert INDICE_OWNER in indices_evento(engine)
    assert conteos(engine) == (6, 12)
