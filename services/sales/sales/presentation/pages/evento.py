"""Página pública `/eventos/[evento_id]`: disponibilidad del evento por sector y plano de asientos.

Solo muestra la disponibilidad: la selección y la reserva llegan con el change de reservas. No exige
sesión (design D5). Llama al caso de uso `ConsultarDisponibilidad` en el mismo proceso.
"""

import asyncio
import dataclasses
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

import reflex as rx

from ticketera_logging import get_logger

from sales import container as container_module
from sales.application.inventario import ConsultarDisponibilidad, Disponibilidad
from sales.domain.errores import EventoNoEncontrado
from sales.domain.valores import EstadoAsiento, EstadoVenta, TipoSector

log = get_logger("sales.pages.evento")

# Argentina no tiene horario de verano: UTC-3 fijo (sin depender de tzdata en la imagen).
HORA_ARGENTINA = timezone(timedelta(hours=-3))

SIMBOLOS = {EstadoAsiento.DISPONIBLE: "○", EstadoAsiento.RESERVADO: "◐", EstadoAsiento.VENDIDO: "●"}
ETIQUETAS = {EstadoAsiento.DISPONIBLE: "Disponible", EstadoAsiento.RESERVADO: "Reservado", EstadoAsiento.VENDIDO: "Vendido"}
COLORES = {
    "DISPONIBLE": "var(--tk-color-exito)",
    "RESERVADO": "var(--tk-color-aviso)",
    "VENDIDO": "var(--tk-color-texto-suave)",
}


@dataclasses.dataclass
class AsientoVista:
    numero: int = 0
    estado: str = ""
    simbolo: str = ""
    etiqueta: str = ""


@dataclasses.dataclass
class FilaVista:
    fila: str = ""
    asientos: list[AsientoVista] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class SectorVista:
    nombre: str = ""
    tipo: str = ""
    precio: str = ""
    disponibles: str = ""
    porcentaje: int = 0
    numerado: bool = False
    filas: list[FilaVista] = dataclasses.field(default_factory=list)


def formatear_ars(monto: Decimal) -> str:
    """`15000` → `$ 15.000,00`."""
    texto = f"{Decimal(monto):,.2f}"
    return "$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _fecha(d: datetime) -> str:
    return d.astimezone(HORA_ARGENTINA).strftime("%d/%m/%Y, %H:%M")


def _hora(d: datetime) -> str:
    return d.astimezone(HORA_ARGENTINA).strftime("%H:%M")


def aviso_de_venta(d: Disponibilidad, ahora: datetime) -> tuple[str, str]:
    """Texto y color del estado de venta."""
    inv = d.inventario
    if inv.estado is EstadoVenta.CANCELADO:
        return "Evento cancelado", "red"
    if inv.estado is EstadoVenta.SUSPENDIDO:
        return "Evento suspendido", "orange"
    if inv.estado is EstadoVenta.PENDIENTE:
        return "Ventas no habilitadas", "gray"
    if d.a_la_venta:
        return "A la venta", "green"
    if ahora < inv.ventas.desde:
        return "Ventas no iniciadas", "gray"
    return "Ventas cerradas", "gray"


def sectores_vista(d: Disponibilidad) -> list[SectorVista]:
    vistas = []
    for s in d.inventario.sectores:
        filas: dict[str, list[AsientoVista]] = {}
        for a in s.asientos:
            filas.setdefault(a.fila, []).append(
                AsientoVista(
                    numero=a.numero,
                    estado=a.estado.value,
                    simbolo=SIMBOLOS[a.estado],
                    etiqueta=f"Fila {a.fila}, asiento {a.numero}: {ETIQUETAS[a.estado]}",
                )
            )
        vistas.append(
            SectorVista(
                nombre=s.nombre,
                tipo="Numerado" if s.tipo is TipoSector.NUMERADO else "General",
                precio=formatear_ars(s.precio.valor),
                disponibles=f"{s.disponibles} disponibles de {s.capacidad}",
                porcentaje=round(100 * s.disponibles / s.capacidad) if s.capacidad else 0,
                numerado=s.tipo is TipoSector.NUMERADO,
                filas=[FilaVista(fila=f, asientos=a) for f, a in filas.items()],
            )
        )
    return vistas


def evento_id_de_url(url: object) -> int | None:
    partes = [p for p in urlsplit(str(url)).path.split("/") if p]
    if len(partes) == 2 and partes[0] == "eventos" and partes[1].isdigit():
        valor = int(partes[1])
        return valor if 0 < valor <= 2**63 - 1 else None
    return None


