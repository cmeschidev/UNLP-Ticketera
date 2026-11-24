"""Página `/eventos/[evento_id]`: disponibilidad del evento, selección de lugares y reserva.

Ver la disponibilidad es público (design D5 de inventario). Seleccionar y reservar se ofrece solo
cuando el evento está a la venta; reservar exige una sesión con el rol `customer` (design D10 de
reservas). Llama a los casos de uso `ConsultarDisponibilidad` y `ReservarEntradas` en el mismo
proceso, sin HTTP.

La clave de idempotencia (K1) se genera en el primer "Reservar" de una selección y se reutiliza
mientras la selección no cambie: un doble clic o un reintento tras un error crea una sola reserva.
"""

import asyncio
import dataclasses
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

import reflex as rx

from sales import container as container_module
from sales.application.inventario import ConsultarDisponibilidad, Disponibilidad
from sales.domain.errores import (
    AsientosNoDisponibles,
    CupoInsuficiente,
    ErrorDeSales,
    EventoNoEncontrado,
    ReservaOcupada,
)
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado
from sales.domain.valores import EstadoAsiento, EstadoVenta, TipoSector, es_id_catalogo
from ticketera_auth import resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.evento")

# Argentina no tiene horario de verano: UTC-3 fijo (sin depender de tzdata en la imagen).
HORA_ARGENTINA = timezone(timedelta(hours=-3))

SIMBOLOS = {EstadoAsiento.DISPONIBLE: "○", EstadoAsiento.RESERVADO: "◐", EstadoAsiento.VENDIDO: "●"}
ETIQUETAS = {
    EstadoAsiento.DISPONIBLE: "Disponible",
    EstadoAsiento.RESERVADO: "Reservado",
    EstadoAsiento.VENDIDO: "Vendido",
}
COLORES = {
    "DISPONIBLE": "var(--tk-color-exito)",
    "RESERVADO": "var(--tk-color-aviso)",
    "VENDIDO": "var(--tk-color-texto-suave)",
}
SELECCIONADO = "var(--tk-color-acento, #4fa8dc)"

MENSAJE_REINTENTAR = "No pudimos completar la reserva. Intentá de nuevo: no se duplica."


@dataclasses.dataclass
class AsientoVista:
    asiento_id: str = ""
    numero: int = 0
    estado: str = ""
    simbolo: str = ""
    etiqueta: str = ""
    seleccionado: bool = False


@dataclasses.dataclass
class FilaVista:
    fila: str = ""
    asientos: list[AsientoVista] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class SectorVista:
    sector_id: str = ""
    nombre: str = ""
    tipo: str = ""
    precio: str = ""
    precio_valor: str = "0"
    disponibles: str = ""
    cupo: int = 0
    porcentaje: int = 0
    numerado: bool = False
    cantidad: int = 0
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
                    asiento_id=a.asiento_evento_id,
                    numero=a.numero,
                    estado=a.estado.value,
                    simbolo=SIMBOLOS[a.estado],
                    etiqueta=f"Fila {a.fila}, asiento {a.numero}: {ETIQUETAS[a.estado]}",
                )
            )
        vistas.append(
            SectorVista(
                sector_id=s.sector_evento_id,
                nombre=s.nombre,
                tipo="Numerado" if s.tipo is TipoSector.NUMERADO else "General",
                precio=formatear_ars(s.precio.valor),
                precio_valor=str(s.precio),
                disponibles=f"{s.disponibles} disponibles de {s.capacidad}",
                cupo=s.disponibles,
                porcentaje=round(100 * s.disponibles / s.capacidad) if s.capacidad else 0,
                numerado=s.tipo is TipoSector.NUMERADO,
                filas=[FilaVista(fila=f, asientos=a) for f, a in filas.items()],
            )
        )
    return vistas


def evento_id_de_url(url: object) -> str | None:
    """Id de catalog del segmento `/eventos/{id}`; `None` si no cumple el formato de catalog."""
    partes = [p for p in urlsplit(str(url)).path.split("/") if p]
    if len(partes) == 2 and partes[0] == "eventos" and es_id_catalogo(partes[1]):
        return partes[1]
    return None


