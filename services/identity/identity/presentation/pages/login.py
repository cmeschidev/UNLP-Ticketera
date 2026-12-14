"""`/login`: formulario HTML nativo a `POST /api/v1/auth/login/form` (design, decisión 3)."""

from collections.abc import Mapping

import reflex as rx

from identity.presentation.api import web
from identity.presentation.pages.common import api_url, aviso, con_next, contenedor, pagina, tarjeta
from ticketera_auth import ACCESS_TOKEN_COOKIE, SESSION_PARAM, SESSION_REQUIRED, Principal, TokenSource
from ticketera_auth.validation import parse_cookie_header

MENSAJES_ERROR = {
    "credenciales": "Email o contraseña incorrectos",
    "limite": "Demasiados intentos. Esperá unos minutos y volvé a intentar.",
}
MENSAJE_REGISTRADO = "Cuenta creada. Ya podés iniciar sesión."
MENSAJE_RESTABLECIDA = "Contraseña actualizada. Iniciá sesión."


def mensajes_login(query: Mapping[str, str]) -> dict[str, str]:
    """Mensajes y `next` según los parámetros de la URL."""
    return {
        "error": MENSAJES_ERROR.get(query.get("error", ""), ""),
        "aviso": (
            MENSAJE_REGISTRADO
            if query.get("registrado") == "1"
            else MENSAJE_RESTABLECIDA
            if query.get("restablecida") == "1"
            else ""
        ),
        "next": query.get("next", ""),
    }


def muestra_formulario(query: Mapping[str, str]) -> bool:
    """El formulario se muestra aunque haya sesión: una página no la aceptó, o hay algo para avisar."""
    return (
        query.get(SESSION_PARAM) == SESSION_REQUIRED
        or "error" in query
        or "registrado" in query
        or "restablecida" in query  # el access token viejo puede seguir vigente unos minutos
    )


class LoginState(rx.State):
    @rx.event
    async def on_load(self):
        """Con una sesión vigente no hay nada que ingresar: va a `next` o a la URL de inicio."""
        query = self.router.url.query_parameters
        token = parse_cookie_header(self.router.headers.cookie).get(ACCESS_TOKEN_COOKIE)
        if not token or muestra_formulario(query):
            return None
        c = contenedor()
        sesion = await c.validator.validate(token, TokenSource.COOKIE)
        if not isinstance(sesion, Principal) or sesion.is_service:
            return None
        return rx.redirect(web.destino_de_sesion(query.get("next"), sesion.roles, c))

    @rx.var
    def error(self) -> str:
        return mensajes_login(self.router.url.query_parameters)["error"]

    @rx.var
    def aviso_registro(self) -> str:
        return mensajes_login(self.router.url.query_parameters)["aviso"]

    @rx.var
    def next_url(self) -> str:
        return mensajes_login(self.router.url.query_parameters)["next"]

    @rx.var
    def registro_href(self) -> str:
        return con_next("/registro", mensajes_login(self.router.url.query_parameters)["next"])

    @rx.var
    def recuperar_href(self) -> str:
        return con_next("/recuperar", mensajes_login(self.router.url.query_parameters)["next"])


def login_page() -> rx.Component:
    return pagina(
        tarjeta(
            rx.heading("Iniciar sesión", size="6", align="center", width="100%"),
            rx.cond(LoginState.aviso_registro != "", aviso(LoginState.aviso_registro, "green")),
            rx.cond(LoginState.error != "", aviso(LoginState.error, "red")),
            rx.el.form(
                rx.vstack(
                    rx.text("Email", size="2"),
                    rx.input(name="email", type="email", required=True, width="100%", auto_complete="username"),
                    rx.text("Contraseña", size="2"),
                    rx.input(
                        name="password", type="password", required=True, width="100%", auto_complete="current-password"
                    ),
                    rx.el.input(type="hidden", name="next", value=LoginState.next_url),
                    rx.button("Ingresar", type="submit", width="100%", margin_top="0.5em"),
                    width="100%",
                ),
                action=f"{api_url()}/api/v1/auth/login/form",
                method="post",
                on_submit=None,  # POST nativo: la respuesta 303 setea las cookies HttpOnly
                width="100%",
            ),
            rx.link(
                "¿Olvidaste tu contraseña?", href=LoginState.recuperar_href, size="2", align="center", width="100%"
            ),
            rx.text(
                "¿No tenés cuenta? ",
                rx.link("Registrate", href=LoginState.registro_href),
                size="2",
                align="center",
                width="100%",
            ),
        )
    )
