"""Página `/reservas/[reserva_id]`: detalle de la reserva con el tiempo restante (design D10).

La ven su dueño, por la sesión o por la cookie de su token de invitado, o un `admin`. Sin sesión y
sin ser el dueño, lleva al login; con sesión, una ajena, inexistente o con id no numérico muestra
"Reserva no encontrada" sin revelar si existe. Una reserva de invitado `PENDIENTE` se paga en tres
pasos (etapa2-sales-checkout-invitado, design D9): los datos del comprador, el código que llega a su
email y "Pagar". La cuenta regresiva se recalcula cada segundo en el servidor a partir de `vence_en`,
sin consultar la base; el estado real lo decide siempre el backend.
"""

import asyncio
import contextlib
import dataclasses
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

import reflex as rx

from sales import container as container_module
from sales.application.compras import QuienPaga
from sales.domain.comprador import DatosDeComprador, VerificacionComprador
from sales.domain.errores import (
    CodigoInvalido,
    CodigoVencido,
    CompradorNoVerificado,
    ErrorDeSales,
    IntentosAgotados,
    NotificacionesNoDisponibles,
    ReenvioDemasiadoPronto,
    ReservaNoEncontrada,
)
from sales.domain.reservas import ClaveIdempotencia, Reserva
from sales.domain.valores import EstadoReserva
from sales.presentation.invitado import token_de_cookies
from sales.presentation.pages.evento import _cargar_sesion_header, _fecha, _hora, encabezado, formatear_ars
from sales.presentation.roles import ROLES_QUE_NO_COMPRAN, puede_comprar
from ticketera_auth import extract_token, resolve_page_session
from ticketera_logging import get_logger

log = get_logger("sales.pages.reserva")

MENSAJE_EMAILS_DISTINTOS = "Los emails no coinciden"
MENSAJE_SIN_ENVIO = "No pudimos enviar el código, probá de nuevo"
MENSAJE_CODIGO_VENCIDO = "El código venció, pedí otro"
MENSAJE_INTENTOS_AGOTADOS = "Se agotaron los intentos, pedí otro código"
MENSAJE_NO_COMPRA = "Tu usuario no puede comprar entradas."
MENSAJE_PAGOS = "El servicio de pagos no está disponible, intentá de nuevo"


def mensaje_codigo_invalido(intentos_restantes: int) -> str:
    if intentos_restantes == 1:
        return "El código no es correcto. Te queda 1 intento."
    return f"El código no es correcto. Te quedan {intentos_restantes} intentos."


def mensaje_espera(segundos: int) -> str:
    return f"Esperá {segundos} segundos para pedir otro código"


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


def paso_del_comprador(v: VerificacionComprador | None) -> str:
    """El paso del invitado según lo guardado: sin datos, el formulario; verificado, "Pagar"."""
    if v is None:
        return "datos"
    return "pagar" if v.verificada else "codigo"


