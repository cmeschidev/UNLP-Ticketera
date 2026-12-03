"""Header de payments, común a todas sus páginas."""

import reflex as rx

from ticketera_ui import MenuUsuarioState, logo_inicio, menu_usuario


def encabezado() -> rx.Component:
    """Logo con link a la entrada, "Mi saldo" para el event owner y, al final, el menú compartido."""
    return rx.el.header(
        logo_inicio(),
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
