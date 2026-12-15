"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni consulta el JWKS de identity.
"""

from functools import cached_property, lru_cache

from sqlalchemy import Engine, create_engine

from recommendations.application import casos as uc
from recommendations.application.motor import DependenciasMotor
from recommendations.domain.puertos import CacheDeDatos, ClienteVentas, ProveedorDeCandidatos, Reloj
from recommendations.infrastructure.cache import CacheRedis, ProveedorConCache, VentasConCache
from recommendations.infrastructure.catalogo_http import CatalogoHttp
from recommendations.infrastructure.redis_client import crear_cliente_redis
from recommendations.infrastructure.sql import RelojDelSistema, SqlUnitOfWork
from recommendations.infrastructure.ventas_http import VentasHttp
from recommendations.settings import RecommendationsSettings, load_settings
from ticketera_auth import (
    AuthConfig,
    JwksKeyProvider,
    JwtAuthenticator,
    KeyProvider,
    ServiceTokenProvider,
    TokenValidator,
    get_auth_config,
)
from ticketera_logging import get_logger

log = get_logger("recommendations.container")


class Container:
    def __init__(
        self,
        settings: RecommendationsSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        key_provider: KeyProvider | None = None,
        reloj: Reloj | None = None,
        service_tokens: ServiceTokenProvider | None = None,
        proveedor: ProveedorDeCandidatos | None = None,
        ventas: ClienteVentas | None = None,
        cache: CacheDeDatos | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self._engine = engine
        self._key_provider = key_provider
        self._reloj = reloj
        self._service_tokens = service_tokens
        self._proveedor = proveedor
        self._ventas = ventas
        self._cache = cache

    @cached_property
    def engine(self) -> Engine:
        return self._engine or create_engine(self.settings.database_url, pool_pre_ping=True, pool_size=10)

    @cached_property
    def key_provider(self) -> KeyProvider:
        """Claves públicas de identity (JWKS), con un único caché para la API."""
        return self._key_provider or JwksKeyProvider.from_config(self.auth_config)

    @cached_property
    def validator(self) -> TokenValidator:
        return TokenValidator(self.key_provider, issuer=self.auth_config.issuer)

    def authenticator(self) -> JwtAuthenticator:
        return JwtAuthenticator(self.auth_config, key_provider=self.key_provider)

    @cached_property
    def service_tokens(self) -> ServiceTokenProvider:
        """Token del cliente `recommendations` (roles `catalog:reader`,
        `sales:recommendations_reader`), para catalog y sales en el motor."""
        return self._service_tokens or ServiceTokenProvider.from_env()

    @cached_property
    def reloj(self) -> Reloj:
        return self._reloj or RelojDelSistema()

    @cached_property
    def cache(self) -> CacheDeDatos | None:
        """Caché compartida (ADR-0003) o `None` si está deshabilitada por configuración."""
        if not self.settings.cache_habilitada:
            log.warning("cache_deshabilitada_por_configuracion")
            return None
        if self._cache is not None:
            return self._cache
        cliente = crear_cliente_redis(
            self.settings.redis_url,
            timeout_seconds=self.settings.cache_timeout_segundos,
            connect_timeout_seconds=min(0.2, self.settings.cache_timeout_segundos),
        )
        return CacheRedis(cliente, plazo_segundos=self.settings.cache_timeout_segundos)

    @cached_property
    def deps(self) -> uc.Dependencias:
        return uc.Dependencias(
            uow=lambda: SqlUnitOfWork(self.engine),
            reloj=self.reloj,
            retencion_vistas_dias=self.settings.retencion_vistas_dias,
            cache=self.cache,
        )

    def caso(self, cls: type):
        return cls(self.deps)

    @cached_property
    def proveedor_catalogo(self) -> ProveedorDeCandidatos:
        interno = self._proveedor or CatalogoHttp(
            self.settings.catalog_url, self.service_tokens, timeout_seconds=float(self.settings.timeout_segundos)
        )
        cache = self.cache
        if cache is None or self._proveedor is not None:
            return interno
        return ProveedorConCache(
            interno,
            cache,  # type: ignore[arg-type]
            self.reloj,
            ttl_segundos=self.settings.cache_ttl_segundos,
            antiguedad_maxima_segundos=self.settings.fallback_candidatos_max_segundos,
        )

    @cached_property
    def cliente_ventas(self) -> ClienteVentas:
        interno = self._ventas or VentasHttp(
            self.settings.sales_url, self.service_tokens, timeout_seconds=float(self.settings.timeout_segundos)
        )
        cache = self.cache
        if cache is None or self._ventas is not None:
            return interno
        return VentasConCache(interno, cache, ttl_segundos=self.settings.cache_ttl_segundos)  # type: ignore[arg-type]

    @cached_property
    def motor_deps(self) -> DependenciasMotor:
        return DependenciasMotor(
            uow=lambda: SqlUnitOfWork(self.engine),
            reloj=self.reloj,
            proveedor=self.proveedor_catalogo,
            ventas=self.cliente_ventas,
            ventana_perfil_dias=self.settings.ventana_perfil_dias,
            ventana_perfil_max_dias=self.settings.ventana_perfil_max_dias,
            maximo_candidatos=self.settings.maximo_candidatos,
            cache=self.cache,
            cache_ttl_segundos=self.settings.cache_ttl_segundos,
        )


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
