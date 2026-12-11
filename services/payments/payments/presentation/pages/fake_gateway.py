"""Página de pago de los gateways simulados: `/fake-gw/[gateway]/pagar/[referencia]`.

Hace de la página del gateway: muestra el monto y deja aprobar, rechazar, dejar pendiente o
abandonar. Usa solo los nombres "(simulado)" y la paleta de tiketeAR, sin marcas reales. Salvo
"Abandonar", cada acción manda el webhook firmado a payments y vuelve a la página de resultado.
"""

import asyncio
from urllib.parse import urlsplit, urlunsplit

import reflex as rx

from payments import container as container_module
from payments.fake_gateways.protocolo import ETIQUETAS
from payments.fake_gateways.servicio import ACCIONES
from payments.presentation.pages.comun import formatear_ars, no_encontrado, pagina, segmentos, tarjeta


def _checkout_url(return_url: str) -> str:
    """El checkout del intento a partir de la URL de resultado, conservando la query (el token de checkout
    de un invitado)."""
    partes = urlsplit(return_url)
    return urlunsplit(partes._replace(path=partes.path.removesuffix("/resultado")))


class FakeGatewayState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_encontrado
    gw: str = ""
    ref_cobro: str = ""
    etiqueta: str = ""
    monto_texto: str = ""
    descripcion: str = ""
    cobro_estado: str = ""
    return_url: str = ""

    async def _cargar(self) -> object | None:
        partes = segmentos(self.router.url)
        if len(partes) != 4 or partes[0] != "fake-gw" or partes[1] not in ETIQUETAS:
            self.estado = "no_encontrado"
            return None
        self.gw, self.ref_cobro = partes[1], partes[3]
        cobro = await asyncio.to_thread(
            container_module.get_container().fake_gateways.consultar, self.gw, self.ref_cobro
        )
        if cobro is None:
            self.estado = "no_encontrado"
            return None
        self.etiqueta = cobro.etiqueta
        self.monto_texto = formatear_ars(cobro.monto)
        self.descripcion = cobro.descripcion
        self.cobro_estado = cobro.estado
        self.return_url = cobro.return_url
        self.estado = "ok"
        return cobro

    @rx.event
    async def on_load(self):
        await self._cargar()

    @rx.event
    async def accion(self, accion: str):
        if accion not in ACCIONES or not await self._cargar():
            return None
        c = container_module.get_container()
        cobro, cambio = await asyncio.to_thread(c.fake_gateways.resolver, self.gw, self.ref_cobro, accion)
        if not cambio:  # cobro ya resuelto: la página muestra su estado
            return None
        self.cobro_estado = cobro.estado
        if accion == "abandonar":
            return rx.redirect(_checkout_url(cobro.return_url))
        c.enviador_webhooks.enviar_en_segundo_plano(self.gw, self.ref_cobro, cobro.estado)
        return rx.redirect(cobro.return_url)


def _botones() -> rx.Component:
    def boton(texto: str, accion: str, color: str, variante: str = "solid") -> rx.Component:
        return rx.button(
            texto, on_click=FakeGatewayState.accion(accion), color_scheme=color, variant=variante, size="3"
        )

    return rx.cond(
        FakeGatewayState.cobro_estado == "iniciado",
        rx.flex(
            boton("Aprobar", "aprobar", "green"),
            boton("Rechazar", "rechazar", "red"),
            boton("Dejar pendiente", "pendiente", "amber", "soft"),
            boton("Abandonar", "abandonar", "gray", "outline"),
            wrap="wrap",
            spacing="3",
        ),
        rx.cond(
            FakeGatewayState.cobro_estado == "pendiente",
            rx.vstack(
                rx.text("El pago está pendiente de confirmación."),
                rx.flex(boton("Aprobar", "aprobar", "green"), boton("Rechazar", "rechazar", "red"), spacing="3"),
            ),
            rx.callout(rx.text("Este cobro ya está ", FakeGatewayState.cobro_estado, "."), color_scheme="gray"),
        ),
    )


def contenido() -> rx.Component:
    return tarjeta(
        rx.badge("Gateway de pago simulado", color_scheme="amber", size="2"),
        rx.heading(FakeGatewayState.etiqueta, size="6"),
        rx.text("Ningún dato se envía a un medio de pago real: esta página reemplaza al gateway en las pruebas."),
        rx.text(FakeGatewayState.descripcion, color_scheme="gray"),
        rx.heading(FakeGatewayState.monto_texto, size="8"),
        _botones(),
    )


def fake_gateway_page() -> rx.Component:
    return pagina(
        rx.cond(
            FakeGatewayState.estado == "ok",
            contenido(),
            rx.cond(
                FakeGatewayState.estado == "no_encontrado", no_encontrado("Cobro no encontrado"), rx.spinner(size="3")
            ),
        )
    )
