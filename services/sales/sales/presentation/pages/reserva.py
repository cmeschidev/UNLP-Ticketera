"""Página `/reservas/[reserva_id]`: detalle de la reserva con el tiempo restante (design D10).

La ven su dueño, por la sesión o por la cookie de su token de invitado, o un `admin`. Sin sesión y
sin ser el dueño, lleva al login; con sesión, una ajena, inexistente o con id no numérico muestra
"Reserva no encontrada" sin revelar si existe. Una reserva de invitado todavía no se puede pagar:
muestra un aviso en lugar de "Pagar" (etapa2-sales-reserva-invitado; el pago llega con el issue 04). El pago todavía no está disponible (llega con
el change de checkout). La cuenta regresiva se recalcula cada segundo en el servidor a partir de
`vence_en`, sin consultar la base; el estado real lo decide siempre el backend.
"""

import asyncio
import dataclasses
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

import reflex as rx

from sales import container as container_module
from sales.domain.errores import ErrorDeSales, ReservaNoEncontrada
from sales.domain.reservas import ClaveIdempotencia, Reserva
from sales.domain.valores import EstadoReserva
from sales.presentation.invitado import token_de_cookies
from sales.presentation.pages.evento import _cargar_sesion_header, _fecha, _hora, encabezado, formatear_ars
from sales.presentation.roles import puede_comprar
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.reserva")

AVISO_PAGO_INVITADO = "El pago sin cuenta todavía no está disponible."

TEXTOS_ESTADO = {
    EstadoReserva.PENDIENTE: ("Pendiente de pago", "orange"),
    EstadoReserva.PROCESANDO_PAGO: ("Procesando el pago", "blue"),
    EstadoReserva.CONFIRMADA: ("Confirmada", "green"),
    EstadoReserva.VENCIDA: ("Vencida", "red"),
    EstadoReserva.CANCELADA: ("Cancelada", "gray"),
}


@dataclasses.dataclass
class ItemVista:
    sector: str = ""
    lugar: str = ""
    precio: str = ""
    cantidad: int = 0
    subtotal: str = ""


def reserva_id_de_url(url: object) -> int | None:
    partes = [p for p in urlsplit(str(url)).path.split("/") if p]
    if len(partes) == 2 and partes[0] == "reservas" and partes[1].isdigit():
        valor = int(partes[1])
        return valor if 0 < valor <= 2**63 - 1 else None
    return None


def formatear_restante(vence_en: datetime, ahora: datetime) -> str:
    """`mm:ss` hasta `vence_en` (`00:00` si ya pasó)."""
    segundos = max(0, int((vence_en - ahora).total_seconds()))
    return f"{segundos // 60:02d}:{segundos % 60:02d}"


def items_vista(reserva: Reserva) -> list[ItemVista]:
    return [
        ItemVista(
            sector=i.sector_nombre,
            lugar=f"Fila {i.fila}, asiento {i.numero}" if i.asiento_evento_id else "General",
            precio=formatear_ars(i.precio_unitario.valor),
            cantidad=i.cantidad,
            subtotal=formatear_ars(i.subtotal),
        )
        for i in reserva.items
    ]


def mostrar(s, reserva: Reserva, estado: EstadoReserva, ahora: datetime, nombre_evento: str, fecha_evento: str) -> None:
    s.reserva_id = reserva.id
    s.evento_id = reserva.evento_id
    s.evento = nombre_evento
    s.evento_fecha = fecha_evento
    s.items = items_vista(reserva)
    s.total = formatear_ars(reserva.total)
    s.estado_reserva = estado.value
    s.estado_texto, s.estado_color = TEXTOS_ESTADO[estado]
    s.vence_hora = _hora(reserva.vence_en)
    s.vence_en_iso = reserva.vence_en.isoformat()
    s.restante = formatear_restante(reserva.vence_en, ahora)
    s.estado = "ok"


def marcar_vencida(s) -> None:
    s.estado_reserva = EstadoReserva.VENCIDA.value
    s.estado_texto, s.estado_color = TEXTOS_ESTADO[EstadoReserva.VENCIDA]
    s.restante = "00:00"


class ReservaState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_encontrada | no_disponible
    reserva_id: int = 0
    evento_id: str = ""
    evento: str = ""
    evento_fecha: str = ""
    items: list[ItemVista] = []
    total: str = ""
    estado_reserva: str = ""
    estado_texto: str = ""
    estado_color: str = "gray"
    vence_hora: str = ""
    vence_en_iso: str = ""
    restante: str = ""
    orden_id: int = 0
    checkout_url: str = ""
    clave_checkout: str = ""
    clave_checkout_reserva_id: int = 0  # la reserva de `clave_checkout`: el State sobrevive a la navegación
    enviando: bool = False
    pago_mensaje: str = ""
    es_de_invitado: bool = False
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0

    @rx.event
    async def on_load(self):
        await _cargar_sesion_header(self)
        c = container_module.get_container()
        session = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
        )
        # El dueño se resuelve con la sesión y con la cookie del invitado (design D7).
        token = token_de_cookies(self.router.headers.cookie)
        principal = session.principal
        if principal is None and not token:
            if session.redirect_to:
                return rx.redirect(session.redirect_to)
            self.estado = "no_disponible"
            return None
        reserva_id = reserva_id_de_url(self.router.url)
        if reserva_id is None:
            self.estado = "no_encontrada"
            return None
        usuario = None
        if principal is not None:
            try:
                usuario = uuid.UUID(principal.user_id)
            except ValueError:
                usuario = None
        es_admin = principal is not None and principal.has_any_role(frozenset({"admin"}))
        try:
            vista = await asyncio.to_thread(c.consultar_reserva().ejecutar, reserva_id, usuario, es_admin, token)
        except ReservaNoEncontrada:
            if principal is None and session.redirect_to:
                # Sin sesión y sin ser el dueño: puede ser la reserva de un usuario que perdió su sesión.
                return rx.redirect(session.redirect_to)
            self.estado = "no_encontrada"
            return None
        except Exception as exc:  # noqa: BLE001 - la base no responde: aviso, no error 500
            log.error("reserva_no_disponible", reserva_id=reserva_id, error_type=type(exc).__name__)
            self.estado = "no_disponible"
            return None
        nombre, fecha = await asyncio.to_thread(datos_del_evento, c, vista.reserva.evento_id)
        mostrar(self, vista.reserva, EstadoReserva(vista.estado_efectivo), datetime.now(UTC), nombre, fecha)
        self.orden_id = vista.orden_id or 0
        self.checkout_url = vista.checkout_url or ""
        self.es_de_invitado = vista.reserva.invitado_id is not None
        if self.estado_reserva == EstadoReserva.PENDIENTE.value:
            self.reservas_pendientes = max(self.reservas_pendientes, 1)
            return ReservaState.cuenta_regresiva
        return None

    @rx.event
    async def pagar(self):
        if self.enviando or getattr(self, "es_de_invitado", False):
            return None
        self.enviando = True
        self.pago_mensaje = ""
        if not self.clave_checkout or self.clave_checkout_reserva_id != self.reserva_id:
            # Una clave por reserva: reintentar el pago de la misma reserva la reutiliza (idempotente);
            # pagar otra reserva en la misma sesión usa una nueva (si no, 409 IDEMPOTENCY_KEY_REUSED).
            self.clave_checkout = str(uuid.uuid4())
            self.clave_checkout_reserva_id = self.reserva_id
        c = container_module.get_container()
        session = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
        )
        if session.redirect_to:
            self.enviando = False
            return rx.redirect(session.redirect_to)
        try:
            usuario = uuid.UUID(session.principal.user_id)
        except (AttributeError, ValueError):
            self.enviando = False
            return rx.redirect("/")
        if not puede_comprar(session.principal.roles):
            self.pago_mensaje = "Tu usuario no puede comprar entradas."
            self.enviando = False
            return None
        try:
            pagos = await c.pagos()
            r = await asyncio.to_thread(
                c.iniciar_checkout().ejecutar,
                usuario,
                self.reserva_id,
                ClaveIdempotencia(uuid.UUID(self.clave_checkout)),
                pagos,
            )
        except ErrorDeSales as exc:
            self.pago_mensaje = (
                "El servicio de pagos no está disponible, intentá de nuevo"
                if exc.code == "PAYMENTS_UNAVAILABLE"
                else str(exc)
            )
            self.enviando = False
            return None
        except Exception as exc:  # noqa: BLE001 - el checkout no se completa
            log.error("checkout_desde_pagina_fallido", reserva_id=self.reserva_id, error_type=type(exc).__name__)
            self.pago_mensaje = "El servicio de pagos no está disponible, intentá de nuevo"
            self.enviando = False
            return None
        self.orden_id = r.orden.id or 0
        self.checkout_url = r.orden.checkout_url or ""
        self.enviando = False
        if self.checkout_url:
            return rx.redirect(self.checkout_url)
        self.pago_mensaje = "El servicio de pagos no está disponible, intentá de nuevo"
        return None

    @rx.event(background=True)
    async def cuenta_regresiva(self):
        """Actualiza el tiempo restante cada segundo hasta `vence_en` (o hasta salir de la reserva)."""
        async with self:
            reserva_id, vence = self.reserva_id, datetime.fromisoformat(self.vence_en_iso)
        while True:
            await asyncio.sleep(1)
            async with self:
                if self.reserva_id != reserva_id or self.estado_reserva != EstadoReserva.PENDIENTE.value:
                    return
                ahora = datetime.now(UTC)
                if ahora >= vence:
                    marcar_vencida(self)
                    return
                self.restante = formatear_restante(vence, ahora)


def datos_del_evento(c, evento_id: str) -> tuple[str, str]:
    """Nombre y fecha del evento para el encabezado; si la base no responde, solo el id."""
    try:
        with c.lectura() as repo:
            inv = repo.obtener(evento_id)
    except Exception:  # noqa: BLE001
        inv = None
    if inv is None:
        return f"Evento {evento_id}", ""
    return inv.nombre, f"{_fecha(inv.inicia_en)} h"


# --- componentes -------------------------------------------------------------------------------


def fila_item(i: ItemVista) -> rx.Component:
    return rx.table.row(
        rx.table.cell(i.sector),
        rx.table.cell(i.lugar),
        rx.table.cell(i.precio, text_align="right"),
        rx.table.cell(i.cantidad, text_align="right"),
        rx.table.cell(i.subtotal, text_align="right"),
    )


def contenido() -> rx.Component:
    R = ReservaState
    pendiente = R.estado_reserva == EstadoReserva.PENDIENTE.value
    en_pago = R.estado_reserva == EstadoReserva.PROCESANDO_PAGO.value
    confirmada = R.estado_reserva == EstadoReserva.CONFIRMADA.value
    return rx.vstack(
        rx.el.div(
            rx.hstack(
                rx.vstack(
                    rx.heading("Tu reserva #", R.reserva_id, size="7"),
                    rx.text(R.evento, " · ", R.evento_fecha, color="var(--tk-color-texto-suave)"),
                    rx.cond(
                        pendiente,
                        rx.text("Vence a las ", R.vence_hora, " h", color="var(--tk-color-texto-suave)", size="2"),
                    ),
                    spacing="1",
                ),
                rx.spacer(),
                rx.vstack(
                    rx.badge(R.estado_texto, color_scheme=R.estado_color, size="3", radius="full"),
                    rx.cond(
                        pendiente,
                        rx.vstack(
                            rx.text(
                                R.restante, size="7", weight="bold", color="var(--tk-color-aviso)", aria_live="polite"
                            ),
                            rx.text("tiempo restante", size="1", color="var(--tk-color-texto-suave)"),
                            spacing="0",
                            align="end",
                        ),
                    ),
                    align="end",
                ),
                width="100%",
                align="start",
                wrap="wrap",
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
                        rx.table.column_header_cell("Precio", text_align="right"),
                        rx.table.column_header_cell("Cant.", text_align="right"),
                        rx.table.column_header_cell("Subtotal", text_align="right"),
                    )
                ),
                rx.table.body(rx.foreach(R.items, fila_item)),
                width="100%",
            ),
            rx.hstack(
                rx.text("Total", weight="bold", size="4"),
                rx.spacer(),
                rx.text(R.total, weight="bold", size="4"),
                width="100%",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.cond(
            pendiente,
            rx.el.div(
                rx.cond(
                    R.es_de_invitado,
                    rx.callout(AVISO_PAGO_INVITADO, icon="info", color_scheme="blue", role="status", width="100%"),
                    rx.hstack(
                        rx.button(
                            "Pagar",
                            on_click=R.pagar,
                            disabled=R.enviando,
                            loading=R.enviando,
                            size="3",
                        ),
                        rx.cond(
                            R.pago_mensaje != "",
                            rx.text(R.pago_mensaje, color="var(--tk-color-aviso)"),
                            rx.text("Ingresá al checkout seguro de pagos", color="var(--tk-color-texto-suave)"),
                        ),
                        align="center",
                        spacing="4",
                        wrap="wrap",
                    ),
                ),
                class_name="tk-tarjeta",
                width="100%",
            ),
            rx.cond(
                en_pago,
                rx.el.div(
                    rx.heading("Pago en curso", size="4"),
                    rx.cond(
                        R.checkout_url != "",
                        rx.link("Continuar el pago", href=R.checkout_url, is_external=True, size="3"),
                        rx.text("El checkout todavía no está disponible"),
                    ),
                    rx.cond(
                        R.orden_id > 0,
                        rx.link("Ver la compra", href="/compra/" + R.orden_id.to_string()),
                    ),
                    class_name="tk-tarjeta",
                    width="100%",
                ),
                rx.cond(
                    confirmada,
                    rx.el.div(
                        rx.heading("Compra confirmada", size="4"),
                        rx.cond(
                            R.orden_id > 0,
                            rx.link("Ver tickets", href="/compra/" + R.orden_id.to_string()),
                            rx.text("La compra fue confirmada"),
                        ),
                        class_name="tk-tarjeta",
                        width="100%",
                    ),
                    rx.callout(
                        rx.vstack(
                            rx.text("Esta reserva está ", R.estado_texto, "."),
                            rx.link("← Volver al evento", href="/eventos/" + R.evento_id),
                            spacing="1",
                        ),
                        color_scheme=R.estado_color,
                        width="100%",
                    ),
                ),
            ),
        ),
        spacing="4",
        width="100%",
    )


def reserva_page() -> rx.Component:
    R = ReservaState
    return rx.box(
        encabezado(R.con_sesion, R.roles, R.reservas_pendientes),
        rx.center(
            rx.box(
                rx.match(
                    R.estado,
                    ("ok", contenido()),
                    (
                        "no_encontrada",
                        rx.el.div(
                            rx.heading("Reserva no encontrada", size="5"),
                            rx.text("Revisá el enlace o iniciá sesión con el usuario que hizo la reserva."),
                            class_name="tk-tarjeta",
                        ),
                    ),
                    (
                        "no_disponible",
                        rx.callout(
                            "No se pudo consultar la reserva. Probá de nuevo en unos minutos.", color_scheme="orange"
                        ),
                    ),
                    rx.center(rx.spinner(size="3")),
                ),
                width="100%",
                max_width="48em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )
