"""Página `/mis-entradas`: tickets del cliente agrupados por evento."""

import asyncio
import dataclasses
import uuid

import reflex as rx

from sales import container as container_module
from sales.presentation.pages.entrada import EntradaState
from sales.presentation.pages.evento import encabezado, formatear_ars
from ticketera_auth import resolve_page_session


@dataclasses.dataclass
class TicketEntradaVista:
    codigo: str = ""
    estado: str = ""
    sector: str = ""
    lugar: str = ""
    precio: str = ""
    evento_id: str = ""


@dataclasses.dataclass
class EventoEntradasVista:
    evento_id: str = ""
    nombre: str = ""
    tickets: list[TicketEntradaVista] = dataclasses.field(default_factory=list)


class MisEntradasState(rx.State):
    estado: str = "cargando"
    eventos: list[EventoEntradasVista] = []
    catalogo_url: str = "http://localhost:3002/events"  # se completa con CATALOG_UI_URL al cargar

    @rx.event
    async def on_load(self):
        c = container_module.get_container()
        self.catalogo_url = f"{c.settings.catalog_ui_url}/events"
        session = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
        )
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        if session.unavailable:
            self.estado = "no_disponible"
            return None
        try:
            usuario = uuid.UUID(session.principal.user_id)
        except (AttributeError, ValueError):
            usuario = None
        if usuario is None:
            self.estado = "no_encontrada"
            return None
        tickets = await asyncio.to_thread(c.consultar_tickets().de_usuario, usuario)
        agrupados: dict[int, EventoEntradasVista] = {}
        for ticket in tickets:
            grupo = agrupados.setdefault(
                ticket.evento_id,
                EventoEntradasVista(evento_id=ticket.evento_id, nombre=ticket.evento_nombre),
            )
            grupo.tickets.append(
                TicketEntradaVista(
                    codigo=str(ticket.codigo),
                    estado=ticket.estado,
                    sector=ticket.sector_nombre,
                    lugar=(f"Fila {ticket.fila}, asiento {ticket.numero}" if ticket.asiento_evento_id else "General"),
                    precio=formatear_ars(ticket.precio_pagado),
                    evento_id=ticket.evento_id,
                )
            )
        self.eventos = list(agrupados.values())
        self.estado = "ok"
        return None


def ticket_mis_entradas(t: TicketEntradaVista) -> rx.Component:
    return rx.el.li(
        rx.text(t.sector, " · ", t.lugar),
        rx.text(t.estado, " · ", t.precio),
        rx.code(t.codigo),
        # El detalle se abre por estado de la sesión: el código no va en la URL (etapa1-sales-tickets).
        rx.button("Ver la entrada", on_click=EntradaState.abrir(t.codigo), variant="soft", size="1"),
    )


def evento_mis_entradas(e: EventoEntradasVista) -> rx.Component:
    return rx.el.div(
        rx.heading(e.nombre, size="4"),
        rx.el.ul(rx.foreach(e.tickets, ticket_mis_entradas)),
        class_name="tk-tarjeta",
        width="100%",
    )


def mis_entradas_page() -> rx.Component:
    M = MisEntradasState
    return rx.box(
        encabezado(),
        rx.center(
            rx.box(
                rx.match(
                    M.estado,
                    (
                        "ok",
                        rx.cond(
                            M.eventos.length() > 0,
                            rx.vstack(rx.foreach(M.eventos, evento_mis_entradas), width="100%"),
                            rx.el.div(
                                rx.heading("Todavía no tenés entradas", size="5"),
                                rx.link("Ver el catálogo de eventos", href=M.catalogo_url),
                                class_name="tk-tarjeta",
                            ),
                        ),
                    ),
                    ("no_disponible", rx.callout("No se pudieron consultar tus entradas.", color_scheme="orange")),
                    rx.center(rx.spinner(size="3")),
                ),
                width="100%",
                max_width="48em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )
