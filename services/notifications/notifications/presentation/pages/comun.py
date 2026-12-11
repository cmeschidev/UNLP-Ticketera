"""Sesión de las páginas de admin de notifications (como `/envios`: `resolve_page_session` de ticketera-auth)."""

import reflex as rx

from notifications import container as container_module
from ticketera_auth import Principal, resolve_page_session


async def principal_o_respuesta(state, roles: tuple[str, ...] = ("admin",)) -> tuple[Principal | None, object]:
    """Resuelve la sesión; devuelve `(principal, redirect)` y deja en `state.estado` el motivo si no hay acceso."""
    c = container_module.get_container()
    s = await resolve_page_session(
        state.router.headers.cookie, str(state.router.url), roles, config=c.auth_config, validator=c.validator
    )
    if s.redirect_to:
        return None, rx.redirect(s.redirect_to)
    if s.unavailable:
        state.estado = "no_disponible"
        return None, None
    if s.forbidden:
        state.estado = "sin_permiso"
        return None, None
    return s.principal, None


def sin_permiso() -> rx.Component:
    return rx.callout("No tenés acceso a esta página: sin permiso.", color_scheme="red")


def no_disponible() -> rx.Component:
    return rx.callout(
        "No se pudo validar la sesión porque identity no responde. Probá de nuevo en unos minutos.",
        color_scheme="orange",
    )
