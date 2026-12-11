"""Header de notifications, común a todas sus páginas."""

import reflex as rx

from ticketera_ui import logo_inicio, menu_usuario


def encabezado() -> rx.Component:
    """Logo con link a la entrada y, al final, el menú de usuario compartido."""
    return rx.el.header(logo_inicio(), menu_usuario(), class_name="tk-encabezado")
