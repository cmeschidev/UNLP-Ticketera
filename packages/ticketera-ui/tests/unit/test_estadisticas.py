"""Tarjeta de estado compartida: formato de valores y horas, vistas y compilación del componente."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
import reflex as rx

from ticketera_estadisticas import (
    Dependencia,
    EstadoDependencia,
    EstadoServicio,
    Numero,
    Salud,
    Tabla,
    TipoDependencia,
)
from ticketera_ui.estadisticas import (
    DependenciaVista,
    NumeroVista,
    ServicioVista,
    TablaVista,
    formatear,
    hora,
    tarjeta_servicio,
    vista_de_estado,
    vista_de_indicadores,
)


@pytest.mark.parametrize(
    ("valor", "texto"),
    [(1234567, "1.234.567"), (1234.5, "1.234,50"), (3.0, "3"), (None, "—"), (0, "0"), ("email", "email")],
)
def test_formatear(valor, texto):
    assert formatear(valor) == texto


def test_hora_de_argentina():
    assert hora(datetime(2026, 12, 14, 21, 5, 9, tzinfo=UTC)) == "18:05:09"
    assert hora(datetime(2026, 12, 14, 23, 0, 0, tzinfo=timezone(timedelta(hours=2)))) == "18:00:00"


ESTADO = EstadoServicio(
    servicio="identity",
    version="0.2.0",
    salud=Salud.DEGRADADO,
    calculado_en=datetime(2026, 12, 14, 21, 5, 9, tzinfo=UTC),
    dependencias=[
        Dependencia(nombre="postgres", tipo=TipoDependencia.BASE, estado=EstadoDependencia.OK),
        Dependencia(nombre="redis", tipo=TipoDependencia.REDIS, estado=EstadoDependencia.CAIDO),
    ],
    indicadores=[
        Numero(clave="activos", etiqueta="Usuarios activos", valor=1234),
        Numero(clave="espera", etiqueta="Espera", valor=None, unidad="min", nota="sin pendientes"),
        Tabla(clave="roles", etiqueta="Por rol", columnas=["rol", "activos"], filas=[["admin", 1], ["customer", 2.5]]),
    ],
)


def test_vista_de_indicadores():
    numeros, tablas = vista_de_indicadores(ESTADO.indicadores)
    assert numeros == [
        NumeroVista("Usuarios activos", "1.234", "", ""),
        NumeroVista("Espera", "—", "min", "sin pendientes"),
    ]
    assert tablas == [TablaVista("Por rol", ["rol", "activos"], [["admin", "1"], ["customer", "2,50"]], "")]


def test_vista_de_estado():
    v = vista_de_estado(ESTADO)
    assert (v.nombre, v.disponible, v.salud, v.version, v.motivo, v.indicadores_motivo) == (
        "identity",
        True,
        "degradado",
        "0.2.0",
        "",
        "",
    )
    assert (v.salud_hora, v.estadisticas_hora) == ("18:05:09", "18:05:09")
    assert v.dependencias == [DependenciaVista("postgres", "base", "ok"), DependenciaVista("redis", "redis", "caido")]
    assert [n.etiqueta for n in v.numeros] == ["Usuarios activos", "Espera"]
    assert [t.etiqueta for t in v.tablas] == ["Por rol"]


def test_vista_de_estado_con_momento_propio():
    v = vista_de_estado(ESTADO, obtenido_en=datetime(2026, 12, 14, 22, 0, 0, tzinfo=UTC))
    assert (v.salud_hora, v.estadisticas_hora) == ("19:00:00", "19:00:00")


class TarjetaState(rx.State):
    servicio: ServicioVista = ServicioVista()


def test_la_tarjeta_compila():
    r = str(tarjeta_servicio(TarjetaState.servicio))
    assert "RadixThemesCard" in r
    assert "no disponible" in r and "Indicadores: " in r and "Salud a las " in r
    assert "RadixThemesTable.Root" in r
