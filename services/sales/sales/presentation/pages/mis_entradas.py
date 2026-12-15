"""Página `/mis-entradas`: tickets del cliente agrupados por evento (etapa2-sales-mis-entradas-visual).

Arriba va el próximo evento destacado, con su imagen horizontal, la cuenta regresiva y sus entradas
desplegadas; debajo, los demás próximos por fecha y, al final, los pasados atenuados. Las imágenes
son las rutas que sales guardó al sincronizar, servidas por la interfaz de catalog; sin imagen, o si
no carga, se ve la inicial del evento. El banner y el talón compacto están en `componentes_evento`,
compartidos con `/compra`.
"""

import asyncio
import dataclasses
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

import reflex as rx

from sales import container as container_module
from sales.domain.puertos import TicketVista
from sales.presentation.pages.componentes_evento import (
    TicketEntradaVista,
    banner_evento,
    fila_ticket,
    formatear_fecha,
    imagen_evento,
    inicial,
    plural,
    ticket_entrada_vista,
    ubicacion,
    url_de_imagen,
)
from sales.presentation.pages.entrada import EntradaState
from sales.presentation.pages.evento import HORA_ARGENTINA, _cargar_sesion_header, encabezado
from sales.presentation.roles import puede_comprar
from ticketera_auth import resolve_page_session


@dataclasses.dataclass
class EventoEntradasVista:
    evento_id: str = ""
    nombre: str = ""
    fecha: str = ""  # "Sáb 21/12/2026 · 20:00 h"
    lugar: str = ""
    imagen: str = ""  # URL absoluta en catalog, o "" si el evento no tiene
    inicial: str = ""
    cuenta: str = ""  # "Hoy", "Mañana", "Faltan N días", "En curso" o "Finalizado"
    resumen: str = ""  # "2 entradas · Campo"
    tickets: list[TicketEntradaVista] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class MisEntradasVista:
    destacado: list[EventoEntradasVista]  # cero o uno
    proximos: list[EventoEntradasVista]
    pasados: list[EventoEntradasVista]
    resumen: str


def cuenta_regresiva(inicia_en: datetime, ahora: datetime) -> str:
    """Días de calendario en hora de Argentina hasta el inicio; "En curso" si ya empezó otro día."""
    dias = (inicia_en.astimezone(HORA_ARGENTINA).date() - ahora.astimezone(HORA_ARGENTINA).date()).days
    if dias < 0:
        return "En curso"
    if dias == 0:
        return "Hoy"
    if dias == 1:
        return "Mañana"
    return f"Faltan {dias} días"


def _resumen_de_tickets(tickets: list[TicketVista]) -> str:
    cantidad = plural(len(tickets), "entrada", "entradas")
    if len(tickets) == 1:
        t = tickets[0]
        return (
            f"{cantidad} · {t.sector_nombre} · {ubicacion(t)}"
            if t.asiento_evento_id
            else f"{cantidad} · {t.sector_nombre}"
        )
    sectores = list(dict.fromkeys(t.sector_nombre for t in tickets))
    return f"{cantidad} · {', '.join(sectores)}"


def _fin(t: TicketVista) -> datetime:
    return t.evento_finaliza_en or t.evento_inicia_en


def armar_mis_entradas(tickets: Iterable[TicketVista], ahora: datetime, catalog_ui_url: str) -> MisEntradasVista:
    """Agrupa por evento y ordena: el próximo destacado, los demás próximos por inicio y los pasados
    (ya terminados) del más reciente al más antiguo."""
    por_evento: dict[str, list[TicketVista]] = {}
    for t in tickets:
        por_evento.setdefault(t.evento_id, []).append(t)

    def vista(grupo: list[TicketVista], pasado: bool, imagen: str | None) -> EventoEntradasVista:
        t = grupo[0]
        nombre = t.evento_nombre
        return EventoEntradasVista(
            evento_id=t.evento_id,
            nombre=nombre,
            fecha=formatear_fecha(t.evento_inicia_en),
            lugar=t.evento_lugar or "",
            imagen=url_de_imagen(imagen, catalog_ui_url),
            inicial=inicial(nombre),
            cuenta="Finalizado" if pasado else cuenta_regresiva(t.evento_inicia_en, ahora),
            resumen=_resumen_de_tickets(grupo),
            tickets=[ticket_entrada_vista(x) for x in grupo],
        )

    grupos = list(por_evento.values())
    proximos = sorted((g for g in grupos if _fin(g[0]) > ahora), key=lambda g: g[0].evento_inicia_en)
    pasados = sorted((g for g in grupos if _fin(g[0]) <= ahora), key=lambda g: g[0].evento_inicia_en, reverse=True)
    total = sum(len(g) for g in grupos)
    return MisEntradasVista(
        destacado=[vista(g, False, g[0].evento_imagen_hero) for g in proximos[:1]],
        proximos=[vista(g, False, g[0].evento_imagen_tile) for g in proximos[1:]],
        pasados=[vista(g, True, g[0].evento_imagen_tile) for g in pasados],
        resumen=f"{plural(total, 'entrada', 'entradas')} en {plural(len(grupos), 'evento', 'eventos')}",
    )


