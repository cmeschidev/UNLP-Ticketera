"""Motor puro: estrategias diferenciadas, exclusiones, cold start y motivos."""

from datetime import UTC, datetime, timedelta

import pytest
from fakes import evento_fake

from recommendations.domain.eventos import CompraHistorial
from recommendations.domain.motor import recomendar
from recommendations.domain.preferencias import Preferencia

AHORA = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
VENTA = datetime(2026, 12, 1, tzinfo=UTC)


def ev(id, dias, **kw):
    return evento_fake(id, inicio=AHORA + timedelta(days=dias), inicio_venta=VENTA, **kw)


JAZZ_POP = ev("e-jazz-pop", 5, nombre="Jazz en La Plata")
ROCK_LP = ev("e-rock", 5, nombre="Rock en La Plata", tipo="concierto", owner_id="o-2")
JAZZ_BA = ev("e-jazz-ba", 10, nombre="Jazz en CABA", ciudad="CABA", owner_id="o-9", lugar="Otro")
FOLK = ev(
    "e-folk",
    3,
    nombre="Folk en Rosario",
    ciudad="Rosario",
    provincia="Santa Fe",
    tipo="folk",
    owner_id="o-3",
    lugar="Estadio",
)
HOY = ev("e-hoy", 0, nombre="Hoy a la noche")
HOY = evento_fake("e-hoy", nombre="Hoy a la noche", inicio=AHORA + timedelta(hours=3), inicio_venta=VENTA)
PASADO = ev("e-pasado", -1)
VENTA_CERRADA = evento_fake("e-cerrada", inicio=AHORA + timedelta(days=2), inicio_venta=AHORA + timedelta(days=1))
COMPRADO = ev("e-comprado", 7, nombre="Jazz que ya compré")

TODOS = [JAZZ_POP, ROCK_LP, JAZZ_BA, FOLK, HOY, PASADO, VENTA_CERRADA, COMPRADO]
VENDIDOS = {"e-jazz-pop": 100, "e-rock": 90, "e-jazz-ba": 80, "e-folk": 10, "e-hoy": 5, "e-comprado": 50}
HISTORIAL = [CompraHistorial("e-comprado", 2, AHORA - timedelta(days=2))]


def correr(**kw):
    base = dict(
        candidatos=TODOS,
        vendidos=VENDIDOS,
        historial=HISTORIAL,
        preferencias=Preferencia.vacia("u-1"),
        zona_explicita=None,
        vistos=[],
        contexto=None,
        ahora=AHORA,
        limite=5,
    )
    base.update(kw)
    return recomendar(**base)


def ids(lista):
    return [r.evento.id for r in lista]


def test_populares_en_tu_zona_filtra_y_ordena_por_ventas():
    r = correr(preferencias=Preferencia("u-1", provincia="Buenos Aires", ciudad="La Plata", tipos=()))
    assert ids(r.populares)[0] == "e-jazz-pop"
    assert all(x.evento.provincia == "Buenos Aires" for x in r.populares)
    assert "100 entradas vendidas" in r.populares[0].motivos
    assert any("tu ciudad" in m for m in r.populares[0].motivos)


def test_exclusiones_pasado_venta_cerrada_y_comprado():
    r = correr()
    for bloque in (r.populares, r.recomendados):
        assert "e-pasado" not in ids(bloque)
        assert "e-cerrada" not in ids(bloque)
        assert "e-comprado" not in ids(bloque)
    assert "e-hoy" in ids(r.populares) or "e-hoy" in ids(r.recomendados)  # hoy con venta abierta entra


def test_recomendados_prioriza_el_tipo_del_historial():
    r = correr()
    assert ids(r.recomendados)[0] == "e-jazz-pop"  # jazz como lo comprado, y el más vendido
    assert any("ya compraste" in m for m in r.recomendados[0].motivos)


def test_recomendados_usa_preferencias_explicitas_de_tipo():
    r = correr(historial=None, preferencias=Preferencia("u-1", tipos=("folk",)))
    assert ids(r.recomendados)[0] == "e-folk"
    assert any("preferiste" in m for m in r.recomendados[0].motivos)


