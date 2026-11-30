"""Componente del menú de usuario: ícono de persona que lleva al login o abre el menú.

- Sin sesión, el ícono es un link a la página de login de identity, que vuelve a la página actual.
- Con sesión, un menú desplegable de Radix (abre con Enter/Espacio, se recorre con el teclado,
  se cierra con Escape o con un click afuera y devuelve el foco al ícono).
"""

import reflex as rx

from ticketera_ui.estado import MenuUsuarioState as M

ETIQUETA_ICONO = "Cuenta"
ETIQUETA_LOGIN = "Iniciar sesión"
FORM_LOGOUT_ID = "tk-menu-usuario-logout"
COLOR_CON_SESION = "var(--tk-color-primario)"
COLOR_SIN_SESION = "var(--tk-color-texto-suave)"


def _visitante() -> rx.Component:
    return rx.el.a(
        rx.icon("circle-user", size=26),
        href=M.login_url,
        aria_label=ETIQUETA_LOGIN,
        title=ETIQUETA_LOGIN,
        color=COLOR_SIN_SESION,
        class_name="tk-menu-usuario-icono",
    )


def _fila(item: rx.Var) -> rx.Component:
    etiqueta = item["etiqueta"].to(str)
    href = item["href"].to(str)
    return rx.match(
        item["tipo"].to(str),
        ("separador", rx.menu.separator()),
        ("titulo", rx.text(etiqueta, size="1", weight="bold", class_name="tk-menu-usuario-titulo")),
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
        rx.menu.trigger(
            rx.icon_button(
                rx.icon("circle-user", size=26),
                variant="ghost",
                aria_label=ETIQUETA_ICONO,
                title=ETIQUETA_ICONO,
                color=COLOR_CON_SESION,
                class_name="tk-menu-usuario-icono",
            )
        ),
        rx.menu.content(rx.foreach(M.items, _fila), side="bottom", align="end", class_name="tk-menu-usuario"),
    )


def menu_usuario() -> rx.Component:
    """Último elemento del header de cada servicio; resuelve la sesión al montarse."""
    return rx.box(
        rx.cond(M.con_sesion, _con_sesion(), _visitante()),
        # POST nativo a identity: su respuesta borra las cookies `HttpOnly` y lleva a la entrada.
        rx.el.form(id=FORM_LOGOUT_ID, action=M.logout_action, method="post", on_submit=None, hidden=True),
        on_mount=M.cargar,
        class_name="tk-menu-usuario-raiz",
    )
