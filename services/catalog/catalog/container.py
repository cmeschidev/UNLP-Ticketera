"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni consulta el JWKS de identity.
"""

from collections.abc import Callable
from datetime import datetime
from functools import cached_property, lru_cache

import redis
from sqlalchemy import Engine, create_engine

from catalog.application.cache_listado import CacheDeListado, SinCacheDeListado
from catalog.domain.evento import ZONA_REFERENCIA
from catalog.domain.repositories import RepositorioEventos
from catalog.infrastructure.cache_listado import CacheDeListadoRedis
from catalog.infrastructure.redis_client import crear_cliente_redis
from catalog.infrastructure.sales_client import NotificadorSales
from catalog.infrastructure.sql import RepositorioEventosSQL
from catalog.settings import CatalogSettings, load_settings
from ticketera_auth import (
    AuthConfig,
    JwksKeyProvider,
    JwtAuthenticator,
    KeyProvider,
    ServiceClientConfig,
    ServiceTokenProvider,
    TokenValidator,
    get_auth_config,
    load_service_client_config,
)
from ticketera_logging import get_logger

log = get_logger("catalog.container")


class Container:
    def __init__(
        self,
        settings: CatalogSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        redis_client: redis.Redis | None = None,
        key_provider: KeyProvider | None = None,
        service_client: ServiceClientConfig | None = None,
        service_tokens: ServiceTokenProvider | None = None,
        notificador_sales: NotificadorSales | None = None,
        cache_listado: CacheDeListado | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self.service_client = service_client or load_service_client_config()
        self._engine = engine
        self._redis = redis_client
        self._key_provider = key_provider
        self._service_tokens = service_tokens
        self._notificador_sales = notificador_sales
        self._cache_listado = cache_listado

    @cached_property
    def engine(self) -> Engine:
        return self._engine or create_engine(self.settings.database_url, pool_pre_ping=True, pool_size=10)

    @cached_property
    def repositorio_eventos(self) -> RepositorioEventos:
        return RepositorioEventosSQL(self.engine)

    @cached_property
    def reloj(self) -> Callable[[], datetime]:
        """Hora actual en la zona de referencia para la landing; los tests la reemplazan por una fija."""
        return lambda: datetime.now(ZONA_REFERENCIA)

    @cached_property
    def reloj_publicacion(self) -> Callable[[], datetime]:
        """Reloj de la validación temporal; los tests pueden reemplazarlo por uno fijo."""
        return lambda: datetime.now(ZONA_REFERENCIA)

    @cached_property
    def redis(self) -> redis.Redis:
        return self._redis or crear_cliente_redis(self.settings.redis_url)

    # --- caché del listado público (etapa2-catalog-cache-listado) ------------------------------

    @cached_property
    def cache_redis(self) -> CacheDeListadoRedis:
        """Caché en Redis con un cliente propio: `CACHE_TIMEOUT_SEGUNDOS` es el plazo total de cada
        operación, resolución del nombre incluida. Existe aunque la caché esté apagada: las
        estadísticas leen sus contadores igual."""
        if isinstance(self._cache_listado, CacheDeListadoRedis):
            return self._cache_listado
        s = self.settings
        client = self._redis or crear_cliente_redis(
            s.redis_url,
            timeout_seconds=s.cache_timeout_segundos,
            connect_timeout_seconds=min(0.2, s.cache_timeout_segundos),
        )
        return CacheDeListadoRedis(client, plazo_segundos=s.cache_timeout_segundos)

    @cached_property
    def cache_listado(self) -> CacheDeListado:
        """La caché que usan `ListarEventos` y `PublicarEvento`: `cache_redis`, o
        `SinCacheDeListado` con `CATALOG_CACHE_HABILITADA=false`."""
        if self._cache_listado is not None:
            return self._cache_listado
        if not self.settings.cache_habilitada:
            log.warning("cache_deshabilitada", variable="CATALOG_CACHE_HABILITADA")
            return SinCacheDeListado()
        return self.cache_redis

    @cached_property
    def key_provider(self) -> KeyProvider:
        """Claves públicas de identity (JWKS), con un único caché para la API y las páginas."""
        return self._key_provider or JwksKeyProvider.from_config(self.auth_config)

    @cached_property
    def validator(self) -> TokenValidator:
        return TokenValidator(self.key_provider, issuer=self.auth_config.issuer)

    @cached_property
    def service_tokens(self) -> ServiceTokenProvider:
        """Token de servicio del cliente `catalog` (`SERVICE_CLIENT_ID`/`SERVICE_CLIENT_SECRET`)."""
        return self._service_tokens or ServiceTokenProvider(self.service_client)

    @cached_property
    def notificador_sales(self) -> NotificadorSales:
        """Notificación de publicación a sales; los tests pueden reemplazarla por un doble."""
        return self._notificador_sales or NotificadorSales(self.settings.sales_api_url, self.service_tokens)

    def authenticator(self) -> JwtAuthenticator:
        return JwtAuthenticator(self.auth_config, key_provider=self.key_provider)


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