def test_porque_viste_con_contexto_excluye_el_contexto():
    r = correr(contexto=JAZZ_POP)
    assert "e-jazz-pop" not in ids(r.porque_viste)
    assert ids(r.porque_viste)[0] == "e-hoy"  # mismo tipo, lugar, organizador y zona que el contexto
    assert all(m.startswith("Similar a") for m in r.porque_viste[0].motivos)


def test_porque_viste_por_vistas_de_24h():
    clonica = ev("e-clon", 4, nombre="Otra noche de jazz", lugar="Teatro", owner_id="o-1")
    r = correr(candidatos=[*TODOS, clonica], vistos=[(JAZZ_POP, AHORA - timedelta(hours=1))])
    # e-hoy también empata en similitud perfecta; el clon es el siguiente
    assert ids(r.porque_viste)[:2] == ["e-hoy", "e-clon"]  # ambos con similitud perfecta; desempata la fecha


def test_sin_senales_de_ventas_cold_start_ordena_por_proximidad():
    r = correr(vendidos=None, historial=None, preferencias=None, avisos=("sales_no_disponible",))
    # sin popularidad ni zona: manda la proximidad temporal (hoy, folk a 3 días...)
    assert ids(r.populares)[0] == "e-hoy"
    assert r.avisos == ("sales_no_disponible",)
    assert r.porque_viste == []  # sin contexto ni vistas no se inventa


def test_zona_explicita_manda_sobre_la_guardada():
    r = correr(
        preferencias=Preferencia("u-1", provincia="Buenos Aires", ciudad="La Plata", tipos=()),
        zona_explicita=("Santa Fe", "Rosario"),
    )
    assert ids(r.populares)[0] == "e-folk"


def test_venta_cierra_una_hora_antes_del_inicio():
    en_30 = evento_fake("e-30min", inicio=AHORA + timedelta(minutes=30), inicio_venta=VENTA)
    en_2h = evento_fake("e-2h", nombre="En dos horas", inicio=AHORA + timedelta(hours=2), inicio_venta=VENTA)
    r = correr(candidatos=[en_30, en_2h], vendidos={}, historial=None, preferencias=None)
    assert "e-30min" not in ids(r.populares) + ids(r.recomendados)
    assert "e-2h" in ids(r.populares)


def test_fallback_geografico_avisa():
    r = correr(zona_explicita=("Santa Fe", "Rosario"), preferencias=None)
    # FOLK sí está en Rosario: sin fallback. Sacándolo, populares cae a global avisando.
    r2 = correr(candidatos=[c for c in TODOS if c.id != "e-folk"], zona_explicita=("Santa Fe", "Rosario"))
    assert "populares_fallback_global" in r2.avisos
    assert r.avisos == ()


def test_decaimiento_de_vistas_prioriza_lo_reciente():
    from recommendations.domain.motor import factor_vista

    assert factor_vista(AHORA, AHORA) == 1.0
    assert factor_vista(AHORA - timedelta(hours=12), AHORA) == pytest.approx(0.5)
    assert factor_vista(AHORA - timedelta(hours=24), AHORA) == pytest.approx(0.25)

    jazz_viejo = ev("e-jazz-visto", 6, nombre="Jazz visto ayer")
    folk_reciente = ev("e-folk-visto", 6, nombre="Folk visto recién", tipo="folk", lugar="Estadio", owner_id="o-3")
    clon_jazz = ev("e-clon-jazz", 6, nombre="Clon jazz", lugar="Teatro", owner_id="o-1")  # idéntico a la semilla vieja
    clon_folk = ev(
        "e-clon-folk",
        6,
        nombre="Clon folk",
        tipo="folk",
        lugar="Estadio",
        provincia="Santa Fe",
        ciudad="Rosario",
        owner_id="o-3",
    )
    r = correr(
        candidatos=[jazz_viejo, folk_reciente, clon_jazz, clon_folk],
        vistos=[(jazz_viejo, AHORA - timedelta(hours=23)), (folk_reciente, AHORA - timedelta(hours=1))],
        historial=None,
        preferencias=None,
    )
    assert ids(r.porque_viste)[0] == "e-clon-folk"


def test_desempate_determinista_por_fecha_y_nombre():
    a = ev("e-b", 5, nombre="Beta")
    b = ev("e-a", 5, nombre="Alfa")
    r = correr(candidatos=[a, b], vendidos={}, historial=None, preferencias=None)
    assert ids(r.populares) == ["e-a", "e-b"]
