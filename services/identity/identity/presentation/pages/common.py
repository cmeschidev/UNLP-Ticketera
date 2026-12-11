"""Piezas comunes de las páginas: layout, acceso al contenedor y revisión de la sesión."""

import asyncio
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import quote

import reflex as rx

from identity import container as container_module
from ticketera_auth import PageSession, resolve_page_session
from ticketera_ui import MenuUsuarioState, logo_inicio, menu_usuario


def contenedor() -> Any:
    """El contenedor del proceso (se reemplaza en los tests)."""
    return container_module.get_container()


def api_url() -> str:
    """URL de la API vista desde el navegador (destino de los formularios nativos)."""
    return rx.config.get_config().api_url.rstrip("/")


async def ejecutar[T](fn: Callable[..., T], /, **kwargs: Any) -> T:
    """Corre un caso de uso (sincrónico) sin bloquear el event loop de Reflex."""
    return await asyncio.to_thread(fn, **kwargs)


async def revisar_sesion(state: Any, required_roles: Iterable[str] = ()) -> PageSession:
    """`resolve_page_session` con la cookie del navegador y la URL completa de la página."""
    c = contenedor()
    return await resolve_page_session(
        state.router.headers.cookie,
        str(state.router.url),
        tuple(required_roles),
        config=c.auth_config,
        validator=c.validator,
    )


def con_next(ruta: str, next_url: str) -> str:
    """Link a otra página de identity que conserva `next`; quien lo valida es el login."""
    if not next_url:
        return ruta
    return f"{ruta}{'&' if '?' in ruta else '?'}next={quote(next_url, safe='')}"


def barra(*items: rx.Component) -> rx.Component:
    """Header de identity: logo, links propios de la página y, al final, el menú de usuario compartido."""
    return rx.el.header(
        logo_inicio(),
        rx.hstack(*items, menu_usuario(), align="center", spacing="4"),
        class_name="tk-encabezado",
    )


def boton_logout() -> rx.Component:
    """Formulario HTML nativo: la respuesta de la API borra las cookies `HttpOnly`."""
    return rx.el.form(
        rx.button("Cerrar sesión", type="submit", variant="outline", color_scheme="gray"),
        action=MenuUsuarioState.logout_action,
        method="post",
        on_submit=None,  # sin esto Reflex agrega preventDefault y no hay POST nativo
    )


def tarjeta(*children: rx.Component, ancho: str = "22em") -> rx.Component:
    return rx.center(
        rx.card(rx.vstack(*children, spacing="4", width="100%"), width=ancho, padding="1.5em"),
        padding_top="3em",
        width="100%",
    )


def pagina(*children: rx.Component, items_barra: tuple[rx.Component, ...] = ()) -> rx.Component:
    return rx.box(barra(*items_barra), *children, class_name="tk-pagina")


def aviso(texto: Any, color: str) -> rx.Component:
    return rx.callout(texto, color_scheme=color, width="100%")
