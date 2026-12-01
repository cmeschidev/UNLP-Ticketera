"""Piezas de navegación comunes: el logo con link a la entrada y la `/` de cada interfaz."""

import reflex as rx

from ticketera_ui.estado import MenuUsuarioState

ETIQUETA_LOGO = "tiketeAR, ir al catálogo de eventos"
TEXTO_ENTRADA = "Ir al catálogo de eventos"


def logo_inicio() -> rx.Component:
    """Primer elemento del header: el destino se resuelve en ejecución, cuando carga `menu_usuario()`."""
    return rx.el.a(
        rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"),
        href=MenuUsuarioState.entrada_url,
        aria_label=ETIQUETA_LOGO,
        class_name="tk-logo-link",
    )


def pagina_raiz() -> rx.Component:
    """`/` de cada interfaz, con `on_load=RaizState.on_load`; el link queda si la redirección no corre."""
    return rx.center(
        rx.vstack(
            rx.spinner(size="3"),
            rx.el.a(TEXTO_ENTRADA, href=MenuUsuarioState.entrada_url, class_name="tk-link"),
            align="center",
            spacing="4",
        ),
        padding="4em 1em",
        class_name="tk-pagina",
    )
