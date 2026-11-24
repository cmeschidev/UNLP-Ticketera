"""`/cuenta` (datos, roles y logout) y `/` (redirige a `/cuenta`)."""

import reflex as rx

from identity.application import use_cases as uc
from identity.domain.permisos import ADMINISTRADORES
from identity.presentation.pages.common import (
    aviso,
    boton_logout,
    contenedor,
    ejecutar,
    pagina,
    revisar_sesion,
    tarjeta,
)


class CuentaState(rx.State):
    cargada: bool = False
    no_disponible: bool = False
    nombre: str = ""
    email: str = ""
    roles: list[str] = []
    alta: str = ""

    @rx.var
    def es_administrador(self) -> bool:
        return any(r in ADMINISTRADORES for r in self.roles)

    @rx.event
    async def on_load(self):
        self.cargada = False
        session = await revisar_sesion(self)
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        if session.unavailable:
            self.no_disponible = True
            return None
        cuenta = await ejecutar(contenedor().caso(uc.ConsultarCuenta), usuario_id=session.principal.user_id)
        self.no_disponible = False
        self.nombre, self.email, self.roles = cuenta.nombre, cuenta.email, list(cuenta.roles)
        self.alta = cuenta.creado_en.strftime("%d/%m/%Y")
        self.cargada = True
        return None


class IndexState(rx.State):
    @rx.event
    def on_load(self):
        return rx.redirect("/cuenta")


def _fila(etiqueta: str, valor: rx.Component) -> rx.Component:
    return rx.hstack(rx.text(etiqueta, color="gray", width="6em"), valor, width="100%", align="center")


def cuenta_page() -> rx.Component:
    return pagina(
        rx.cond(
            CuentaState.no_disponible,
            tarjeta(aviso("El servicio de identidad no está disponible. Probá de nuevo en unos minutos.", "amber")),
            rx.cond(
                CuentaState.cargada,
                tarjeta(
                    rx.heading("Mi cuenta", size="6"),
                    _fila("Nombre", rx.text(CuentaState.nombre)),
                    _fila("Email", rx.text(CuentaState.email)),
                    _fila("Roles", rx.hstack(rx.foreach(CuentaState.roles, lambda r: rx.badge(r)), wrap="wrap")),
                    _fila("Alta", rx.text(CuentaState.alta)),
                    boton_logout(),
                    ancho="30em",
                ),
                rx.center(rx.spinner(), padding_top="4em"),
            ),
        ),
        items_barra=(
            rx.cond(
                CuentaState.es_administrador,
                rx.link("Administrar usuarios", href="/admin/usuarios", class_name="tk-link"),
            ),
        ),
    )


def index_page() -> rx.Component:
    return rx.center(rx.spinner(), padding_top="4em")