def mostrar_comprador(s, v: VerificacionComprador | None, ahora: datetime) -> None:
    s.paso_invitado = paso_del_comprador(v)
    if v is not None:
        s.comprador_nombre = v.datos.nombre
        s.comprador_apellido = v.datos.apellido
        s.comprador_email = v.datos.email
        s.comprador_telefono = v.datos.telefono or ""
        desde = None if v.verificada else v.reenvio_desde
        s.reenvio_desde_iso = desde.isoformat() if desde else ""
        s.reenvio_segundos = max(0, int((desde - ahora).total_seconds()) + 1) if desde and desde > ahora else 0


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
    # Comprador invitado (etapa2-sales-checkout-invitado, design D9): datos → codigo → pagar.
    paso_invitado: str = ""
    comprador_nombre: str = ""
    comprador_apellido: str = ""
    comprador_email: str = ""
    comprador_telefono: str = ""
    comprador_mensaje: str = ""
    codigo_mensaje: str = ""
    codigo_aviso: str = ""
    reenvio_desde_iso: str = ""
    reenvio_segundos: int = 0
    verificacion_email: bool = True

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
        self.paso_invitado = ""
        self.verificacion_email = c.settings.verificacion_email
        if self.es_de_invitado and self.estado_reserva == EstadoReserva.PENDIENTE.value:
            try:
                v = await asyncio.to_thread(c.consultar_comprador().ejecutar, reserva_id, token)
            except Exception as exc:  # noqa: BLE001 - sin los datos guardados, arranca por el formulario
                log.error("comprador_no_disponible", reserva_id=reserva_id, error_type=type(exc).__name__)
                v = None
            mostrar_comprador(self, v, datetime.now(UTC))
        if self.estado_reserva == EstadoReserva.PENDIENTE.value:
            self.reservas_pendientes = max(self.reservas_pendientes, 1)
            return ReservaState.cuenta_regresiva
        return None

    @rx.event
    async def pagar(self):
        if self.enviando:
            return None
        if getattr(self, "es_de_invitado", False):
            return await _pagar_como_invitado(self)
        self.enviando = True
        self.pago_mensaje = ""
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
            self.pago_mensaje = MENSAJE_NO_COMPRA
            self.enviando = False
            return None
        return await _iniciar_checkout(self, c, usuario)

    # --- comprador invitado ----------------------------------------------------------------------

    @rx.event
    async def guardar_comprador(self, form: dict):
        if self.enviando:
            return None
        self.comprador_mensaje = ""
        nombre, apellido = str(form.get("nombre", "")), str(form.get("apellido", ""))
        email, repetido = str(form.get("email", "")).strip(), str(form.get("email_repetido", "")).strip()
        telefono = str(form.get("telefono", "")).strip() or None
        self.comprador_nombre, self.comprador_apellido = nombre, apellido
        self.comprador_email, self.comprador_telefono = email, telefono or ""
        if email.lower() != repetido.lower():
            self.comprador_mensaje = MENSAJE_EMAILS_DISTINTOS
            return None
        try:
            datos = DatosDeComprador.crear(nombre, apellido, email, telefono)
        except ValueError as exc:
            self.comprador_mensaje = str(exc)
            return None
        self.enviando = True
        c = container_module.get_container()
        token = token_de_cookies(self.router.headers.cookie)
        try:
            notificador = await c.notificador()
            v = await asyncio.to_thread(c.guardar_comprador().ejecutar, self.reserva_id, token, datos, notificador)
        except ErrorDeSales as exc:
            self.comprador_mensaje = _mensaje_de(exc)
            self.enviando = False
            return None
        except Exception as exc:  # noqa: BLE001
            log.error("comprador_desde_pagina_fallido", reserva_id=self.reserva_id, error_type=type(exc).__name__)
            self.comprador_mensaje = MENSAJE_SIN_ENVIO
            self.enviando = False
            return None
        self.enviando = False
        self.codigo_mensaje = ""
        self.codigo_aviso = "" if v.verificada else f"Te mandamos un código a {v.datos.email}"
        mostrar_comprador(self, v, datetime.now(UTC))
        return None

    @rx.event
    async def reenviar_codigo(self):
        if self.enviando:
            return None
        self.enviando = True
        self.codigo_mensaje = ""
        c = container_module.get_container()
        token = token_de_cookies(self.router.headers.cookie)
        try:
            notificador = await c.notificador()
            v = await asyncio.to_thread(c.reenviar_codigo().ejecutar, self.reserva_id, token, notificador)
        except ErrorDeSales as exc:
            self.codigo_mensaje = _mensaje_de(exc)
            self.enviando = False
            return None
        except Exception as exc:  # noqa: BLE001
            log.error("reenvio_desde_pagina_fallido", reserva_id=self.reserva_id, error_type=type(exc).__name__)
            self.codigo_mensaje = MENSAJE_SIN_ENVIO
            self.enviando = False
            return None
        self.enviando = False
        self.codigo_aviso = f"Te mandamos un código nuevo a {v.datos.email}"
        mostrar_comprador(self, v, datetime.now(UTC))
        return None

    @rx.event
    async def verificar_codigo(self, form: dict):
        if self.enviando:
            return None
        codigo = str(form.get("codigo", "")).strip()
        self.codigo_mensaje = ""
        if len(codigo) != 6 or not codigo.isdigit():
            self.codigo_mensaje = "El código tiene 6 dígitos"
            return None
        self.enviando = True
        c = container_module.get_container()
        token = token_de_cookies(self.router.headers.cookie)
        try:
            v = await asyncio.to_thread(c.verificar_codigo().ejecutar, self.reserva_id, token, codigo)
        except ErrorDeSales as exc:
            self.codigo_mensaje = _mensaje_de(exc)
            self.enviando = False
            return None
        except Exception as exc:  # noqa: BLE001
            log.error("verificacion_desde_pagina_fallida", reserva_id=self.reserva_id, error_type=type(exc).__name__)
            self.codigo_mensaje = "No pudimos verificar el código, probá de nuevo"
            self.enviando = False
            return None
        self.enviando = False
        self.codigo_aviso = ""
        mostrar_comprador(self, v, datetime.now(UTC))
        return None

    @rx.event
    def cambiar_datos(self):
        self.paso_invitado = "datos"
        self.comprador_mensaje = ""
        self.codigo_mensaje = ""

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
                if self.reenvio_desde_iso:  # "Reenviar el código" se habilita en `reenvio_desde`
                    desde = datetime.fromisoformat(self.reenvio_desde_iso)
                    self.reenvio_segundos = max(0, int((desde - ahora).total_seconds()) + 1) if desde > ahora else 0