# --- selección (funciones sobre el State, para poder probarlas sin Reflex) ------------------------


def _asientos(s) -> dict[int, tuple[SectorVista, FilaVista, AsientoVista]]:
    return {a.asiento_id: (sec, f, a) for sec in s.sectores for f in sec.filas for a in f.asientos}


def nombre_de_asiento(s, asiento_id: str) -> str:
    sec, f, a = _asientos(s).get(asiento_id, (None, None, None))
    return f"{sec.nombre} {f.fila}{a.numero}" if a else str(asiento_id)


def aplicar_seleccion(s) -> None:
    """Recalcula la vista (asientos seleccionados, cantidades) y el resumen con el total."""
    seleccion = set(s.seleccion)
    total, entradas, resumen, sectores = Decimal("0"), 0, [], []
    for sec in s.sectores:
        filas = [
            dataclasses.replace(
                f, asientos=[dataclasses.replace(a, seleccionado=a.asiento_id in seleccion) for a in f.asientos]
            )
            for f in sec.filas
        ]
        cantidad = 0 if sec.numerado else int(s.cantidades.get(str(sec.sector_id), 0))
        sectores.append(dataclasses.replace(sec, filas=filas, cantidad=cantidad))
        elegidos = [f"{f.fila}{a.numero}" for f in filas for a in f.asientos if a.seleccionado]
        n = len(elegidos) if sec.numerado else cantidad
        if n:
            subtotal = Decimal(sec.precio_valor) * n
            detalle = f" ({', '.join(elegidos)})" if sec.numerado else ""
            resumen.append(f"{n} × {sec.nombre}{detalle}: {formatear_ars(subtotal)}")
            total += subtotal
            entradas += n
    s.sectores = sectores
    s.resumen = resumen
    s.total_entradas = entradas
    s.total = formatear_ars(total)


def alternar_asiento(s, asiento_id: str) -> None:
    if not s.a_la_venta or s.enviando:
        return
    encontrado = _asientos(s).get(asiento_id)
    if encontrado is None or encontrado[2].estado != EstadoAsiento.DISPONIBLE.value:
        return
    if asiento_id in s.seleccion:
        s.seleccion = [a for a in s.seleccion if a != asiento_id]
    elif s.total_entradas >= s.max_entradas:
        s.mensaje = f"Podés reservar hasta {s.max_entradas} entradas por compra."
        return
    else:
        s.seleccion = [*s.seleccion, asiento_id]
    s.clave_intento = ""  # otra selección: otro intento lógico
    s.mensaje = ""
    aplicar_seleccion(s)


def cambiar_cantidad(s, sector_id: str, delta: int) -> None:
    if not s.a_la_venta or s.enviando:
        return
    sec = next((x for x in s.sectores if x.sector_id == sector_id and not x.numerado), None)
    if sec is None:
        return
    actual = int(s.cantidades.get(str(sector_id), 0))
    nueva = max(0, min(actual + delta, sec.cupo))
    if delta > 0 and s.total_entradas + (nueva - actual) > s.max_entradas:
        s.mensaje = f"Podés reservar hasta {s.max_entradas} entradas por compra."
        return
    if nueva == actual:
        return
    s.cantidades = {**s.cantidades, str(sector_id): nueva}
    s.clave_intento = ""
    s.mensaje = ""
    aplicar_seleccion(s)


def items_de(s) -> list[ItemSolicitado]:
    items = []
    for sec in s.sectores:
        if sec.numerado:
            items += [
                ItemSolicitado(sec.sector_id, asiento_evento_id=a) for a in s.seleccion if a in _ids_del_sector(sec)
            ]
        elif sec.cantidad:
            items.append(ItemSolicitado(sec.sector_id, cantidad=sec.cantidad))
    return items


def _ids_del_sector(sec: SectorVista) -> set[int]:
    return {a.asiento_id for f in sec.filas for a in f.asientos}


