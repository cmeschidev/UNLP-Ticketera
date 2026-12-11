"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni consulta el JWKS de identity.
"""

from datetime import UTC, datetime, timedelta
from functools import cached_property, lru_cache

import httpx
import redis
from sqlalchemy import Engine, create_engine

from payments.application import casos as uc
from payments.domain.comision import PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.fake_gateways.fallas import FallasStore
from payments.fake_gateways.servicio import FakeGatewayService
from payments.fake_gateways.webhooks import EnviadorDeWebhooks
from payments.infrastructure.firma_checkout import FirmaHmac
from payments.infrastructure.gateways import TIMEOUT, GatewayResiliente, HttpGateway, RegistroDeGateways, crear_breaker
from payments.infrastructure.outbox import OutboxRelay
from payments.infrastructure.redis_client import crear_cliente_redis
from payments.infrastructure.sql import SqlUnitOfWork
from payments.settings import GATEWAYS, PaymentsSettings, load_settings
from ticketera_auth import (
    AuthConfig,
    JwksKeyProvider,
    JwtAuthenticator,
    KeyProvider,
    ServiceTokenProvider,
    TokenValidator,
    get_auth_config,
)


class SystemClock:
    def ahora(self) -> datetime:
        return datetime.now(UTC)


class Container:
    def __init__(
        self,
        settings: PaymentsSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        redis_client: redis.Redis | None = None,
        key_provider: KeyProvider | None = None,
        gateway_transport: httpx.BaseTransport | None = None,
        webhook_transport: httpx.AsyncBaseTransport | None = None,
        reintentar_con_espera: bool = True,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self._engine = engine
        self._redis = redis_client
        self._key_provider = key_provider
        self._gateway_transport = gateway_transport
        self._webhook_transport = webhook_transport
        self._reintentar_con_espera = reintentar_con_espera

    @cached_property
    def engine(self) -> Engine:
        return self._engine or create_engine(self.settings.database_url, pool_pre_ping=True, pool_size=10)

    @cached_property
    def redis(self) -> redis.Redis:
        return self._redis or crear_cliente_redis(self.settings.redis_url)

    @cached_property
    def redis_bytes(self) -> "redis.Redis":
        """Cliente sin decodificar: lo exige el almacenamiento en Redis de pybreaker."""
        return crear_cliente_redis(self.settings.redis_url, decode_responses=False)

    # --- gateways ---

    @cached_property
    def fallas(self) -> FallasStore:
        return FallasStore(self.redis)

    @cached_property
    def fake_gateways(self) -> FakeGatewayService:
        return FakeGatewayService(self.engine, self.settings.public_ui_url)

    @cached_property
    def enviador_webhooks(self) -> EnviadorDeWebhooks:
        s = self.settings
        return EnviadorDeWebhooks(s.api_interna_url, s.webhook_secrets, self.fallas, transport=self._webhook_transport)

    @cached_property
    def gateways(self) -> RegistroDeGateways:
        s = self.settings
        client = httpx.Client(timeout=TIMEOUT, transport=self._gateway_transport)
        return RegistroDeGateways(
            [
                GatewayResiliente(
                    HttpGateway(nombre, s.api_interna_url, s.webhook_secrets[nombre], client=client),
                    crear_breaker(nombre, self.redis_bytes),
                    esperar=self._reintentar_con_espera,
                )
                for nombre in GATEWAYS
            ]
        )

    @cached_property
    def deps(self) -> uc.Dependencias:
        s = self.settings
        return uc.Dependencias(
            uow=lambda: SqlUnitOfWork(self.engine),
            gateways=self.gateways,
            reloj=SystemClock(),
            politica=PoliticaDeComision(s.comision_porcentaje, Dinero.de(s.comision_fija)),
            vencimiento=timedelta(minutes=s.vencimiento_minutos),
            dias_retencion=s.dias_retencion,
            public_ui_url=s.public_ui_url,
            return_url_origins=s.return_url_origins,
            firma=FirmaHmac(s.checkout_token_secret),
        )

    @cached_property
    def service_tokens(self) -> ServiceTokenProvider:
        """Token de servicio del simulador (`SERVICE_CLIENT_ID`/`SERVICE_CLIENT_SECRET`)."""
        return ServiceTokenProvider.from_env()

    @cached_property
    def relay(self) -> OutboxRelay:
        return OutboxRelay(self.engine, self.redis)

    def caso(self, cls: type):
        return cls(self.deps)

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
