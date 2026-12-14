"""Raíz de composición: arma la infraestructura y los casos de uso.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni lee la clave de firma.
"""

from datetime import UTC, datetime, timedelta
from functools import cached_property, lru_cache

import redis
from sqlalchemy import Engine, create_engine

from identity.application import use_cases as uc
from identity.domain.cliente_servicio import SUB_PREFIX
from identity.infrastructure.notificaciones import NotificacionesHttp
from identity.infrastructure.outbox import OutboxRelay
from identity.infrastructure.ratelimit import RedisRateLimiter, crear_cliente_redis
from identity.infrastructure.security import Argon2Hasher, JwtTokenIssuer, load_or_create_signing_key
from identity.infrastructure.sql import SqlUnitOfWork
from identity.settings import IdentitySettings, load_settings
from ticketera_auth import AuthConfig, JwtAuthenticator, StaticKeyProvider, TokenValidator, get_auth_config
from ticketera_logging import AuthResult
from ticketera_ui import MenuConfig


class SystemClock:
    def ahora(self) -> datetime:
        return datetime.now(UTC)


class Container:
    def __init__(
        self,
        settings: IdentitySettings | None = None,
        auth_config: AuthConfig | None = None,
        *,
        engine: Engine | None = None,
        redis_client: redis.Redis | None = None,
        menu_config: MenuConfig | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.auth_config = auth_config or get_auth_config()
        self.menu_config = menu_config or MenuConfig.from_env(auth=self.auth_config)
        self._engine = engine
        self._redis = redis_client

    # --- infraestructura ---

    @cached_property
    def engine(self) -> Engine:
        return self._engine or create_engine(self.settings.database_url, pool_pre_ping=True, pool_size=10)

    @cached_property
    def redis(self) -> redis.Redis:
        return self._redis or crear_cliente_redis(self.settings.redis_url)

    @cached_property
    def issuer(self) -> JwtTokenIssuer:
        key = load_or_create_signing_key(self.settings.signing_key_path)
        return JwtTokenIssuer(
            key,
            issuer=self.auth_config.issuer,
            ttl_seconds=self.settings.access_token_ttl_seconds,
            service_ttl_seconds=self.settings.service_token_ttl_seconds,
        )

    @cached_property
    def validator(self) -> TokenValidator:
        """Valida con la clave propia: identity no se consulta a sí mismo por HTTP."""
        return TokenValidator(StaticKeyProvider(self.issuer.jwks), issuer=self.auth_config.issuer)

    @cached_property
    def deps(self) -> uc.Dependencias:
        return uc.Dependencias(
            uow=lambda: SqlUnitOfWork(self.engine),
            hasher=Argon2Hasher(),
            tokens=self.issuer,
            limiter=self.limiter,
            clock=SystemClock(),
            refresh_ttl=timedelta(seconds=self.settings.refresh_token_ttl_seconds),
            gracia=timedelta(seconds=self.settings.refresh_reuse_grace_seconds),
            roles_administrados={c.client_id: c.managed_roles for c in self.settings.service_clients},
            origenes_permitidos=frozenset(self.auth_config.allowed_origins),
            notificador=self.notificador,
            url_restablecer=f"{self.auth_config.identity_ui_url}/restablecer",
        )

    @cached_property
    def limiter(self) -> RedisRateLimiter:
        s = self.settings
        return RedisRateLimiter(
            self.redis,
            ip_limit=s.login_intentos_por_ip,
            ip_window_seconds=s.login_ventana_ip_segundos,
            email_limit=s.login_fallos_por_email,
            email_window_seconds=s.login_ventana_email_segundos,
        )

    @cached_property
    def notificador(self) -> NotificacionesHttp:
        return NotificacionesHttp(self.settings.notifications_url, token=self.token_para_notificaciones)

    def token_para_notificaciones(self) -> str | None:
        """Token de servicio firmado acá mismo para el cliente propio de identity (`notifications:send`).

        `None` si ese cliente no está configurado: el envío falla de forma controlada.
        """
        cliente = next(
            (c for c in self.settings.service_clients if c.client_id == self.settings.notifications_client_id), None
        )
        if cliente is None or "notifications:send" not in cliente.roles:
            return None
        return self.issuer.emitir_servicio(SUB_PREFIX + cliente.client_id, cliente.roles).token

    @cached_property
    def relay(self) -> OutboxRelay:
        return OutboxRelay(self.engine, self.redis)

    @cached_property
    def iniciar_sesion(self) -> uc.IniciarSesion:
        return uc.IniciarSesion(self.deps)  # guarda el hash fijo entre requests

    @cached_property
    def emitir_token_servicio(self) -> uc.EmitirTokenDeServicio:
        return uc.EmitirTokenDeServicio(self.deps)  # guarda el hash fijo entre requests

    def caso(self, cls: type):
        return cls(self.deps)

    # --- arranque ---

    def bootstrap(self) -> None:
        """Carga la clave de firma, asegura el admin inicial y los datos demo y sincroniza los
        clientes de servicio."""
        _ = self.issuer
        s = self.settings
        uc.AsegurarAdminInicial(self.deps)(email=s.admin_email, password=s.admin_password, nombre=s.admin_nombre)
        uc.AsegurarUsuariosDemo(self.deps)(activado=s.demo_data)
        uc.SincronizarClientesDeServicio(self.deps)(s.service_clients)

    def authenticator(self) -> "LazyJwtAuthenticator":
        return LazyJwtAuthenticator(self)


class LazyJwtAuthenticator:
    """`JwtAuthenticator` con la clave propia, creado en el primer request (no al importar)."""

    def __init__(self, container: Container) -> None:
        self.container = container
        self._inner: JwtAuthenticator | None = None

    async def __call__(self, headers: dict[str, str]) -> AuthResult:
        if self._inner is None:
            c = self.container
            self._inner = JwtAuthenticator(c.auth_config, key_provider=StaticKeyProvider(c.issuer.jwks))
        return await self._inner(headers)


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
