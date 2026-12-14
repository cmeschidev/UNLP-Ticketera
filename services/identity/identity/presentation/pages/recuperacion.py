"""Recuperación de contraseña (design D7).

- `/recuperar`: formulario HTML nativo a `POST /api/v1/auth/password-reset/form`, como el login, así el
  límite por IP ve la IP real del navegador. Muestra siempre el mismo mensaje.
- `/restablecer?token=...`: event handler que llama a `RestablecerContrasena` en el mismo proceso, como
  el registro, y al terminar lleva al login sin iniciar sesión.
"""

from collections.abc import Mapping

import reflex as rx

from identity.application.errors import DatosInvalidos, TokenRecuperacionInvalido
from identity.application.recuperacion import RestablecerContrasena
from identity.presentation.pages.common import api_url, aviso, contenedor, ejecutar, pagina, tarjeta

MENSAJE_ENVIADO = (
    "Si el email corresponde a una cuenta, te mandamos un link para restablecer la contraseña. Vence en 30 minutos."
)
MENSAJE_LIMITE = "Demasiados pedidos. Esperá unos minutos y volvé a intentar."
MENSAJE_NO_COINCIDEN = "Las contraseñas no coinciden"


def mensajes_recuperar(query: Mapping[str, str]) -> dict[str, str]:
    return {
        "aviso": MENSAJE_ENVIADO if query.get("enviado") == "1" else "",
        "error": MENSAJE_LIMITE if query.get("error") == "limite" else "",
    }


class RecuperarState(rx.State):
    @rx.var
    def aviso_enviado(self) -> str:
        return mensajes_recuperar(self.router.url.query_parameters)["aviso"]

    @rx.var
    def error_limite(self) -> str:
        return mensajes_recuperar(self.router.url.query_parameters)["error"]


def recuperar_page() -> rx.Component:
    return pagina(
        tarjeta(
            rx.heading("Recuperar contraseña", size="6", align="center", width="100%"),
            rx.text("Escribí el email de tu cuenta y te mandamos un link para elegir una contraseña nueva.", size="2"),
            rx.cond(RecuperarState.aviso_enviado != "", aviso(RecuperarState.aviso_enviado, "green")),
            rx.cond(RecuperarState.error_limite != "", aviso(RecuperarState.error_limite, "red")),
            rx.el.form(
                rx.vstack(
                    rx.text("Email", size="2"),
                    rx.input(name="email", type="email", required=True, width="100%", auto_complete="username"),
                    rx.button("Mandarme el link", type="submit", width="100%", margin_top="0.5em"),
                    width="100%",
                ),
                action=f"{api_url()}/api/v1/auth/password-reset/form",
                method="post",
                on_submit=None,  # POST nativo: la respuesta 303 vuelve a esta página con el mensaje
                width="100%",
            ),
            rx.link("Volver a iniciar sesión", href="/login", size="2", align="center", width="100%"),
        )
    )


class RestablecerState(rx.State):
    error: str = ""
    link_invalido: bool = False
    enviando: bool = False

    @rx.event
    async def restablecer(self, form_data: dict):
        self.error = ""
        self.link_invalido = False
        password = form_data.get("password", "")
        if password != form_data.get("confirmacion", ""):
            self.error = MENSAJE_NO_COINCIDEN
            return None
        token = self.router.url.query_parameters.get("token", "")
        self.enviando = True
        try:
            await ejecutar(contenedor().caso(RestablecerContrasena), token=token, password=password)
        except DatosInvalidos as exc:
            self.error = next(iter(exc.errores.values()), str(exc))
            return None
        except TokenRecuperacionInvalido:
            self.link_invalido = True
            return None
        finally:
            self.enviando = False
        return rx.redirect("/login?restablecida=1")


def _campo(etiqueta: str, nombre: str) -> rx.Component:
    return rx.vstack(
        rx.text(etiqueta, size="2"),
        rx.input(name=nombre, type="password", required=True, width="100%", auto_complete="new-password"),
        width="100%",
        spacing="1",
    )


def restablecer_page() -> rx.Component:
    return pagina(
        tarjeta(
            rx.heading("Elegí una contraseña nueva", size="6", align="center", width="100%"),
            rx.cond(
                RestablecerState.link_invalido,
                rx.callout(
                    rx.text(
                        TokenRecuperacionInvalido.MENSAJE + " ",
                        rx.link("Pedir otro link", href="/recuperar"),
                    ),
                    color_scheme="red",
                    width="100%",
                ),
            ),
            rx.cond(RestablecerState.error != "", aviso(RestablecerState.error, "red")),
            rx.form(
                rx.vstack(
                    _campo("Contraseña nueva", "password"),
                    _campo("Repetí la contraseña", "confirmacion"),
                    rx.button("Guardar", type="submit", width="100%", loading=RestablecerState.enviando),
                    width="100%",
                ),
                on_submit=RestablecerState.restablecer,
                width="100%",
            ),
        )
    )