def _clave_de_la_reserva(s) -> ClaveIdempotencia:
    if not s.clave_checkout or s.clave_checkout_reserva_id != s.reserva_id:
        # Una clave por reserva: reintentar el pago de la misma reserva la reutiliza (idempotente);
        # pagar otra reserva en la misma sesión usa una nueva (si no, 409 IDEMPOTENCY_KEY_REUSED).
        s.clave_checkout = str(uuid.uuid4())
        s.clave_checkout_reserva_id = s.reserva_id
    return ClaveIdempotencia(uuid.UUID(s.clave_checkout))


async def _pagar_como_invitado(s):
    """La reserva es del token, haya o no sesión (el dueño se fija al reservar). Un `admin` o
    `event_owner` con sesión no paga, igual que en la API."""
    s.enviando = True
    s.pago_mensaje = ""
    c = container_module.get_container()
    token = token_de_cookies(s.router.headers.cookie)
    session = await resolve_page_session(
        s.router.headers.cookie, str(s.router.url), config=c.auth_config, validator=c.validator
    )
    principal = session.principal
    quien = QuienPaga(None, False, token)
    if principal is not None:
        if set(principal.roles) & ROLES_QUE_NO_COMPRAN:
            s.pago_mensaje = MENSAJE_NO_COMPRA
            s.enviando = False
            return None
        with contextlib.suppress(ValueError):
            extraido = extract_token({"cookie": s.router.headers.cookie or ""})
            quien = QuienPaga(
                uuid.UUID(principal.user_id),
                puede_comprar(principal.roles),
                token,
                access_token=getattr(extraido, "token", None),
            )
    return await _iniciar_checkout(s, c, quien)


async def _iniciar_checkout(s, c, quien):
    clave = _clave_de_la_reserva(s)
    try:
        pagos = await c.pagos()
        r = await asyncio.to_thread(c.iniciar_checkout().ejecutar, quien, s.reserva_id, clave, pagos)
    except CompradorNoVerificado:
        s.paso_invitado = "codigo" if s.comprador_email else "datos"
        s.pago_mensaje = "Primero verificá tu email"
        s.enviando = False
        return None
    except ErrorDeSales as exc:
        s.pago_mensaje = MENSAJE_PAGOS if exc.code == "PAYMENTS_UNAVAILABLE" else str(exc)
        s.enviando = False
        return None
    except Exception as exc:  # noqa: BLE001 - el checkout no se completa
        log.error("checkout_desde_pagina_fallido", reserva_id=s.reserva_id, error_type=type(exc).__name__)
        s.pago_mensaje = MENSAJE_PAGOS
        s.enviando = False
        return None
    s.orden_id = r.orden.id or 0
    s.checkout_url = r.orden.checkout_url or ""
    s.enviando = False
    if s.checkout_url:
        return rx.redirect(s.checkout_url)
    s.pago_mensaje = MENSAJE_PAGOS
    return None


def _mensaje_de(exc: ErrorDeSales) -> str:
    if isinstance(exc, NotificacionesNoDisponibles):
        return MENSAJE_SIN_ENVIO
    if isinstance(exc, ReenvioDemasiadoPronto):
        return mensaje_espera(exc.segundos)
    if isinstance(exc, CodigoInvalido):
        return mensaje_codigo_invalido(exc.intentos_restantes)
    if isinstance(exc, CodigoVencido):
        return MENSAJE_CODIGO_VENCIDO
    if isinstance(exc, IntentosAgotados):
        return MENSAJE_INTENTOS_AGOTADOS
    return str(exc)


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


def _campo(etiqueta: str, *, name: str, valor, tipo: str = "text", requerido: bool = True, **kw) -> rx.Component:
    return rx.vstack(
        rx.el.label(etiqueta, html_for=f"comprador-{name}", class_name="tk-etiqueta"),
        rx.input(
            id=f"comprador-{name}",
            name=name,
            default_value=valor,
            type=tipo,
            required=requerido,
            width="100%",
            **kw,
        ),
        spacing="1",
        width="100%",
    )


def _mensaje(texto) -> rx.Component:
    return rx.cond(texto != "", rx.text(texto, color="var(--tk-color-aviso)", role="alert"))