async def cargar_disponibilidad(s, evento_id: str, *, conservar: bool = False) -> None:
    """Carga la disponibilidad. Con `conservar`, mantiene la selección que sigue siendo válida."""
    c = container_module.get_container()
    caso = ConsultarDisponibilidad(c.lectura)
    try:
        d = await asyncio.to_thread(caso.ejecutar, evento_id)
    except EventoNoEncontrado:
        s.estado = "no_encontrado"
        return
    except Exception as exc:  # noqa: BLE001 - la base no responde: aviso, no error 500
        log.error("disponibilidad_no_disponible", evento_id=evento_id, error_type=type(exc).__name__)
        s.estado = "error"
        return
    inv = d.inventario
    s.evento_id = evento_id
    s.nombre = inv.nombre
    s.fechas = f"{_fecha(inv.inicia_en)} a {_hora(inv.finaliza_en)} h"
    s.ventana = f"Venta: del {_fecha(inv.ventas.desde)} h al {_fecha(inv.ventas.hasta)} h"
    s.aviso, s.aviso_color = aviso_de_venta(d, caso.reloj.ahora())
    s.a_la_venta = d.a_la_venta
    s.max_entradas = c.settings.reserva_max_entradas
    s.sectores = sectores_vista(d)
    if conservar and d.a_la_venta:
        libres = {a.asiento_id for sec in s.sectores for f in sec.filas for a in f.asientos if a.estado == "DISPONIBLE"}
        s.seleccion = [a for a in s.seleccion if a in libres]
        cupos = {str(sec.sector_id): sec.cupo for sec in s.sectores if not sec.numerado}
        s.cantidades = {k: min(v, cupos.get(k, 0)) for k, v in s.cantidades.items()}
    else:
        s.seleccion, s.cantidades, s.clave_intento = [], {}, ""
    aplicar_seleccion(s)
    s.estado = "ok"


async def _cargar_sesion_header(s) -> None:
    """Carga sesión y contadores para header. Falla en silencio."""
    import uuid as _uuid

    c = container_module.get_container()
    try:
        session = await resolve_page_session(
            s.router.headers.cookie, str(s.router.url), config=c.auth_config, validator=c.validator
        )
    except Exception:  # noqa: BLE001
        s.con_sesion, s.roles, s.reservas_pendientes, s.tiene_entradas = False, [], 0, False
        return
    s.con_sesion = session.principal is not None and not session.unavailable
    s.roles = sorted(session.principal.roles) if s.con_sesion else []
    s.reservas_pendientes = 0
    s.tiene_entradas = False
    if not s.con_sesion or "customer" not in s.roles:
        return
    try:
        uid = _uuid.UUID(session.principal.user_id)
    except (ValueError, AttributeError, TypeError):
        return
    try:
        vistas = await asyncio.to_thread(c.listar_reservas_del_usuario().ejecutar, uid)
        s.reservas_pendientes = sum(1 for v in vistas if v.estado_efectivo in {"PENDIENTE", "PROCESANDO_PAGO"})
    except Exception:  # noqa: BLE001
        pass
    try:
        tickets = await asyncio.to_thread(c.consultar_tickets().de_usuario, uid)
        s.tiene_entradas = len(tickets) > 0
    except Exception:  # noqa: BLE001
        pass


class EventoDisponibilidadState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_encontrado | error
    evento_id: str = ""
    nombre: str = ""
    fechas: str = ""
    ventana: str = ""
    aviso: str = ""
    aviso_color: str = "gray"
    a_la_venta: bool = False
    sectores: list[SectorVista] = []
    # Selección y reserva.
    max_entradas: int = 10
    seleccion: list[str] = []
    cantidades: dict[str, int] = {}
    resumen: list[str] = []
    total: str = ""
    total_entradas: int = 0
    clave_intento: str = ""
    enviando: bool = False
    mensaje: str = ""
    # Header global
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0
    tiene_entradas: bool = False
    siguiente: str = "/"

    @rx.event
    async def on_load(self):
        self.mensaje, self.enviando = "", False
        from urllib.parse import urlsplit

        _p = urlsplit(str(self.router.url))
        self.siguiente = (_p.path or "/") + (f"?{_p.query}" if _p.query else "")
        await _cargar_sesion_header(self)
        evento_id = evento_id_de_url(self.router.url)
        if evento_id is None:
            self.estado = "no_encontrado"
            return None
        await cargar_disponibilidad(self, evento_id)
        return None

    @rx.event
    def alternar_asiento(self, asiento_id: str):
        alternar_asiento(self, asiento_id)

    @rx.event
    def cambiar_cantidad(self, sector_id: str, delta: int):
        cambiar_cantidad(self, sector_id, delta)

    @rx.event
    async def reservar(self):
        async for evento in reservar(self):
            yield evento