class MisEntradasState(rx.State):
    estado: str = "cargando"
    destacado: list[EventoEntradasVista] = []
    proximos: list[EventoEntradasVista] = []
    pasados: list[EventoEntradasVista] = []
    resumen: str = ""
    abiertos: list[str] = []  # eventos de la lista con las entradas desplegadas
    ver_pasados: bool = False
    catalogo_url: str = "http://localhost:3002/events"  # se completa con CATALOG_UI_URL al cargar
    puede_comprar: bool = False  # solo quien puede comprar ve el link al catálogo (no un admin)
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0

    @rx.var
    def tiene_entradas(self) -> bool:
        return bool(self.destacado or self.proximos or self.pasados)

    @rx.event
    def alternar(self, evento_id: str):
        if evento_id in self.abiertos:
            self.abiertos = [e for e in self.abiertos if e != evento_id]
        else:
            self.abiertos = [*self.abiertos, evento_id]

    @rx.event
    def alternar_pasados(self):
        self.ver_pasados = not self.ver_pasados

    @rx.event
    async def on_load(self):
        c = container_module.get_container()
        self.catalogo_url = f"{c.settings.catalog_ui_url}/events"
        await _cargar_sesion_header(self)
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
        self.puede_comprar = puede_comprar(session.principal.roles)
        tickets = await asyncio.to_thread(c.consultar_tickets().de_usuario, usuario)
        vista = armar_mis_entradas(tickets, datetime.now(UTC), c.settings.catalog_ui_url)
        self.destacado, self.proximos, self.pasados = vista.destacado, vista.proximos, vista.pasados
        self.resumen = vista.resumen
        self.abiertos = []
        self.ver_pasados = False
        self.estado = "ok"
        return None


def ticket_mis_entradas(t: TicketEntradaVista) -> rx.Component:
    """Talón completo, como en `/entradas`: va en el evento destacado."""
    return rx.el.li(
        rx.el.div(class_name="tk-entrada__muesca tk-entrada__muesca--izq"),
        rx.el.div(class_name="tk-entrada__muesca tk-entrada__muesca--der"),
        rx.el.div(
            rx.el.span("ENTRADA", class_name="tk-entrada__etiqueta"),
            rx.badge(t.estado, color_scheme=t.estado_color, variant="soft", size="1"),
            class_name="tk-entrada__encabezado",
        ),
        rx.el.div(
            rx.text(t.sector, weight="medium"),
            rx.text(t.ubicacion, color="var(--tk-color-texto-suave)", size="2"),
            rx.text(t.precio, size="2"),
            rx.code(t.codigo, class_name="tk-me-codigo"),
            rx.button("Ver la entrada", on_click=EntradaState.abrir(t.codigo), variant="soft", size="1"),
            class_name="tk-entrada__cuerpo",
        ),
        class_name="tk-entrada",
    )


def destacado(e: EventoEntradasVista) -> rx.Component:
    """Banner bajo con el título sobre la foto (un degradado oscuro abajo) y, debajo, las entradas."""
    return rx.el.section(
        banner_evento(
            e.inicial,
            e.imagen,
            rx.el.span("PRÓXIMO · ", e.cuenta, class_name="tk-me-chip"),
            e.nombre,
            e.fecha,
            e.lugar,
        ),
        rx.el.div(
            rx.el.span("TUS ", e.resumen, class_name="tk-me-rotulo"),
            rx.el.ul(rx.foreach(e.tickets, ticket_mis_entradas), class_name="tk-me-talones"),
            class_name="tk-me-destacado__cuerpo",
        ),
        class_name="tk-tarjeta tk-me-destacado",
        aria_label="Próximo evento",
    )


