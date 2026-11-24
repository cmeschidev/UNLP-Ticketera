"""Página inicial (`/`): exige una sesión de identity y muestra el usuario y sus roles."""

import reflex as rx

from payments import container as container_module
from ticketera_auth import resolve_page_session
from ticketera_ui import MenuUsuarioState, menu_usuario

NOMBRE = "Pagos"


class InicioState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_disponible
    usuario_id: str = ""
    roles: list[str] = []

    @rx.var
    def roles_texto(self) -> str:
        return ", ".join(self.roles) if self.roles else "sin roles"

    @rx.event
    async def on_load(self):
        c = container_module.get_container()
        session = await resolve_page_session(
            self.router.headers.cookie,
            str(self.router.url),
            config=c.auth_config,
            validator=c.validator,
        )
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        if session.unavailable:
            self.estado = "no_disponible"
            return None
        self.usuario_id = session.principal.user_id
        self.roles = sorted(session.principal.roles)
        self.estado = "ok"
        return None


def encabezado() -> rx.Component:
    """Logo, "Mi saldo" para el event owner y, al final, el menú de usuario compartido."""
    return rx.el.header(
        rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"),
        rx.hstack(
            rx.cond(
                MenuUsuarioState.roles.contains("event_owner"),
                rx.link("Mi saldo", href="/owner/saldo", class_name="tk-link"),
            ),
            menu_usuario(),
            align="center",
            spacing="4",
        ),
        class_name="tk-encabezado",
    )


def contenido() -> rx.Component:
    return rx.el.div(
        rx.heading(NOMBRE, size="6"),
        rx.text("Servicio en construcción: por ahora solo muestra la sesión."),
        rx.text("Sesión iniciada como ", rx.code(InicioState.usuario_id), "."),
        rx.text("Roles: ", InicioState.roles_texto),
        class_name="tk-tarjeta",
    )


def inicio_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.cond(
                InicioState.estado == "ok",
                contenido(),
                rx.cond(
                    InicioState.estado == "no_disponible",
                    rx.callout(
                        "No se pudo validar la sesión porque identity no responde. Probá de nuevo en unos minutos.",
                        color_scheme="orange",
                    ),
                    rx.spinner(size="3"),
                ),
            ),
            padding="3em 1em",
        ),
        class_name="tk-pagina",
    )
