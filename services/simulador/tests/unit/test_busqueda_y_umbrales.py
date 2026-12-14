import random

import pytest

from simulador.busqueda import LARGO_MAXIMO, Buscador, terminos_del_dataset
from simulador.umbrales import Umbrales, evaluar
from ticketera_eventos_ar.lectura import Lector


@pytest.fixture(scope="module")
def terminos():
    return terminos_del_dataset()


def test_los_terminos_salen_del_dataset(terminos):
    with Lector() as lector:
        artistas = {a.nombre for a in lector.artistas()}
        lugares = lector.lugares()
    esperados = artistas | {lugar.nombre for lugar in lugares} | {lugar.ciudad for lugar in lugares}
    assert terminos and set(terminos) <= {t.strip()[:LARGO_MAXIMO] for t in esperados}
    assert len(terminos) == len(set(terminos))
    assert any(t in artistas for t in terminos) and any(t in {lugar.ciudad for lugar in lugares} for t in terminos)


def test_proporcion_de_busquedas_sin_resultado(terminos):
    buscador = Buscador(terminos, 0.1, "prueba1", random.Random(7))
    elegidos = [buscador.elegir() for _ in range(1000)]
    sin_resultado = [texto for texto, vacio in elegidos if vacio]
    assert 70 <= len(sin_resultado) <= 130
    assert all(texto.startswith("zzz-prueba1-") and texto not in terminos for texto in sin_resultado)
    assert all(texto in terminos for texto, vacio in elegidos if not vacio)


def test_eleccion_reproducible(terminos):
    a = Buscador(terminos, 0.2, "x", random.Random(3))
    b = Buscador(terminos, 0.2, "x", random.Random(3))
    assert [a.elegir() for _ in range(50)] == [b.elegir() for _ in range(50)]


UMBRALES = Umbrales(p95_ms=1000, max_errores=0.01)


def test_cumple():
    r = evaluar(1000, 2, 300, UMBRALES)
    assert r.paso and r.motivos == () and "cumple" in r.informe()


def test_falla_por_errores():
    r = evaluar(1000, 50, 300, UMBRALES)
    assert not r.paso
    assert r.motivos == ("errores 5.00% (50 de 1000) por encima del máximo de 1.00%",)


def test_falla_por_p95():
    r = evaluar(1000, 0, 1500, UMBRALES)
    assert not r.paso and r.motivos == ("p95 de 1500 ms por encima de 1000 ms",)


def test_falla_por_los_dos():
    r = evaluar(100, 10, 2000, UMBRALES)
    assert not r.paso and len(r.motivos) == 2
    assert "no cumple" in r.informe() and "2000 ms" in r.informe() and "10.00%" in r.informe()


def test_corrida_sin_requests():
    r = evaluar(0, 0, None, UMBRALES)
    assert not r.paso and r.motivos == ("no se envió ningún request",)


def test_justo_en_el_limite_pasa():
    assert evaluar(100, 1, 1000, UMBRALES).paso
