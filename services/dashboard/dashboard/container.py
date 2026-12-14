"""Composición del dashboard: configuración, autenticación, token de servicio, caché y caso de uso.

`get_container()` devuelve un único container por proceso: la API y las páginas comparten la caché de
las consultas a los servicios.
"""

from functools import cached_property, lru_cache

import httpx

from dashboard.application.armar_panel import ArmarPanel
from dashboard.infrastructure.cache import CacheDeConsultas
from dashboard.infrastructure.fuente_http import FuenteHttp
from dashboard.settings import DashboardSettings, load_settings
from ticketera_auth import (
    AuthConfig,
    JwksKeyProvider,
    JwtAuthenticator,
    KeyProvider,
    ServiceTokenProvider,
    TokenValidator,
    get_auth_config,
)


class Container:
    def __init__(
        self,
        settings: DashboardSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        key_provider: KeyProvider | None = None,
        service_tokens: ServiceTokenProvider | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self._key_provider = key_provider
        self._service_tokens = service_tokens
        self._transport = transport

    @cached_property
    def key_provider(self) -> KeyProvider:
        """Claves públicas de identity (JWKS), con un único caché para la API y las páginas."""
        return self._key_provider or JwksKeyProvider.from_config(self.auth_config)

    @cached_property
    def validator(self) -> TokenValidator:
        return TokenValidator(self.key_provider, issuer=self.auth_config.issuer)

    def authenticator(self) -> JwtAuthenticator:
        return JwtAuthenticator(self.auth_config, key_provider=self.key_provider)

    @cached_property
    def service_tokens(self) -> ServiceTokenProvider:
        """Token de servicio del cliente `dashboard` (`SERVICE_CLIENT_ID`/`SERVICE_CLIENT_SECRET`)."""
        return self._service_tokens or ServiceTokenProvider.from_env()

    @cached_property
    def cache(self) -> CacheDeConsultas:
        return CacheDeConsultas(self.settings.cache_segundos)

    @cached_property
    def fuente(self) -> FuenteHttp:
        return FuenteHttp(
            self.service_tokens,
            self.cache,
            timeout_segundos=self.settings.timeout_segundos,
            mailpit_url=self.settings.mailpit_url,
            token_timeout_segundos=self.settings.token_timeout_segundos,
            transport=self._transport,
        )

    @cached_property
    def armar_panel(self) -> ArmarPanel:
        return ArmarPanel(self.fuente, self.settings.servicios)


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
