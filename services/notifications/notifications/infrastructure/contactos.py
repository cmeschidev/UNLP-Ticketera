"""`DirectorioDeContactos` contra identity: `GET /api/v1/usuarios/{user_id}/contacto` con token de servicio.

| Respuesta de identity | Resultado |
|---|---|
| 200 `{user_id, email, nombre, registro_pendiente}` | `Contacto` |
| 404 | `FallaDefinitiva("destinatario_inexistente")`, sin reintentos ni efecto en el circuito |
| 401 | se descarta el token y se reintenta una vez con uno nuevo |
| 5xx, timeout, sin token de servicio | `FallaTransitoria` (reintento corto con `tenacity` y circuit breaker) |
"""

import concurrent.futures

import httpx
import pybreaker
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter, wait_none

from notifications.domain.puertos import Contacto, FallaDefinitiva, FallaTransitoria
from notifications.infrastructure.resiliencia import LoopEnHilo
from ticketera_auth import ServiceTokenProvider, ServiceTokenUnavailable
from ticketera_logging import get_logger

log = get_logger("notifications.contactos")


class DirectorioIdentity:
    def __init__(
        self,
        base_url: str,
        tokens: ServiceTokenProvider,
        breaker: pybreaker.CircuitBreaker,
        *,
        timeout: float = 2,
        intentos: int = 3,
        esperar: bool = True,
        transport: httpx.BaseTransport | None = None,
        loop: LoopEnHilo | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.tokens = tokens
        self.breaker = breaker
        self.timeout = timeout
        self.intentos = intentos
        self.esperar = esperar
        self.transport = transport
        self.loop = loop or LoopEnHilo()

    def contacto(self, user_id: str) -> Contacto:
        try:
            return self.breaker.call(self._con_reintentos, user_id)
        except pybreaker.CircuitBreakerError as exc:
            raise FallaTransitoria("identity: circuito abierto") from exc

    def _con_reintentos(self, user_id: str) -> Contacto:
        for intento in Retrying(
            stop=stop_after_attempt(self.intentos),
            wait=wait_exponential_jitter(initial=0.2, max=1) if self.esperar else wait_none(),
            retry=retry_if_exception_type(FallaTransitoria),
            reraise=True,
        ):
            with intento:
                return self._pedir(user_id)
        raise AssertionError("inalcanzable")  # pragma: no cover

    def _token(self) -> str:
        try:
            return self.loop.ejecutar(self.tokens.get_token(), timeout=self.timeout + 5)
        except (ServiceTokenUnavailable, concurrent.futures.TimeoutError) as exc:
            raise FallaTransitoria("identity: sin token de servicio") from exc

    def _pedir(self, user_id: str) -> Contacto:
        token = self._token()
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            url = f"{self.base_url}/api/v1/usuarios/{user_id}/contacto"
            try:
                response = client.get(url, headers={"Authorization": f"Bearer {token}"})
                if response.status_code == 401:
                    self.tokens.invalidate(token)
                    response = client.get(url, headers={"Authorization": f"Bearer {self._token()}"})
            except httpx.HTTPError as exc:
                raise FallaTransitoria(f"identity: {type(exc).__name__}") from exc
        if response.status_code == 404:
            raise FallaDefinitiva("destinatario_inexistente")
        if response.status_code != 200:
            raise FallaTransitoria(f"identity: HTTP {response.status_code}")
        try:
            body = response.json()
            email = body["email"]
            if not isinstance(email, str) or "@" not in email:
                raise ValueError
        except (ValueError, KeyError, TypeError) as exc:
            raise FallaTransitoria("identity: respuesta inválida") from exc
        return Contacto(user_id=user_id, email=email, nombre=body.get("nombre"))