def _tarjeta(e: EventoEntradasVista, pasado: bool) -> rx.Component:
    abierto = MisEntradasState.abiertos.contains(e.evento_id)
    return rx.el.article(
        rx.el.div(
            imagen_evento(e.inicial, e.imagen, "tk-me-imagen--tile"),
            rx.el.div(
                rx.heading(e.nombre, size="4"),
                rx.text(e.fecha, rx.cond(e.lugar != "", rx.fragment("  ·  ", e.lugar)), class_name="tk-me-dato"),
                rx.text(e.resumen, size="2"),
                class_name="tk-me-tarjeta__datos",
            ),
            rx.el.div(
                rx.badge(e.cuenta, variant="soft", color_scheme="gray" if pasado else "blue"),
                rx.button(
                    rx.cond(abierto, "Ocultar entradas ▴", "Ver entradas ▾"),
                    on_click=MisEntradasState.alternar(e.evento_id),
                    variant="ghost",
                    size="1",
                    aria_expanded=rx.cond(abierto, "true", "false"),
                ),
                class_name="tk-me-tarjeta__acciones",
            ),
            class_name="tk-me-tarjeta__fila",
        ),
        rx.cond(abierto, rx.el.ul(rx.foreach(e.tickets, fila_ticket), class_name="tk-me-talones")),
        class_name="tk-tarjeta tk-me-tarjeta" + (" tk-me-tarjeta--pasado" if pasado else ""),
    )


# Una función por lista: `rx.foreach` pasa el índice como segundo argumento si la función lo acepta.
def tarjeta_proxima(e: EventoEntradasVista) -> rx.Component:
    return _tarjeta(e, pasado=False)


def tarjeta_pasada(e: EventoEntradasVista) -> rx.Component:
    return _tarjeta(e, pasado=True)


def lista_de_entradas() -> rx.Component:
    M = MisEntradasState
    return rx.vstack(
        rx.el.div(
            rx.heading("Mis entradas", size="7"),
            rx.text(M.resumen, color="var(--tk-color-texto-suave)"),
        ),
        rx.foreach(M.destacado, destacado),
        rx.cond(
            M.proximos.length() > 0,
            rx.el.section(
                rx.el.div(
                    rx.heading("Próximos", size="5"),
                    rx.text("ordenados por fecha", size="2", color="var(--tk-color-texto-suave)"),
                    class_name="tk-me-seccion__titulo",
                ),
                rx.foreach(M.proximos, tarjeta_proxima),
                class_name="tk-me-seccion",
            ),
        ),
        rx.cond(
            M.pasados.length() > 0,
            rx.el.section(
                rx.el.div(
                    rx.heading("Pasados ", rx.el.span("(", M.pasados.length(), ")"), size="5"),
                    rx.button(
                        rx.cond(M.ver_pasados, "Ocultar ▴", "Ver ▾"),
                        on_click=MisEntradasState.alternar_pasados,
                        variant="ghost",
                        size="1",
                        aria_expanded=rx.cond(M.ver_pasados, "true", "false"),
                    ),
                    class_name="tk-me-seccion__titulo",
                ),
                rx.cond(M.ver_pasados, rx.foreach(M.pasados, tarjeta_pasada)),
                class_name="tk-me-seccion",
            ),
        ),
        width="100%",
        spacing="5",
    )


def mis_entradas_page() -> rx.Component:
    M = MisEntradasState
    return rx.box(
        encabezado(M.con_sesion, M.roles, M.reservas_pendientes),
        rx.center(
            rx.box(
                rx.match(
                    M.estado,
                    (
                        "ok",
                        rx.cond(
                            M.tiene_entradas,
                            lista_de_entradas(),
                            rx.el.div(
                                rx.heading("Todavía no tenés entradas", size="5"),
                                rx.cond(M.puede_comprar, rx.link("Ver el catálogo de eventos", href=M.catalogo_url)),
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
