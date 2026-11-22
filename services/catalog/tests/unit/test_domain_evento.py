"""Invariantes de `Evento`/`Sector`, filtro de publicados y precio mínimo."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest

from catalog.domain.errors import DatoInvalido
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector

FECHA = date(2026, 12, 15)
HORA = time(20, 0)
VENTA = datetime(2026, 11, 1, tzinfo=UTC)


def sector(**kwargs):
    datos = {
        "id": "s-1",
        "nombre": "Platea",
        "es_numerado": True,
        "capacidad": 100,
        "precio": Decimal("100.00"),
    }
    datos.update(kwargs)
    return Sector(**datos)


def evento(**kwargs):
    datos = {
        "id": "e-1",
        "nombre": "Concierto de primavera",
        "descripcion": None,
        "fecha_inicio": FECHA,
        "hora_inicio": HORA,
        "lugar": "Teatro Argentino",
        "direccion": None,
        "inicio_venta": VENTA,
        "organizador_id": "o-1",
        "publicado": True,
        "sectores": [sector()],
    }
    datos.update(kwargs)
    return Evento(**datos)


def test_sector_valido_normaliza_y_conserva_valores():
    s = sector(nombre="  Platea Este  ", precio=Decimal("150.50"))

    assert s.id == "s-1" and s.nombre == "Platea Este"
    assert s.es_numerado is True and s.capacidad == 100
    assert s.precio == Decimal("150.50")


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101, 123, None])
def test_sector_con_nombre_invalido(nombre):
    with pytest.raises(DatoInvalido) as exc:
        sector(nombre=nombre)
    assert exc.value.campo == "nombre"


@pytest.mark.parametrize("capacidad", [0, -1, "10", 1.5, True])
def test_sector_con_capacidad_invalida(capacidad):
    with pytest.raises(DatoInvalido) as exc:
        sector(capacidad=capacidad)
    assert exc.value.campo == "capacidad"


@pytest.mark.parametrize("precio", [Decimal("-0.01"), Decimal("NaN"), Decimal("Infinity"), 100, 10.0, "100.00"])
def test_sector_con_precio_invalido(precio):
    with pytest.raises(DatoInvalido) as exc:
        sector(precio=precio)
    assert exc.value.campo == "precio"


def test_sector_acepta_precio_cero():
    assert sector(precio=Decimal("0.00")).precio == Decimal("0.00")


def test_evento_valido_normaliza_textos():
    e = evento(
        nombre="  Concierto  ",
        lugar="  Teatro  ",
        direccion="  Calle 1  ",
        descripcion="  Una descripción  ",
    )

    assert e.nombre == "Concierto" and e.lugar == "Teatro"
    assert e.direccion == "Calle 1" and e.descripcion == "Una descripción"
    assert e.esta_publicado() is True


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("nombre", ""),
        ("nombre", "x" * 201),
        ("lugar", "   "),
        ("lugar", "x" * 201),
        ("direccion", "x" * 301),
        ("direccion", 123),
    ],
)
def test_evento_con_texto_invalido(campo, valor):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: valor})
    assert exc.value.campo == campo


@pytest.mark.parametrize("campo", ["id", "organizador_id"])
def test_evento_con_identificador_invalido(campo):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: "   "})
    assert exc.value.campo == campo


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("fecha_inicio", "2026-12-15"),
        ("hora_inicio", "20:00:00"),
        ("inicio_venta", date(2026, 11, 1)),
        ("publicado", 1),
        ("sectores", "no-lista"),
    ],
)
def test_evento_con_tipo_invalido(campo, valor):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: valor})
    assert exc.value.campo == campo


def test_evento_rechaza_elemento_que_no_es_sector():
    with pytest.raises(DatoInvalido) as exc:
        evento(sectores=["s-1"])
    assert exc.value.campo == "sectores"


def test_evento_con_fecha_pasada_es_valido():
    e = evento(fecha_inicio=date(2020, 1, 1), inicio_venta=datetime(2019, 1, 1, tzinfo=UTC))

    assert e.fecha_inicio == date(2020, 1, 1)
    assert e.esta_publicado() is True


def test_evento_no_compara_inicio_venta_con_fecha_inicio():
    e = evento(inicio_venta=datetime(2027, 1, 1, tzinfo=UTC))

    assert e.inicio_venta.year == 2027
    assert e.fecha_inicio == FECHA


@pytest.mark.parametrize("publicado,esperado", [(True, True), (False, False)])
def test_esta_publicado(publicado, esperado):
    assert evento(publicado=publicado).esta_publicado() is esperado


def test_precio_desde_es_el_minimo_de_los_sectores():
    e = evento(
        sectores=[
            sector(id="s-1", precio=Decimal("150.00")),
            sector(id="s-2", precio=Decimal("100.50")),
        ]
    )

    assert e.precio_desde == Decimal("100.50")


def test_precio_desde_con_un_sector():
    assert evento(sectores=[sector(precio=Decimal("80.00"))]).precio_desde == Decimal("80.00")


def test_precio_desde_sin_sectores_es_none():
    assert evento(sectores=[]).precio_desde is None


def test_sectores_con_nombre_repetido_son_validos():
    e = evento(
        sectores=[
            sector(id="s-1", nombre="Platea", precio=Decimal("120.00")),
            sector(id="s-2", nombre="Platea", precio=Decimal("90.00")),
        ]
    )

    assert [s.id for s in e.sectores] == ["s-1", "s-2"]
    assert e.precio_desde == Decimal("90.00")
