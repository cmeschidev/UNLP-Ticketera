"""Página `/mi-compra`: "Ver mi compra" de un comprador invitado (etapa2-sales-compra-confirmada, D6).

No exige sesión ni la cookie de invitado: la compra se busca con el código de compra del mail y el
email del comprador. El link del mail trae `?orden=<id>&codigo=<código>`: `on_load` consulta enseguida,
guarda el resultado en el estado de la sesión (backend de Reflex) y redirige a `/mi-compra`, así el
código no queda en la URL ni en el historial.
"""

import asyncio
from urllib.parse import parse_qs, urlsplit

import reflex as rx

from sales import container as container_module
from sales.domain.errores import CompraNoEncontrada, DemasiadosIntentos
from sales.presentation.pages.compra import TicketCompraVista, tickets_de
from sales.presentation.pages.evento import _cargar_sesion_header, _ip, encabezado, formatear_ars
from ticketera_logging import get_logger

log = get_logger("sales.pages.mi_compra")

RUTA = "/mi-compra"
MENSAJE_NO_ENCONTRADA = "No encontramos una compra con esos datos"
MENSAJE_LIMITE = "Demasiados intentos, probá de nuevo en unos minutos"
MENSAJE_NO_DISPONIBLE = "No pudimos consultar la compra. Probá de nuevo en unos minutos."


def parametros_del_link(url: object) -> tuple[int | None, str]:
    """`orden` y `codigo` del link del mail; un `orden` que no es un id válido cuenta como ausente."""
    query = parse_qs(urlsplit(str(url)).query)
    orden, codigo = (query.get("orden") or [""])[0].strip(), (query.get("codigo") or [""])[0].strip()
    if not orden.isdigit() or not 0 < int(orden) <= 2**63 - 1:
        return None, codigo
    return int(orden), codigo


async def consultar(s, codigo: str, *, email: str | None = None, orden_id: int | None = None) -> None:
    """Consulta la compra y deja en el estado el resultado o el mensaje. Nunca registra el código."""
    c = container_module.get_container()
    try:
        compra = await asyncio.to_thread(
            c.consultar_compra_por_codigo().ejecutar, codigo, email=email, orden_id=orden_id, ip=_ip(s)
        )
    except CompraNoEncontrada:
        s.mensaje = MENSAJE_NO_ENCONTRADA
        return
    except DemasiadosIntentos:
        s.mensaje = MENSAJE_LIMITE
        return
    except Exception as exc:  # noqa: BLE001 - Redis o la base no responden: aviso, no error 500
        log.error("mi_compra_no_disponible", error_type=type(exc).__name__)
        s.mensaje = MENSAJE_NO_DISPONIBLE
        return
    s.mensaje = ""
    s.codigo = ""
    s.orden_id = compra.orden.id
    s.evento = compra.evento_nombre or f"Evento {compra.orden.evento_id}"
    s.estado_orden = compra.orden.estado.value
    s.monto = formatear_ars(compra.orden.monto_total.valor)
    s.tickets = tickets_de(compra)
    s.estado = "ok"


class MiCompraState(rx.State):
    estado: str = "formulario"  # formulario | ok
    email: str = ""
    codigo: str = ""
    mensaje: str = ""
    enviando: bool = False
    orden_id: int = 0
    evento: str = ""
    estado_orden: str = ""
    monto: str = ""
    tickets: list[TicketCompraVista] = []
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0

    @rx.event
    async def on_load(self):
        await _cargar_sesion_header(self)
        orden_id, codigo = parametros_del_link(self.router.url)
        if orden_id is None or not codigo:
            return None  # sin link: el formulario, o la compra que ya se consultó
        self.estado = "formulario"
        await consultar(self, codigo, orden_id=orden_id)
        return rx.redirect(RUTA, replace=True)

    @rx.event
    def set_email(self, valor: str):
        self.email = valor

    @rx.event
    def set_codigo(self, valor: str):
        self.codigo = valor

    @rx.event
    async def ver(self):
        email, codigo = self.email.strip(), self.codigo.strip()
        if not email or not codigo:
            self.mensaje = "Completá tu email y el código de compra"
            return
        self.enviando = True
        try:
            await consultar(self, codigo, email=email)
        finally:
            self.enviando = False

    @rx.event
    def otra(self):
        self.estado = "formulario"
        self.mensaje = ""
        self.tickets = []


def fila(t: TicketCompraVista) -> rx.Component:
    return rx.table.row(rx.table.cell(t.sector), rx.table.cell(t.lugar), rx.table.cell(t.codigo))


def formulario() -> rx.Component:
    M = MiCompraState
    return rx.el.div(
        rx.heading("Ver mi compra", size="6"),
        rx.text(
            "Escribí el email con el que compraste y el código de compra que te mandamos por mail.",
            color="var(--tk-color-texto-suave)",
        ),
        rx.el.form(
            rx.vstack(
                rx.input(
                    placeholder="Email",
                    type="email",
                    value=M.email,
                    on_change=M.set_email,
                    auto_complete="email",
                    width="100%",
                ),
                rx.input(
                    placeholder="Código de compra (XXXX-XXXX-XX)",
                    value=M.codigo,
                    on_change=M.set_codigo,
                    auto_complete="off",
                    max_length=14,
                    width="100%",
                ),
                rx.cond(M.mensaje != "", rx.callout(M.mensaje, color_scheme="red", size="1"), rx.fragment()),
                rx.button("Ver mi compra", type="submit", loading=M.enviando),
                spacing="3",
                width="100%",
            ),
            on_submit=lambda _: M.ver(),
            reset_on_submit=False,
        ),
        class_name="tk-tarjeta",
        width="100%",
    )


def compra() -> rx.Component:
    M = MiCompraState
    return rx.vstack(
        rx.el.div(
            rx.heading("Compra #", M.orden_id, size="7"),
            rx.text(M.evento, color="var(--tk-color-texto-suave)"),
            rx.hstack(
                rx.badge(
                    rx.cond(M.estado_orden == "PAGADA", "Compra confirmada", M.estado_orden), color_scheme="green"
                ),
                rx.text("Total ", M.monto, weight="bold"),
                justify="between",
                width="100%",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.el.div(
            rx.heading("Entradas", size="4"),
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        rx.table.column_header_cell("Sector"),
                        rx.table.column_header_cell("Lugar"),
                        rx.table.column_header_cell("Código"),
                    )
                ),
                rx.table.body(rx.foreach(M.tickets, fila)),
                width="100%",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.button("Consultar otra compra", on_click=M.otra, variant="soft"),
        spacing="4",
        width="100%",
    )


def mi_compra_page() -> rx.Component:
    M = MiCompraState
    return rx.box(
        encabezado(M.con_sesion, M.roles, M.reservas_pendientes),
        rx.center(
            rx.box(
                rx.cond(M.estado == "ok", compra(), formulario()),
                width="100%",
                max_width="48em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )
