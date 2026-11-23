"""Tokens de servicio para las llamadas salientes de un microservicio a otro.

```python
import httpx
from ticketera_auth import ServiceAuth, ServiceTokenProvider

provider = ServiceTokenProvider.from_env()  # SERVICE_CLIENT_ID, SERVICE_CLIENT_SECRET, AUTH_TOKEN_URL
async with httpx.AsyncClient(auth=ServiceAuth(provider), timeout=5) as client:
    response = await client.post("http://payments:8004/api/v1/intentos-de-pago", json=..., headers=...)
```

- El token se pide a identity con client credentials (HTTP Basic) y se cachea en memoria hasta
  que le queda menos del 20% de su vigencia (`expires_in`, contado desde que llegó).
- Varias llamadas simultáneas sin token vigente hacen un solo pedido a identity.
- Si el destino responde 401, se descarta el token, se pide otro y se reintenta una sola vez.
- Si identity falla, el request no sale y se lanza `ServiceTokenUnavailable`; durante
  `retry_interval_seconds` las llamadas fallan sin volver a consultar a identity.
- El secreto y los tokens nunca se loguean.
"""

import asyncio
import os
import time
from collections.abc import AsyncGenerator, Callable, Generator, Mapping
from dataclasses import dataclass, field

import httpx

from ticketera_auth.config import AuthConfigError, _positive_number, _url
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("ticketera_auth.service_client")

DEFAULT_TOKEN_URL = "http://identity:8001/api/v1/oauth/token"


class ServiceTokenUnavailable(Exception):
    """No se pudo obtener un token de servicio (identity caído, timeout o credenciales rechazadas)."""


@dataclass(frozen=True)
class ServiceClientConfig:
    client_id: str | None = None
    client_secret: str | None = field(default=None, repr=False)
    token_url: str = DEFAULT_TOKEN_URL
    timeout_seconds: float = 5
    renew_ratio: float = 0.8
    retry_interval_seconds: float = 5

    def require(self) -> None:
        """Lanza `AuthConfigError` con el nombre de la variable que falta."""
        if not self.client_id:
            raise AuthConfigError("SERVICE_CLIENT_ID es obligatoria para hacer requests con token de servicio")
        if not self.client_secret:
            raise AuthConfigError("SERVICE_CLIENT_SECRET es obligatoria para hacer requests con token de servicio")


def load_service_client_config(env: Mapping[str, str] | None = None) -> ServiceClientConfig:
    """Lee `SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET`, `AUTH_TOKEN_URL` y
    `AUTH_TOKEN_TIMEOUT_SECONDS`. Las credenciales son opcionales al cargar: se exigen recién al
    pedir un token, así un servicio que no hace llamadas salientes no necesita definirlas."""
    env = os.environ if env is None else env
    d = ServiceClientConfig()
    return ServiceClientConfig(
        client_id=(env.get("SERVICE_CLIENT_ID") or "").strip() or None,
        client_secret=(env.get("SERVICE_CLIENT_SECRET") or "").strip() or None,
        token_url=_url(env, "AUTH_TOKEN_URL", DEFAULT_TOKEN_URL),
        timeout_seconds=_positive_number(env, "AUTH_TOKEN_TIMEOUT_SECONDS", d.timeout_seconds),
    )


class ServiceTokenProvider:
    def __init__(
        self,
        config: ServiceClientConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self._transport = transport
        self._clock = clock
        self._lock = asyncio.Lock()
        self._token: str | None = None
        self._renew_at = 0.0
        self._failed_at: float | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **kwargs) -> "ServiceTokenProvider":
        return cls(load_service_client_config(env), **kwargs)

    def _vigente(self, now: float) -> str | None:
        return self._token if self._token is not None and now < self._renew_at else None

    def _falla_reciente(self, now: float) -> bool:
        return self._failed_at is not None and now - self._failed_at < self.config.retry_interval_seconds

    async def get_token(self) -> str:
        self.config.require()
        now = self._clock()
        if token := self._vigente(now):
            return token
        if self._falla_reciente(now):
            raise ServiceTokenUnavailable("El último pedido de token de servicio falló hace instantes")
        async with self._lock:
            now = self._clock()
            if token := self._vigente(now):  # otra tarea lo obtuvo mientras esperábamos
                return token
            if self._falla_reciente(now):
                raise ServiceTokenUnavailable("El último pedido de token de servicio falló hace instantes")
            return await self._pedir()

    def invalidate(self, token: str) -> None:
        """Descarta `token` solo si sigue siendo el cacheado (no pisa uno nuevo de otra tarea)."""
        if self._token == token:
            self._token = None

    async def _pedir(self) -> str:
        cfg = self.config
        try:
            async with httpx.AsyncClient(timeout=cfg.timeout_seconds, transport=self._transport) as client:
                # El timeout de httpx es por fase (conexión, lectura...); `wait_for` acota el total.
                response = await asyncio.wait_for(
                    client.post(
                        cfg.token_url,
                        data={"grant_type": "client_credentials"},
                        auth=(cfg.client_id, cfg.client_secret),
                        headers=outgoing_headers(),
                    ),
                    cfg.timeout_seconds,
                )
        except (httpx.HTTPError, TimeoutError) as exc:
            return self._fallo(error_type=type(exc).__name__)
        if response.status_code != 200:
            try:
                error = response.json().get("error")
            except ValueError:
                error = None
            return self._fallo(status_code=response.status_code, error=error)
        try:
            body = response.json()
            token, expires_in = body["access_token"], int(body["expires_in"])
            if not isinstance(token, str) or not token or expires_in <= 0:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self._fallo(error="respuesta_invalida")
        self._token = token
        self._renew_at = self._clock() + expires_in * cfg.renew_ratio
        self._failed_at = None
        log.info("token_servicio_obtenido", client_id=cfg.client_id, expires_in=expires_in)
        return token

    def _fallo(self, **detalle) -> str:
        self._failed_at = self._clock()
        log.warning(
            "token_servicio_no_disponible", client_id=self.config.client_id, url=self.config.token_url, **detalle
        )
        raise ServiceTokenUnavailable("No se pudo obtener un token de servicio de identity")


class ServiceAuth(httpx.Auth):
    """`httpx.Auth` (solo `AsyncClient`) que adjunta el token de servicio y reintenta una vez ante 401."""

    requires_response_body = False

    def __init__(self, provider: ServiceTokenProvider) -> None:
        self.provider = provider

    async def async_auth_flow(self, request: httpx.Request) -> AsyncGenerator[httpx.Request, httpx.Response]:
        token = await self.provider.get_token()
        request.headers["Authorization"] = f"Bearer {token}"
        response = yield request
        if response.status_code == 401:
            self.provider.invalidate(token)
            token = await self.provider.get_token()
            request.headers["Authorization"] = f"Bearer {token}"
            yield request

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        raise RuntimeError("ServiceAuth solo funciona con httpx.AsyncClient")
        yield request  # pragma: no cover
