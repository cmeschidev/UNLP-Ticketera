"""Piezas compartidas por `/mis-entradas`, `/compra` y `/entradas` (etapa2-sales-compra-visual y
etapa2-sales-entrada-visual): el banner del evento con su imagen o su inicial, el talón compacto de una
entrada y los formatos de fecha y estado.

Las imágenes son rutas relativas a los assets de catalog, servidas por su interfaz; sin imagen, o si no
carga, se ve la inicial del evento.
"""

import dataclasses
from datetime import datetime

import reflex as rx

from sales.domain.puertos import TicketVista
from sales.presentation.pages.evento import HORA_ARGENTINA, formatear_ars

DIAS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
# Estado de un ticket: texto y color de la etiqueta del talón, y clase del chip del banner.
TEXTOS_ESTADO = {
    "VALIDO": ("Válida", "green"),
    "CANCELADO": ("Cancelada", "gray"),
    "DEVUELTO": ("Devuelta", "orange"),
}
CHIPS_ESTADO = {
    "VALIDO": "tk-me-chip tk-me-chip--exito",
    "CANCELADO": "tk-me-chip tk-me-chip--neutro",
    "DEVUELTO": "tk-me-chip tk-me-chip--aviso",
}


@dataclasses.dataclass
class TicketEntradaVista:
    codigo: str = ""
    estado: str = ""  # texto para mostrar: "Válida", "Cancelada" o "Devuelta", como en `/entradas`
    estado_color: str = "gray"
    sector: str = ""
    ubicacion: str = ""  # "Fila A · Asiento 3" o "General"
    precio: str = ""
    evento_id: str = ""


def plural(n: int, singular: str, plural_: str) -> str:
    return f"{n} {singular if n == 1 else plural_}"


def formatear_fecha(d: datetime) -> str:
    local = d.astimezone(HORA_ARGENTINA)
    return f"{DIAS[local.weekday()]} {local:%d/%m/%Y · %H:%M} h"


def url_de_imagen(ruta: str | None, catalog_ui_url: str) -> str:
    return f"{catalog_ui_url.rstrip('/')}/{ruta}" if ruta else ""


def inicial(nombre: str) -> str:
    return nombre.strip()[:1].upper()


def ubicacion(t: TicketVista) -> str:
    return f"Fila {t.fila} · Asiento {t.numero}" if t.asiento_evento_id else "General"


def ticket_entrada_vista(t: TicketVista) -> TicketEntradaVista:
    texto, color = TEXTOS_ESTADO.get(t.estado, (t.estado, "gray"))
    return TicketEntradaVista(
        codigo=str(t.codigo),
        estado=texto,
        estado_color=color,
        sector=t.sector_nombre,
        ubicacion=ubicacion(t),
        precio=formatear_ars(t.precio_pagado),
        evento_id=str(getattr(t, "evento_id", "") or ""),
    )


def imagen_evento(inicial_: rx.Var | str, imagen: rx.Var | str, clase: str, *contenido: rx.Component) -> rx.Component:
    """La inicial debajo y la imagen encima: si no hay imagen o no carga, queda la inicial.
    `contenido` va por encima de la imagen (el título de un banner)."""
    return rx.el.div(
        rx.el.span(inicial_, class_name="tk-me-imagen__inicial", aria_hidden="true"),
        rx.cond(
            imagen != "",
            rx.el.div(class_name="tk-me-imagen__foto", style={"background_image": f"url('{imagen}')"}),
        ),
        *contenido,
        class_name=f"tk-me-imagen {clase}",
    )


def banner_evento(inicial_, imagen, chip: rx.Component, nombre, fecha, lugar) -> rx.Component:
    """Franja baja con la foto del evento y, encima, el chip, el nombre, la fecha y el lugar."""
    return imagen_evento(
        inicial_,
        imagen,
        "tk-me-imagen--banner",
        rx.el.div(
            chip,
            rx.heading(nombre, size="6"),
            rx.text(fecha, rx.cond(lugar != "", rx.fragment("  ·  ", lugar)), class_name="tk-me-dato"),
            class_name="tk-me-banner__texto",
        ),
    )


def fila_ticket(t: TicketEntradaVista) -> rx.Component:
    """Talón compacto en una fila, con las muescas del boleto."""
    from sales.presentation.pages.entrada import EntradaState  # entrada.py importa este módulo

    return rx.el.li(
        rx.el.div(class_name="tk-entrada__muesca tk-entrada__muesca--izq"),
        rx.el.div(class_name="tk-entrada__muesca tk-entrada__muesca--der"),
        rx.el.span("ENTRADA", class_name="tk-entrada__etiqueta"),
        rx.el.div(
            rx.text(t.sector, " · ", t.ubicacion, " · ", t.precio, size="2", weight="medium"),
            rx.code(t.codigo, class_name="tk-me-codigo", size="1"),
            class_name="tk-me-fila__datos",
        ),
        rx.badge(t.estado, color_scheme=t.estado_color, variant="soft", size="1"),
        rx.button("Ver la entrada", on_click=EntradaState.abrir(t.codigo), variant="soft", size="1"),
        class_name="tk-entrada tk-entrada--fila",
    )
