"""2.3: repositorio SQL contra PostgreSQL real (paginación, orden y filtro de publicados)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from sqlalchemy import delete, event, func, insert, select

from catalog.infrastructure.models import EventoRow, SectorRow
from catalog.infrastructure.sql import RepositorioEventosSQL

pytestmark = pytest.mark.integration

FECHA_SEMILLA = date(2026, 12, 15)


@pytest.fixture
def repositorio(engine):
    return RepositorioEventosSQL(engine)


def ids(eventos):
    return [evento.id for evento in eventos]


def insertar_evento(engine, id_evento, fecha_inicio, *, publicado=True):
    sector_id = f"s-{id_evento}"
    with engine.begin() as conn:
        conn.execute(
            insert(EventoRow).values(
                id=id_evento,
                nombre=f"Evento {id_evento}",
                descripcion=None,
                fecha_inicio=fecha_inicio,
                hora_inicio=time(20, 0),
                lugar="Sala de pruebas",
                direccion=None,
                inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
                owner_id="o-int",
                publicado=publicado,
            )
        )
        conn.execute(
            insert(SectorRow).values(
                id=sector_id,
                evento_id=id_evento,
                nombre="Platea numerada",
                es_numerado=True,
                capacidad=50,
                precio=Decimal("75.00"),
            )
        )


def borrar_eventos(engine, eventos):
    with engine.begin() as conn:
        conn.execute(delete(EventoRow).where(EventoRow.id.in_(eventos)))


def test_paginacion_y_total_general(repositorio):
    primera, total = repositorio.listar_publicados(1, 2)

    assert ids(primera) == ["e-1", "e-2"]
    assert total == 3

    segunda, total = repositorio.listar_publicados(2, 2)

    assert ids(segunda) == ["e-3"]
    assert total == 3


def test_pagina_vacia_conserva_el_total(repositorio):
    eventos, total = repositorio.listar_publicados(4, 2)

    assert eventos == []
    assert total == 3


def test_orden_por_id_cuando_la_fecha_es_la_misma(engine, repositorio):
    nuevos = ["e-0", "e-a"]
    try:
        for id_evento in nuevos:
            insertar_evento(engine, id_evento, FECHA_SEMILLA)

        eventos, total = repositorio.listar_publicados(1, 3)
    finally:
        borrar_eventos(engine, nuevos)

    assert ids(eventos) == ["e-0", "e-1", "e-a"]
    assert total == 5


def test_evento_no_publicado_no_aparece_ni_se_cuenta(engine, repositorio):
    privado = "e-privado"
    try:
        insertar_evento(engine, privado, date(2026, 12, 1), publicado=False)

        eventos, total = repositorio.listar_publicados(1, 20)
    finally:
        borrar_eventos(engine, [privado])

    assert privado not in ids(eventos)
    assert ids(eventos) == ["e-1", "e-2", "e-3"]
    assert total == 3


def test_mapea_owner_id_y_sectores_de_la_semilla(repositorio):
    eventos, _ = repositorio.listar_publicados(1, 1)
    evento = eventos[0]

    assert evento.id == "e-1"
    assert evento.owner_id == "o-1"
    assert [(sector.id, sector.nombre, sector.precio) for sector in evento.sectores] == [
        ("s-1", "Platea numerada", Decimal("100.00")),
        ("s-2", "Campo no numerado", Decimal("50.00")),
    ]
    assert evento.precio_desde == Decimal("50.00")


def test_intento_de_inyeccion_no_ejecuta_sql_ni_modifica_datos(engine, repositorio):
    sentencias = []

    def capturar(conexion, cursor, sentencia, parametros, contexto, executemany):
        sentencias.append(sentencia)

    event.listen(engine, "before_cursor_execute", capturar)
    try:
        with pytest.raises(TypeError):
            repositorio.listar_publicados("1; DROP TABLE evento", 1)
    finally:
        event.remove(engine, "before_cursor_execute", capturar)

    assert sentencias == []
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(EventoRow)).scalar_one() == 3
