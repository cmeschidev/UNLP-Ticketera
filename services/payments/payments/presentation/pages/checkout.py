"""Checkout hospedado en payments: `/checkout/[intento_id]` y `/checkout/[intento_id]/resultado`.

- Un intento de usuario exige sesión de identity y solo lo ve el cliente de la orden. Uno de un comprador
  invitado no pide sesión: se autoriza con el token de checkout de la query (`?token=`), que se conserva
  al volver del gateway y al reintentar.
- Lista los medios de pago con su disponibilidad (circuito abierto → "No disponible por el momento").
- Al elegir un medio inicia el cobro y redirige a la página de pago del gateway.
- La página de resultado consulta el estado mientras siga en proceso, ofrece reintentar si se
  rechazó y vuelve a sales (`return_url?intento_id=...&estado=...`), sola a los 5 s si se aprobó.
"""

import asyncio
from urllib.parse import parse_qs, urlencode, urlsplit

import reflex as rx

from payments import container as container_module
from payments.application import casos as uc
from payments.application.errores import Conflicto, MedioNoDisponible, NoEncontrado, SinPermiso
from payments.domain.pago import EstadoCobro, EstadoIntento, IntentoDePago
from payments.presentation.pages.comun import aviso, formatear_ars, pagina, segmentos, sesion, tarjeta
from payments.presentation.pages.encabezado import encabezado

SEGUIMIENTO_INTERVALO = 2.0
SEGUIMIENTO_MAXIMO = 60  # 2 minutos
REDIRECCION_APROBADO = 5.0


def volver_url(intento: IntentoDePago) -> str:
    separador = "&" if "?" in intento.return_url else "?"
    return f"{intento.return_url}{separador}{urlencode({'intento_id': intento.id, 'estado': intento.estado.value})}"


def ultimo_cobro(intento: IntentoDePago) -> str:
    return intento.cobros[-1].estado.value if intento.cobros else ""


class CheckoutBase(rx.State):
    """Datos comunes del checkout y del resultado."""

    estado: str = "cargando"  # cargando | ok | no_encontrado | sin_permiso | no_disponible
    id_intento: str = ""
    evento_nombre: str = ""
    descripcion: str = ""
    monto_texto: str = ""
    intento_estado: str = ""
    ultimo_cobro_estado: str = ""
    volver: str = ""
    medios: list[dict[str, str | bool]] = []
    mensaje: str = ""
    hay_disponibles: bool = True
    reintentar: str = ""  # el checkout de este intento (con el token si es de un invitado)
    _usuario_id: str = ""
    _token: str = ""  # solo en el backend: el token de checkout de un invitado

    def _token_de_url(self) -> str:
        return parse_qs(urlsplit(str(self.router.url)).query).get("token", [""])[0]

    def _id_de_url(self) -> str:
        partes = segmentos(self.router.url)
        return partes[1] if len(partes) >= 2 and partes[0] == "checkout" else ""

    def _mostrar(self, intento: IntentoDePago, medios: list) -> None:
        self.id_intento = intento.id
        self.evento_nombre = intento.evento_nombre
        self.descripcion = intento.descripcion
        self.monto_texto = formatear_ars(intento.monto.monto)
        self.intento_estado = intento.estado.value
        self.ultimo_cobro_estado = ultimo_cobro(intento)
        self.volver = volver_url(intento)
        self.medios = [{"nombre": m.nombre, "etiqueta": m.etiqueta, "disponible": m.disponible} for m in medios]
        self.hay_disponibles = any(m.disponible for m in medios)
        self.reintentar = uc.checkout_url("", intento.id, self._token if intento.es_de_invitado else None)
        self.estado = "ok"

    async def _cargar(self, *, consultar: bool = True) -> IntentoDePago | None:
        caso = container_module.get_container().caso(uc.VerCheckout)
        try:
            intento, medios = await asyncio.to_thread(
                caso, self._id_de_url(), self._usuario_id or None, token=self._token or None, consultar=consultar
            )
        except NoEncontrado:
            self.estado = "no_encontrado"
            return None
        except SinPermiso:
            self.estado = "sin_permiso"
            return None
        self._mostrar(intento, medios)
        return intento

    async def _entrar(self):
        """Un intento de invitado se carga con el token, sin sesión; uno de usuario pide sesión."""
        self._token = self._token_de_url()
        self._usuario_id = ""
        invitado = await asyncio.to_thread(uc.es_de_invitado, container_module.get_container().deps, self._id_de_url())
        if invitado is None:
            self.estado = "no_encontrado"
            return None, None
        if invitado:
            return None, await self._cargar()
        principal, evento, estado = await sesion(self)
        if principal is None:
            self.estado = estado
            return evento, None
        self._usuario_id = principal.user_id
        return None, await self._cargar()


