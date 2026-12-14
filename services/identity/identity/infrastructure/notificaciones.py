"""Adaptador del puerto `Notificador`: el envío directo de notifications (design D5).

`POST /api/v1/envios` con un token de servicio que identity firma para su propio cliente (`identity`,
con `notifications:send`): no hace falta pedirlo por HTTP ni renovarlo. Timeout de 3 s y un
reintento con la misma `Idempotency-Key` ante timeout, error de red o 5xx; un 4xx no se reintenta.
El link viaja solo en el cuerpo, como parámetro de la plantilla, y nunca va a un log ni a un error.
"""

from collections.abc import Callable

import httpx

from identity.application.ports import NotificacionesNoDisponibles
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("identity.notificaciones")

RUTA = "/api/v1/envios"
PLANTILLA_RECUPERACION = "recuperar-contrasena"
VIGENCIA_MINUTOS = 30


class NotificacionesHttp:
    def __init__(
        self,
        base_url: str,
        *,
        token: Callable[[], str | None],
        timeout_seconds: float = 3.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.token = token
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=min(2.0, timeout_seconds)))

    def enviar_recuperacion(self, *, email: str, nombre: str, link: str, clave: str) -> None:
        cuerpo = {
            "plantilla": PLANTILLA_RECUPERACION,
            "canal": "email",
            "destinatario": {"email": email},
            "parametros": {"nombre": nombre, "link": link, "vigencia_minutos": VIGENCIA_MINUTOS},
        }
        token = self.token()
        if not token:
            raise NotificacionesNoDisponibles("identity no tiene un cliente de servicio con notifications:send")
        headers = {**outgoing_headers(), "Authorization": f"Bearer {token}", "Idempotency-Key": clave}
        motivo = ""
        for intento in (1, 2):
            try:
                respuesta = self.client.post(f"{self.base}{RUTA}", json=cuerpo, headers=headers)
            except httpx.HTTPError as exc:
                motivo = type(exc).__name__
            else:
                if respuesta.status_code < 400:
                    return
                motivo = f"HTTP {respuesta.status_code}"
                if respuesta.status_code < 500:
                    break  # error de contrato o de permisos: reintentar no cambia nada
            if intento == 1:
                log.info("notifications_reintento", motivo=motivo)
        raise NotificacionesNoDisponibles(f"notifications no aceptó el envío ({motivo})")
