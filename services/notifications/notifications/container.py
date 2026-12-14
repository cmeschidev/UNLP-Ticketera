"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni consulta el JWKS de identity.
"""

from functools import cached_property, lru_cache

import redis
from sqlalchemy import Engine, create_engine

from notifications.application import casos as uc
from notifications.domain.canales import Canal
from notifications.domain.eventos import ContextoReglas, streams_con_regla
from notifications.domain.puertos import AvisoDeCola, CanalDeEnvio, CifradorDeSecretos, DirectorioDeContactos, Reloj
from notifications.fake_sms.bandeja import BandejaSms
from notifications.infrastructure.cifrado import CifradorFernet
from notifications.infrastructure.cola import AvisoRedis, EsperaDeAvisos, WorkerDeEntrega
from notifications.infrastructure.consumidor import ConsumidorDeEventos
from notifications.infrastructure.contactos import DirectorioIdentity
from notifications.infrastructure.email_smtp import CanalSmtp
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.infrastructure.resiliencia import crear_breaker
from notifications.infrastructure.sms_http import CanalSmsHttp
from notifications.infrastructure.sql import RelojDelSistema, SqlUnitOfWork
from notifications.settings import NotificationsSettings, load_settings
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
        settings: NotificationsSettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        redis_client: "redis.Redis | None" = None,
        key_provider: KeyProvider | None = None,
        canales: dict[Canal, CanalDeEnvio] | None = None,
        cifrador: CifradorDeSecretos | None = None,
        aviso: AvisoDeCola | None = None,
        directorio: DirectorioDeContactos | None = None,
        reloj: Reloj | None = None,
        service_tokens: ServiceTokenProvider | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self._engine = engine
        self._redis = redis_client
        self._key_provider = key_provider
        self._canales = canales or {}
        self._cifrador = cifrador
        self._aviso = aviso
        self._directorio = directorio
        self._reloj = reloj
        self._service_tokens = service_tokens

    @cached_property
    def engine(self) -> Engine:
        return self._engine or create_engine(self.settings.database_url, pool_pre_ping=True, pool_size=10)

    @cached_property
    def redis(self) -> "redis.Redis":
        return self._redis or crear_cliente_redis(self.settings.redis_url)

    @cached_property
    def redis_bytes(self) -> "redis.Redis":
        """Cliente sin decodificar: lo exige el almacenamiento en Redis de pybreaker."""
        return crear_cliente_redis(self.settings.redis_url, decode_responses=False)

    @cached_property
    def redis_consumo(self) -> "redis.Redis":
        """Cliente del consumidor: su timeout de socket supera el bloqueo de `XREADGROUP`."""
        return crear_cliente_redis(self.settings.redis_url, timeout_seconds=10)

    @cached_property
    def key_provider(self) -> KeyProvider:
        """Claves públicas de identity (JWKS), con un único caché para la API y las páginas."""
        return self._key_provider or JwksKeyProvider.from_config(self.auth_config)

    @cached_property
    def validator(self) -> TokenValidator:
        return TokenValidator(self.key_provider, issuer=self.auth_config.issuer)

    def authenticator(self) -> JwtAuthenticator:
        return JwtAuthenticator(self.auth_config, key_provider=self.key_provider)

    # --- notificaciones ---

    @cached_property
    def service_tokens(self) -> ServiceTokenProvider:
        """Token de servicio del cliente `notifications` (`SERVICE_CLIENT_ID`/`SERVICE_CLIENT_SECRET`)."""
        return self._service_tokens or ServiceTokenProvider.from_env()

    @cached_property
    def redis_espera(self) -> "redis.Redis":
        """Cliente del worker: su timeout de socket supera el bloqueo de `XREAD` (el intervalo de sondeo)."""
        return crear_cliente_redis(
            self.settings.redis_url, timeout_seconds=self.settings.intervalo_entrega_segundos + 5
        )

    @cached_property
    def canales(self) -> dict[Canal, CanalDeEnvio]:
        """Un adaptador por canal, cada uno con su circuit breaker: un canal caído no frena al otro."""
        s = self.settings
        canales: dict[Canal, CanalDeEnvio] = dict(self._canales)
        if Canal.EMAIL not in canales:
            canales[Canal.EMAIL] = CanalSmtp(
                s.smtp_host,
                s.smtp_port,
                s.remitente,
                crear_breaker("smtp", self.redis_bytes),
                timeout=s.smtp_timeout_segundos,
            )
        if Canal.SMS not in canales:
            canales[Canal.SMS] = CanalSmsHttp(
                s.sms_url, crear_breaker("sms", self.redis_bytes), timeout=s.sms_timeout_segundos
            )
        return canales

    @cached_property
    def cifrador(self) -> CifradorDeSecretos:
        return self._cifrador or CifradorFernet(self.settings.claves_cifrado)

    @cached_property
    def aviso(self) -> AvisoDeCola:
        return self._aviso or AvisoRedis(self.redis)

    @cached_property
    def bandeja_sms(self) -> BandejaSms:
        return BandejaSms(self.redis)

    @cached_property
    def directorio(self) -> DirectorioDeContactos:
        s = self.settings
        return self._directorio or DirectorioIdentity(
            s.identity_url,
            self.service_tokens,
            crear_breaker("identity", self.redis_bytes),
            timeout=s.identity_timeout_segundos,
        )

    @cached_property
    def deps(self) -> uc.Dependencias:
        s = self.settings
        return uc.Dependencias(
            uow=lambda: SqlUnitOfWork(self.engine),
            canales=self.canales,
            directorio=self.directorio,
            reloj=self._reloj or RelojDelSistema(),
            contexto_reglas=ContextoReglas(identity_ui_url=s.identity_ui_url, catalog_ui_url=s.catalog_ui_url),
            cifrador=self.cifrador,
            aviso=self.aviso,
            backoff_segundos=s.backoff_segundos,
            max_intentos=s.max_intentos,
            lote_entrega=s.lote_entrega,
        )

    def caso(self, cls: type):
        return cls(self.deps)

    @cached_property
    def consumidor(self) -> ConsumidorDeEventos:
        return ConsumidorDeEventos(
            self.redis_consumo,
            self.caso(uc.RegistrarNotificacionDeEvento),
            streams_con_regla(incluir_etapa_iii=self.settings.consumir_etapa_iii),
            reclamo_ms=self.settings.reclamo_segundos * 1000,
        )

    @cached_property
    def worker_entrega(self) -> WorkerDeEntrega:
        s = self.settings
        return WorkerDeEntrega(
            entregar=self.caso(uc.EntregarPendientes),
            lote=s.lote_entrega,
            espera=EsperaDeAvisos(self.redis_espera),
            intervalo=s.intervalo_entrega_segundos,
        )


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
