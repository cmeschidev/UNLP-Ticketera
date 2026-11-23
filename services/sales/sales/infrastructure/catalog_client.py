"""Adaptadores del puerto `CatalogoDeEventos`.

- `CatalogoHttp`: habla con la API de catalog según el contrato **supuesto** del design (D14):
  `GET /api/v1/events/{id}/sales-configuration` y, por cada sector numerado,
  `GET /api/v1/events/{id}/sectors/{sector}/seats?page=N&page_size=M` hasta completar `total`.
  Timeout, error de red o 5xx → `CatalogoNoDisponible`; 404 de la configuración →
  `EventoNoEncontrado`; otro 4xx → `CatalogoRechazo`; respuesta que no cumple el contrato →
  `ConfiguracionInvalida`. Si el contrato de catalog cambia, solo se toca este módulo.
- `CatalogoResiliente`: reintentos con backoff exponencial (`tenacity`, solo ante
  `CatalogoNoDisponible`: son lecturas, por eso idempotentes) dentro de un `pybreaker` con estado
  en Redis (`sales:breaker:catalog`). Una consulta con los reintentos agotados cuenta como una
  falla; los 4xx y los errores de contrato no cuentan. Si Redis no responde al crear el breaker,
  se usa uno en memoria (fail-open).

Son sincrónicos (`httpx.Client`) porque la sincronización corre en un hilo, dentro de la
transacción que retiene el advisory lock del evento. El token de servicio lo obtiene antes quien
llama, de forma asíncrona, y lo entrega con `token`.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

import httpx
import pybreaker
import redis
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter, wait_none

from sales.domain.configuracion import AsientoConfig, ConfiguracionDeVenta, SectorConfig
from sales.domain.errores import CatalogoNoDisponible, CatalogoRechazo, ConfiguracionInvalida, EventoNoEncontrado
from sales.domain.valores import EstadoVenta, Precio, TipoSector, VentanaDeVentas, id_catalogo
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("sales.catalog")
T = TypeVar("T")

PAGE_SIZE = 500
FAIL_MAX = 5
RESET_TIMEOUT = 30
MAX_PAGINAS = 1000


class CatalogoHttp:
    def __init__(
        self,
        base_url: str,
        *,
        token: Callable[[], str],
        timeout_seconds: float = 5.0,
        client: httpx.Client | None = None,
        page_size: int = PAGE_SIZE,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.token = token
        self.page_size = page_size
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=min(2.0, timeout_seconds)))

    def _get(self, path: str, *, params: dict | None = None, es_evento: bool = True) -> Any:
        headers = {**outgoing_headers(), "Authorization": f"Bearer {self.token()}"}
        try:
            response = self.client.get(self.base + path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise CatalogoNoDisponible(f"catalog no respondió: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise CatalogoNoDisponible(f"catalog respondió HTTP {response.status_code}")
        if response.status_code == 404 and es_evento:
            raise EventoNoEncontrado("catalog no encontró el evento")
        if response.status_code >= 400:
            error = CatalogoRechazo(f"catalog rechazó la consulta con HTTP {response.status_code}")
            error.status_code = response.status_code  # type: ignore[attr-defined]
            raise error
        try:
            return response.json()
        except ValueError as exc:
            raise ConfiguracionInvalida("catalog respondió un cuerpo que no es JSON") from exc

    def _asientos(self, evento_id: str, sector_id: str) -> tuple[AsientoConfig, ...]:
        asientos: list[AsientoConfig] = []
        for page in range(1, MAX_PAGINAS + 1):
            datos = self._get(
                f"/api/v1/events/{evento_id}/sectors/{sector_id}/seats",
                params={"page": page, "page_size": self.page_size},
                es_evento=False,
            )
            try:
                items, total = datos["items"], int(datos["total"])
                asientos.extend(AsientoConfig(i["asiento_evento_id"], i["fila"], i["numero"]) for i in items)
            except (KeyError, TypeError, ValueError) as exc:
                raise ConfiguracionInvalida(f"página {page} de asientos del sector {sector_id} inválida") from exc
            if len(asientos) >= total or not items:
                if len(asientos) != total:
                    raise ConfiguracionInvalida(
                        f"el sector {sector_id} informa {total} asientos y devolvió {len(asientos)}"
                    )
                return tuple(asientos)
        raise ConfiguracionInvalida(f"el sector {sector_id} tiene demasiadas páginas de asientos")

    def obtener_configuracion(self, evento_id: str) -> ConfiguracionDeVenta:
        datos = self._get(f"/api/v1/events/{evento_id}/sales-configuration")
        try:
            if datos["evento_id"] != evento_id:
                raise ConfiguracionInvalida(
                    f"catalog respondió el evento {datos['evento_id']!r} en lugar de {evento_id}"
                )
            sectores = []
            for s in datos["sectores"]:
                tipo = _tipo(s["tipo"])
                sector_id = id_catalogo(s["sector_evento_id"], "sector_evento_id")  # antes de usarlo en la URL
                asientos = self._asientos(evento_id, sector_id) if tipo is TipoSector.NUMERADO else ()
                sectores.append(
                    SectorConfig(sector_id, s["nombre"], tipo, s["capacidad"], Precio.de(s["precio"]), asientos)
                )
            inicia = _fecha(datos["inicia_en"])
            return ConfiguracionDeVenta(
                evento_id=evento_id,
                nombre=datos["nombre"],
                owner_id=datos["owner_id"],
                estado=EstadoVenta.desde_catalog(str(datos["estado"])),
                inicia_en=inicia,
                finaliza_en=_fecha(datos["finaliza_en"]),
                ventas=VentanaDeVentas(_fecha(datos["ventas_desde"]), _fecha(datos["ventas_hasta"])),
                sectores=tuple(sectores),
            )
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ConfiguracionInvalida(f"la configuración de venta de catalog no cumple el contrato: {exc}") from exc


def _tipo(valor: Any) -> TipoSector:
    try:
        return TipoSector(str(valor).upper())
    except ValueError:
        raise ConfiguracionInvalida(f"tipo de sector desconocido: {valor!r}") from None


def _fecha(valor: Any) -> datetime:
    fecha = datetime.fromisoformat(str(valor))
    if fecha.tzinfo is None:
        raise ConfiguracionInvalida(f"fecha sin zona horaria: {valor!r}")
    return fecha


def crear_breaker(client: redis.Redis | None) -> pybreaker.CircuitBreaker:
    """Breaker con estado en Redis; si Redis no responde al crearlo, en memoria (fail-open)."""
    storage: pybreaker.CircuitBreakerStorage
    try:
        if client is None:
            raise redis.RedisError("sin cliente")
        storage = pybreaker.CircuitRedisStorage(pybreaker.STATE_CLOSED, client, namespace="sales:breaker:catalog")
    except redis.RedisError as exc:
        log.warning("breaker_en_memoria", dependencia="catalog", error_type=type(exc).__name__)
        storage = pybreaker.CircuitMemoryStorage(pybreaker.STATE_CLOSED)
    return pybreaker.CircuitBreaker(
        fail_max=FAIL_MAX,
        reset_timeout=RESET_TIMEOUT,
        exclude=[EventoNoEncontrado, CatalogoRechazo, ConfiguracionInvalida],
        state_storage=storage,
        name="catalog",
    )


class CatalogoResiliente:
    def __init__(
        self, inner: CatalogoHttp, breaker: pybreaker.CircuitBreaker, *, esperar: bool = True, intentos: int = 3
    ) -> None:
        self.inner = inner
        self.breaker = breaker
        self.esperar = esperar
        self.intentos = intentos

    def _con_reintentos(self, fn: Callable[[], T]) -> Callable[[], T]:
        def llamada() -> T:
            for intento in Retrying(
                stop=stop_after_attempt(self.intentos),
                wait=wait_exponential_jitter(initial=0.2, max=2) if self.esperar else wait_none(),
                retry=retry_if_exception_type(CatalogoNoDisponible),
                reraise=True,
            ):
                with intento:
                    if intento.retry_state.attempt_number > 1:
                        log.info("catalog_reintento", intento=intento.retry_state.attempt_number)
                    return fn()
            raise AssertionError("inalcanzable")  # pragma: no cover

        return llamada

    def obtener_configuracion(self, evento_id: str) -> ConfiguracionDeVenta:
        try:
            return self.breaker.call(self._con_reintentos(lambda: self.inner.obtener_configuracion(evento_id)))
        except pybreaker.CircuitBreakerError as exc:
            log.warning("catalog_circuito_abierto", evento_id=evento_id)
            raise CatalogoNoDisponible("circuito abierto hacia catalog") from exc
        except redis.RedisError as exc:
            # El breaker no pudo leer su estado: se consulta a catalog sin él (fail-open).
            log.warning("breaker_sin_redis", dependencia="catalog", error_type=type(exc).__name__)
            return self._con_reintentos(lambda: self.inner.obtener_configuracion(evento_id))()
