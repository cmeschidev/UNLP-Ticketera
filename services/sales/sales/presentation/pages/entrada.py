"""Página `/entradas`: detalle de una entrada (change etapa1-sales-tickets, design D5).

El código del ticket nunca va en la URL: la entrada se elige en "Mis entradas" o en la compra con
`EntradaState.abrir(codigo)`, que guarda el código en el estado de la sesión (backend de Reflex) y
navega a `/entradas`. Abrir `/entradas` sin una entrada elegida vuelve a "Mis entradas". La entrada
de un comprador invitado se muestra con la cookie de su token, sin sesión y sin el link a "Mis
entradas" (etapa2-sales-checkout-invitado, design D9); si no, exige sesión. Una entrada ajena o
inexistente muestra "Entrada no encontrada" sin revelar si existe.

Diseño (etapa2-sales-entrada-visual, mockup `docs/mockups/sales/entrada.svg`): el banner del evento
de `/mis-entradas` con un chip por estado, la entrada como un ticket con línea de corte y el código
con "Copiar". Una entrada cancelada o devuelta se muestra apagada, con el código tachado.
"""

import asyncio
import uuid

import reflex as rx

from sales import container as container_module
from sales.domain.errores import TicketNoEncontrado
from sales.presentation.invitado import token_de_cookies
from sales.presentation.pages.componentes_evento import (
    CHIPS_ESTADO,
    TEXTOS_ESTADO,
    banner_evento,
    formatear_fecha,
    inicial,
    ubicacion,
    url_de_imagen,
)
from sales.presentation.pages.evento import _cargar_sesion_header, encabezado, formatear_ars
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.entrada")

RUTA = "/entradas"
SEGUNDOS_COPIADO = 2
__all__ = ["TEXTOS_ESTADO", "EntradaState", "entrada_page"]


def codigo_valido(codigo: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(codigo).strip())
    except (ValueError, AttributeError):
        return None


def partes_del_codigo(codigo: str) -> tuple[str, str]:
    """El código en dos partes por el guion del medio ("234cb2ff-3929-4927-", "a44c-07510f3bc7f1"),
    para que en celular se parta ahí y no en cualquier carácter."""
    grupos = codigo.split("-")
    if len(grupos) != 5:
        return codigo, ""
    return "-".join(grupos[:3]) + "-", "-".join(grupos[3:])


def mostrar(s, t, catalog_ui_url: str) -> None:
    s.evento = t.evento_nombre
    s.evento_inicial = inicial(t.evento_nombre)
    s.evento_fecha = formatear_fecha(t.evento_inicia_en)
    s.evento_lugar = t.evento_lugar or ""
    s.evento_imagen = url_de_imagen(t.evento_imagen_hero, catalog_ui_url)
    s.sector = t.sector_nombre
    s.ubicacion = ubicacion(t)
    s.estado_texto = TEXTOS_ESTADO.get(t.estado, (t.estado, "gray"))[0]
    s.chip_clase = CHIPS_ESTADO.get(t.estado, "tk-me-chip tk-me-chip--neutro")
    s.vigente = t.estado == "VALIDO"
    s.precio = formatear_ars(t.precio_pagado)
    s.codigo_mostrado = str(t.codigo)
    s.codigo_inicio, s.codigo_fin = partes_del_codigo(s.codigo_mostrado)
    s.orden_id = t.orden_id
    s.copiado = False
    s.estado = "ok"


class EntradaState(rx.State):
    codigo: str = ""  # entrada elegida: vive en el estado de la sesión, nunca en la URL
    estado: str = "cargando"  # cargando | ok | no_encontrada | no_disponible
    evento: str = ""
    evento_inicial: str = ""
    evento_fecha: str = ""
    evento_lugar: str = ""
    evento_imagen: str = ""
    sector: str = ""
    ubicacion: str = ""
    estado_texto: str = ""
    chip_clase: str = "tk-me-chip"
    vigente: bool = True
    precio: str = ""
    codigo_mostrado: str = ""
    codigo_inicio: str = ""
    codigo_fin: str = ""
    orden_id: int = 0
    copiado: bool = False
    copias: int = 0  # cuántas veces se copió: la espera de "Copiado" se reinicia con cada copia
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
    def copiar(self):
        """Copia el código en el navegador y muestra "Copiado" unos segundos."""
        self.copiado = True
        self.copias += 1
        return [rx.set_clipboard(self.codigo_mostrado), EntradaState.volver_a_copiar(self.copias)]

    @rx.event(background=True)
    async def volver_a_copiar(self, copia: int):
        await asyncio.sleep(SEGUNDOS_COPIADO)
        async with self:
            if self.copias == copia:  # si se copió de nuevo, espera la última copia
                self.copiado = False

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
                mostrar(self, t, c.settings.catalog_ui_url)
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
        mostrar(self, t, c.settings.catalog_ui_url)
        return None


