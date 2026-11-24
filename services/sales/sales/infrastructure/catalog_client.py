"""Adaptadores de catalog: el listado público de eventos (etapa1-sales-eventos-catalog, design D1).

- `CatalogoHttp`: lee `GET /api/v1/events?page=N&size=100` hasta cubrir `total`, sin token (el
  listado es público). `listar()` devuelve los eventos tal como llegan y si se leyeron todas las
  páginas; `obtener_configuracion(evento_id)` busca un evento en el listado y lo convierte con los
  datos provisorios (`sales.domain.listado`). Timeout, error de red o 5xx → `CatalogoNoDisponible`;
  otro 4xx → `CatalogoRechazo`; cuerpo fuera de contrato → `ConfiguracionInvalida`. Una página que
  falla después de la primera deja el listado incompleto (`completo=False`) en lugar de fallar.
- `CatalogoResiliente`: reintentos con backoff exponencial (`tenacity`, solo ante
  `CatalogoNoDisponible`: son lecturas, por eso idempotentes) dentro de un `pybreaker` con estado
  en Redis (`sales:breaker:catalog`). Una consulta con los reintentos agotados cuenta como una
  falla; los 4xx y los errores de contrato no cuentan. Si Redis no responde al crear el breaker,
  se usa uno en memoria (fail-open).

Son sincrónicos (`httpx.Client`): la sincronización corre en un hilo.
"""

from collections.abc import Callable, Mapping
from typing import Any, TypeVar

import httpx
import pybreaker
import redis
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter, wait_none

from sales.domain.configuracion import ConfiguracionDeVenta
from sales.domain.errores import CatalogoNoDisponible, CatalogoRechazo, ConfiguracionInvalida, EventoNoEncontrado
from sales.domain.listado import ParametrosProvisorios, configuracion_desde_listado
from sales.domain.puertos import ListadoDeCatalog
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("sales.catalog")
T = TypeVar("T")

PAGE_SIZE = 100  # el máximo que acepta catalog
FAIL_MAX = 5
RESET_TIMEOUT = 30
MAX_PAGINAS = 1000
RUTA_LISTADO = "/api/v1/events"


class CatalogoHttp:
    def __init__(
        self,
        base_url: str,
        *,
        provisorios: ParametrosProvisorios,
        timeout_seconds: float = 5.0,
        client: httpx.Client | None = None,
        page_size: int = PAGE_SIZE,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.provisorios = provisorios
        self.page_size = page_size
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=min(2.0, timeout_seconds)))

    def _pagina(self, page: int) -> tuple[list[Mapping[str, Any]], int]:
        try:
            response = self.client.get(
                self.base + RUTA_LISTADO, params={"page": page, "size": self.page_size}, headers=outgoing_headers()
            )
        except httpx.HTTPError as exc:
            raise CatalogoNoDisponible(f"catalog no respondió: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise CatalogoNoDisponible(f"catalog respondió HTTP {response.status_code}")
        if response.status_code >= 400:
            error = CatalogoRechazo(f"catalog rechazó el listado con HTTP {response.status_code}")
            error.status_code = response.status_code  # type: ignore[attr-defined]  # lo lee la API
            raise error
        try:
            datos = response.json()
            items, total = datos["items"], datos["total"]
            if not isinstance(items, list) or isinstance(total, bool) or not isinstance(total, int) or total < 0:
                raise TypeError("items o total con otro tipo")
        except (ValueError, KeyError, TypeError) as exc:
            raise ConfiguracionInvalida(f"página {page} del listado de catalog fuera de contrato") from exc
        return items, total

    def listar(self) -> ListadoDeCatalog:
        items, total = self._pagina(1)  # si la primera página falla, falla todo el listado
        eventos = list(items)
        page = 1
        while len(eventos) < total and items:
            page += 1
            if page > MAX_PAGINAS:
                log.warning("listado_de_catalog_demasiado_largo", paginas=MAX_PAGINAS, total=total)
                return ListadoDeCatalog(tuple(eventos), completo=False)
            try:
                items, total = self._pagina(page)
            except (CatalogoNoDisponible, CatalogoRechazo, ConfiguracionInvalida) as exc:
                log.warning("pagina_de_catalog_fallida", page=page, error_type=type(exc).__name__)
                return ListadoDeCatalog(tuple(eventos), completo=False)
            eventos.extend(items)
        return ListadoDeCatalog(tuple(eventos), completo=True)

    def obtener_configuracion(self, evento_id: str) -> ConfiguracionDeVenta:
        listado = self.listar()
        item = next((e for e in listado.eventos if isinstance(e, Mapping) and e.get("id") == evento_id), None)
        if item is None:
            if listado.completo:
                raise EventoNoEncontrado("catalog no publica el evento")
            raise CatalogoNoDisponible("no se pudo leer el listado completo de catalog")
        return configuracion_desde_listado(item, self.provisorios)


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

    def _llamar(self, fn: Callable[[], T]) -> T:
        try:
            return self.breaker.call(self._con_reintentos(fn))
        except pybreaker.CircuitBreakerError as exc:
            log.warning("catalog_circuito_abierto")
            raise CatalogoNoDisponible("circuito abierto hacia catalog") from exc
        except redis.RedisError as exc:
            # El breaker no pudo leer su estado: se consulta a catalog sin él (fail-open).
            log.warning("breaker_sin_redis", dependencia="catalog", error_type=type(exc).__name__)
            return self._con_reintentos(fn)()

    def listar(self) -> ListadoDeCatalog:
        return self._llamar(self.inner.listar)

    def obtener_configuracion(self, evento_id: str) -> ConfiguracionDeVenta:
        return self._llamar(lambda: self.inner.obtener_configuracion(evento_id))
