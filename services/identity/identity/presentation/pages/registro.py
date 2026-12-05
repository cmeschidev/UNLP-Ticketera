"""`/registro`: event handler que llama a `RegistrarCliente` en el mismo proceso."""

import reflex as rx

from identity.application import use_cases as uc
from identity.application.errors import Conflicto, DatosInvalidos
from identity.presentation.pages.common import con_next, contenedor, ejecutar, pagina, tarjeta


def errores_por_campo(exc: Exception) -> dict[str, str]:
    if isinstance(exc, DatosInvalidos):
        return dict(exc.errores)
    if isinstance(exc, Conflicto):
        return {"email": "Ya existe una cuenta con ese email"}
    raise exc


class RegistroState(rx.State):
    errores: dict[str, str] = {}
    enviando: bool = False

    @rx.var
    def login_href(self) -> str:
        return con_next("/login", self.router.url.query_parameters.get("next", ""))

    @rx.event
    async def registrar(self, form_data: dict):
        self.errores = {}
        self.enviando = True
        try:
            await ejecutar(
                contenedor().caso(uc.RegistrarCliente),
                email=form_data.get("email", ""),
                nombre=form_data.get("nombre", ""),
                password=form_data.get("password", ""),
            )
        except (DatosInvalidos, Conflicto) as exc:
            self.errores = errores_por_campo(exc)
            return None
        finally:
            self.enviando = False
        return rx.redirect(con_next("/login?registrado=1", self.router.url.query_parameters.get("next", "")))


def _campo(etiqueta: str, nombre: str, tipo: str = "text", autocomplete: str = "off") -> rx.Component:
    error = RegistroState.errores.get(nombre, "")
    return rx.vstack(
        rx.text(etiqueta, size="2"),
        rx.input(name=nombre, type=tipo, width="100%", auto_complete=autocomplete),
        rx.cond(error != "", rx.text(error, color="red", size="1")),
        width="100%",
        spacing="1",
    )


def registro_page() -> rx.Component:
    return pagina(
        tarjeta(
            rx.heading("Crear cuenta", size="6", align="center", width="100%"),
            rx.form(
                rx.vstack(
                    _campo("Nombre", "nombre", autocomplete="name"),
                    _campo("Email", "email", "email", "username"),
                    _campo("Contraseña", "password", "password", "new-password"),
                    rx.button("Registrarme", type="submit", width="100%", loading=RegistroState.enviando),
                    width="100%",
                ),
                on_submit=RegistroState.registrar,
                width="100%",
            ),
            rx.text(
                "¿Ya tenés cuenta? ",
                rx.link("Iniciá sesión", href=RegistroState.login_href),
                size="2",
                align="center",
                width="100%",
            ),
        )
    )