# --- componentes -------------------------------------------------------------------------------


def chip_entrada() -> rx.Component:
    E = EntradaState
    return rx.el.span(rx.cond(E.vigente, rx.icon("check", size=14)), E.estado_texto, class_name=E.chip_clase)


def dato(etiqueta: str, valor) -> rx.Component:
    return rx.el.div(
        rx.el.span(etiqueta, class_name="tk-ticket__etiqueta"),
        rx.el.span(valor, class_name="tk-ticket__valor"),
        class_name="tk-ticket__dato",
    )


def ticket_vigente() -> rx.Component:
    """El ticket grande: datos arriba de la línea de corte y el código con "Copiar" abajo."""
    E = EntradaState
    return rx.el.div(
        rx.el.div(
            dato("Sector", E.sector),
            dato("Ubicación", E.ubicacion),
            dato("Precio pagado", E.precio),
            class_name="tk-ticket__datos",
        ),
        rx.el.div(class_name="tk-ticket__corte", aria_hidden="true"),
        rx.el.div(
            rx.el.span("Código de la entrada", class_name="tk-ticket__etiqueta tk-ticket__etiqueta--codigo"),
            rx.el.div(
                rx.el.code(
                    rx.el.span(E.codigo_inicio),
                    rx.el.span(E.codigo_fin),
                    class_name="tk-ticket__codigo",
                    aria_label=E.codigo_mostrado,
                ),
                rx.button(
                    rx.cond(E.copiado, rx.icon("check", size=16), rx.icon("copy", size=16)),
                    rx.cond(E.copiado, "Copiado", "Copiar"),
                    on_click=EntradaState.copiar,
                    variant="soft",
                    size="3",
                    class_name="tk-ticket__copiar",
                ),
                class_name="tk-ticket__fila-codigo",
            ),
            class_name="tk-ticket__pie",
        ),
        class_name="tk-ticket",
    )


def ticket_anulado() -> rx.Component:
    """Entrada cancelada o devuelta: el ticket compacto, apagado y con el código tachado."""
    E = EntradaState
    return rx.el.div(
        rx.el.div(
            rx.el.div(class_name="tk-entrada__muesca tk-entrada__muesca--izq"),
            rx.el.div(class_name="tk-entrada__muesca tk-entrada__muesca--der"),
            rx.text(E.sector, " · ", E.ubicacion, " · ", E.precio, size="2", weight="medium"),
            rx.el.del_(E.codigo_mostrado, class_name="tk-me-codigo tk-ticket__codigo-anulado"),
            class_name="tk-entrada tk-ticket--anulado",
        ),
        rx.text("Esta entrada ya no es válida para ingresar."),
        class_name="tk-cp-bloque",
    )


def contenido() -> rx.Component:
    E = EntradaState
    return rx.el.section(
        rx.el.div(
            banner_evento(E.evento_inicial, E.evento_imagen, chip_entrada(), E.evento, E.evento_fecha, E.evento_lugar),
            class_name=rx.cond(E.vigente, "", "tk-entrada-banner--anulado"),
        ),
        rx.el.div(
            rx.cond(E.vigente, ticket_vigente(), ticket_anulado()),
            rx.el.div(
                rx.link(
                    rx.button("Ver la compra", size="3"),
                    href="/compra/" + E.orden_id.to_string(),
                    class_name="tk-cp-boton",
                ),
                rx.cond(
                    E.es_invitado,
                    rx.fragment(),
                    rx.link("Ver mis entradas", href="/mis-entradas", class_name="tk-link"),
                ),
                rx.text("Compra #", E.orden_id, size="2", class_name="tk-ticket__compra"),
                class_name="tk-cp-acciones",
            ),
            class_name="tk-me-destacado__cuerpo",
        ),
        class_name="tk-tarjeta tk-me-destacado tk-cp",
        aria_label="Tu entrada",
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