async def reservar(s):
    """Crea la reserva de la selección. Generador: emite actualizaciones y, al terminar, la redirección."""
    if not s.a_la_venta or s.enviando or s.total_entradas == 0:
        return
    c = container_module.get_container()
    session = await resolve_page_session(
        s.router.headers.cookie, str(s.router.url), config=c.auth_config, validator=c.validator
    )
    if session.redirect_to:
        yield rx.redirect(session.redirect_to)  # login de identity; vuelve a esta página
        return
    if session.unavailable:
        s.mensaje = "No pudimos verificar tu sesión. Probá de nuevo en unos minutos."
        return
    if "customer" not in session.principal.roles:
        s.mensaje = "Tu usuario no puede comprar entradas."
        return
    try:
        usuario = uuid.UUID(session.principal.user_id)
    except ValueError:
        s.mensaje = "Tu usuario no puede comprar entradas."
        return
    if not s.clave_intento:
        s.clave_intento = str(uuid.uuid4())
    s.enviando, s.mensaje = True, ""
    yield
    try:
        r = await asyncio.to_thread(
            c.reservar().ejecutar, usuario, ClaveIdempotencia(uuid.UUID(s.clave_intento)), s.evento_id, items_de(s)
        )
    except AsientosNoDisponibles as exc:
        tomados = ", ".join(nombre_de_asiento(s, a) for a in exc.asientos)
        s.seleccion = [a for a in s.seleccion if a not in exc.asientos]
        s.mensaje = f"Ya no está disponible: {tomados}. Actualizamos el plano y mantuvimos el resto de tu selección."
        s.clave_intento = ""
        await cargar_disponibilidad(s, s.evento_id, conservar=True)
    except CupoInsuficiente:
        s.mensaje = "No queda cupo suficiente en el sector general elegido. Ajustamos la cantidad máxima."
        s.clave_intento = ""
        await cargar_disponibilidad(s, s.evento_id, conservar=True)
    except ReservaOcupada:
        s.mensaje = MENSAJE_REINTENTAR
    except ErrorDeSales as exc:
        s.mensaje = str(exc)[:1].upper() + str(exc)[1:] + "."
        s.clave_intento = ""
        await cargar_disponibilidad(s, s.evento_id, conservar=True)
    except Exception as exc:  # noqa: BLE001 - la base no responde: la selección y la K1 se conservan
        log.error("reserva_desde_pagina_fallida", evento_id=s.evento_id, error_type=type(exc).__name__)
        s.mensaje = MENSAJE_REINTENTAR
    else:
        s.enviando = False
        yield rx.redirect(f"/reservas/{r.reserva.id}")
        return
    finally:
        s.enviando = False


# --- componentes -------------------------------------------------------------------------------


def _catalogo_url() -> str:
    return container_module.get_container().settings.catalog_ui_url.rstrip("/")


def _identity_urls() -> tuple[str, str]:
    c = container_module.get_container().auth_config
    return c.identity_public_url.rstrip("/"), c.identity_ui_url.rstrip("/")


def boton_logout() -> rx.Component:
    api, ui = _identity_urls()
    from urllib.parse import quote

    return rx.el.form(
        rx.button("Cerrar sesión", type="submit", variant="outline", color_scheme="gray"),
        action=f"{api}/api/v1/auth/logout?next={quote(ui + '/login', safe='')}",
        method="post",
        on_submit=None,
    )


