"""Modelos SQLModel de evento y sector: columnas, índice, FK y restricciones."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, exc, inspect, text

from catalog.infrastructure.models import AsientoRow, EventoRow, SectorRow

EVENTO_COLUMNS = {
    "id",
    "nombre",
    "descripcion",
    "fecha_inicio",
    "hora_inicio",
    "fecha_fin",
    "hora_fin",
    "lugar",
    "direccion",
    "ciudad",
    "provincia",
    "inicio_venta",
    "owner_id",
    "publicado",
    "tipo",
    "imagen_hero",
    "imagen_tile",
}

SECTOR_COLUMNS = {
    "id",
    "evento_id",
    "nombre",
    "es_numerado",
    "capacidad",
    "precio",
    "asientos_por_fila",
    "orden",
}

EVENTO_VALUES = {
    "id": "e-1",
    "nombre": "Concierto",
    "descripcion": "Descripción",
    "fecha_inicio": date(2026, 12, 15),
    "hora_inicio": time(20, 0),
    "lugar": "Teatro",
    "direccion": None,
    "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
    "owner_id": "o-1",
    "publicado": 1,
}


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    EventoRow.__table__.create(engine)
    SectorRow.__table__.create(engine)
    AsientoRow.__table__.create(engine)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        yield conn
    engine.dispose()


def insertar_evento(conn, id="e-1"):
    conn.execute(EventoRow.__table__.insert().values({**EVENTO_VALUES, "id": id}))
    conn.commit()


def insertar_sector(conn, id="s-1", nombre="Platea Este", capacidad=100, precio=Decimal("100.00")):
    conn.execute(
        SectorRow.__table__.insert().values(
            id=id,
            evento_id="e-1",
            nombre=nombre,
            es_numerado=True,
            capacidad=capacidad,
            precio=precio,
            asientos_por_fila=10,
            orden=0,
        )
    )
    conn.commit()


def test_columnas_y_longitudes_del_diseno():
    inspector = inspect(EventoRow.__table__)
    columnas = {column.name for column in inspector.columns}

    assert columnas == EVENTO_COLUMNS
    assert "organizador_id" not in columnas
    assert EventoRow.__table__.c.id.type.length == 36
    assert EventoRow.__table__.c.nombre.type.length == 200
    assert EventoRow.__table__.c.lugar.type.length == 200
    assert EventoRow.__table__.c.direccion.type.length == 300
    assert EventoRow.__table__.c.ciudad.type.length == 100
    assert EventoRow.__table__.c.provincia.type.length == 100
    assert EventoRow.__table__.c.ciudad.nullable is True
    assert EventoRow.__table__.c.provincia.nullable is True
    assert EventoRow.__table__.c.owner_id.type.length == 64
    assert EventoRow.__table__.c.descripcion.nullable is True
    assert EventoRow.__table__.c.direccion.nullable is True
    assert EventoRow.__table__.c.owner_id.nullable is False
    assert EventoRow.__table__.c.publicado.nullable is False


def test_fin_opcional_y_coherente(db):
    assert EventoRow.__table__.c.fecha_fin.nullable is True
    assert EventoRow.__table__.c.hora_fin.nullable is True
    insertar_evento(db)

    with pytest.raises(exc.IntegrityError):
        db.execute(EventoRow.__table__.insert().values({**EVENTO_VALUES, "id": "e-2", "fecha_fin": date(2026, 12, 16)}))
    db.rollback()

    with pytest.raises(exc.IntegrityError):
        db.execute(EventoRow.__table__.insert().values({**EVENTO_VALUES, "id": "e-3", "hora_fin": time(23, 0)}))
    db.rollback()

    db.execute(
        EventoRow.__table__.insert().values(
            {**EVENTO_VALUES, "id": "e-4", "fecha_fin": date(2026, 12, 16), "hora_fin": time(1, 0)}
        )
    )
    db.commit()
    assert db.execute(text("SELECT count(*) FROM evento WHERE fecha_fin IS NOT NULL")).scalar() == 1


def test_indice_compuesto_de_evento(db):
    indices = inspect(db.engine).get_indexes("evento")

    assert any(
        indice["name"] == "ix_evento_publicado_fecha_inicio_id"
        and indice["column_names"] == ["publicado", "fecha_inicio", "id"]
        and not indice["unique"]
        for indice in indices
    )


def test_indice_de_owner_para_el_listado_propio(db):
    indices = inspect(db.engine).get_indexes("evento")

    assert any(
        indice["name"] == "ix_evento_owner_publicado_fecha_inicio_id"
        and indice["column_names"] == ["owner_id", "publicado", "fecha_inicio", "id"]
        and not indice["unique"]
        for indice in indices
    )


def test_fk_de_sector_con_cascade(db):
    foreign_keys = inspect(db.engine).get_foreign_keys("sector")

    assert len(foreign_keys) == 1
    assert foreign_keys[0]["constrained_columns"] == ["evento_id"]
    assert foreign_keys[0]["referred_table"] == "evento"
    assert foreign_keys[0]["referred_columns"] == ["id"]
    assert foreign_keys[0]["options"].get("ondelete") == "CASCADE"


def test_sector_no_tiene_unique_en_nombre(db):
    inspector = inspect(db.engine)
    columns = {column["name"] for column in inspector.get_columns("sector")}

    assert columns == SECTOR_COLUMNS
    assert inspector.get_unique_constraints("sector") == []
    assert not any(
        indice["unique"] and indice["column_names"] == ["nombre"] for indice in inspector.get_indexes("sector")
    )


def test_checks_de_sector(db):
    nombres = {check["name"] for check in inspect(db.engine).get_check_constraints("sector")}

    assert {"ck_sector_capacidad_positiva", "ck_sector_precio_no_negativo"} <= nombres


def test_nombres_de_sector_se_repiten_y_cascade_borra_sectores(db):
    insertar_evento(db)
    insertar_sector(db, id="s-1", nombre="Platea")
    insertar_sector(db, id="s-2", nombre="Platea")

    assert db.execute(text("SELECT count(*) FROM sector")).scalar() == 2

    db.execute(text("DELETE FROM evento WHERE id = 'e-1'"))
    db.commit()

    assert db.execute(text("SELECT count(*) FROM sector")).scalar() == 0


def test_capacidad_debe_ser_positiva(db):
    insertar_evento(db)

    with pytest.raises(exc.IntegrityError):
        insertar_sector(db, capacidad=0)
    db.rollback()


def test_precio_no_puede_ser_negativo(db):
    insertar_evento(db)

    with pytest.raises(exc.IntegrityError):
        insertar_sector(db, precio=Decimal("-1.00"))
    db.rollback()
