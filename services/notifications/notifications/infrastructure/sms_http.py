"""Canal SMS por HTTP: `POST {NOTIFICATIONS_SMS_URL}/mensajes {"para", "texto"}`.

En el compose el gateway es el simulador del propio servicio (`/fake-sms/api`).

| Respuesta del gateway | Resultado |
|---|---|
| 2xx | entregado |
| 4xx | `FallaDefinitiva("destinatario_rechazado")`, sin reintentos ni efecto en el circuito |
| 5xx, timeout, sin conexión, circuito abierto | `FallaTransitoria` (reintento con backoff) |
"""

import httpx
import pybreaker

from notifications.domain.plantillas import MensajeRenderizado
from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria


class CanalSmsHttp:
    def __init__(
        self,
        base_url: str,
        breaker: pybreaker.CircuitBreaker,
        *,
        timeout: float = 3,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.breaker = breaker
        self.timeout = timeout
        self.transport = transport

    def enviar(self, destino: str, mensaje: MensajeRenderizado) -> None:
        try:
            self.breaker.call(self._enviar, destino, mensaje.texto)
        except pybreaker.CircuitBreakerError as exc:
            raise FallaTransitoria("sms: circuito abierto") from exc

    def _enviar(self, destino: str, texto: str) -> None:
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                r = client.post(f"{self.base_url}/mensajes", json={"para": destino, "texto": texto})
        except httpx.HTTPError as exc:
            raise FallaTransitoria(f"sms: {type(exc).__name__}") from exc
        if r.is_success:
            return
        if 400 <= r.status_code < 500:
            raise FallaDefinitiva("destinatario_rechazado")
        raise FallaTransitoria(f"sms: {r.status_code}")
