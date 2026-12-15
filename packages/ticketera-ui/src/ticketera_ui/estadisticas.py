"""Tarjeta de estado de un servicio, compartida por el dashboard central y los mini dashboards.

Dibuja lo que llega en el contrato de `ticketera-estadisticas` sin conocer los dominios: salud,
dependencias, números con su unidad y su nota, y tablas con sus columnas. Los valores y las horas se
muestran en formato argentino. Un mini dashboard arma su tarjeta así:

    from ticketera_ui.estadisticas import ServicioVista, tarjeta_servicio, vista_de_estado

    class EstadoState(rx.State):
        servicio: ServicioVista = ServicioVista()

        def cargar(self):
            self.servicio = vista_de_estado(calcular_estado())

    tarjeta_servicio(EstadoState.servicio)
"""

import dataclasses
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

import reflex as rx

from ticketera_estadisticas import EstadoServicio, Indicador, Numero, Tabla

ARGENTINA = timezone(timedelta(hours=-3))
SIN_VALOR = "—"


@dataclasses.dataclass
class DependenciaVista:
    nombre: str = ""
    tipo: str = ""
    estado: str = ""


@dataclasses.dataclass
class NumeroVista:
    etiqueta: str = ""
    valor: str = ""
    unidad: str = ""
    nota: str = ""


@dataclasses.dataclass
class TablaVista:
    etiqueta: str = ""
    columnas: list[str] = dataclasses.field(default_factory=list)
    filas: list[list[str]] = dataclasses.field(default_factory=list)
    nota: str = ""


@dataclasses.dataclass
class ServicioVista:
    nombre: str = ""
    disponible: bool = False
    motivo: str = ""
    salud: str = ""
    version: str = ""
    salud_hora: str = ""
    estadisticas_hora: str = ""
    indicadores_motivo: str = ""
    dependencias: list[DependenciaVista] = dataclasses.field(default_factory=list)
    numeros: list[NumeroVista] = dataclasses.field(default_factory=list)
    tablas: list[TablaVista] = dataclasses.field(default_factory=list)


def hora(momento: datetime) -> str:
    """`HH:MM:SS` en la hora de Argentina (UTC−3)."""
    return momento.astimezone(ARGENTINA).strftime("%H:%M:%S")


def formatear(valor) -> str:
    """Enteros con punto de miles, decimales con coma y dos decimales, `—` sin valor."""
    if valor is None:
        return SIN_VALOR
    if isinstance(valor, float) and not valor.is_integer():
        return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if isinstance(valor, int | float):
        return f"{int(valor):,}".replace(",", ".")
    return str(valor)


def vista_de_indicadores(indicadores: Iterable[Indicador]) -> tuple[list[NumeroVista], list[TablaVista]]:
    """Separa números y tablas, con sus valores ya formateados."""
    indicadores = list(indicadores)
    numeros = [
        NumeroVista(i.etiqueta, formatear(i.valor), i.unidad or "", i.nota or "")
        for i in indicadores
        if isinstance(i, Numero)
    ]
    tablas = [
        TablaVista(i.etiqueta, list(i.columnas), [[formatear(c) for c in f] for f in i.filas], i.nota or "")
        for i in indicadores
        if isinstance(i, Tabla)
    ]
    return numeros, tablas


def vista_de_estado(estado: EstadoServicio, *, obtenido_en: datetime | None = None) -> ServicioVista:
    """La vista de un servicio que calculó su propio estado (un mini dashboard): siempre disponible."""
    momento = hora(obtenido_en or estado.calculado_en)
    numeros, tablas = vista_de_indicadores(estado.indicadores)
    return ServicioVista(
        nombre=estado.servicio,
        disponible=True,
        salud=estado.salud.value,
        version=estado.version,
        salud_hora=momento,
        estadisticas_hora=momento,
        dependencias=[DependenciaVista(d.nombre, d.tipo.value, d.estado.value) for d in estado.dependencias],
        numeros=numeros,
        tablas=tablas,
    )


# --- Componentes ---


def _chip_dependencia(d: rx.Var) -> rx.Component:
    return rx.badge(
        d.nombre,
        ": ",
        d.estado,
        color_scheme=rx.match(d.estado, ("ok", "green"), "red"),
        variant="soft",
    )


def _numero(n: rx.Var) -> rx.Component:
    return rx.vstack(
        rx.text(n.etiqueta, size="2", color_scheme="gray"),
        rx.hstack(
            rx.text(n.valor, size="7", weight="bold"),
            rx.text(n.unidad, size="2", color_scheme="gray"),
            align="baseline",
            spacing="1",
        ),
        rx.cond(n.nota != "", rx.text(n.nota, size="1", color_scheme="orange")),
        spacing="0",
        min_width="9em",
    )


def _tabla(t: rx.Var) -> rx.Component:
    return rx.vstack(
        rx.text(t.etiqueta, size="2", weight="medium"),
        rx.cond(t.nota != "", rx.text(t.nota, size="1", color_scheme="orange")),
        rx.table.root(
            rx.table.header(rx.table.row(rx.foreach(t.columnas, rx.table.column_header_cell))),
            rx.table.body(rx.foreach(t.filas, lambda f: rx.table.row(rx.foreach(f, rx.table.cell)))),
            size="1",
            width="100%",
        ),
        width="100%",
        spacing="1",
    )


def tarjeta_servicio(s: rx.Var) -> rx.Component:
    """La tarjeta de un servicio (`s` es un `rx.Var` de `ServicioVista`)."""
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.heading(s.nombre, size="5"),
                rx.cond(s.version != "", rx.text("v", s.version, size="1", color_scheme="gray")),
                rx.spacer(),
                rx.cond(
                    s.disponible,
                    rx.badge(s.salud, color_scheme=rx.match(s.salud, ("ok", "green"), "orange"), size="2"),
                    rx.badge("no disponible", color_scheme="red", size="2"),
                ),
                width="100%",
                align="center",
            ),
            rx.cond(
                s.disponible,
                rx.flex(rx.foreach(s.dependencias, _chip_dependencia), wrap="wrap", spacing="2"),
                rx.callout(s.motivo, color_scheme="red", size="1"),
            ),
            rx.cond(
                s.indicadores_motivo != "",
                rx.text("Indicadores: ", s.indicadores_motivo, size="2", color_scheme="gray"),
                rx.vstack(
                    rx.flex(rx.foreach(s.numeros, _numero), wrap="wrap", spacing="5"),
                    rx.foreach(s.tablas, _tabla),
                    width="100%",
                ),
            ),
            rx.text(
                "Salud a las ",
                s.salud_hora,
                " · indicadores a las ",
                s.estadisticas_hora,
                size="1",
                color_scheme="gray",
            ),
            spacing="3",
            width="100%",
        ),
        width="100%",
    )
