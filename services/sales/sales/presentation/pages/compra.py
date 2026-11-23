"""Pagina `/compra/[orden_id]`: estado de la compra y sus tickets."""

import asyncio
import dataclasses
import uuid
from urllib.parse import urlsplit

import reflex as rx

from sales import container as container_module
from sales.domain.errores import OrdenNoEncontrada
from sales.presentation.pages.entrada import EntradaState
from sales.presentation.pages.evento import encabezado, formatear_ars
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.compra")


@dataclasses.dataclass
class TicketCompraVista:
    codigo: str = ""
    estado: str = ""
    sector: str = ""
    lugar: str = ""
    precio: str = ""


def compra_id_de_url(url: object) -> int | None:
    partes = [p for p in urlsplit(str(url)).path.split("/") if p]
    if len(partes) == 2 and partes[0] == "compra" and partes[1].isdigit():
        valor = int(partes[1])
        return valor if 0 < valor <= 2**63 - 1 else None
    return None


class CompraState(rx.State):
    estado: str = "cargando"
    orden_id: int = 0
    reserva_id: int = 0
    evento_id: int = 0
    evento: str = ""
    estado_orden: str = ""
    monto: str = ""
    tickets: list[TicketCompraVista] = []

    @rx.event
    async def on_load(self):
        c = container_module.get_container()
        session = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
        )
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        if session.unavailable:
            self.estado = "no_disponible"
            return None
        orden_id = compra_id_de_url(self.router.url)
        if orden_id is None:
            self.estado = "no_encontrada"
            return None
        try:
            usuario = uuid.UUID(session.principal.user_id)
        except (AttributeError, ValueError):
            usuario = None
        es_admin = session.principal.has_any_role(frozenset({"admin"}))
        try:
            pagos = await c.pagos()
        except Exception:  # noqa: BLE001 - payments no disponible no invalida la compra
            pagos = None
        try:
            vista = await asyncio.to_thread(
                c.actualizar_compra().ejecutar,
                orden_id,
                usuario,
                es_admin,
                pagos,
            )
        except OrdenNoEncontrada:
            self.estado = "no_encontrada"
            return None
        except Exception as exc:  # noqa: BLE001
            log.error("compra_no_disponible", orden_id=orden_id, error_type=type(exc).__name__)
            self.estado = "no_disponible"
            return None
        self.orden_id = vista.orden.id or orden_id
        self.reserva_id = vista.reserva.id or 0
        self.evento_id = vista.orden.evento_id
        self.evento = vista.evento_nombre or f"Evento {vista.orden.evento_id}"
        self.estado_orden = vista.orden.estado.value
        self.monto = formatear_ars(vista.orden.monto_total.valor)
        self.tickets = [
            TicketCompraVista(
                codigo=str(t.codigo),
                estado=t.estado,
                sector=t.sector_nombre,
                lugar=(f"Fila {t.fila}, asiento {t.numero}" if t.asiento_evento_id else "General"),
                precio=formatear_ars(t.precio_pagado),
            )
            for t in vista.tickets
        ]
        self.estado = "ok"
        if vista.orden.pendiente:
            return CompraState.consultar_periodicamente
        return None

    @rx.event
    async def actualizar(self):
        c = container_module.get_container()
        try:
            pagos = await c.pagos()
            usuario = uuid.UUID(self.router.session.client_token) if False else None
        except Exception:  # noqa: BLE001 - sin token de servicio la página sigue sin consultar a payments
            pagos = None
            usuario = None
        if usuario is None:
            session = await resolve_page_session(
                self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
            )
            try:
                usuario = uuid.UUID(session.principal.user_id)
            except (AttributeError, ValueError):
                return None
        es_admin = False
        try:
            vista = await asyncio.to_thread(
                c.actualizar_compra().ejecutar,
                self.orden_id,
                usuario,
                es_admin,
                pagos,
            )
        except Exception:  # noqa: BLE001 - la base no responde: la página conserva lo que mostraba
            return None
        self.estado_orden = vista.orden.estado.value
        self.tickets = [
            TicketCompraVista(
                codigo=str(t.codigo),
                estado=t.estado,
                sector=t.sector_nombre,
                lugar=(f"Fila {t.fila}, asiento {t.numero}" if t.asiento_evento_id else "General"),
                precio=formatear_ars(t.precio_pagado),
            )
            for t in vista.tickets
        ]

    @rx.event(background=True)
    async def consultar_periodicamente(self):
        for _ in range(24):
            await asyncio.sleep(5)
            async with self:
                if self.estado_orden != "PENDIENTE":
                    return
            await self.actualizar.fn(self)


