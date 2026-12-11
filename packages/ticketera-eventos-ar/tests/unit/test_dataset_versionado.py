"""El SQLite versionado: cumple las reglas, la cobertura de la fase 1 y coincide con las instantáneas."""

import sqlite3
from collections import Counter

import pytest

from ticketera_eventos_ar.calidad import validar
from ticketera_eventos_ar.ensamblado import INSTANTANEAS, SQLITE, ensamblar, preparar
from ticketera_eventos_ar.modelo import TIPOS_CATALOG

FUERA_DEL_AMBA = {"Córdoba", "Santa Fe", "Mendoza"}  # más los partidos bonaerenses lejos del conurbano
CIUDADES_BONAERENSES_FUERA_DEL_AMBA = {"Mar del Plata", "Bahía Blanca", "Tandil"}
# catalog crea cada asiento en la transacción del alta: con más numerados supera el timeout de 10 s del cargador
NUMERADOS_POR_EVENTO_MAX = 3000


@pytest.fixture(scope="module")
def ds():
    return preparar(INSTANTANEAS)


def test_las_instantaneas_cumplen_todas_las_reglas(ds):
    assert validar(ds) == []


def test_cobertura_minima_de_la_fase_1(ds):
    assert len(ds.eventos) >= 30
    assert len(ds.lugares) >= 15
    fuera = [
        lu for lu in ds.lugares if lu.provincia in FUERA_DEL_AMBA or lu.ciudad in CIUDADES_BONAERENSES_FUERA_DEL_AMBA
    ]
    assert len(fuera) >= 5
    assert len(ds.artistas) >= 25
    assert len(ds.productoras) >= 8
    assert len(ds.personas) >= 30


def test_hay_eventos_de_todos_los_tipos_de_catalog(ds):
    assert {e.genero.tipo_catalog for e in ds.eventos} == set(TIPOS_CATALOG)


def test_casos_de_sectores_y_artistas(ds):
    assert any(len(e.artistas) > 1 for e in ds.eventos)
    assert any(all(s.es_numerado for s in e.sectores) for e in ds.eventos)
    assert any(not any(s.es_numerado for s in e.sectores) for e in ds.eventos)


def test_los_numerados_de_cada_evento_entran_en_el_timeout_de_carga(ds):
    for e in ds.eventos:
        assert sum(s.capacidad for s in e.sectores if s.es_numerado) <= NUMERADOS_POR_EVENTO_MAX, e.id


def test_la_taxonomia_cubre_los_generos_pedidos(ds):
    nombres = {g.nombre for g in ds.generos}
    pedidos = {"rock", "pop", "cuarteto", "cumbia", "trap", "tango", "folklore", "jazz", "electronica", "clasica"}
    pedidos |= {"opera", "stand-up", "infantil", "musical", "circo", "ballet"}
    assert pedidos <= nombres
    assert Counter(g.nombre for g in ds.generos)["tango"] == 2  # recital y baile


def _contenido(ruta):
    con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    try:
        tablas = [t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {t: con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in tablas}
    finally:
        con.close()


def test_el_sqlite_versionado_coincide_con_las_instantaneas(tmp_path):
    nuevo = tmp_path / "eventos-ar.sqlite"
    ensamblar(INSTANTANEAS, nuevo)
    # solo el contenido: otra versión de SQLite (por ejemplo en Linux) escribe otros bytes
    assert _contenido(SQLITE) == _contenido(nuevo), "reensamblá con `uv run ensamblar-eventos`"
