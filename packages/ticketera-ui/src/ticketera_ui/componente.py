"""Componente del menú de usuario: ícono de persona con login (sin sesión) o menú (con sesión).

- Sin sesión, un popover con el formulario nativo de login de identity: el menú desplegable de
  Radix captura el teclado para buscar por tipeo y no deja escribir en los campos.
- Con sesión, un menú desplegable de Radix (abre con Enter/Espacio, se recorre con el teclado,
  se cierra con Escape o con un click afuera y devuelve el foco al ícono).
"""

import reflex as rx

from ticketera_ui.estado import MenuUsuarioState as M

ETIQUETA_ICONO = "Cuenta"
FORM_LOGOUT_ID = "tk-menu-usuario-logout"
COLOR_CON_SESION = "var(--tk-color-primario)"
COLOR_SIN_SESION = "var(--tk-color-texto-suave)"


def _icono(con_sesion: bool | rx.Var) -> rx.Component:
    return rx.icon_button(
        rx.icon("circle-user", size=26),
        variant="ghost",
        aria_label=ETIQUETA_ICONO,
        title=ETIQUETA_ICONO,
        color=rx.cond(con_sesion, COLOR_CON_SESION, COLOR_SIN_SESION),
        class_name="tk-menu-usuario-icono",
    )


def formulario_login() -> rx.Component:
    """POST nativo a identity: su respuesta 303 setea las cookies `HttpOnly` y vuelve a `next`."""
    return rx.el.form(
        rx.vstack(
            rx.text("Email", size="2"),
            rx.input(name="email", type="email", required=True, width="100%", auto_complete="username"),
            rx.text("Contraseña", size="2"),
            rx.input(name="password", type="password", required=True, width="100%", auto_complete="current-password"),
            rx.el.input(type="hidden", name="next", value=M.pagina_actual),
            rx.button("Ingresar", type="submit", width="100%"),
            rx.text("¿No tenés cuenta? ", rx.link("Registrarse", href=M.registro_url), size="2"),
            spacing="2",
            width="100%",
        ),
        action=M.login_action,
        method="post",
        on_submit=None,  # sin esto Reflex agrega preventDefault y no hay POST nativo
        width="16em",
    )


def _visitante() -> rx.Component:
    return rx.popover.root(
        rx.popover.trigger(_icono(False)),
        rx.popover.content(formulario_login(), side="bottom", align="end", class_name="tk-menu-usuario"),
    )


def _fila(item: rx.Var) -> rx.Component:
    etiqueta = item["etiqueta"].to(str)
    href = item["href"].to(str)
    return rx.match(
        item["tipo"].to(str),
        ("separador", rx.menu.separator()),
        ("titulo", rx.text(etiqueta, size="1", weight="bold", class_name="tk-menu-usuario-titulo")),
        ("texto", rx.text(etiqueta, size="2", class_name="tk-menu-usuario-email")),
        (
            "logout",
            # El ítem es el propio botón (as_child) y envía el formulario oculto de logout por su id:
            # así Enter sobre el ítem también cierra la sesión.
            rx.menu.item(
                rx.el.button(etiqueta, type="submit", form=FORM_LOGOUT_ID, class_name="tk-menu-usuario-boton"),
                as_child=True,
            ),
        ),
        rx.menu.item(rx.el.a(etiqueta, href=href, class_name="tk-menu-usuario-link"), as_child=True),
    )


def _con_sesion() -> rx.Component:
    return rx.menu.root(
        rx.menu.trigger(_icono(True)),
        rx.menu.content(rx.foreach(M.items, _fila), side="bottom", align="end", class_name="tk-menu-usuario"),
    )


def menu_usuario() -> rx.Component:
    """Último elemento del header de cada servicio; resuelve la sesión al montarse."""
    return rx.box(
        rx.cond(M.con_sesion, _con_sesion(), _visitante()),
        # POST nativo a identity: su respuesta borra las cookies `HttpOnly` y lleva al login.
        rx.el.form(id=FORM_LOGOUT_ID, action=M.logout_action, method="post", on_submit=None, hidden=True),
        on_mount=M.cargar,
        class_name="tk-menu-usuario-raiz",
    )
