"""Piezas comunes de las páginas de payments."""

from decimal import Decimal
from urllib.parse import urlsplit

import reflex as rx


def segmentos(url: object) -> list[str]:
    """Segmentos del path de la URL de la página (`/checkout/abc/resultado` → `["checkout", "abc", "resultado"]`)."""
    return [s for s in urlsplit(str(url)).path.split("/") if s]


def formatear_ars(monto: Decimal | str) -> str:
    """`15000` → `$ 15.000,00`."""
    texto = f"{Decimal(monto):,.2f}"
    return "$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def pagina(*hijos: rx.Component, encabezado: rx.Component | None = None, ancho: str = "44em") -> rx.Component:
    return rx.box(
        *([encabezado] if encabezado is not None else []),
        rx.center(rx.vstack(*hijos, spacing="4", width="100%", max_width=ancho), padding="3em 1em"),
        class_name="tk-pagina",
    )


def tarjeta(*hijos: rx.Component, **props) -> rx.Component:
    return rx.el.div(rx.vstack(*hijos, spacing="3", width="100%"), class_name="tk-tarjeta", width="100%", **props)


def no_encontrado(mensaje: str = "Página no encontrada") -> rx.Component:
    return tarjeta(rx.heading(mensaje, size="5"), rx.text("Revisá el enlace o volvé a la tienda."))


async def sesion(state: object, roles: tuple[str, ...] = ()) -> tuple[object | None, object | None, str]:
    """Resuelve la sesión de identity de una página.

    Devuelve `(principal, evento, estado)`: con sesión válida `(principal, None, "ok")`; si hay que
    renovarla o loguearse, `(None, redirect, "cargando")`; si identity no responde,
    `(None, None, "no_disponible")`; sin el rol pedido, `(None, None, "sin_permiso")`.
    """
    from payments import container as container_module
    from ticketera_auth import resolve_page_session

    c = container_module.get_container()
    s = await resolve_page_session(
        state.router.headers.cookie, str(state.router.url), roles, config=c.auth_config, validator=c.validator
    )
    if s.redirect_to:
        return None, rx.redirect(s.redirect_to), "cargando"
    if s.unavailable:
        return None, None, "no_disponible"
    if s.forbidden:
        return None, None, "sin_permiso"
    return s.principal, None, "ok"


def aviso(estado: rx.Var) -> rx.Component:
    """Mensajes de los estados comunes: identity caído, sin permiso, no encontrado o cargando."""
    return rx.match(
        estado,
        (
            "no_disponible",
            rx.callout(
                "No se pudo validar la sesión porque identity no responde. Probá de nuevo en unos minutos.",
                color_scheme="orange",
            ),
        ),
        ("sin_permiso", rx.callout("No tenés acceso a esta página.", color_scheme="red")),
        ("no_encontrado", no_encontrado("Pago no encontrado")),
        rx.spinner(size="3"),
    )
