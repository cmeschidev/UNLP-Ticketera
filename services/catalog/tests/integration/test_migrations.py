"""2.1/2.2: tablas, semilla demo, idempotencia y downgrade dentro del schema `catalog`."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration

SERVICE_DIR = Path(__file__).resolve().parents[2]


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

    assert [evento[0] for evento in eventos] == [f"e-{n}" for n in range(1, 10)]
    assert all(evento[2] for evento in eventos)
    assert all(evento[3] for evento in eventos)
    assert [sector[0] for sector in sectores] == [f"s-{n}" for n in range(1, 19)]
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
        ("e-7", "Pista", False),
        ("e-7", "VIP", False),
        ("e-8", "Mesas", True),
        ("e-8", "General", False),
        ("e-9", "Platea", True),
        ("e-9", "Tertulia", True),
    ]
    assert all(sector[4] > 0 for sector in sectores)


def test_migrar_dos_veces_no_duplica_la_semilla(database_url, engine):
    from conftest import run_migrations

    result = run_migrations(database_url)
    assert result.returncode == 0, result.stderr
    assert conteos(engine) == (9, 18)


def test_downgrade_de_la_semilla_y_vuelta(engine, database_url):
    """Bajar hasta las tablas borra todas las semillas demo; el upgrade las restaura."""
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
    assert conteos(engine) == (9, 18)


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
    assert conteos(engine) == (9, 18)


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
    assert conteos(engine) == (9, 18)


# ---------------------------------------------------------------------------
# Landing: tipo e imágenes del evento y semilla con fechas posteriores al 20/12/2026.
# ---------------------------------------------------------------------------

REVISION_ADICIONAL = "d4e8f1a2b3c4"
REVISION_COLUMNAS_LANDING = "e5b2c8d1f7a3"


def test_columnas_de_tipo_e_imagenes(engine):
    columnas = {c["name"]: c for c in inspect(engine).get_columns("evento", schema="catalog")}

    for nombre, largo in (("tipo", 20), ("imagen_hero", 200), ("imagen_tile", 200)):
        assert columnas[nombre]["nullable"] is True
        assert columnas[nombre]["type"].length == largo
    checks = {c["name"] for c in inspect(engine).get_check_constraints("evento", schema="catalog")}
    assert "ck_evento_tipo" in checks


def test_el_check_rechaza_un_tipo_fuera_de_la_lista(engine):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE catalog.evento SET tipo = 'cumbia' WHERE id = 'e-1'"))


def test_semilla_de_la_landing(engine):
    with engine.connect() as conn:
        filas = conn.execute(
            text("SELECT id, tipo, imagen_hero, imagen_tile, fecha_inicio FROM catalog.evento ORDER BY id")
        ).all()

    tipos = {fila[0]: fila[1] for fila in filas}
    assert tipos == {
        "e-1": "concierto",
        "e-2": "jazz",
        "e-3": "teatro",
        "e-4": "concierto",
        "e-5": "teatro",
        "e-6": "jazz",
        "e-7": "electronica",
        "e-8": "folk",
        "e-9": "danza",
    }
    assert set(tipos.values()) == {"concierto", "jazz", "teatro", "electronica", "folk", "danza"}
    for evento_id, tipo, hero, tile, fecha in filas:
        assert hero == f"eventos/{tipo}-hero.jpg" and tile == f"eventos/{tipo}-tile.jpg", evento_id
        assert fecha > date(2026, 12, 20), evento_id
        assert (SERVICE_DIR / "assets" / hero).is_file() and (SERVICE_DIR / "assets" / tile).is_file()


def test_downgrade_de_la_landing_restaura_la_semilla_anterior(engine, database_url):
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", REVISION_ADICIONAL)
    assert result.returncode == 0, result.stderr
    try:
        columnas = {c["name"] for c in inspect(engine).get_columns("evento", schema="catalog")}
        assert not {"tipo", "imagen_hero", "imagen_tile"} & columnas
        assert conteos(engine) == (6, 12)
        with engine.connect() as conn:
            fechas = dict(
                conn.execute(text("SELECT id, fecha_inicio FROM catalog.evento WHERE id IN ('e-1', 'e-2')")).all()
            )
        assert fechas == {"e-1": date(2026, 12, 15), "e-2": date(2026, 12, 20)}
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert conteos(engine) == (9, 18)


def test_columnas_sin_semilla_dejan_las_filas_en_null(engine, database_url):
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", REVISION_COLUMNAS_LANDING)
    assert result.returncode == 0, result.stderr
    try:
        with engine.connect() as conn:
            con_tipo = conn.execute(text("SELECT count(*) FROM catalog.evento WHERE tipo IS NOT NULL")).scalar()
        assert con_tipo == 0
        assert conteos(engine) == (6, 12)
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------------------
# Owner demo: los eventos demo pertenecen al organizador demo de identity.
# ---------------------------------------------------------------------------

OWNER_DEMO_ID = "00000000-0000-4000-8000-000000000101"
REVISION_SEMILLA_LANDING = "f1c9a4e6b2d8"


def owners_demo(engine):
    with engine.connect() as conn:
        return dict(conn.execute(text("SELECT id, owner_id FROM catalog.evento WHERE id LIKE 'e-%'")).all())


def test_eventos_demo_del_owner_demo(engine):
    owners = owners_demo(engine)

    assert len(owners) == 9
    assert set(owners.values()) == {OWNER_DEMO_ID}


def test_downgrade_del_owner_demo_restaura_los_owners_anteriores(engine, database_url):
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", REVISION_SEMILLA_LANDING)
    assert result.returncode == 0, result.stderr
    try:
        assert owners_demo(engine) == {f"e-{n}": f"o-{n}" for n in range(1, 10)}
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    assert set(owners_demo(engine).values()) == {OWNER_DEMO_ID}


def test_el_owner_demo_no_pisa_un_evento_que_cambio_de_owner(engine, database_url):
    """La migración solo toca los eventos demo que siguen con su owner inventado."""
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", REVISION_SEMILLA_LANDING)
    assert result.returncode == 0, result.stderr
    try:
        with engine.begin() as conn:
            conn.execute(text("UPDATE catalog.evento SET owner_id = 'otro-owner' WHERE id = 'e-3'"))
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
    try:
        assert owners_demo(engine)["e-3"] == "otro-owner"
    finally:
        with engine.begin() as conn:
            conn.execute(text("UPDATE catalog.evento SET owner_id = :owner WHERE id = 'e-3'"), {"owner": OWNER_DEMO_ID})


# ---------------------------------------------------------------------------
# Sectores con asientos: columna, tabla, backfill compatible con Sales y rollback.
# ---------------------------------------------------------------------------

REVISION_ASIENTOS = "b7e4c2a9d1f6"
REVISION_ANTERIOR_ASIENTOS = "a3d8f2c6e9b1"
ASIENTOS_BACKFILL = 1200  # suma de las capacidades de los 10 sectores numerados de la semilla


def sectores_numerados(engine):
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT id, capacidad FROM catalog.sector WHERE es_numerado = true ORDER BY length(id), id")
        ).all()


def asientos_por_sector(engine):
    with engine.connect() as conn:
        filas = conn.execute(
            text("SELECT sector_id, fila, numero, id FROM catalog.asiento ORDER BY sector_id, fila, numero")
        ).all()
    agrupados = {}
    for sector_id, fila, numero, id_ in filas:
        agrupados.setdefault(sector_id, []).append((fila, numero, id_))
    return agrupados


def test_estructura_de_asientos_y_layout(engine):
    inspector = inspect(engine)

    assert "asiento" in inspector.get_table_names(schema="catalog")
    columnas_sector = {c["name"]: c for c in inspector.get_columns("sector", schema="catalog")}
    assert columnas_sector["asientos_por_fila"]["nullable"] is True
    assert columnas_sector["orden"]["nullable"] is False
    columnas_asiento = {c["name"] for c in inspector.get_columns("asiento", schema="catalog")}
    assert columnas_asiento == {"id", "sector_id", "fila", "numero"}

    checks_sector = {c["name"] for c in inspector.get_check_constraints("sector", schema="catalog")}
    checks_asiento = {c["name"] for c in inspector.get_check_constraints("asiento", schema="catalog")}
    assert "ck_sector_asientos_por_fila" in checks_sector
    assert "ck_sector_orden_no_negativo" in checks_sector
    assert "ck_asiento_numero_positivo" in checks_asiento

    uniques = {u["name"]: u["column_names"] for u in inspector.get_unique_constraints("asiento", schema="catalog")}
    assert uniques["uq_asiento_sector_fila_numero"] == ["sector_id", "fila", "numero"]
    indices = {i["name"]: i for i in inspector.get_indexes("asiento", schema="catalog")}
    assert indices["ix_asiento_sector_id"]["column_names"] == ["sector_id"]

    fks = inspector.get_foreign_keys("asiento", schema="catalog")
    assert len(fks) == 1 and fks[0]["referred_table"] == "sector"
    assert fks[0]["options"].get("ondelete") == "CASCADE"


def test_backfill_igual_a_sales_para_los_sectores_existentes(engine):
    from sales.domain import listado as sales_listado

    numerados = sectores_numerados(engine)
    generados = asientos_por_sector(engine)

    assert len(numerados) == 10
    assert sum(capacidad for _, capacidad in numerados) == ASIENTOS_BACKFILL
    for sector_id, capacidad in numerados:
        esperados = [
            (asiento.fila, asiento.numero, asiento.asiento_evento_id)
            for asiento in sales_listado.asientos_generados(sector_id, capacidad)
        ]
        assert generados[sector_id] == esperados, sector_id

    with engine.connect() as conn:
        aproximados = conn.execute(
            text("SELECT count(*) FROM catalog.sector WHERE es_numerado = true AND asientos_por_fila <> :filas"),
            {"filas": 10},
        ).scalar_one()
        generales = conn.execute(
            text("SELECT count(*) FROM catalog.sector WHERE es_numerado = false AND asientos_por_fila IS NOT NULL")
        ).scalar_one()
    assert aproximados == 0
    assert generales == 0


def test_downgrade_y_upgrade_de_asientos_conserva_la_semilla(engine, database_url):
    from conftest import run_migrations

    antes = asientos_por_sector(engine)
    assert sum(len(filas) for filas in antes.values()) == ASIENTOS_BACKFILL

    result = run_migrations(database_url, "downgrade", REVISION_ANTERIOR_ASIENTOS)
    assert result.returncode == 0, result.stderr
    try:
        inspector = inspect(engine)
        assert "asiento" not in inspector.get_table_names(schema="catalog")
        columnas = {c["name"] for c in inspector.get_columns("sector", schema="catalog")}
        assert "asientos_por_fila" not in columnas
        assert "orden" not in columnas
        assert conteos(engine) == (9, 18)
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr

    assert conteos(engine) == (9, 18)
    assert asientos_por_sector(engine) == antes


# ---------------------------------------------------------------------------
# Fin del evento: columnas opcionales, coherencia y rollback sin tocar la semilla.
# ---------------------------------------------------------------------------

REVISION_FIN = "a8d3f1c5e7b2"


def test_columnas_del_fin_son_opcionales_y_coherentes(engine):
    columnas = {c["name"]: c for c in inspect(engine).get_columns("evento", schema="catalog")}

    assert columnas["fecha_fin"]["nullable"] is True
    assert columnas["hora_fin"]["nullable"] is True
    checks = {c["name"] for c in inspect(engine).get_check_constraints("evento", schema="catalog")}
    assert "ck_evento_fin_completo" in checks


def test_la_semilla_queda_sin_fin(engine):
    with engine.connect() as conn:
        con_fin = conn.execute(
            text("SELECT count(*) FROM catalog.evento WHERE fecha_fin IS NOT NULL OR hora_fin IS NOT NULL")
        ).scalar()
    assert con_fin == 0


def test_el_check_rechaza_un_fin_a_medias(engine):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE catalog.evento SET fecha_fin = DATE '2026-12-16' WHERE id = 'e-1'"))


def test_downgrade_y_upgrade_del_fin_conserva_la_semilla(engine, database_url):
    from conftest import run_migrations

    antes_eventos, antes_sectores = conteos(engine)
    asientos_antes = sum(len(filas) for filas in asientos_por_sector(engine).values())

    result = run_migrations(database_url, "downgrade", "b7e4c2a9d1f6")
    assert result.returncode == 0, result.stderr
    try:
        columnas = {c["name"] for c in inspect(engine).get_columns("evento", schema="catalog")}
        assert not {"fecha_fin", "hora_fin"} & columnas
        checks = {c["name"] for c in inspect(engine).get_check_constraints("evento", schema="catalog")}
        assert "ck_evento_fin_completo" not in checks
        assert conteos(engine) == (antes_eventos, antes_sectores)
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr

    assert conteos(engine) == (antes_eventos, antes_sectores)
    assert sum(len(filas) for filas in asientos_por_sector(engine).values()) == asientos_antes
    with engine.connect() as conn:
        con_fin = conn.execute(
            text("SELECT count(*) FROM catalog.evento WHERE fecha_fin IS NOT NULL OR hora_fin IS NOT NULL")
        ).scalar()
    assert con_fin == 0


# ---------------------------------------------------------------------------
# Localidad estructurada: ciudad/provincia opcionales con backfill conservador.
# ---------------------------------------------------------------------------

REVISION_FIN_EVENTO = "a8d3f1c5e7b2"


def test_localidad_backfill_solo_con_provincia_conocida(engine, database_url):
    from conftest import run_migrations

    result = run_migrations(database_url, "downgrade", REVISION_FIN_EVENTO)
    assert result.returncode == 0, result.stderr
    try:
        columnas = {c["name"] for c in inspect(engine).get_columns("evento", schema="catalog")}
        assert not {"ciudad", "provincia"} & columnas
        with engine.begin() as conn:
            direccion_e1 = conn.execute(text("SELECT direccion FROM catalog.evento WHERE id = 'e-1'")).scalar()
            direccion_e2 = conn.execute(text("SELECT direccion FROM catalog.evento WHERE id = 'e-2'")).scalar()
            conn.execute(
                text("UPDATE catalog.evento SET direccion = 'Calle 7 1234, La Plata, Buenos Aires' WHERE id = 'e-1'")
            )
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        with engine.connect() as conn:
            fila = conn.execute(text("SELECT ciudad, provincia FROM catalog.evento WHERE id = 'e-1'")).one()
            fila_e2 = conn.execute(text("SELECT ciudad, provincia FROM catalog.evento WHERE id = 'e-2'")).one()
        assert fila == ("La Plata", "Buenos Aires")
        assert fila_e2 == (None, None)  # la dirección demo no trae localidad reconocible
    finally:
        result = run_migrations(database_url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        with engine.begin() as conn:
            conn.execute(text("UPDATE catalog.evento SET direccion = :d WHERE id = 'e-2'"), {"d": direccion_e2})
            conn.execute(
                text("UPDATE catalog.evento SET direccion = :d, ciudad = NULL, provincia = NULL WHERE id = 'e-1'"),
                {"d": direccion_e1},
            )