class EventoDisponibilidadState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_encontrado | error
    nombre: str = ""
    fechas: str = ""
    ventana: str = ""
    aviso: str = ""
    aviso_color: str = "gray"
    sectores: list[SectorVista] = []

    @rx.event
    async def on_load(self):
        evento_id = evento_id_de_url(self.router.url)
        if evento_id is None:
            self.estado = "no_encontrado"
            return None
        caso = ConsultarDisponibilidad(container_module.get_container().lectura)
        try:
            d = await asyncio.to_thread(caso.ejecutar, evento_id)
        except EventoNoEncontrado:
            self.estado = "no_encontrado"
            return None
        except Exception as exc:  # noqa: BLE001 - la base no responde: aviso, no error 500
            log.error("disponibilidad_no_disponible", evento_id=evento_id, error_type=type(exc).__name__)
            self.estado = "error"
            return None
        inv = d.inventario
        self.nombre = inv.nombre
        self.fechas = f"{_fecha(inv.inicia_en)} a {_hora(inv.finaliza_en)} h"
        self.ventana = f"Venta: del {_fecha(inv.ventas.desde)} h al {_fecha(inv.ventas.hasta)} h"
        self.aviso, self.aviso_color = aviso_de_venta(d, caso.reloj.ahora())
        self.sectores = sectores_vista(d)
        self.estado = "ok"
        return None


def encabezado() -> rx.Component:
    return rx.el.header(
        rx.link(rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"), href="/"),
        class_name="tk-encabezado",
    )


def asiento(a: AsientoVista) -> rx.Component:
    color = rx.match(a.estado, *[(k, v) for k, v in COLORES.items()], "inherit")
    return rx.box(
        rx.text(a.simbolo, size="1", line_height="1", aria_hidden="true"),
        rx.text(a.numero, size="1", line_height="1"),
        title=a.etiqueta,
        aria_label=a.etiqueta,
        role="img",
        class_name="tk-asiento",
        border=rx.match(
            a.estado,
            ("DISPONIBLE", f"1px solid {COLORES['DISPONIBLE']}"),
            ("RESERVADO", f"1px solid {COLORES['RESERVADO']}"),
            "1px solid var(--tk-color-borde)",
        ),
        color=color,
        background=rx.cond(a.estado == "VENDIDO", "var(--tk-color-borde)", "transparent"),
        border_radius="6px",
        width="2.1em",
        height="2.4em",
        display="flex",
        flex_direction="column",
        align_items="center",
        justify_content="center",
        gap="2px",
    )


def fila(f: FilaVista) -> rx.Component:
    return rx.hstack(
        rx.text(f.fila, width="1.5em", color="var(--tk-color-texto-suave)", text_align="center"),
        rx.foreach(f.asientos, asiento),
        spacing="1",
        align="center",
    )


def leyenda() -> rx.Component:
    return rx.hstack(
        *[
            rx.hstack(rx.text(SIMBOLOS[e], color=COLORES[e.value], aria_hidden="true"), rx.text(ETIQUETAS[e], size="2"), spacing="1")
            for e in EstadoAsiento
        ],
        spacing="5",
        wrap="wrap",
    )


def sector(s: SectorVista) -> rx.Component:
    return rx.el.div(
        rx.vstack(
            rx.hstack(
                rx.hstack(rx.heading(s.nombre, size="4"), rx.badge(s.tipo, color_scheme="gray"), align="center", spacing="2"),
                rx.spacer(),
                rx.text(s.precio, weight="bold", size="4"),
                width="100%",
                align="center",
            ),
            rx.text(s.disponibles, color="var(--tk-color-texto-suave)", size="2"),
            rx.cond(
                s.numerado,
                rx.vstack(
                    rx.box(
                        rx.text("ESCENARIO", size="1", color="var(--tk-color-texto-suave)"),
                        background="var(--tk-color-borde)",
                        border_radius="4px",
                        padding="2px 0",
                        width="100%",
                        text_align="center",
                    ),
                    rx.box(
                        rx.vstack(rx.foreach(s.filas, fila), spacing="2", width="fit-content", margin="0 auto"),
                        overflow_x="auto",
                        width="100%",
                    ),
                    leyenda(),
                    spacing="3",
                    width="100%",
                    align="center",
                ),
                rx.progress(value=s.porcentaje, color_scheme="green", aria_label=s.disponibles),
            ),
            spacing="3",
            width="100%",
        ),
        class_name="tk-tarjeta",
        width="100%",
    )


def contenido() -> rx.Component:
    E = EventoDisponibilidadState
    return rx.vstack(
        rx.el.div(
            rx.hstack(
                rx.vstack(
                    rx.heading(E.nombre, size="7"),
                    rx.text(E.fechas, color="var(--tk-color-texto-suave)"),
                    rx.text(E.ventana, color="var(--tk-color-texto-suave)", size="2"),
                    spacing="1",
                ),
                rx.spacer(),
                rx.badge(E.aviso, color_scheme=E.aviso_color, size="3", radius="full"),
                width="100%",
                align="start",
                wrap="wrap",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.foreach(E.sectores, sector),
        spacing="4",
        width="100%",
    )


def evento_page() -> rx.Component:
    E = EventoDisponibilidadState
    return rx.box(
        encabezado(),
        rx.center(
            rx.box(
                rx.match(
                    E.estado,
                    ("ok", contenido()),
                    (
                        "no_encontrado",
                        rx.el.div(
                            rx.heading("Evento no encontrado", size="5"),
                            rx.text("Revisá el enlace: el evento no existe o todavía no está a la venta."),
                            class_name="tk-tarjeta",
                        ),
                    ),
                    (
                        "error",
                        rx.callout(
                            "No se pudo consultar la disponibilidad. Probá de nuevo en unos minutos.", color_scheme="orange"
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
