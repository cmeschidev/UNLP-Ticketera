"""Pagina `/compra/[orden_id]`: estado de la compra y sus tickets.

La carga, el botón "Actualizar" y la consulta periódica resuelven la sesión y consultan la compra con
`consultar_compra`, que no toca el estado de la página: así la tarea en segundo plano solo modifica
el estado dentro de `async with self`, como exige Reflex.

Primero prueba con la cookie del comprador invitado: si la orden es de ese token, la muestra sin
resolver la sesión (etapa2-sales-checkout-invitado, design D9). Si no, sigue con la sesión o el login.
"""

import asyncio
import dataclasses
import uuid
from typing import Any
from urllib.parse import urlsplit

import reflex as rx

from sales import container as container_module
from sales.domain.errores import OrdenNoEncontrada
from sales.presentation.invitado import token_de_cookies
from sales.presentation.pages.entrada import EntradaState
from sales.presentation.pages.evento import _cargar_sesion_header, encabezado, formatear_ars
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.compra")

INTERVALO_CONSULTA_SEGUNDOS = 5
CONSULTAS_MAXIMAS = 24


@dataclasses.dataclass
class TicketCompraVista:
    codigo: str = ""
    estado: str = ""
    sector: str = ""
    lugar: str = ""
    precio: str = ""


@dataclasses.dataclass(frozen=True)
class ResultadoConsulta:
    """Lo que hay que hacer con la página: redirigir, mostrar la compra o un aviso."""

    redirect_to: str | None = None
    vista: Any = None
    no_encontrada: bool = False
    no_disponible: bool = False
    invitado: bool = False


def compra_id_de_url(url: object) -> int | None:
    partes = [p for p in urlsplit(str(url)).path.split("/") if p]
    if len(partes) == 2 and partes[0] == "compra" and partes[1].isdigit():
        valor = int(partes[1])
        return valor if 0 < valor <= 2**63 - 1 else None
    return None


def usuario_y_rol(principal) -> tuple[uuid.UUID | None, bool]:
    """Usuario de la sesión y si es admin (el admin puede ver y actualizar compras ajenas)."""
    try:
        usuario = uuid.UUID(principal.user_id)
    except (AttributeError, TypeError, ValueError):
        usuario = None
    es_admin = principal is not None and principal.has_any_role(frozenset({"admin"}))
    return usuario, es_admin


async def consultar_compra(cookie: str, url: str, orden_id: int | None) -> ResultadoConsulta:
    """Resuelve la sesión y consulta la compra (y su pago en payments) sin tocar el estado."""
    c = container_module.get_container()
    token = token_de_cookies(cookie)
    if token and orden_id is not None:
        r = await _consultar(c, orden_id, None, False, token)
        if not r.no_encontrada:
            return dataclasses.replace(r, invitado=r.vista is not None)
    session = await resolve_page_session(cookie, url, config=c.auth_config, validator=c.validator)
    if session.redirect_to:
        return ResultadoConsulta(redirect_to=session.redirect_to)
    if session.unavailable:
        return ResultadoConsulta(no_disponible=True)
    if orden_id is None:
        return ResultadoConsulta(no_encontrada=True)
    usuario, es_admin = usuario_y_rol(session.principal)
    return await _consultar(c, orden_id, usuario, es_admin, None)


async def _consultar(c, orden_id: int, usuario, es_admin: bool, token: str | None) -> ResultadoConsulta:
    try:
        pagos = await c.pagos()
    except Exception:  # noqa: BLE001 - sin token de servicio la compra se muestra sin consultar a payments
        pagos = None
    try:
        vista = await asyncio.to_thread(c.actualizar_compra().ejecutar, orden_id, usuario, es_admin, pagos, token)
    except OrdenNoEncontrada:
        return ResultadoConsulta(no_encontrada=True)
    except Exception as exc:  # noqa: BLE001 - la base no responde: aviso, no error 500
        log.error("compra_no_disponible", orden_id=orden_id, error_type=type(exc).__name__)
        return ResultadoConsulta(no_disponible=True)
    return ResultadoConsulta(vista=vista)


def tickets_de(vista) -> list[TicketCompraVista]:
    return [
        TicketCompraVista(
            codigo=str(t.codigo),
            estado=t.estado,
            sector=t.sector_nombre,
            lugar=(f"Fila {t.fila}, asiento {t.numero}" if t.asiento_evento_id else "General"),
            precio=formatear_ars(t.precio_pagado),
        )
        for t in vista.tickets
    ]


