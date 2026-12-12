"""Repositorio SQL: SQL parametrizado, traducción de fallos y cableado del Container."""

from datetime import UTC, date, datetime, time
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from catalog.application.errors import CatalogoNoDisponible
from catalog.container import Container
from catalog.domain.evento import DatosEdicionEvento
from catalog.infrastructure import sql
from catalog.infrastructure.sql import RepositorioEventosSQL
from catalog.settings import CatalogSettings
from ticketera_auth import load_config


class SesionQueFalla:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def __enter__(self):
        raise self.error

    def __exit__(self, *args):
        return False


def test_consulta_de_pagina_usa_parametros_enlazados():
    consulta = RepositorioEventosSQL._consulta_pagina(size=2, offset=4)
    sentencia = str(consulta.compile(dialect=postgresql.dialect()))

    assert "evento.publicado = true" in sentencia
    assert "ORDER BY evento.fecha_inicio, evento.id" in sentencia
    assert "LIMIT %(param_1)s" in sentencia
    assert "OFFSET %(param_2)s" in sentencia
    assert "LIMIT 2" not in sentencia and "OFFSET 4" not in sentencia


def test_traduce_fallo_de_conexion(monkeypatch):
    error = OperationalError("SELECT 1", {}, Exception("dsn://secreto"))
    monkeypatch.setattr(sql, "Session", lambda engine: SesionQueFalla(error))
    repositorio = RepositorioEventosSQL(engine=object())

    try:
        repositorio.listar_publicados(1, 20)
    except CatalogoNoDisponible as exc:
        assert str(exc) == "Catálogo no disponible"
        assert exc.__cause__ is error
    else:
        raise AssertionError("Debe lanzar CatalogoNoDisponible")


def test_no_traduce_otros_errores(monkeypatch):
    error = ValueError("fallo inesperado")
    monkeypatch.setattr(sql, "Session", lambda engine: SesionQueFalla(error))
    repositorio = RepositorioEventosSQL(engine=object())

    try:
        repositorio.listar_publicados(1, 20)
    except ValueError as exc:
        assert exc is error
    else:
        raise AssertionError("Debe propagar ValueError")


def test_container_expone_el_repositorio_y_lo_reutiliza():
    engine = object()
    container = Container(CatalogSettings(), load_config({}), engine=engine)

    repositorio = container.repositorio_eventos

    assert isinstance(repositorio, RepositorioEventosSQL)
    assert repositorio.engine is engine
    assert container.repositorio_eventos is repositorio


# ---------------------------------------------------------------------------
# Gestión de eventos: sentencias enlazadas y contrato del puerto del primer PR.
# El repositorio solo aplica el filtro que recibe: no interpreta roles.
# ---------------------------------------------------------------------------

FILTRO_OWNER = "%(owner_id)s::VARCHAR IS NULL OR evento.owner_id = %(owner_id)s::VARCHAR"


def datos_edicion():
    return DatosEdicionEvento(
        nombre="Nuevo nombre",
        descripcion=None,
        lugar="Nueva sala",
        direccion=None,
        fecha_inicio=date(2026, 12, 15),
        hora_inicio=time(20, 0),
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
    )


def compilar(sentencia):
    return str(sentencia.compile(dialect=postgresql.dialect()))


def test_lectura_por_id_enlaza_id_y_owner():
    sentencia = compilar(RepositorioEventosSQL._consulta_por_id("e-1'; DROP TABLE evento", "o-1"))

    assert "evento.id = %(id_1)s::VARCHAR" in sentencia
    assert FILTRO_OWNER in sentencia
    assert "DROP TABLE" not in sentencia
    assert "o-1" not in sentencia


def test_lectura_publicada_por_id_enlaza_id_y_publicado_sin_owner():
    sentencia = compilar(RepositorioEventosSQL._consulta_publicado_por_id("e-1'; DROP TABLE evento"))

    assert "evento.id = %(id_1)s::VARCHAR" in sentencia
    assert "evento.publicado = true" in sentencia
    assert FILTRO_OWNER not in sentencia
    assert "evento.owner_id =" not in sentencia
    assert "DROP TABLE" not in sentencia


