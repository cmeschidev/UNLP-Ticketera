"""Caso de uso `ListarEventos`: normalización, paginación y propagación de errores."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from fakes import RepositorioEventosEnMemoria

from catalog.application.errors import CatalogoNoDisponible
from catalog.application.use_cases import ListarEventos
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
        "asientos_por_fila": 10,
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
        "owner_id": "o-1",
        "publicado": True,
        "sectores": [sector()],
    }
    datos.update(kwargs)
    return Evento(**datos)


def ids(resultado) -> list[str]:
    return [evento.id for evento in resultado.eventos]


def test_usa_valores_por_defecto():
    repositorio = RepositorioEventosEnMemoria([evento()])

    resultado = ListarEventos(repositorio)()

    assert repositorio.llamadas == [(1, 20)]
    assert (resultado.page, resultado.size, resultado.total) == (1, 20, 1)
    assert ids(resultado) == ["e-1"]


@pytest.mark.parametrize(
    ("page", "size", "normalizado"),
    [
        (0, 20, (1, 20)),
        (-3, 20, (1, 20)),
        (2, 0, (2, 1)),
        (2, -1, (2, 1)),
        (2, 101, (2, 100)),
        (2, 20, (2, 20)),
    ],
)
def test_normaliza_page_y_size(page, size, normalizado):
    repositorio = RepositorioEventosEnMemoria()

    resultado = ListarEventos(repositorio)(page=page, size=size)

    assert repositorio.llamadas == [normalizado]
    assert (resultado.page, resultado.size) == normalizado


def test_segunda_pagina_con_total_general():
    eventos = [evento(id=f"e-{numero}", fecha_inicio=date(2026, 12, 10 + numero)) for numero in range(1, 6)]
    repositorio = RepositorioEventosEnMemoria(eventos)

    resultado = ListarEventos(repositorio)(page=2, size=2)

    assert repositorio.llamadas == [(2, 2)]
    assert ids(resultado) == ["e-3", "e-4"]
    assert resultado.total == 5


def test_ordena_por_id_cuando_la_fecha_es_la_misma():
    eventos = [evento(id="e-3"), evento(id="e-1"), evento(id="e-2")]
    repositorio = RepositorioEventosEnMemoria(eventos)

    resultado = ListarEventos(repositorio)(size=10)

    assert ids(resultado) == ["e-1", "e-2", "e-3"]


def test_excluye_no_publicados_del_items_y_del_total():
    eventos = [evento(id="e-1"), evento(id="e-2", publicado=False), evento(id="e-3")]
    repositorio = RepositorioEventosEnMemoria(eventos)

    resultado = ListarEventos(repositorio)(size=10)

    assert ids(resultado) == ["e-1", "e-3"]
    assert resultado.total == 2


def test_pagina_vacia_conserva_el_total():
    repositorio = RepositorioEventosEnMemoria([evento(id=f"e-{numero}") for numero in range(1, 4)])

    resultado = ListarEventos(repositorio)(page=4, size=2)

    assert repositorio.llamadas == [(4, 2)]
    assert list(resultado.eventos) == []
    assert resultado.total == 3


def test_propaga_catalogo_no_disponible_sin_modificarlo():
    error = CatalogoNoDisponible()
    repositorio = RepositorioEventosEnMemoria(error=error)

    with pytest.raises(CatalogoNoDisponible) as exc:
        ListarEventos(repositorio)()

    assert exc.value is error
    assert str(exc.value) == "Catálogo no disponible"
    assert repositorio.llamadas == [(1, 20)]


def test_no_envuelve_otras_excepciones():
    error = RuntimeError("DSN secreto")
    repositorio = RepositorioEventosEnMemoria(error=error)

    with pytest.raises(RuntimeError) as exc:
        ListarEventos(repositorio)()

    assert exc.value is error


def test_conserva_precio_desde_none_de_la_entidad():
    repositorio = RepositorioEventosEnMemoria([evento(sectores=[])])

    resultado = ListarEventos(repositorio)()

    assert resultado.eventos[0].precio_desde is None
