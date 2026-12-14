"""`DirectorioDeContactos` contra identity, con el token de servicio del cliente `notifications`
(`identity:contact_reader`):

- `GET /api/v1/users/{user_id}/contact`: el contacto de un usuario, activo o no.
- `GET /api/v1/users/contacts?role=admin`: los contactos de los admins activos.

| Respuesta de identity | Resultado |
|---|---|
| 200 `{user_id, email, nombre, registro_pendiente}` (o una lista) | `Contacto` (o la lista) |
| 404 del contacto individual | `FallaDefinitiva("destinatario_inexistente")`, sin reintentos ni efecto en el circuito |
| 401 | se descarta el token y se reintenta una vez con uno nuevo |
| 5xx, timeout, sin token de servicio, cuerpo inválido | `FallaTransitoria` (reintento corto con `tenacity` y circuit breaker) |

Las dos consultas comparten el circuito `identity`: si identity se cae, se cae para las dos.
"""

import concurrent.futures
from collections.abc import Callable
from typing import Any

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
        return self._llamar(
            lambda: _contacto(self._get(f"/api/v1/users/{user_id}/contact", definitiva_404=True), user_id)
        )

    def contactos_admin(self) -> list[Contacto]:
        return self._llamar(lambda: _lista_de_contactos(self._get("/api/v1/users/contacts?role=admin")))

    def _llamar[T](self, pedir: Callable[[], T]) -> T:
        try:
            return self.breaker.call(self._con_reintentos, pedir)
        except pybreaker.CircuitBreakerError as exc:
            raise FallaTransitoria("identity: circuito abierto") from exc

    def _con_reintentos[T](self, pedir: Callable[[], T]) -> T:
        for intento in Retrying(
            stop=stop_after_attempt(self.intentos),
            wait=wait_exponential_jitter(initial=0.2, max=1) if self.esperar else wait_none(),
            retry=retry_if_exception_type(FallaTransitoria),
            reraise=True,
        ):
            with intento:
                return pedir()
        raise AssertionError("inalcanzable")  # pragma: no cover

    def _token(self) -> str:
        try:
            return self.loop.ejecutar(self.tokens.get_token(), timeout=self.timeout + 5)
        except (ServiceTokenUnavailable, concurrent.futures.TimeoutError) as exc:
            raise FallaTransitoria("identity: sin token de servicio") from exc

    def _get(self, path: str, *, definitiva_404: bool = False) -> Any:
        token = self._token()
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            url = f"{self.base_url}{path}"
            try:
                response = client.get(url, headers={"Authorization": f"Bearer {token}"})
                if response.status_code == 401:
                    self.tokens.invalidate(token)
                    response = client.get(url, headers={"Authorization": f"Bearer {self._token()}"})
            except httpx.HTTPError as exc:
                raise FallaTransitoria(f"identity: {type(exc).__name__}") from exc
        if response.status_code == 404 and definitiva_404:
            raise FallaDefinitiva("destinatario_inexistente")
        if response.status_code != 200:
            raise FallaTransitoria(f"identity: HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise FallaTransitoria("identity: respuesta inválida") from exc


def _contacto(body: Any, user_id: str | None = None) -> Contacto:
    """Un contacto de la respuesta de identity; lanza `FallaTransitoria` si no tiene un email válido."""
    try:
        email = body["email"]
        uid = user_id or body["user_id"]
        if not isinstance(email, str) or "@" not in email or not isinstance(uid, str) or not uid:
            raise ValueError
        nombre = body.get("nombre")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise FallaTransitoria("identity: respuesta inválida") from exc
    return Contacto(user_id=uid, email=email, nombre=nombre if isinstance(nombre, str) else None)


def _lista_de_contactos(body: Any) -> list[Contacto]:
    """Toda la lista o nada: un elemento sin `user_id` o sin email invalida la respuesta."""
    if not isinstance(body, list):
        raise FallaTransitoria("identity: respuesta inválida")
    return [_contacto(item) for item in body]
