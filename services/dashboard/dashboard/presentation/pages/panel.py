"""Página `/` (solo admin): el panel de estado de todos los servicios.

Cada servicio se dibuja con la tarjeta compartida de `ticketera_ui.estadisticas`, la misma de los mini
dashboards. Se refresca sola cada 30 s (una tarea en segundo plano acotada a dos horas por
página abierta) y tiene un botón para refrescar en el momento.
"""

import asyncio

import reflex as rx

from dashboard import container as container_module
from dashboard.domain.panel import Panel
from ticketera_auth import resolve_page_session
from ticketera_ui import logo_inicio, menu_usuario
from ticketera_ui.estadisticas import (
    DependenciaVista,
    ServicioVista,
    hora,
    tarjeta_servicio,
    vista_de_indicadores,
)

INTERVALO_SEGUNDOS = 30
VUELTAS_MAXIMAS = 240  # 2 horas por página abierta


def vista_de_servicios(panel: Panel) -> list[ServicioVista]:
    vistas = []
    for s in panel.servicios:
        numeros, tablas = vista_de_indicadores(s.estadisticas.indicadores)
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
            rx.foreach(P.servicios, tarjeta_servicio),
            columns=rx.breakpoints(initial="1", md="2"),
            spacing="4",
            width="100%",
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