def encabezado(con_sesion=False, roles=None, reservas_pendientes=0, tiene_entradas=False, siguiente="/"):
    """Header global. Acepta Vars de Reflex o valores estáticos."""
    catalogo = _catalogo_url()
    _, ui = _identity_urls()
    roles = roles if roles is not None else []
    logo = rx.link(
        rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"), href=f"{catalogo}/events"
    )
    inicio = rx.link("Inicio", href=f"{catalogo}/events", class_name="tk-link")

    if (
        not isinstance(con_sesion, bool)
        or not isinstance(roles, list)
        or not isinstance(reservas_pendientes, int)
        or not isinstance(tiene_entradas, bool)
    ):
        es_customer = roles.contains("customer")
        login_href = (
            (ui + "/login?next=" + siguiente) if not isinstance(siguiente, str) else f"{ui}/login?next={siguiente}"
        )
        visitante = rx.hstack(
            inicio,
            rx.link("Iniciar sesión", href=login_href, class_name="tk-link"),
            rx.link("Registrarse", href=f"{ui}/registro", class_name="tk-link"),
            align="center",
            spacing="4",
            wrap="wrap",
        )
        sesion = rx.hstack(
            inicio,
            rx.cond(
                es_customer & (reservas_pendientes > 0),
                rx.link("Mis reservas", href="/mis-reservas", class_name="tk-link"),
            ),
            rx.cond(es_customer & tiene_entradas, rx.link("Mis entradas", href="/mis-entradas", class_name="tk-link")),
            rx.cond(es_customer, rx.link("Mi cuenta", href=f"{ui}/cuenta", class_name="tk-link")),
            boton_logout(),
            align="center",
            spacing="4",
            wrap="wrap",
        )
        return rx.el.header(logo, rx.cond(con_sesion, sesion, visitante), class_name="tk-encabezado")

    # Static
    if not con_sesion:
        visit = rx.hstack(
            inicio,
            rx.link("Iniciar sesión", href=f"{ui}/login?next={siguiente}", class_name="tk-link"),
            rx.link("Registrarse", href=f"{ui}/registro", class_name="tk-link"),
            align="center",
            spacing="4",
            wrap="wrap",
        )
        return rx.el.header(logo, visit, class_name="tk-encabezado")
    items = [inicio]
    if "customer" in roles and reservas_pendientes > 0:
        items.append(rx.link("Mis reservas", href="/mis-reservas", class_name="tk-link"))
    if "customer" in roles and tiene_entradas:
        items.append(rx.link("Mis entradas", href="/mis-entradas", class_name="tk-link"))
    if "customer" in roles:
        items.append(rx.link("Mi cuenta", href=f"{ui}/cuenta", class_name="tk-link"))
    items.append(boton_logout())
    return rx.el.header(logo, rx.hstack(*items, align="center", spacing="4", wrap="wrap"), class_name="tk-encabezado")


