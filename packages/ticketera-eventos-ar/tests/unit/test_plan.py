"""Planificación: subconjunto, borradores, corrimiento de fechas, precios y tope de numerados."""

from dataclasses import replace
from datetime import date, datetime, time

import pytest
from fabrica import EVENTO, GENERO, PLATEA, PULLMAN

from ticketera_eventos_ar.carga.plan import (
    ajustar_precio,
    cantidad_de_borradores,
    corrimiento,
    planificar,
    topar_numerados,
)
from ticketera_eventos_ar.ensamblado import INSTANTANEAS, preparar
from ticketera_eventos_ar.modelo import ZONA

AHORA = datetime(2026, 12, 9, 15, 0, tzinfo=ZONA)  # miércoles


@pytest.fixture(scope="module")
def eventos():
    return list(preparar(INSTANTANEAS).eventos)


def test_el_subconjunto_es_reproducible_y_proporcional(eventos):
    a = planificar(eventos, ahora=AHORA, cantidad=10, semilla=7)
    b = planificar(eventos, ahora=AHORA, cantidad=10, semilla=7)
    ids = [p.evento.id for p in a.eventos]
    assert ids == [p.evento.id for p in b.eventos] and len(ids) == 10
    tipos = {p.evento.genero.tipo_catalog for p in a.eventos}
    assert {"concierto", "folk"} <= tipos  # los tipos más numerosos siempre entran
    otra = planificar(eventos, ahora=AHORA, cantidad=10, semilla=8)
    assert [p.evento.id for p in otra.eventos] != ids


def test_todos_sin_cantidad(eventos):
    assert len(planificar(eventos, ahora=AHORA).eventos) == len(eventos)


@pytest.mark.parametrize(("total", "pct", "esperado"), [(20, 25, 5), (10, 10, 1), (10, 20, 2), (20, 0, 0), (10, 5, 1)])
def test_cantidad_de_borradores(total, pct, esperado):
    assert cantidad_de_borradores(total, pct) == esperado


def test_borradores_por_semilla(eventos):
    a = planificar(eventos, ahora=AHORA, cantidad=20, semilla=3, borradores=25)
    b = planificar(eventos, ahora=AHORA, cantidad=20, semilla=3, borradores=25)
    assert sum(p.borrador for p in a.eventos) == 5
    assert [p.borrador for p in a.eventos] == [p.borrador for p in b.eventos]


def test_sabado_21_llega_sabado_21_en_el_futuro():
    plan = planificar([EVENTO], ahora=AHORA, borradores=0)
    ev = plan.eventos[0].evento
    assert EVENTO.fecha.weekday() == 5 and ev.fecha.weekday() == 5
    assert ev.hora == time(21, 0)
    assert plan.corrimiento_dias % 7 == 0
    assert 7 <= (ev.fecha - AHORA.date()).days <= 13


def test_primer_evento_entre_7_y_13_dias(eventos):
    for ahora in (AHORA, datetime(2027, 6, 30, 9, 0, tzinfo=ZONA), datetime(2028, 3, 1, 23, 0, tzinfo=ZONA)):
        plan = planificar(eventos, ahora=ahora)
        primero = min(p.evento.fecha for p in plan.eventos)
        assert 7 <= (primero - ahora.date()).days <= 13
        originales = {e.id: e for e in eventos}
        assert all(p.evento.fecha.weekday() == originales[p.evento.id].fecha.weekday() for p in plan.eventos)


def test_estacionalidad_festival_de_enero():
    enero = replace(EVENTO, fecha=date(2027, 1, 23), inicio_venta=datetime(2027, 1, 4, 10, 0, tzinfo=ZONA))
    septiembre = datetime(2027, 9, 15, 12, 0, tzinfo=ZONA)
    plan = planificar([enero], ahora=septiembre, estacionalidad=True, borradores=0)
    ev = plan.eventos[0].evento
    assert plan.corrimiento_dias == 364
    assert ev.fecha.weekday() == enero.fecha.weekday()
    assert (ev.fecha.month, ev.fecha.year) in {(1, 2028), (12, 2027)}
    assert ev.inicio > septiembre


def test_estacionalidad_sin_correr_si_ya_esta_en_el_futuro():
    assert corrimiento([EVENTO], datetime(2026, 12, 1, tzinfo=ZONA), estacionalidad=True) == 0


def test_venta_en_el_pasado_pasa_al_momento_de_la_carga():
    # corrido, el evento empieza en 8-13 días y su venta 30 días antes: queda en el pasado
    ev = replace(EVENTO, inicio_venta=datetime(2027, 2, 11, 10, 0, tzinfo=ZONA))
    planificado = planificar([ev], ahora=AHORA, borradores=0).eventos[0].evento
    assert planificado.inicio_venta == AHORA


def test_venta_futura_se_corre_igual_que_el_evento():
    ev = replace(EVENTO, inicio_venta=datetime(2027, 3, 12, 10, 0, tzinfo=ZONA))  # el día anterior
    plan = planificar([ev], ahora=AHORA, borradores=0)
    planificado = plan.eventos[0].evento
    assert (planificado.inicio_venta.date() - ev.inicio_venta.date()).days == plan.corrimiento_dias
    assert planificado.inicio_venta.time() == time(10, 0)


@pytest.mark.parametrize(
    ("precio", "factor", "esperado"),
    [(12000, 1.3, 15500), (45000, 1, 45000), (1000, 0.1, 500), (30000, 0.75, 22500), (750, 1, 1000)],
)
def test_factor_de_precios(precio, factor, esperado):
    assert ajustar_precio(precio, factor) == esperado


def test_el_factor_se_aplica_a_todos_los_sectores():
    plan = planificar([EVENTO], ahora=AHORA, borradores=0, factor_precios=1.3)
    assert [s.precio for s in plan.eventos[0].evento.sectores] == [58500, 39000]


def test_tope_de_numerados_400_da_300_y_100():
    a = replace(PLATEA, nombre="A", filas=300)
    b = replace(PLATEA, nombre="B", filas=100)
    topados = topar_numerados((a, PULLMAN, b), 400)
    assert [s.capacidad for s in topados] == [300, PULLMAN.cupo, 100]
    assert all(s.asientos_por_fila == 10 for s in topados if s.es_numerado)


def test_tope_reparte_por_resto_mayor_y_deja_una_fila():
    sectores = (
        replace(PLATEA, nombre="A", filas=95),
        replace(PLATEA, nombre="B", filas=3),
        replace(PLATEA, nombre="C", filas=2),
    )
    topados = topar_numerados(sectores, 50)
    assert sum(s.filas for s in topados) == 5
    assert all(s.filas >= 1 for s in topados)
    assert [s.filas for s in topados] == [3, 1, 1]


def test_sin_tope_o_bajo_el_tope_no_cambia():
    assert topar_numerados((PLATEA, PULLMAN), None) == (PLATEA, PULLMAN)
    assert topar_numerados((PLATEA, PULLMAN), 5000) == (PLATEA, PULLMAN)


def test_ahora_sin_zona_se_rechaza():
    with pytest.raises(ValueError, match="zona"):
        planificar([replace(EVENTO, genero=GENERO)], ahora=datetime(2026, 12, 9))
