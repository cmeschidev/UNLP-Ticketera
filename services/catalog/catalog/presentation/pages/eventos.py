"""Página pública `/events`: catálogo de eventos publicados, sin exigir sesión.

La carga usa directamente `ListarEventos` con el repositorio del contenedor: no hay una llamada
HTTP interna a `GET /api/v1/events`. La cookie se valida con el `TokenValidator` del contenedor;
cualquier rechazo o fallo de identity deja el encabezado en modo visitante, sin redirigir.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from urllib.parse import quote

import reflex as rx

from catalog import container as container_module
from catalog.application import use_cases as uc
from catalog.domain.evento import Evento
from ticketera_auth import ACCESS_TOKEN_COOKIE, Principal, TokenSource
from ticketera_auth.validation import parse_cookie_header

TITULO = "Eventos"
MENSAJE_VACIO = "No hay eventos publicados por ahora."
MENSAJE_NO_DISPONIBLE = "El catálogo no está disponible en este momento. Probá de nuevo en unos minutos."


def _precio(importe: Decimal | None) -> str:
    """Formato de importe de la interfaz, con dos decimales fijos o texto sin precios."""
    return "Sin sectores" if importe is None else f"{importe:.2f}"


def _evento_como_dict(evento: Evento) -> dict:
    """Convierte la entidad a datos primitivos, seguros para el estado de Reflex."""
    return {
        "id": evento.id,
        "nombre": evento.nombre,
        "fecha_inicio": str(evento.fecha_inicio),
        "hora_inicio": str(evento.hora_inicio),
        "lugar": evento.lugar,
        "precio_desde": _precio(evento.precio_desde),
        "sectores": ", ".join(f"{sector.nombre}: {_precio(sector.precio)}" for sector in evento.sectores),
    }


class EventosState(rx.State):
    estado: str = "cargando"  # cargando | ok | vacio | no_disponible
    eventos: list[dict] = []
    total: int = 0
    con_sesion: bool = False

    @rx.event
    async def on_load(self):
        c = container_module.get_container()

        self.con_sesion = False
        token = parse_cookie_header(self.router.headers.cookie).get(ACCESS_TOKEN_COOKIE)
        if token:
            try:
                resultado = await c.validator.validate(token, TokenSource.COOKIE)
                self.con_sesion = isinstance(resultado, Principal)
            except Exception:  # noqa: BLE001 - cualquier fallo de identity deja el encabezado de visitante
                self.con_sesion = False

        self.estado = "cargando"
        self.eventos = []
        self.total = 0
        try:
            pagina = await asyncio.to_thread(
                uc.ListarEventos(c.repositorio_eventos),
                page=uc.PAGINA_POR_DEFECTO,
                size=uc.TAMANIO_POR_DEFECTO,
            )
        except Exception:  # noqa: BLE001 - la interfaz nunca expone el detalle del fallo
            self.estado = "no_disponible"
            return None
        self.total = pagina.total
        self.eventos = [_evento_como_dict(evento) for evento in pagina.eventos]
        self.estado = "vacio" if not self.eventos else "ok"
        return None


def _urls_identity() -> tuple[str, str]:
    c = container_module.get_container()
    return c.auth_config.identity_public_url, c.auth_config.identity_ui_url


def boton_logout() -> rx.Component:
    """Formulario nativo: la respuesta de identity borra las cookies `HttpOnly`."""
    api, ui = _urls_identity()
    return rx.el.form(
        rx.button("Cerrar sesión", type="submit", variant="outline", color_scheme="gray"),
        action=f"{api}/api/v1/auth/logout?next={quote(ui + '/login', safe='')}",
        method="post",
        on_submit=None,
    )


def encabezado_visitante() -> rx.Component:
    _, ui = _urls_identity()
    return rx.hstack(
        rx.link("Ingresar", href=f"{ui}/login", class_name="tk-link"),
        rx.link("Registrarse", href=f"{ui}/registro", class_name="tk-link"),
        align="center",
        spacing="4",
    )


def encabezado_sesion() -> rx.Component:
    _, ui = _urls_identity()
    return rx.hstack(
        rx.link("Mi cuenta", href=f"{ui}/cuenta", class_name="tk-link"),
        boton_logout(),
        align="center",
        spacing="4",
    )


def encabezado() -> rx.Component:
    return rx.el.header(
        rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"),
        rx.cond(EventosState.con_sesion, encabezado_sesion(), encabezado_visitante()),
        class_name="tk-encabezado",
    )


def _tarjeta(evento: rx.Var) -> rx.Component:
    """Tarjeta con texto seguro: `rx.heading`/`rx.text`, nunca HTML crudo."""
    return rx.card(
        rx.vstack(
            rx.heading(evento["nombre"].to(str), size="5"),
            rx.text("Fecha: ", evento["fecha_inicio"].to(str)),
            rx.text("Hora: ", evento["hora_inicio"].to(str)),
            rx.text("Lugar: ", evento["lugar"].to(str)),
            rx.text("Precio: ", evento["precio_desde"].to(str), " — ", evento["sectores"].to(str)),
            spacing="2",
            width="100%",
        ),
        class_name="tk-tarjeta",
        width="100%",
        max_width="32em",
    )


def _estado_visible() -> rx.Component:
    return rx.cond(
        EventosState.estado == "cargando",
        rx.center(rx.spinner(size="3"), padding="3em"),
        rx.cond(
            EventosState.estado == "no_disponible",
            rx.center(rx.callout(MENSAJE_NO_DISPONIBLE, color_scheme="orange"), padding="3em"),
            rx.cond(
                EventosState.estado == "vacio",
                rx.center(rx.callout(MENSAJE_VACIO, color_scheme="gray"), padding="3em"),
                rx.vstack(
                    rx.text("Total: ", EventosState.total, size="2", color="gray"),
                    rx.foreach(EventosState.eventos, _tarjeta),
                    spacing="4",
                    width="100%",
                ),
            ),
        ),
    )


def eventos_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.vstack(
                rx.heading(TITULO, size="7"),
                _estado_visible(),
                spacing="4",
                width="100%",
                max_width="60em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )
