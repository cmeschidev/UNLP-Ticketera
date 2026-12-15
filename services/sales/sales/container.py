"""Raíz de composición: arma la infraestructura del servicio.

Todo se crea de forma perezosa: importar la app (por ejemplo, en `reflex export` durante el
build de la imagen) no conecta a la base ni a Redis ni consulta el JWKS de identity.
"""

import asyncio
from datetime import timedelta
from functools import cached_property, lru_cache

import httpx
import pybreaker
import redis
from sqlalchemy import Engine, create_engine

from sales.application.comprador import ConsultarComprador, GuardarComprador, ReenviarCodigo, VerificarCodigo
from sales.application.compras import (
    ActualizarCompra,
    ConsultarCompraPorCodigo,
    ConsultarOrden,
    ConsultarPagosEnCurso,
    ConsultarTickets,
    EnviarConfirmaciones,
    IniciarCheckout,
)
from sales.application.inventario import ConsultarDisponibilidad, SincronizarCatalogo, SincronizarInventario
from sales.application.reservas import (
    ConsultarReserva,
    ListarReservasDelUsuario,
    ReservarEntradas,
    TokenParaEntregar,
    VencerReservas,
)
from sales.domain.codigo_compra import CodigosDeCompra
from sales.domain.comprador import CodigosDeVerificacion
from sales.domain.listado import ParametrosProvisorios
from sales.domain.puertos import (
    CacheDeInventario,
    CatalogoDeEventos,
    CuentasDeIdentity,
    LimitadorDeConsultas,
    LimitadorDeInvitados,
    ListadoDeEventos,
    LocksRapidos,
    Notificador,
    PasarelaDePagos,
    SinCache,
)
from sales.infrastructure.cache_inventario import OPERACIONES_EN_CURSO, CacheDeInventarioRedis
from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker
from sales.infrastructure.compras_sql import LecturaDeComprasSql, UnidadDeTrabajoComprasSql
from sales.infrastructure.identity_client import CuentasHttp
from sales.infrastructure.limitador_redis import LimitadorMiCompra, LimitadorRedis, Limite
from sales.infrastructure.locks_redis import LocksRedis
from sales.infrastructure.notifications_client import NotificacionesHttp, NotificadorSinToken
from sales.infrastructure.payments_client import PagosHttp, PagosResiliente, TokenDeServicio
from sales.infrastructure.payments_client import crear_breaker as crear_breaker_pagos
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.infrastructure.reservas_sql import RegistroDeIntentosSql, UnidadDeTrabajoReservasSql
from sales.infrastructure.sql import LecturaSql, UnidadDeTrabajoSql
from sales.settings import SalesSettings, load_settings
from ticketera_auth import (
    AuthConfig,
    AuthConfigError,
    JwksKeyProvider,
    JwtAuthenticator,
    KeyProvider,
    ServiceClientConfig,
    ServiceTokenProvider,
    ServiceTokenUnavailable,
    TokenValidator,
    get_auth_config,
    load_service_client_config,
)
from ticketera_logging import get_logger