def asiento(a: AsientoVista) -> rx.Component:
    E = EventoDisponibilidadState
    color = rx.match(a.estado, *[(k, v) for k, v in COLORES.items()], "inherit")
    elegible = E.a_la_venta & (a.estado == "DISPONIBLE")
    return rx.box(
        rx.text(rx.cond(a.seleccionado, "✓", a.simbolo), size="1", line_height="1", aria_hidden="true"),
        rx.text(a.numero, size="1", line_height="1"),
        title=rx.cond(a.seleccionado, a.etiqueta + " (seleccionado)", a.etiqueta),
        aria_label=rx.cond(a.seleccionado, a.etiqueta + " (seleccionado)", a.etiqueta),
        aria_pressed=rx.cond(elegible, rx.cond(a.seleccionado, "true", "false"), None),
        role=rx.cond(elegible, "button", "img"),
        tab_index=rx.cond(elegible, 0, -1),
        on_click=E.alternar_asiento(a.asiento_id),
        cursor=rx.cond(elegible, "pointer", "default"),
        class_name="tk-asiento",
        border=rx.cond(
            a.seleccionado,
            f"1px solid {SELECCIONADO}",
            rx.match(
                a.estado,
                ("DISPONIBLE", f"1px solid {COLORES['DISPONIBLE']}"),
                ("RESERVADO", f"1px solid {COLORES['RESERVADO']}"),
                "1px solid var(--tk-color-borde)",
            ),
        ),
        color=rx.cond(a.seleccionado, "var(--tk-color-fondo, #0d1117)", color),
        background=rx.cond(
            a.seleccionado, SELECCIONADO, rx.cond(a.estado == "VENDIDO", "var(--tk-color-borde)", "transparent")
        ),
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
    E = EventoDisponibilidadState
    return rx.hstack(
        *[
            rx.hstack(
                rx.text(SIMBOLOS[e], color=COLORES[e.value], aria_hidden="true"),
                rx.text(ETIQUETAS[e], size="2"),
                spacing="1",
            )
            for e in EstadoAsiento
        ],
        rx.cond(
            E.a_la_venta,
            rx.hstack(
                rx.text("✓", color=SELECCIONADO, aria_hidden="true"), rx.text("Seleccionado", size="2"), spacing="1"
            ),
        ),
        spacing="5",
        wrap="wrap",
    )


def control_cantidad(s: SectorVista) -> rx.Component:
    E = EventoDisponibilidadState
    return rx.hstack(
        rx.text("Cantidad", size="2", color="var(--tk-color-texto-suave)"),
        rx.icon_button(
            rx.icon("minus"),
            on_click=E.cambiar_cantidad(s.sector_id, -1),
            variant="outline",
            aria_label="Una entrada menos de " + s.nombre,
            disabled=s.cantidad == 0,
        ),
        rx.text(s.cantidad, weight="bold", min_width="1.5em", text_align="center", aria_live="polite"),
        rx.icon_button(
            rx.icon("plus"),
            on_click=E.cambiar_cantidad(s.sector_id, 1),
            variant="outline",
            aria_label="Una entrada más de " + s.nombre,
            disabled=(s.cantidad >= s.cupo) | (E.total_entradas >= E.max_entradas),
        ),
        align="center",
        spacing="2",
    )


def sector(s: SectorVista) -> rx.Component:
    E = EventoDisponibilidadState
    return rx.el.div(
        rx.vstack(
            rx.hstack(
                rx.hstack(
                    rx.heading(s.nombre, size="4"), rx.badge(s.tipo, color_scheme="gray"), align="center", spacing="2"
                ),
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
                rx.hstack(
                    rx.progress(value=s.porcentaje, color_scheme="green", aria_label=s.disponibles, max_width="16em"),
                    rx.spacer(),
                    rx.cond(E.a_la_venta, control_cantidad(s)),
                    width="100%",
                    align="center",
                    wrap="wrap",
                ),
            ),
            spacing="3",
            width="100%",
        ),
        class_name="tk-tarjeta",
        width="100%",
    )


def resumen() -> rx.Component:
    E = EventoDisponibilidadState
    return rx.el.div(
        rx.vstack(
            rx.heading("Tu selección", size="4"),
            rx.cond(
                E.total_entradas > 0,
                rx.vstack(rx.foreach(E.resumen, lambda linea: rx.text(linea, size="2")), spacing="1"),
                rx.text(
                    "Elegí asientos disponibles o una cantidad de entradas generales.",
                    size="2",
                    color="var(--tk-color-texto-suave)",
                ),
            ),
            rx.hstack(
                rx.text(
                    "Total: ", E.total, " · ", E.total_entradas, " de ", E.max_entradas, " entradas", weight="bold"
                ),
                rx.spacer(),
                rx.button(
                    "Reservar",
                    on_click=E.reservar,
                    loading=E.enviando,
                    disabled=(E.total_entradas == 0) | E.enviando,
                    size="3",
                ),
                width="100%",
                align="center",
                wrap="wrap",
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
        rx.cond(E.a_la_venta, resumen()),
        rx.cond(E.mensaje != "", rx.callout(E.mensaje, color_scheme="red", role="alert", width="100%")),
        spacing="4",
        width="100%",
    )


def evento_page() -> rx.Component:
    E = EventoDisponibilidadState
    return rx.box(
        encabezado(E.con_sesion, E.roles, E.reservas_pendientes, E.tiene_entradas, E.siguiente),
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
                            "No se pudo consultar la disponibilidad. Probá de nuevo en unos minutos.",
                            color_scheme="orange",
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
