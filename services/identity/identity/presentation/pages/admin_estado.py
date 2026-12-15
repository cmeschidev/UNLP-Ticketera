"""`/admin/estado`: el mini dashboard de identity, para `admin` e `identity:admin`.

Muestra la salud, las dependencias y los indicadores con la misma tarjeta que el dashboard central. El
estado se calcula al abrir la página y con "Refrescar", con el contenedor del proceso: no hace HTTP.
"""

import reflex as rx

from identity.domain.permisos import ADMINISTRADORES
from identity.presentation.estado import estado_de_identity
from identity.presentation.pages.common import aviso, contenedor, pagina, revisar_sesion
from ticketera_ui.estadisticas import ServicioVista, tarjeta_servicio, vista_de_estado


class AdminEstadoState(rx.State):
    cargado: bool = False
    cargando: bool = False
    no_autorizado: bool = False
    no_disponible: bool = False
    servicio: ServicioVista = ServicioVista()

    async def _calcular(self):
        """Revisa la sesión y, si es de un administrador, recalcula el estado."""
        session = await revisar_sesion(self, ADMINISTRADORES)
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        self.no_autorizado = session.forbidden
        self.no_disponible = session.unavailable
        if session.principal is None:
            self.servicio, self.cargado = ServicioVista(), False
            return None
        self.servicio = vista_de_estado(await estado_de_identity(contenedor()))
        self.cargado = True
        return None

    @rx.event
    async def on_load(self):
        return await self._calcular()

    @rx.event
    async def refrescar(self):
        """Muestra el indicador de carga mientras recalcula; un pedido por vez."""
        if self.cargando:
            return
        self.cargando = True
        yield
        try:
            evento = await self._calcular()
        finally:
            self.cargando = False
        if evento is not None:
            yield evento


def _contenido() -> rx.Component:
    S = AdminEstadoState
    return rx.vstack(
        rx.hstack(
            rx.heading("Estado de identity", size="6"),
            rx.spacer(),
            rx.link("Usuarios", href="/admin/usuarios", class_name="tk-link"),
            rx.button(
                rx.icon("refresh-cw", size=14), "Refrescar", loading=S.cargando, on_click=S.refrescar, variant="soft"
            ),
            align="center",
            width="100%",
            spacing="4",
        ),
        rx.box(tarjeta_servicio(S.servicio), width="100%"),
        padding="2em",
        width="100%",
        max_width="40em",
        spacing="4",
    )


def admin_estado_page() -> rx.Component:
    S = AdminEstadoState
    return pagina(
        rx.cond(
            S.no_autorizado,
            rx.center(aviso("No tenés permiso para ver esta página.", "amber"), padding="3em"),
            rx.cond(
                S.no_disponible,
                rx.center(aviso("El servicio de identidad no está disponible.", "amber"), padding="3em"),
                rx.cond(S.cargado, rx.center(_contenido()), rx.center(rx.spinner(), padding_top="4em")),
            ),
        ),
    )
