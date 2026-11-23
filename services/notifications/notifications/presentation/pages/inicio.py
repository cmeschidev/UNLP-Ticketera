"""Página inicial (`/`): exige una sesión de identity y muestra el usuario y sus roles."""

from urllib.parse import quote

import reflex as rx

from notifications import container as container_module
from ticketera_auth import get_auth_config, resolve_page_session

NOMBRE = "Notificaciones"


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


def _urls_identity() -> tuple[str, str]:
    config = get_auth_config()
    return config.identity_public_url, config.identity_ui_url


def boton_logout() -> rx.Component:
    """Formulario HTML nativo a identity: su respuesta borra las cookies `HttpOnly`."""
    api, ui = _urls_identity()
    return rx.el.form(
        rx.button("Cerrar sesión", type="submit", variant="outline", color_scheme="gray"),
        action=f"{api}/api/v1/auth/logout?next={quote(ui + '/login', safe='')}",
        method="post",
        on_submit=None,  # sin esto Reflex agrega preventDefault y no hay POST nativo
    )


def encabezado() -> rx.Component:
    _, ui = _urls_identity()
    return rx.el.header(
        rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"),
        rx.hstack(
            rx.link("Mi cuenta", href=f"{ui}/cuenta", class_name="tk-link"), boton_logout(), align="center", spacing="4"
        ),
        class_name="tk-encabezado",
    )


def contenido() -> rx.Component:
    return rx.el.div(
        rx.heading(NOMBRE, size="6"),
        rx.text("Avisos por email de tiketeAR: notificaciones a partir de eventos y envíos directos."),
        rx.text("Sesión iniciada como ", rx.code(InicioState.usuario_id), "."),
        rx.text("Roles: ", InicioState.roles_texto),
        rx.cond(
            InicioState.roles.contains("admin"),
            rx.link("Ver el registro de envíos", href="/envios", class_name="tk-link"),
        ),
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