def aplicar_estado(s, vista) -> None:
    """Lo que cambia al actualizar: estado, tickets y acceso al checkout vigente."""
    s.estado_orden = vista.orden.estado.value
    s.tickets = tickets_de(vista)
    s.checkout_url = str(getattr(vista.orden, "checkout_url", None) or "")
    # Sin una consulta exitosa a payments no se ofrece el link: puede estar vencido.
    s.puede_continuar_pago = bool(
        getattr(vista, "pago_consultado", False) and s.estado_orden == "PENDIENTE" and s.checkout_url
    )


class CompraState(rx.State):
    estado: str = "cargando"
    orden_id: int = 0
    reserva_id: int = 0
    evento_id: str = ""
    evento: str = ""
    estado_orden: str = ""
    monto: str = ""
    tickets: list[TicketCompraVista] = []
    checkout_url: str = ""
    puede_continuar_pago: bool = False
    es_invitado: bool = False
    email_comprador: str = ""  # para el aviso del código de compra (etapa2-sales-compra-confirmada)
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0

    @rx.event
    async def on_load(self):
        await _cargar_sesion_header(self)
        orden_id = compra_id_de_url(self.router.url)
        r = await consultar_compra(self.router.headers.cookie, str(self.router.url), orden_id)
        if r.redirect_to:
            return rx.redirect(r.redirect_to)
        if r.no_disponible:
            self.estado = "no_disponible"
            return None
        if r.no_encontrada:
            self.estado = "no_encontrada"
            return None
        vista = r.vista
        self.es_invitado = r.invitado
        self.email_comprador = (getattr(vista.orden, "email_comprador", None) or "") if r.invitado else ""
        self.orden_id = vista.orden.id or orden_id
        self.reserva_id = vista.reserva.id or 0
        self.evento_id = vista.orden.evento_id
        self.evento = vista.evento_nombre or f"Evento {vista.orden.evento_id}"
        self.monto = formatear_ars(vista.orden.monto_total.valor)
        aplicar_estado(self, vista)
        self.estado = "ok"
        if vista.orden.pendiente:
            return CompraState.consultar_periodicamente
        return None

    @rx.event
    async def actualizar(self):
        r = await consultar_compra(self.router.headers.cookie, str(self.router.url), self.orden_id)
        if r.redirect_to:
            return rx.redirect(r.redirect_to)
        if r.vista is not None:
            aplicar_estado(self, r.vista)
        return None  # sin respuesta: la página conserva lo que mostraba

    @rx.event(background=True)
    async def consultar_periodicamente(self):
        for _ in range(CONSULTAS_MAXIMAS):
            await asyncio.sleep(INTERVALO_CONSULTA_SEGUNDOS)
            async with self:
                if self.estado_orden != "PENDIENTE":
                    return None
                cookie, url, orden_id = self.router.headers.cookie, str(self.router.url), self.orden_id
            r = await consultar_compra(cookie, url, orden_id)
            if r.redirect_to:
                return rx.redirect(r.redirect_to)
            if r.vista is not None:
                async with self:
                    aplicar_estado(self, r.vista)
        return None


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
                rx.hstack(
                    rx.button("Actualizar", on_click=C.actualizar, size="2"),
                    rx.cond(
                        C.puede_continuar_pago,
                        rx.link("Continuar el pago", href=C.checkout_url, class_name="tk-link"),
                        rx.fragment(),
                    ),
                    spacing="4",
                    align="center",
                ),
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
                rx.cond(C.es_invitado, rx.fragment(), rx.link("Mis entradas", href="/mis-entradas")),
                class_name="tk-tarjeta",
                width="100%",
            ),
            rx.fragment(),
        ),
        rx.cond(
            pagada & C.es_invitado & (C.email_comprador != ""),
            aviso_codigo_de_compra(),
            rx.fragment(),
        ),
        rx.cond(vencida, rx.link("← Volver al evento", href="/eventos/" + C.evento_id), rx.fragment()),
        spacing="4",
        width="100%",
    )


def aviso_codigo_de_compra() -> rx.Component:
    """Solo para la compra pagada de un invitado (design D7 de etapa2-sales-compra-confirmada)."""
    return rx.callout(
        rx.vstack(
            rx.text(
                "Te mandamos a ",
                rx.text.strong(CompraState.email_comprador),
                " tu código de compra para volver a ver tus entradas desde cualquier dispositivo",
            ),
            rx.link("Ver mi compra", href="/mi-compra", class_name="tk-link"),
            spacing="1",
        ),
        icon="mail",
        color_scheme="green",
        width="100%",
    )


def compra_page() -> rx.Component:
    C = CompraState
    return rx.box(
        encabezado(C.con_sesion, C.roles, C.reservas_pendientes),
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
