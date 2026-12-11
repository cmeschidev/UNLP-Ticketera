"""Página `/entradas`: detalle de una entrada (change etapa1-sales-tickets, design D5).

El código del ticket nunca va en la URL: la entrada se elige en "Mis entradas" o en la compra con
`EntradaState.abrir(codigo)`, que guarda el código en el estado de la sesión (backend de Reflex) y
navega a `/entradas`. Abrir `/entradas` sin una entrada elegida vuelve a "Mis entradas". La entrada
de un comprador invitado se muestra con la cookie de su token, sin sesión y sin el link a "Mis
entradas" (etapa2-sales-checkout-invitado, design D9); si no, exige sesión. Una entrada ajena o
inexistente muestra "Entrada no encontrada" sin revelar si existe.
"""

import asyncio
import uuid

import reflex as rx

from sales import container as container_module
from sales.domain.errores import TicketNoEncontrado
from sales.presentation.invitado import token_de_cookies
from sales.presentation.pages.evento import _cargar_sesion_header, _fecha, _hora, encabezado, formatear_ars
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.entrada")

RUTA = "/entradas"
TEXTOS_ESTADO = {
    "VALIDO": ("Válida", "green"),
    "CANCELADO": ("Cancelada", "gray"),
    "DEVUELTO": ("Devuelta", "orange"),
}


def codigo_valido(codigo: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(codigo).strip())
    except (ValueError, AttributeError):
        return None


def mostrar(s, t) -> None:
    s.evento = t.evento_nombre
    s.evento_fecha = _fecha(t.evento_inicia_en)
    s.evento_fin = _hora(t.evento_finaliza_en) if t.evento_finaliza_en else ""
    s.sector = t.sector_nombre
    s.lugar = f"Fila {t.fila}, asiento {t.numero}" if t.asiento_evento_id else "General"
    s.estado_texto, s.estado_color = TEXTOS_ESTADO.get(t.estado, (t.estado, "gray"))
    s.precio = formatear_ars(t.precio_pagado)
    s.codigo_mostrado = str(t.codigo)
    s.orden_id = t.orden_id
    s.estado = "ok"


class EntradaState(rx.State):
    codigo: str = ""  # entrada elegida: vive en el estado de la sesión, nunca en la URL
    estado: str = "cargando"  # cargando | ok | no_encontrada | no_disponible
    evento: str = ""
    evento_fecha: str = ""
    evento_fin: str = ""
    sector: str = ""
    lugar: str = ""
    estado_texto: str = ""
    estado_color: str = "gray"
    precio: str = ""
    codigo_mostrado: str = ""
    orden_id: int = 0
    es_invitado: bool = False
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0

    @rx.event
    def abrir(self, codigo: str):
        """Elige una entrada y navega a su detalle, sin poner el código en la URL."""
        self.codigo = str(codigo)
        self.estado = "cargando"
        return rx.redirect(RUTA)

    @rx.event
    async def on_load(self):
        await _cargar_sesion_header(self)
        c = container_module.get_container()
        self.es_invitado = False
        token = token_de_cookies(self.router.headers.cookie)
        codigo = codigo_valido(self.codigo) if self.codigo else None
        if token and codigo is not None:
            try:
                t = await asyncio.to_thread(c.consultar_tickets().por_codigo, codigo, None, False, token)
            except TicketNoEncontrado:
                t = None  # no es del invitado: sigue con la sesión
            except Exception as exc:  # noqa: BLE001 - la base no responde (sin el código ni el token)
                log.error("entrada_no_disponible", error_type=type(exc).__name__)
                self.estado = "no_disponible"
                return None
            if t is not None:
                mostrar(self, t)
                self.es_invitado = True
                return None
        session = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), config=c.auth_config, validator=c.validator
        )
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        if session.unavailable:
            self.estado = "no_disponible"
            return None
        if not self.codigo:
            return rx.redirect("/mis-entradas")
        codigo = codigo_valido(self.codigo)
        if codigo is None:
            self.estado = "no_encontrada"
            return None
        try:
            usuario = uuid.UUID(session.principal.user_id)
        except (AttributeError, ValueError):
            usuario = None
        es_admin = session.principal.has_any_role(frozenset({"admin"}))
        try:
            t = await asyncio.to_thread(c.consultar_tickets().por_codigo, codigo, usuario, es_admin)
        except TicketNoEncontrado:
            self.estado = "no_encontrada"
            return None
        except Exception as exc:  # noqa: BLE001 - la base no responde: aviso, no error 500 (sin el código)
            log.error("entrada_no_disponible", error_type=type(exc).__name__)
            self.estado = "no_disponible"
            return None
        mostrar(self, t)
        return None


# --- componentes -------------------------------------------------------------------------------


def dato(etiqueta: str, valor) -> rx.Component:
    return rx.hstack(
        rx.text(etiqueta, color="var(--tk-color-texto-suave)", min_width="9em"),
        rx.text(valor),
        width="100%",
        wrap="wrap",
    )


def contenido() -> rx.Component:
    E = EntradaState
    return rx.vstack(
        rx.el.div(
            rx.hstack(
                rx.vstack(
                    rx.heading(E.evento, size="7"),
                    rx.text(E.evento_fecha, " h a ", E.evento_fin, " h", color="var(--tk-color-texto-suave)"),
                    spacing="1",
                ),
                rx.spacer(),
                rx.badge(E.estado_texto, color_scheme=E.estado_color, size="3", radius="full"),
                width="100%",
                align="start",
                wrap="wrap",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.el.div(
            rx.heading("Tu entrada", size="4"),
            dato("Sector", E.sector),
            dato("Lugar", E.lugar),
            dato("Precio pagado", E.precio),
            rx.hstack(
                rx.text("Código", color="var(--tk-color-texto-suave)", min_width="9em"),
                rx.code(E.codigo_mostrado),
                width="100%",
                wrap="wrap",
            ),
            rx.hstack(
                rx.link("Ver la compra →", href="/compra/" + E.orden_id.to_string()),
                rx.cond(E.es_invitado, rx.fragment(), rx.link("Mis entradas →", href="/mis-entradas")),
                spacing="5",
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        spacing="4",
        width="100%",
    )


def entrada_page() -> rx.Component:
    E = EntradaState
    return rx.box(
        encabezado(E.con_sesion, E.roles, E.reservas_pendientes),
        rx.center(
            rx.box(
                rx.match(
                    E.estado,
                    ("ok", contenido()),
                    (
                        "no_encontrada",
                        rx.el.div(
                            rx.heading("Entrada no encontrada", size="5"),
                            rx.link("Ir a Mis entradas", href="/mis-entradas"),
                            class_name="tk-tarjeta",
                        ),
                    ),
                    (
                        "no_disponible",
                        rx.callout(
                            "No se pudo consultar la entrada. Probá de nuevo en unos minutos.", color_scheme="orange"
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
