"""Página `/` (solo admin): el panel de estado de todos los servicios.

Dibuja lo que llega en el contrato sin conocer los dominios: números con su unidad y su nota, y tablas
con sus columnas. Se refresca sola cada 30 s (una tarea en segundo plano acotada a dos horas por
página abierta) y tiene un botón para refrescar en el momento.
"""

import asyncio
import dataclasses
from datetime import datetime, timedelta, timezone

import reflex as rx

from dashboard import container as container_module
from dashboard.domain.panel import Panel
from ticketera_auth import resolve_page_session
from ticketera_estadisticas import Numero, Tabla
from ticketera_ui import logo_inicio, menu_usuario

INTERVALO_SEGUNDOS = 30
VUELTAS_MAXIMAS = 240  # 2 horas por página abierta
ARGENTINA = timezone(timedelta(hours=-3))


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
    return momento.astimezone(ARGENTINA).strftime("%H:%M:%S")


def formatear(valor) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, float) and not valor.is_integer():
        return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if isinstance(valor, int | float):
        return f"{int(valor):,}".replace(",", ".")
    return str(valor)


def vista_de_servicios(panel: Panel) -> list[ServicioVista]:
    vistas = []
    for s in panel.servicios:
        numeros = [
            NumeroVista(i.etiqueta, formatear(i.valor), i.unidad or "", i.nota or "")
            for i in s.estadisticas.indicadores
            if isinstance(i, Numero)
        ]
        tablas = [
            TablaVista(i.etiqueta, list(i.columnas), [[formatear(c) for c in f] for f in i.filas], i.nota or "")
            for i in s.estadisticas.indicadores
            if isinstance(i, Tabla)
        ]
        vistas.append(
            ServicioVista(
                nombre=s.nombre,
                disponible=s.disponible,
                motivo=s.salud.motivo or "",
                salud=s.salud.salud or "",
                version=s.estadisticas.version or "",
                salud_hora=hora(s.salud.obtenido_en),
                estadisticas_hora=hora(s.estadisticas.obtenido_en),
                indicadores_motivo=s.estadisticas.motivo or "",
                dependencias=[DependenciaVista(d.nombre, d.tipo.value, d.estado.value) for d in s.dependencias],
                numeros=numeros,
                tablas=tablas,
            )
        )
    return vistas


class PanelState(rx.State):
    estado: str = "cargando"  # cargando | ok | sin_permiso | no_disponible
    refrescando: bool = False
    generado: str = ""
    mail_estado: str = ""
    mail_motivo: str = ""
    servicios: list[ServicioVista] = []
    _vigilancia: int = 0

    def _aplicar(self, panel: Panel) -> None:
        self.generado = hora(panel.generado_en)
        self.mail_estado = panel.mail.estado
        self.mail_motivo = panel.mail.motivo or ""
        self.servicios = vista_de_servicios(panel)

    @rx.event
    async def on_load(self):
        c = container_module.get_container()
        s = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), ("admin",), config=c.auth_config, validator=c.validator
        )
        if s.redirect_to:
            return rx.redirect(s.redirect_to)
        if s.unavailable:
            self.estado = "no_disponible"
            return None
        if s.forbidden:
            self.estado = "sin_permiso"
            self.servicios = []
            return None
        self._aplicar(await c.armar_panel())
        self.estado = "ok"
        self._vigilancia += 1
        return PanelState.vigilar

    @rx.event
    async def refrescar(self):
        if self.estado != "ok" or self.refrescando:
            return
        self.refrescando = True
        yield
        try:
            self._aplicar(await container_module.get_container().armar_panel(refrescar=True))
        finally:
            self.refrescando = False

    @rx.event(background=True)
    async def vigilar(self):
        """Refresca cada 30 s. Una vigilancia nueva (otra carga de la página) termina la anterior."""
        async with self:
            mia = self._vigilancia
        for _ in range(VUELTAS_MAXIMAS):
            await asyncio.sleep(INTERVALO_SEGUNDOS)
            async with self:
                if self._vigilancia != mia or self.estado != "ok":
                    return
            panel = await container_module.get_container().armar_panel()
            async with self:
                if self._vigilancia != mia:
                    return
                self._aplicar(panel)


# --- Componentes ---

_COLOR_ESTADO = (("ok", "green"), ("degradado", "orange"), ("caido", "red"), ("sin_chequeo", "gray"))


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


def _tarjeta(s: rx.Var) -> rx.Component:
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


def _panel() -> rx.Component:
    P = PanelState
    return rx.vstack(
        rx.hstack(
            rx.heading("Estado del sistema", size="7"),
            rx.spacer(),
            rx.text("Actualizado a las ", P.generado, size="2", color_scheme="gray"),
            rx.button(
                rx.cond(P.refrescando, rx.spinner(size="2"), rx.icon("refresh-cw", size=16)),
                "Refrescar",
                on_click=P.refrescar,
                disabled=P.refrescando,
                variant="soft",
            ),
            width="100%",
            align="center",
        ),
        rx.hstack(
            rx.text("Mail (Mailpit)", weight="medium"),
            rx.badge(P.mail_estado, color_scheme=rx.match(P.mail_estado, *_COLOR_ESTADO, "gray")),
            rx.cond(P.mail_motivo != "", rx.text(P.mail_motivo, size="2", color_scheme="gray")),
            align="center",
        ),
        rx.grid(
            rx.foreach(P.servicios, _tarjeta), columns=rx.breakpoints(initial="1", md="2"), spacing="4", width="100%"
        ),
        width="100%",
        spacing="4",
    )


def panel_page() -> rx.Component:
    return rx.box(
        rx.el.header(logo_inicio(), menu_usuario(), class_name="tk-encabezado"),
        rx.center(
            rx.match(
                PanelState.estado,
                ("ok", _panel()),
                ("sin_permiso", rx.callout("No tenés acceso a esta página: sin permiso.", color_scheme="red")),
                (
                    "no_disponible",
                    rx.callout(
                        "No se pudo validar la sesión porque identity no responde. Probá de nuevo en unos minutos.",
                        color_scheme="orange",
                    ),
                ),
                rx.spinner(size="3"),
            ),
            padding="3em 1em",
            max_width="80em",
            margin="0 auto",
        ),
        class_name="tk-pagina",
    )