def paso_datos() -> rx.Component:
    R = ReservaState
    return rx.form(
        rx.vstack(
            rx.heading("Tus datos", size="4"),
            rx.text(
                rx.cond(
                    R.verificacion_email,
                    "Te mandamos un código a tu email para confirmar que es tuyo. Ahí van a llegar tus entradas.",
                    "Ahí van a llegar tus entradas.",
                ),
                color="var(--tk-color-texto-suave)",
                size="2",
            ),
            rx.grid(
                _campo("Nombre", name="nombre", valor=R.comprador_nombre, auto_complete="given-name"),
                _campo("Apellido", name="apellido", valor=R.comprador_apellido, auto_complete="family-name"),
                _campo("Email", name="email", valor=R.comprador_email, tipo="email", auto_complete="email"),
                _campo("Repetí el email", name="email_repetido", valor=R.comprador_email, tipo="email"),
                _campo(
                    "Teléfono (opcional)",
                    name="telefono",
                    valor=R.comprador_telefono,
                    tipo="tel",
                    requerido=False,
                    placeholder="+5492215550101",
                    auto_complete="tel",
                ),
                columns=rx.breakpoints(initial="1", sm="2"),
                spacing="3",
                width="100%",
            ),
            _mensaje(R.comprador_mensaje),
            rx.button("Continuar", type="submit", disabled=R.enviando, loading=R.enviando, size="3"),
            spacing="3",
            width="100%",
        ),
        on_submit=R.guardar_comprador,
        reset_on_submit=False,
        width="100%",
    )


def paso_codigo() -> rx.Component:
    R = ReservaState
    return rx.vstack(
        rx.heading("Revisá tu email", size="4"),
        rx.cond(
            R.codigo_aviso != "",
            rx.text(R.codigo_aviso, color="var(--tk-color-texto-suave)", role="status"),
            rx.text("Te mandamos un código a ", R.comprador_email, color="var(--tk-color-texto-suave)"),
        ),
        rx.form(
            rx.hstack(
                rx.input(
                    name="codigo",
                    placeholder="Código de 6 dígitos",
                    input_mode="numeric",
                    auto_complete="one-time-code",
                    max_length=6,
                    required=True,
                    aria_label="Código de verificación",
                ),
                rx.button("Verificar", type="submit", disabled=R.enviando, loading=R.enviando),
                spacing="3",
                wrap="wrap",
            ),
            on_submit=R.verificar_codigo,
            reset_on_submit=True,
        ),
        _mensaje(R.codigo_mensaje),
        rx.hstack(
            rx.button(
                rx.cond(
                    R.reenvio_segundos > 0,
                    rx.text("Reenviar el código (", R.reenvio_segundos, " s)"),
                    rx.text("Reenviar el código"),
                ),
                on_click=R.reenviar_codigo,
                disabled=R.enviando | (R.reenvio_segundos > 0),
                variant="soft",
            ),
            rx.button("Cambiar mis datos", on_click=R.cambiar_datos, variant="ghost"),
            spacing="3",
            wrap="wrap",
        ),
        spacing="3",
        width="100%",
    )


def boton_pagar() -> rx.Component:
    R = ReservaState
    return rx.hstack(
        rx.button("Pagar", on_click=R.pagar, disabled=R.enviando, loading=R.enviando, size="3"),
        rx.cond(
            R.pago_mensaje != "",
            rx.text(R.pago_mensaje, color="var(--tk-color-aviso)"),
            rx.text("Ingresá al checkout seguro de pagos", color="var(--tk-color-texto-suave)"),
        ),
        align="center",
        spacing="4",
        wrap="wrap",
    )


def paso_pagar() -> rx.Component:
    R = ReservaState
    return rx.vstack(
        rx.hstack(
            rx.badge("Email verificado", color_scheme="green", radius="full"),
            rx.text(R.comprador_nombre, " ", R.comprador_apellido, " · ", R.comprador_email, size="2"),
            align="center",
            spacing="2",
            wrap="wrap",
        ),
        boton_pagar(),
        rx.button("Cambiar mis datos", on_click=R.cambiar_datos, variant="ghost", size="1"),
        spacing="3",
        width="100%",
    )


def pasos_invitado() -> rx.Component:
    """Formulario → código → "Pagar" (etapa2-sales-checkout-invitado, design D9)."""
    R = ReservaState
    return rx.match(
        R.paso_invitado,
        ("datos", paso_datos()),
        ("codigo", paso_codigo()),
        ("pagar", paso_pagar()),
        rx.center(rx.spinner(size="2")),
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
                rx.cond(R.es_de_invitado, pasos_invitado(), boton_pagar()),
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
