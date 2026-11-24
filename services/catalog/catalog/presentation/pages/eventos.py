"""Página pública `/events`: catálogo de eventos publicados, sin exigir sesión.

La carga usa directamente `ListarEventos` con el repositorio del contenedor: no hay una llamada
HTTP interna a `GET /api/v1/events`. La sesión la resuelve el menú de usuario compartido del
encabezado (`ticketera_ui`), que valida la cookie sin redirigir.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import reflex as rx

from catalog import container as container_module
from catalog.application import use_cases as uc
from catalog.domain.evento import Evento
from ticketera_ui import menu_usuario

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

    @rx.event
    async def on_load(self):
        c = container_module.get_container()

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


def encabezado() -> rx.Component:
    """Logo y, al final, el menú de usuario compartido (resuelve la sesión sin redirigir)."""
    return rx.el.header(
        rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"),
        menu_usuario(),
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