ComprarState = CompraState


def fila_ticket(t: TicketCompraVista) -> rx.Component:
    return rx.table.row(
        rx.table.cell(t.sector),
        rx.table.cell(t.lugar),
        rx.table.cell(t.precio),
        rx.table.cell(t.codigo),
        rx.table.cell(rx.button("Ver", on_click=EntradaState.abrir(t.codigo), variant="soft", size="1")),
    )


def compra_contenido() -> rx.Component:
    C = CompraState
    pendiente = C.estado_orden == "PENDIENTE"
    pagada = C.estado_orden == "PAGADA"
    vencida = C.estado_orden == "VENCIDA"
    return rx.vstack(
        rx.el.div(
            rx.heading("Compra #", C.orden_id, size="7"),
            rx.text(C.evento, color="var(--tk-color-texto-suave)"),
            rx.hstack(
                rx.badge(
                    rx.cond(
                        pendiente,
                        "Estamos procesando tu pago",
                        rx.cond(pagada, "Compra confirmada", rx.cond(vencida, "El pago venció", C.estado_orden)),
                    ),
                    color_scheme=rx.cond(pagada, "green", rx.cond(vencida, "red", "blue")),
                ),
                rx.text("Total ", C.monto, weight="bold"),
                justify="between",
                width="100%",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.cond(
            pendiente,
            rx.el.div(
                rx.text("Estamos procesando tu pago"),
                rx.button("Actualizar", on_click=C.actualizar, size="2"),
                class_name="tk-tarjeta",
                width="100%",
            ),
            rx.fragment(),
        ),
        rx.cond(
            pagada,
            rx.el.div(
                rx.heading("Tickets", size="4"),
                rx.table.root(
                    rx.table.header(
                        rx.table.row(
                            rx.table.column_header_cell("Sector"),
                            rx.table.column_header_cell("Lugar"),
                            rx.table.column_header_cell("Precio"),
                            rx.table.column_header_cell("Código"),
                            rx.table.column_header_cell("Detalle"),
                        )
                    ),
                    rx.table.body(rx.foreach(C.tickets, fila_ticket)),
                    width="100%",
                ),
                rx.link("Mis entradas", href="/mis-entradas"),
                class_name="tk-tarjeta",
                width="100%",
            ),
            rx.cond(
                vencida,
                rx.link("← Volver al evento", href="/eventos/" + C.evento_id.to_string()),
                rx.fragment(),
            ),
        ),
        spacing="4",
        width="100%",
    )


def compra_page() -> rx.Component:
    C = CompraState
    return rx.box(
        encabezado(),
        rx.center(
            rx.box(
                rx.match(
                    C.estado,
                    ("ok", compra_contenido()),
                    (
                        "no_encontrada",
                        rx.el.div(
                            rx.heading("Compra no encontrada", size="5"),
                            rx.text("Revisá el enlace o iniciá sesión."),
                            class_name="tk-tarjeta",
                        ),
                    ),
                    ("no_disponible", rx.callout("No se pudo consultar la compra.", color_scheme="orange")),
                    rx.center(rx.spinner(size="3")),
                ),
                width="100%",
                max_width="48em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )
