"""Página `/mis-reservas`: reservas pendientes del cliente."

Las filas se leen de la base al cargar la página (con la cookie de sesión), nunca del estado de
Reflex ni de `localStorage`. El `vence_en` original no se reescribe: la cuenta regresiva solo muestra
el tiempo restante y deja de ofrecer acciones en cuanto pasa el vencimiento.
"""

import asyncio
import dataclasses
import uuid
from datetime import UTC, datetime

import reflex as rx

from sales import container as container_module
from sales.domain.valores import EstadoReserva
from sales.presentation.pages.evento import _cargar_sesion_header, encabezado
from sales.presentation.pages.reserva import TEXTOS_ESTADO, datos_del_evento, formatear_restante
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.mis_reservas")


@dataclasses.dataclass
class ReservaVista:
    reserva_id: int = 0
    evento_id: str = ""
    nombre_evento: str = ""
    fecha_evento: str = ""
    estado: str = ""
    estado_texto: str = ""
    estado_color: str = "gray"
    vence_en_iso: str = ""
    restante: str = ""
    total: str = ""
    resumen: str = ""
    orden_id: int = 0
    checkout_url: str = ""
    vigente: bool = False


def _resumen(items) -> str:
    return " · ".join(
        f"{i.sector_nombre} x{i.cantidad} (${float(i.precio_unitario.valor):.2f} c/u)"
        if i.asiento_evento_id is None
        else f"{i.sector_nombre} {i.fila}-{i.numero} (${float(i.precio_unitario.valor):.2f})"
        for i in items
    )


def actualizar_restantes(filas: list[ReservaVista], ahora: datetime) -> int:
    """Recalcula cada fila desde su propio `vence_en_iso`. Devuelve cuántas siguen vigentes.

    Cada reserva conserva su vencimiento original: el contador solo muestra el tiempo restante y,
    cuando llega a cero, marca la fila vencida sin consultar la base ni renovar el TTL.
    """
    activas = 0
    for fila in filas:
        if not fila.vigente:
            continue
        vence = datetime.fromisoformat(fila.vence_en_iso)
        if ahora >= vence:
            fila.vigente = False
            fila.estado = EstadoReserva.VENCIDA.value
            fila.estado_texto, fila.estado_color = TEXTOS_ESTADO[EstadoReserva.VENCIDA]
            fila.restante = "00:00"
        else:
            fila.restante = formatear_restante(vence, ahora)
            activas += 1
    return activas


class MisReservasState(rx.State):
    estado: str = "cargando"  # cargando | ok | vacio | no_disponible
    filas: list[ReservaVista] = []
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0
    tiene_entradas: bool = False
    siguiente: str = "/mis-reservas"

    @rx.event
    async def on_load(self):
        """Reconstruye las reservas desde sales con el `usuario_id` de la sesión."""
        self.siguiente = "/mis-reservas"
        c = container_module.get_container()
        session = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
        )
        self.con_sesion = session.principal is not None and not session.unavailable
        self.roles = sorted(session.principal.roles) if self.con_sesion else []
        self.reservas_pendientes = 0
        self.tiene_entradas = False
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
            self.estado = "no_disponible"
            return None
        try:
            vistas = await asyncio.to_thread(c.listar_reservas_del_usuario().ejecutar, usuario)
        except Exception as exc:  # noqa: BLE001 - la base no responde: aviso, no error 500
            log.error("mis_reservas_no_disponible", error_type=type(exc).__name__)
            self.estado = "no_disponible"
            return None

        ahora = datetime.now(UTC)
        filas: list[ReservaVista] = []
        for vista in vistas:
            estado = EstadoReserva(vista.estado_efectivo)
            texto, color = TEXTOS_ESTADO[estado]
            nombre, fecha = await asyncio.to_thread(datos_del_evento, c, vista.reserva.evento_id)
            filas.append(
                ReservaVista(
                    reserva_id=vista.reserva.id,
                    evento_id=vista.reserva.evento_id,
                    nombre_evento=nombre,
                    fecha_evento=fecha,
                    estado=estado.value,
                    estado_texto=texto,
                    estado_color=color,
                    vence_en_iso=vista.reserva.vence_en.isoformat(),
                    restante=formatear_restante(vista.reserva.vence_en, ahora),
                    total=f"{vista.reserva.total:.2f}",
                    resumen=_resumen(vista.reserva.items),
                    orden_id=vista.orden_id or 0,
                    checkout_url=vista.checkout_url or "",
                    vigente=estado in (EstadoReserva.PENDIENTE, EstadoReserva.PROCESANDO_PAGO),
                )
            )
        self.filas = filas
        self.reservas_pendientes = sum(1 for f in filas if f.vigente)
        self.estado = "vacio" if not filas else "ok"
        if any(f.vigente for f in filas):
            return MisReservasState.cuenta_regresiva
        return None

    @rx.event(background=True)
    async def cuenta_regresiva(self):
        """Actualiza `mm:ss` cada segundo en memoria. No consulta la base ni renueva el TTL."""
        while True:
            await asyncio.sleep(1)
            ahora = datetime.now(UTC)
            async with self:
                activas = actualizar_restantes(self.filas, ahora)
                self.filas = list(self.filas)
                self.reservas_pendientes = activas
            if activas == 0:
                return


# --- componentes -------------------------------------------------------------------------------


def acciones(f) -> rx.Component:
    """Sin orden → continuar la reserva; con checkout → continuar el pago. Vencida → solo el evento."""
    return rx.cond(
        f.vigente,
        rx.cond(
            f.orden_id > 0,
            rx.cond(
                f.checkout_url != "",
                rx.link("Continuar el pago →", href="/compra/" + f.orden_id.to_string()),
            ),
            rx.link("Continuar compra →", href="/reservas/" + f.reserva_id.to_string()),
        ),
        rx.text("Ya no podés pagar esta reserva.", color="var(--tk-color-texto-suave)", size="2"),
    )


def fila_reserva(f) -> rx.Component:
    return rx.el.li(
        rx.hstack(
            rx.vstack(
                rx.heading(f.nombre_evento, size="4"),
                rx.text(f.fecha_evento, color="var(--tk-color-texto-suave)", size="2"),
                rx.text(f.resumen, size="2"),
                spacing="1",
            ),
            rx.spacer(),
            rx.vstack(
                rx.badge(f.estado_texto, color_scheme=f.estado_color, radius="full"),
                rx.cond(f.vigente, rx.text("Vence en ", f.restante, size="2"), rx.text("Vencida", size="2")),
                spacing="1",
                align="end",
            ),
            width="100%",
            wrap="wrap",
        ),
        rx.hstack(
            rx.text("Total: $ ", f.total, weight="bold"),
            acciones(f),
            rx.link("Ver el evento →", href="/eventos/" + f.evento_id),
            justify="between",
            width="100%",
            wrap="wrap",
        ),
        class_name="tk-tarjeta",
        width="100%",
    )


def contenido() -> rx.Component:
    return rx.vstack(
        rx.heading("Mis reservas", size="6"),
        rx.text("Reservas pendientes recuperadas desde tu cuenta.", color="var(--tk-color-texto-suave)"),
        rx.el.ul(rx.foreach(MisReservasState.filas, fila_reserva), width="100%", style={"list_style": "none"}),
        spacing="4",
        width="100%",
    )


def mis_reservas_page() -> rx.Component:
    M = MisReservasState
    return rx.box(
        encabezado(M.con_sesion, M.roles, M.reservas_pendientes, M.tiene_entradas, M.siguiente),
        rx.center(
            rx.box(
                rx.match(
                    M.estado,
                    ("ok", contenido()),
                    (
                        "vacio",
                        rx.el.div(
                            rx.heading("No tenés reservas pendientes", size="5"),
                            rx.text("Cuando reserves entradas, vas a verlas acá mientras estén vigentes.", size="2"),
                            class_name="tk-tarjeta",
                        ),
                    ),
                    ("no_disponible", rx.callout("No se pudieron consultar tus reservas.", color_scheme="orange")),
                    rx.center(rx.spinner(size="3")),
                ),
                width="100%",
                max_width="48em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )
