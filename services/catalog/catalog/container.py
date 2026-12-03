"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni consulta el JWKS de identity.
"""

from collections.abc import Callable
from datetime import datetime
from functools import cached_property, lru_cache

import redis
from sqlalchemy import Engine, create_engine

from catalog.domain.evento import ZONA_REFERENCIA
from catalog.domain.repositories import RepositorioEventos
from catalog.infrastructure.redis_client import crear_cliente_redis
from catalog.infrastructure.sql import RepositorioEventosSQL
from catalog.settings import CatalogSettings, load_settings
from ticketera_auth import AuthConfig, JwksKeyProvider, JwtAuthenticator, KeyProvider, TokenValidator, get_auth_config


class Container:
    def __init__(
        self,
        settings: CatalogSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        redis_client: redis.Redis | None = None,
        key_provider: KeyProvider | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self._engine = engine
        self._redis = redis_client
        self._key_provider = key_provider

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

    @cached_property
    def key_provider(self) -> KeyProvider:
        """Claves públicas de identity (JWKS), con un único caché para la API y las páginas."""
        return self._key_provider or JwksKeyProvider.from_config(self.auth_config)

    @cached_property
    def validator(self) -> TokenValidator:
        return TokenValidator(self.key_provider, issuer=self.auth_config.issuer)

    def authenticator(self) -> JwtAuthenticator:
        return JwtAuthenticator(self.auth_config, key_provider=self.key_provider)


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
