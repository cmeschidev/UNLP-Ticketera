"""Modelo: el esquema se crea con sus pragmas y las dataclasses son inmutables."""

import dataclasses
import sqlite3

import pytest

from ticketera_eventos_ar.modelo import VERSION_ESQUEMA, Sector, crear_esquema

TABLAS = {
    "metadatos",
    "genero",
    "lugar",
    "artista",
    "artista_genero",
    "productora",
    "evento",
    "evento_artista",
    "sector",
    "persona",
    "persona_genero",
}


def test_esquema_crea_las_tablas_y_la_version():
    con = sqlite3.connect(":memory:")
    crear_esquema(con)

    tablas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tablas == TABLAS
    assert con.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
    assert con.execute("PRAGMA page_size").fetchone()[0] == 4096


def test_sector_numerado_calcula_la_capacidad_por_forma():
    s = Sector(nombre="Platea", clase="platea", es_numerado=True, precio=30000, filas=20, asientos_por_fila=10)
    assert s.capacidad == 200


def test_sector_general_usa_el_cupo():
    s = Sector(nombre="Campo", clase="general", es_numerado=False, precio=20000, cupo=5000)
    assert s.capacidad == 5000


def test_las_dataclasses_son_inmutables():
    s = Sector(nombre="Campo", clase="general", es_numerado=False, precio=20000, cupo=5000)
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.precio = 1  # type: ignore[misc]
