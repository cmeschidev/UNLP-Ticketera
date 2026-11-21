"""Piezas comunes de las páginas: layout, acceso al contenedor y revisión de la sesión."""

import asyncio
from collections.abc import Callable, Iterable
from typing import Any, TypeVar
from urllib.parse import quote

import reflex as rx

from ticketera_auth import PageSession, resolve_page_session

from identity import container as container_module

T = TypeVar("T")


def contenedor() -> Any:
    """El contenedor del proceso (se reemplaza en los tests)."""
    return container_module.get_container()


def api_url() -> str:
    """URL de la API vista desde el navegador (destino de los formularios nativos)."""
    return rx.config.get_config().api_url.rstrip("/")


async def ejecutar(fn: Callable[..., T], /, **kwargs: Any) -> T:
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


def logout_action() -> str:
    ui = contenedor().auth_config.identity_ui_url
    return f"{api_url()}/api/v1/auth/logout?next={quote(ui + '/login', safe='')}"


def barra(*items: rx.Component) -> rx.Component:
    return rx.hstack(
        rx.text("Ticketera", weight="bold", size="4", color="white"),
        rx.spacer(),
        *items,
        align="center",
        padding_x="1.5em",
        height="3.5em",
        background_color="#1f2937",
        width="100%",
    )


def boton_logout() -> rx.Component:
    """Formulario HTML nativo: la respuesta de la API borra las cookies `HttpOnly`."""
    return rx.el.form(
        rx.button("Cerrar sesión", type="submit", variant="outline", color_scheme="gray"),
        action=logout_action(),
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
    return rx.box(barra(*items_barra), *children, min_height="100vh", background_color="#f4f5f7")


def aviso(texto: Any, color: str) -> rx.Component:
    return rx.callout(texto, color_scheme=color, width="100%")