class CheckoutState(CheckoutBase):
    @rx.event
    async def on_load(self):
        evento, _ = await self._entrar()
        return evento

    @rx.event
    async def elegir(self, gateway: str):
        if not self._usuario_id and not self._token:
            return None
        self.mensaje = ""
        caso = container_module.get_container().caso(uc.IniciarCobro)
        try:
            url = await asyncio.to_thread(
                caso, self._id_de_url(), gateway, self._usuario_id or None, token=self._token or None
            )
        except MedioNoDisponible as exc:
            self.mensaje = str(exc)
            await self._cargar(consultar=False)
            return None
        except (Conflicto, NoEncontrado, SinPermiso):
            await self._cargar(consultar=False)
            return None
        return rx.redirect(url)


class ResultadoState(CheckoutBase):
    @rx.event
    async def on_load(self):
        evento, intento = await self._entrar()
        if evento is not None:
            return evento
        seguir = intento is not None and (
            intento.estado is EstadoIntento.EN_GATEWAY or intento.estado is EstadoIntento.APROBADO
        )
        return ResultadoState.seguir if seguir else None

    async def _paso(self) -> bool:
        """Un paso del seguimiento: vuelve a consultar. Devuelve si hay que seguir esperando."""
        intento = await self._cargar()
        return intento is not None and intento.estado is EstadoIntento.EN_GATEWAY

    @rx.event(background=True)
    async def seguir(self):
        for _ in range(SEGUIMIENTO_MAXIMO):
            async with self:
                aprobado = self.intento_estado == EstadoIntento.APROBADO.value
                destino = self.volver
            if aprobado:
                await asyncio.sleep(REDIRECCION_APROBADO)
                yield rx.redirect(destino)
                return
            await asyncio.sleep(SEGUIMIENTO_INTERVALO)
            async with self:
                if not await self._paso() and self.intento_estado != EstadoIntento.APROBADO.value:
                    return


# --- Vistas -----------------------------------------------------------------------------------------


def resumen(state: type[CheckoutBase]) -> rx.Component:
    return rx.vstack(
        rx.text("Estás pagando", color_scheme="gray"),
        rx.heading(state.evento_nombre, size="6"),
        rx.text(state.descripcion),
        rx.heading(state.monto_texto, size="8"),
        spacing="1",
    )


def boton_volver(state: type[CheckoutBase]) -> rx.Component:
    return rx.link(rx.button("Volver a la tienda", size="3"), href=state.volver)


def medio(m: rx.Var) -> rx.Component:
    return rx.cond(
        m["disponible"],
        rx.button(m["etiqueta"], on_click=CheckoutState.elegir(m["nombre"]), size="3", width="100%"),
        rx.button(
            rx.text(m["etiqueta"], " - No disponible por el momento"),
            disabled=True,
            size="3",
            width="100%",
            variant="soft",
            color_scheme="gray",
        ),
    )


def checkout_contenido() -> rx.Component:
    s = CheckoutState
    return tarjeta(
        resumen(s),
        rx.match(
            s.intento_estado,
            ("aprobado", rx.vstack(rx.callout("Pago aprobado", color_scheme="green"), boton_volver(s))),
            ("vencido", rx.vstack(rx.callout("El tiempo para pagar venció", color_scheme="orange"), boton_volver(s))),
            rx.vstack(
                rx.text("Elegí el medio de pago"),
                rx.foreach(s.medios, medio),
                rx.cond(
                    s.hay_disponibles,
                    rx.fragment(),
                    rx.callout(
                        "No hay medios de pago disponibles en este momento. Probá de nuevo en unos minutos.",
                        color_scheme="orange",
                    ),
                ),
                rx.cond(s.mensaje != "", rx.callout(s.mensaje, color_scheme="red")),
                width="100%",
            ),
        ),
    )


def checkout_page() -> rx.Component:
    return pagina(
        rx.cond(CheckoutState.estado == "ok", checkout_contenido(), aviso(CheckoutState.estado)),
        encabezado=encabezado(),
    )


def resultado_contenido() -> rx.Component:
    s = ResultadoState
    return tarjeta(
        resumen(s),
        rx.match(
            s.intento_estado,
            (
                "aprobado",
                rx.vstack(
                    rx.callout("Pago aprobado", color_scheme="green"),
                    rx.text("Te llevamos a la tienda en unos segundos."),
                    boton_volver(s),
                ),
            ),
            ("vencido", rx.vstack(rx.callout("El tiempo para pagar venció", color_scheme="orange"), boton_volver(s))),
            ("en_gateway", rx.hstack(rx.spinner(), rx.text("Estamos esperando la confirmación del medio de pago..."))),
            rx.vstack(
                rx.cond(
                    s.ultimo_cobro_estado == EstadoCobro.RECHAZADO.value,
                    rx.callout("El pago fue rechazado", color_scheme="red"),
                    rx.callout("El pago no se completó", color_scheme="orange"),
                ),
                rx.link(rx.button("Elegir otro medio de pago", size="3"), href=s.reintentar),
            ),
        ),
    )


def resultado_page() -> rx.Component:
    return pagina(
        rx.cond(ResultadoState.estado == "ok", resultado_contenido(), aviso(ResultadoState.estado)),
        encabezado=encabezado(),
    )
