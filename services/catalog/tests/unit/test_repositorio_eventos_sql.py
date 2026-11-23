"""Repositorio SQL: SQL parametrizado, traducción de fallos y cableado del Container."""

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from catalog.application.errors import CatalogoNoDisponible
from catalog.container import Container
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
