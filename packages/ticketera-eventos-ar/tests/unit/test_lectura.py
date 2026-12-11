"""API de lectura sobre el SQLite versionado: filtros, solo lectura y lectores concurrentes."""

import sqlite3
import subprocess
import sys

import pytest

from ticketera_eventos_ar.ensamblado import INSTANTANEAS, SQLITE, preparar
from ticketera_eventos_ar.lectura import abrir


@pytest.fixture(scope="module")
def lector():
    with abrir() as lec:
        yield lec


def test_lee_lo_mismo_que_se_ensambla(lector):
    esperado = preparar(INSTANTANEAS)
    leido = lector.dataset()
    assert leido.metadatos == esperado.metadatos
    assert leido.generos == tuple(sorted(esperado.generos, key=lambda g: g.id))
    assert leido.eventos == tuple(sorted(esperado.eventos, key=lambda e: e.id))
    assert {p.id: dict(p.generos) for p in leido.personas} == {p.id: dict(p.generos) for p in esperado.personas}


def test_filtrar_por_tipo(lector):
    folk = lector.eventos(tipo="folk")
    assert folk
    assert {e.genero.tipo_catalog for e in folk} == {"folk"}
    assert all(e.artistas and e.sectores for e in folk)
    assert len(folk) < len(lector.eventos())


@pytest.mark.parametrize(
    ("filtro", "valor", "campo"),
    [
        ("genero", "musica/cuarteto", lambda e: e.genero.id),
        ("provincia", "Córdoba", lambda e: e.lugar.provincia),
        ("ciudad", "Rosario", lambda e: e.lugar.ciudad),
        ("productora", "risa-en-sala", lambda e: e.productora.id),
    ],
)
def test_filtros(lector, filtro, valor, campo):
    eventos = lector.eventos(**{filtro: valor})
    assert eventos
    assert {campo(e) for e in eventos} == {valor}


def test_filtros_combinados_y_sin_resultados(lector):
    assert {e.lugar.ciudad for e in lector.eventos(tipo="concierto", provincia="Santa Fe")} <= {"Rosario"}
    assert lector.eventos(genero="musica/cuarteto", provincia="Mendoza") == []


def test_correspondencia(lector):
    corr = lector.correspondencia()
    assert corr["musica/cuarteto"] == "concierto"
    assert corr["musica/folklore"] == "folk"
    assert len(corr) == len(lector.generos())


def test_archivo_inexistente_no_se_crea(tmp_path):
    ruta = tmp_path / "no-esta.sqlite"
    with pytest.raises(FileNotFoundError, match="no-esta.sqlite"):
        abrir(ruta)
    assert not ruta.exists()


def test_la_escritura_se_rechaza(tmp_path):
    copia = tmp_path / "copia.sqlite"
    copia.write_bytes(SQLITE.read_bytes())
    antes = copia.read_bytes()
    with abrir(copia) as lec, pytest.raises(sqlite3.OperationalError, match="readonly"):
        lec.conexion.execute("DELETE FROM evento")
    assert copia.read_bytes() == antes


LECTOR = """
import hashlib, sys
from ticketera_eventos_ar.lectura import abrir
with abrir(sys.argv[1]) as lec:
    print(hashlib.sha256(repr(lec.dataset()).encode()).hexdigest())
"""


def test_dos_procesos_leen_lo_mismo():
    antes = SQLITE.read_bytes()
    procesos = [
        subprocess.Popen([sys.executable, "-c", LECTOR, str(SQLITE)], stdout=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    salidas = [p.communicate(timeout=60)[0].strip() for p in procesos]
    assert all(p.returncode == 0 for p in procesos)
    assert salidas[0] and salidas[0] == salidas[1]
    assert SQLITE.read_bytes() == antes
