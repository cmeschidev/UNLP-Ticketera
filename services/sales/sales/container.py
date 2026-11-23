"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni consulta el JWKS de identity.
"""

from functools import cached_property, lru_cache

import httpx
import pybreaker
import redis
from sqlalchemy import Engine, create_engine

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

from sales.application.reservas import ConsultarReserva, ReservarEntradas, VencerReservas
from sales.domain.puertos import CatalogoDeEventos, LocksRapidos
from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker
from sales.infrastructure.locks_redis import LocksRedis
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.infrastructure.reservas_sql import RegistroDeIntentosSql, UnidadDeTrabajoReservasSql
from sales.infrastructure.sql import LecturaSql, UnidadDeTrabajoSql
from sales.settings import SalesSettings, load_settings


class Container:
    def __init__(
        self,
        settings: SalesSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        redis_client: redis.Redis | None = None,
        key_provider: KeyProvider | None = None,
        service_client: ServiceClientConfig | None = None,
        service_tokens: ServiceTokenProvider | None = None,
        catalogo: CatalogoDeEventos | None = None,
        locks: LocksRapidos | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self.service_client = service_client or load_service_client_config()
        self._engine = engine
        self._redis = redis_client
        self._key_provider = key_provider
        self._service_tokens = service_tokens
        self._catalogo = catalogo
        self._locks = locks

    @cached_property
    def engine(self) -> Engine:
        return self._engine or create_engine(self.settings.database_url, pool_pre_ping=True, pool_size=10)

    @cached_property
    def redis(self) -> redis.Redis:
        return self._redis or crear_cliente_redis(self.settings.redis_url)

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
        """Token de servicio del cliente `sales` (`SERVICE_CLIENT_ID`/`SERVICE_CLIENT_SECRET`)."""
        return self._service_tokens or ServiceTokenProvider(self.service_client)

    @cached_property
    def uow(self) -> UnidadDeTrabajoSql:
        return UnidadDeTrabajoSql(self.engine)

    @cached_property
    def lectura(self) -> LecturaSql:
        return LecturaSql(self.engine)

    # --- reservas ---------------------------------------------------------------------------

    @cached_property
    def uow_reservas(self) -> UnidadDeTrabajoReservasSql:
        return UnidadDeTrabajoReservasSql(self.engine)

    @cached_property
    def locks(self) -> LocksRapidos:
        """Locks rápidos con un cliente de Redis propio y timeout corto (0,2 s, design D3)."""
        return self._locks or LocksRedis(crear_cliente_redis(self.settings.redis_url, timeout_seconds=0.2))

    @cached_property
    def registro_intentos(self) -> RegistroDeIntentosSql:
        return RegistroDeIntentosSql(self.engine)

    def reservar(self) -> ReservarEntradas:
        s = self.settings
        return ReservarEntradas(
            self.uow_reservas,
            self.lectura,
            self.locks,
            self.registro_intentos,
            ttl_minutos=s.reserva_ttl_minutos,
            max_entradas=s.reserva_max_entradas,
            espera_lock_sector_ms=s.reserva_lock_espera_ms,
        )

    def consultar_reserva(self) -> ConsultarReserva:
        return ConsultarReserva(self.uow_reservas)

    def vencer_reservas(self) -> VencerReservas:
        return VencerReservas(self.uow_reservas)

    @cached_property
    def _catalog_http_client(self) -> httpx.Client:
        t = self.settings.catalog_timeout_seconds
        return httpx.Client(timeout=httpx.Timeout(t, connect=min(2.0, t)))

    @cached_property
    def catalog_breaker(self) -> pybreaker.CircuitBreaker:
        try:
            client = crear_cliente_redis(self.settings.redis_url, decode_responses=False)
        except redis.RedisError:
            client = None
        return crear_breaker(client)

    async def catalogo(self) -> CatalogoDeEventos:
        """Adaptador de catalog para una sincronización. Pide (o reutiliza) el token de servicio de
        forma asíncrona, antes de entrar a la transacción. Lanza `ServiceTokenUnavailable` o
        `AuthConfigError`."""
        if self._catalogo is not None:
            return self._catalogo
        token = await self.service_tokens.get_token()
        self._ultimo_token = token
        http = CatalogoHttp(self.settings.catalog_api_url, token=lambda: token, client=self._catalog_http_client)
        return CatalogoResiliente(http, self.catalog_breaker)

    def invalidar_token_de_servicio(self) -> None:
        if token := getattr(self, "_ultimo_token", None):
            self.service_tokens.invalidate(token)


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