log = get_logger("sales.container")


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
        catalogo: CatalogoResiliente | None = None,
        locks: LocksRapidos | None = None,
        pagos: PasarelaDePagos | None = None,
        limitador: LimitadorDeInvitados | None = None,
        notificador: Notificador | None = None,
        limitador_mi_compra: LimitadorDeConsultas | None = None,
        cuentas: CuentasDeIdentity | None = None,
        cache: CacheDeInventario | None = None,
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
        self._pagos = pagos
        self._limitador = limitador
        self._notificador = notificador
        self._limitador_mi_compra = limitador_mi_compra
        self._cuentas = cuentas
        self._cache = cache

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

    # --- caché de la disponibilidad (etapa2-sales-cache-disponibilidad, design D5) -------------

    @cached_property
    def cache_redis(self) -> CacheDeInventarioRedis:
        """Caché en Redis con un cliente propio: `CACHE_TIMEOUT_SEGUNDOS` es el plazo total de cada
        operación, DNS incluido (design D9), y el pool tiene tantas conexiones como operaciones en
        curso. Existe aunque la caché esté apagada: las estadísticas leen sus contadores igual."""
        if isinstance(self._cache, CacheDeInventarioRedis):
            return self._cache
        s = self.settings
        client = crear_cliente_redis(
            s.redis_url,
            timeout_seconds=s.cache_timeout_segundos,
            connect_timeout_seconds=min(0.2, s.cache_timeout_segundos),
            decode_responses=False,
            max_connections=OPERACIONES_EN_CURSO,
        )
        return CacheDeInventarioRedis(client, plazo_segundos=s.cache_timeout_segundos)

    @cached_property
    def cache_inventario(self) -> CacheDeInventario:
        """La caché que usan los casos de uso: `cache_redis`, o `SinCache` con
        `SALES_CACHE_HABILITADA=false`."""
        if self._cache is not None:
            return self._cache
        if not self.settings.cache_habilitada:
            log.warning("cache_deshabilitada", variable="SALES_CACHE_HABILITADA")
            return SinCache()
        return self.cache_redis

    def consultar_disponibilidad(self) -> ConsultarDisponibilidad:
        return ConsultarDisponibilidad(self.lectura, self.cache_inventario)

    def sincronizar_inventario(self) -> SincronizarInventario:
        return SincronizarInventario(self.uow, cache=self.cache_inventario)

    # --- reservas ---------------------------------------------------------------------------

    @cached_property
    def uow_reservas(self) -> UnidadDeTrabajoReservasSql:
        return UnidadDeTrabajoReservasSql(self.engine)

    @cached_property
    def locks(self) -> LocksRapidos:
        """Locks rápidos con un cliente de Redis propio y timeout corto (0,2 s, design D3)."""
        return self._locks or LocksRedis(crear_cliente_redis(self.settings.redis_url, timeout_seconds=0.2))

    @cached_property
    def limitador_invitados(self) -> LimitadorDeInvitados:
        """Límites por IP de los invitados, con un cliente de Redis de timeout corto (design D5 de
        etapa2-sales-reserva-invitado): si Redis no responde, la reserva sigue sin ellos."""
        if self._limitador is not None:
            return self._limitador
        s = self.settings
        return LimitadorRedis(
            crear_cliente_redis(s.redis_url, timeout_seconds=0.2),
            {
                "reservas": Limite(s.invitado_reservas_por_ip, s.invitado_reservas_ventana_minutos * 60),
                "tokens": Limite(s.invitado_tokens_por_ip, s.invitado_tokens_ventana_minutos * 60),
            },
        )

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
            limitador=self.limitador_invitados,
            max_reservas_activas_invitado=s.invitado_max_reservas_activas,
            vigencia_token_horas=s.invitado_token_ttl_horas,
            cache=self.cache_inventario,
        )

    def token_para_entregar(self) -> TokenParaEntregar:
        return TokenParaEntregar(self.uow_reservas)

    def consultar_reserva(self) -> ConsultarReserva:
        return ConsultarReserva(self.uow_compras)

    def listar_reservas_del_usuario(self) -> ListarReservasDelUsuario:
        return ListarReservasDelUsuario(self.uow_compras)

    def vencer_reservas(self) -> VencerReservas:
        return VencerReservas(self.uow_reservas, lectura_inventario=self.lectura, cache=self.cache_inventario)

    # --- compras ------------------------------------------------------------------------------

    @cached_property
    def uow_compras(self) -> UnidadDeTrabajoComprasSql:
        return UnidadDeTrabajoComprasSql(self.engine)

    @cached_property
    def lectura_compras(self) -> LecturaDeComprasSql:
        return LecturaDeComprasSql(self.engine)

    def iniciar_checkout(self) -> IniciarCheckout:
        return IniciarCheckout(self.uow_compras, sales_ui_url=self.settings.sales_ui_url, cuentas=self.cuentas_identity)

    @cached_property
    def cuentas_identity(self) -> CuentasDeIdentity:
        """Nombre y email de la cuenta para la confirmación (etapa2-sales-compra-confirmada, design D5)."""
        if self._cuentas is not None:
            return self._cuentas
        return CuentasHttp(self.settings.identity_api_url)

    @cached_property
    def limitador_mi_compra(self) -> LimitadorDeConsultas:
        """Intentos fallidos de "Ver mi compra" (design D6), con un cliente de Redis de timeout corto:
        si Redis no responde, la consulta sigue sin límites."""
        if self._limitador_mi_compra is not None:
            return self._limitador_mi_compra
        s = self.settings
        return LimitadorMiCompra(
            crear_cliente_redis(s.redis_url, timeout_seconds=0.2),
            Limite(s.mi_compra_intentos, s.mi_compra_ventana_minutos * 60),
        )

    def consultar_compra_por_codigo(self) -> ConsultarCompraPorCodigo:
        return ConsultarCompraPorCodigo(self.lectura_compras, self.limitador_mi_compra, self.codigos_compra)

    def consultar_pagos_en_curso(self) -> ConsultarPagosEnCurso:
        return ConsultarPagosEnCurso(
            self.uow_compras,
            sales_ui_url=self.settings.sales_ui_url,
            codigos=self.codigos_compra,
            lectura_inventario=self.lectura,
            cache=self.cache_inventario,
        )

    def actualizar_compra(self) -> ActualizarCompra:
        return ActualizarCompra(
            self.uow_compras,
            self.lectura_compras,
            codigos=self.codigos_compra,
            lectura_inventario=self.lectura,
            cache=self.cache_inventario,
        )

    @cached_property
    def codigos_compra(self) -> CodigosDeCompra:
        """Códigos de compra con `SALES_COMPRA_SECRET` (etapa2-sales-compra-confirmada, design D1)."""
        return CodigosDeCompra(self.settings.compra_secret)

    def enviar_confirmaciones(self) -> EnviarConfirmaciones:
        return EnviarConfirmaciones(
            self.uow_compras,
            self.lectura_compras,
            sales_ui_url=self.settings.sales_ui_url,
            codigos=self.codigos_compra,
        )

    def consultar_orden(self) -> ConsultarOrden:
        return ConsultarOrden(self.lectura_compras)

    def consultar_tickets(self) -> ConsultarTickets:
        return ConsultarTickets(self.lectura_compras)

    # --- comprador invitado (etapa2-sales-checkout-invitado) -------------------------------------

    @cached_property
    def codigos(self) -> CodigosDeVerificacion:
        return CodigosDeVerificacion(self.settings.verificacion_secret)

    def _caso_comprador(self, cls):
        return cls(self.uow_compras, self.codigos, verificacion_email=self.settings.verificacion_email)

    def guardar_comprador(self) -> GuardarComprador:
        return self._caso_comprador(GuardarComprador)

    def reenviar_codigo(self) -> ReenviarCodigo:
        return self._caso_comprador(ReenviarCodigo)

    def verificar_codigo(self) -> VerificarCodigo:
        return self._caso_comprador(VerificarCodigo)

    def consultar_comprador(self) -> ConsultarComprador:
        return self._caso_comprador(ConsultarComprador)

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

    @cached_property
    def provisorios(self) -> ParametrosProvisorios:
        """Datos que sales completa mientras el listado de catalog no los trae (design D2)."""
        return ParametrosProvisorios(
            duracion=timedelta(hours=self.settings.duracion_evento_horas),
            owner_id=self.settings.owner_provisorio_id,
        )

    async def catalogo(self) -> CatalogoDeEventos | ListadoDeEventos:
        """Cliente de catalog, con reintentos y circuit breaker. El listado es público (sin token,
        design D1); la consulta individual por evento usa el token de servicio (`catalog:reader`).
        Sin token disponible devuelve el cliente sin token: el listado sigue funcionando y la
        consulta individual fallará como rechazo, sin tumbar la reconciliación periódica. Ese
        cliente no se guarda: la llamada siguiente vuelve a pedir el token, así un arranque con
        identity todavía caído no deja a sales sin token hasta reiniciarse."""
        if self._catalogo is not None:
            return self._catalogo
        try:
            valor = await self.service_tokens.get_token()
            token = TokenDeServicio(valor, self._renovar_token, asyncio.get_running_loop())
        except (ServiceTokenUnavailable, AuthConfigError):
            token = None
        http = CatalogoHttp(
            self.settings.catalog_api_url,
            provisorios=self.provisorios,
            client=self._catalog_http_client,
            token=token,
        )
        catalogo = CatalogoResiliente(http, self.catalog_breaker)
        if token is not None:
            self._catalogo = catalogo
        return catalogo

    async def sincronizar_catalogo(self) -> SincronizarCatalogo:
        return SincronizarCatalogo(self.uow, await self.catalogo(), self.provisorios, cache=self.cache_inventario)

    # --- payments --------------------------------------------------------------------------------

    @cached_property
    def _payments_http_client(self) -> httpx.Client:
        t = self.settings.payments_timeout_seconds
        return httpx.Client(timeout=httpx.Timeout(t, connect=min(2.0, t)))

    @cached_property
    def payments_breaker(self) -> pybreaker.CircuitBreaker:
        try:
            client = crear_cliente_redis(self.settings.redis_url, decode_responses=False)
        except redis.RedisError:
            client = None
        return crear_breaker_pagos(client)

    async def _renovar_token(self, rechazado: str) -> str:
        self.service_tokens.invalidate(rechazado)
        return await self.service_tokens.get_token()

    async def pagos(self) -> PasarelaDePagos:
        """Adaptador de payments para un caso de uso que corre en un hilo. Pide (o reutiliza) el
        token de servicio de forma asíncrona antes de entrar al hilo; si payments lo rechaza, el hilo
        lo renueva una vez en este event loop. Lanza `ServiceTokenUnavailable` o `AuthConfigError`."""
        if self._pagos is not None:
            return self._pagos
        token = TokenDeServicio(await self.service_tokens.get_token(), self._renovar_token, asyncio.get_running_loop())
        http = PagosHttp(self.settings.payments_api_url, token=token, client=self._payments_http_client)
        return PagosResiliente(http, self.payments_breaker)

    # --- notifications (etapa2-sales-checkout-invitado, design D5) --------------------------------

    @cached_property
    def _notifications_http_client(self) -> httpx.Client:
        t = self.settings.notifications_timeout_seconds
        return httpx.Client(timeout=httpx.Timeout(t, connect=min(2.0, t)))

    async def notificador(self) -> Notificador:
        """Adaptador de notifications para un caso de uso que corre en un hilo. Sin token de servicio
        devuelve uno que siempre falla: el comprador ve "probá de nuevo"."""
        if self._notificador is not None:
            return self._notificador
        try:
            valor = await self.service_tokens.get_token()
        except (ServiceTokenUnavailable, AuthConfigError):
            return NotificadorSinToken()
        token = TokenDeServicio(valor, self._renovar_token, asyncio.get_running_loop())
        return NotificacionesHttp(
            self.settings.notifications_api_url, token=token, client=self._notifications_http_client
        )


@lru_cache(maxsize=1)
def get_container() -> Container:
    return Container()
