"""Adaptador del puerto `Notificador`: envío directo de notifications (design D5 de
etapa2-sales-checkout-invitado).

`POST /api/v1/envios` con el token de servicio del cliente `sales` (rol `notifications:send`) y la
`Idempotency-Key` del envío. Notifications responde 202 sin esperar la entrega. Ante un timeout, un
error de red o un 5xx reintenta una vez con la misma clave; ante un 401 renueva el token y reintenta
una vez. Cualquier otro resultado (4xx de contrato, fallos persistentes, sin token) se informa como
`NotificacionesNoDisponibles`: para el comprador es lo mismo, "probá de nuevo".

El código viaja solo en el cuerpo del pedido, como parámetro secreto de la plantilla, y nunca va a
un log.

`enviar_confirmacion` (design D4 de etapa2-sales-compra-confirmada) manda la plantilla
`compra-confirmada` en un solo intento, salvo la renovación del token ante un 401: los reintentos
son de la tarea `confirmaciones`, con espera creciente. Tampoco registra destinatario, link ni código.
"""

import httpx

from sales.domain.comprador import EnvioDeCodigo
from sales.domain.confirmaciones import PLANTILLA as PLANTILLA_CONFIRMACION
from sales.domain.confirmaciones import PedidoDeConfirmacion
from sales.domain.errores import NotificacionesNoDisponibles, PagosNoDisponible
from sales.infrastructure.payments_client import TokenDeServicio
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("sales.notifications")

RUTA = "/api/v1/envios"
PLANTILLA_VERIFICACION = "verificacion-email"


class _Reintentable(Exception):
    pass


class _TokenRechazado(Exception):
    pass


class NotificacionesHttp:
    def __init__(
        self,
        base_url: str,
        *,
        token: TokenDeServicio,
        timeout_seconds: float = 3.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.token = token
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=min(2.0, timeout_seconds)))

    def enviar_codigo(self, envio: EnvioDeCodigo) -> None:
        cuerpo = {
            "plantilla": PLANTILLA_VERIFICACION,
            "canal": "email",
            "destinatario": {"email": envio.email},
            "parametros": {"codigo": envio.codigo, "vigencia_minutos": envio.vigencia_minutos, "nombre": envio.nombre},
        }
        clave = str(envio.clave)
        token_renovado = False
        reintentado = False
        while True:
            try:
                self._una_vez(cuerpo, clave)
                return
            except _TokenRechazado:
                if token_renovado:
                    raise NotificacionesNoDisponibles("notifications rechazó el token de servicio") from None
                token_renovado = True
                log.info("notifications_token_rechazado")
                try:
                    self.token.renovar()
                except PagosNoDisponible as exc:
                    raise NotificacionesNoDisponibles("no se pudo renovar el token de servicio") from exc
            except _Reintentable as exc:
                if reintentado:
                    log.warning("envio_codigo_fallido", motivo=str(exc))
                    raise NotificacionesNoDisponibles(f"notifications no aceptó el envío: {exc}") from None
                reintentado = True

    def enviar_confirmacion(self, pedido: PedidoDeConfirmacion) -> None:
        cuerpo = {
            "plantilla": PLANTILLA_CONFIRMACION,
            "canal": pedido.canal.value,
            "destinatario": pedido.destinatario,
            "parametros": pedido.parametros,
        }
        token_renovado = False
        while True:
            try:
                self._una_vez(cuerpo, pedido.clave, evento="envio_confirmacion_rechazado")
                return
            except _TokenRechazado:
                if token_renovado:
                    raise NotificacionesNoDisponibles("notifications rechazó el token de servicio") from None
                token_renovado = True
                log.info("notifications_token_rechazado")
                try:
                    self.token.renovar()
                except PagosNoDisponible as exc:
                    raise NotificacionesNoDisponibles("no se pudo renovar el token de servicio") from exc
            except _Reintentable as exc:
                raise NotificacionesNoDisponibles(f"notifications no aceptó el envío: {exc}") from None

    def _una_vez(self, cuerpo: dict, clave: str, evento: str = "envio_codigo_rechazado") -> None:
        headers = {
            **outgoing_headers(),
            "Idempotency-Key": clave,
            "Authorization": f"Bearer {self.token.valor}",
        }
        try:
            response = self.client.post(self.base + RUTA, json=cuerpo, headers=headers)
        except httpx.HTTPError as exc:
            raise _Reintentable(type(exc).__name__) from None
        if response.status_code >= 500:
            raise _Reintentable(f"HTTP {response.status_code}")
        if response.status_code == 401:
            raise _TokenRechazado()
        if response.status_code >= 300:
            # 403 (falta el rol `notifications:send`), 409 o 422: error de configuración o de contrato.
            log.error(evento, status_code=response.status_code)
            raise NotificacionesNoDisponibles(f"notifications rechazó el envío con HTTP {response.status_code}")


class NotificadorSinToken:
    """Sin token de servicio (identity caído o mal configurado) no se puede enviar el código."""

    def enviar_codigo(self, envio: EnvioDeCodigo) -> None:
        raise NotificacionesNoDisponibles("no hay token de servicio para notifications")

    def enviar_confirmacion(self, pedido: PedidoDeConfirmacion) -> None:
        raise NotificacionesNoDisponibles("no hay token de servicio para notifications")