def test_listado_propio_enlaza_owner_y_orden():
    total = compilar(RepositorioEventosSQL._consulta_total_owner("o-1"))
    pagina = compilar(RepositorioEventosSQL._consulta_pagina_owner("o-1", 2, 4))

    assert FILTRO_OWNER in total and FILTRO_OWNER in pagina
    assert "ORDER BY evento.publicado ASC, evento.fecha_inicio, evento.id" in pagina
    assert "LIMIT %(param_1)s" in pagina and "OFFSET %(param_2)s" in pagina


def test_edicion_es_condicional_y_no_escribe_identidad():
    sentencia = compilar(RepositorioEventosSQL._sentencia_edicion("e-1", "o-1", datos_edicion()))

    assert "evento.publicado = false" in sentencia
    assert FILTRO_OWNER in sentencia
    assert "SET id=" not in sentencia
    assert "SET owner_id=" not in sentencia and ", owner_id=" not in sentencia
    assert ", publicado=" not in sentencia
    assert "nombre=%(nombre)s" in sentencia and "direccion=%(direccion)s" in sentencia


def test_publicacion_es_condicional_y_solo_escribe_publicado():
    sentencia = compilar(RepositorioEventosSQL._sentencia_publicacion("e-1", None))

    assert "SET publicado=true" in sentencia
    assert "evento.publicado = false" in sentencia
    assert FILTRO_OWNER in sentencia
    assert "owner_id=" not in sentencia


def test_publicacion_atomica_bloquea_la_fila_y_enlaza_el_alcance():
    sentencia = compilar(RepositorioEventosSQL._consulta_por_id("e-1'; DROP TABLE evento", None).with_for_update())

    assert "FOR UPDATE" in sentencia
    assert FILTRO_OWNER in sentencia
    assert "evento.id = %(id_1)s::VARCHAR" in sentencia
    assert "DROP TABLE" not in sentencia


def test_listar_por_owner_rechaza_alcance_global():
    repositorio = RepositorioEventosSQL(engine=object())

    with pytest.raises(ValueError):
        repositorio.listar_por_owner(None, 1, 20)


@pytest.mark.parametrize(
    ("metodo", "args", "kwargs"),
    [
        ("obtener_por_id", ("e-1", "o-1"), {}),
        ("obtener_publicado_por_id", ("e-1",), {}),
        ("listar_por_owner", ("o-1", 1, 20), {}),
        ("agregar", (SimpleNamespace(sectores=[]),), {}),
        ("editar", ("e-1", "o-1", None), {}),
        ("publicar", ("e-1", "o-1"), {}),
        ("publicar_atomico", ("e-1", "o-1"), {"validar": lambda evento: None}),
    ],
)
def test_traduce_fallo_de_conexion_en_nuevos_metodos(monkeypatch, metodo, args, kwargs):
    error = OperationalError("SELECT 1", {}, Exception("dsn://secreto"))
    monkeypatch.setattr(sql, "Session", lambda engine: SesionQueFalla(error))
    repositorio = RepositorioEventosSQL(engine=object())

    with pytest.raises(CatalogoNoDisponible) as exc:
        getattr(repositorio, metodo)(*args, **kwargs)

    assert exc.value.__cause__ is error


@pytest.mark.parametrize(
    ("metodo", "args", "kwargs"),
    [
        ("obtener_por_id", ("e-1", "o-1"), {}),
        ("obtener_publicado_por_id", ("e-1",), {}),
        ("listar_por_owner", ("o-1", 1, 20), {}),
        ("agregar", (SimpleNamespace(sectores=[]),), {}),
        ("editar", ("e-1", "o-1", None), {}),
        ("publicar", ("e-1", "o-1"), {}),
        ("publicar_atomico", ("e-1", "o-1"), {"validar": lambda evento: None}),
    ],
)
def test_no_traduce_otros_errores_en_nuevos_metodos(monkeypatch, metodo, args, kwargs):
    error = ValueError("fallo inesperado")
    monkeypatch.setattr(sql, "Session", lambda engine: SesionQueFalla(error))
    repositorio = RepositorioEventosSQL(engine=object())

    with pytest.raises(ValueError) as exc:
        getattr(repositorio, metodo)(*args, **kwargs)

    assert exc.value is error
