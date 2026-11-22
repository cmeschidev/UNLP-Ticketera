"""Adaptadores del puerto `GatewayDePago` y su resiliencia.

- `HttpGateway`: habla con la API HTTP del gateway (hoy, los simulados) con `httpx.Client` y
  timeouts. Timeout, error de red o 5xx → `GatewayNoDisponible`; 4xx → `GatewayRechazoPedido`.
- `GatewayResiliente`: decorador con `tenacity` (reintentos con backoff exponencial y jitter) dentro
  de un `pybreaker.CircuitBreaker` por gateway. Un intento con los reintentos agotados cuenta como
  una sola falla; los 4xx no cuentan. El estado del circuito vive en Redis
  (`payments:breaker:<gateway>`) para que todos los procesos lo compartan; si Redis no está, se
  usa uno en memoria (fail-open).

Los adaptadores son sincrónicos porque `pybreaker` envuelve llamadas sincrónicas: desde código
asíncrono se llaman con `asyncio.to_thread`.
"""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, TypeVar

import httpx
import pybreaker
import redis
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter, wait_none

from payments.domain.pago import EstadoExterno
from payments.domain.puertos import (
    CobroIniciado,
    FirmaInvalida,
    GatewayNoDisponible,
    GatewayRechazoPedido,
    Notificacion,
    PedidoDeCobro,
)
from payments.fake_gateways.protocolo import ETIQUETAS, FirmaNoValida, verificar_webhook
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("payments.gateways")
T = TypeVar("T")

TIMEOUT = httpx.Timeout(5.0, connect=2.0)
FAIL_MAX = 5
RESET_TIMEOUT = 30


class HttpGateway:
    def __init__(self, nombre: str, base_url: str, secreto: str, *, client: httpx.Client | None = None) -> None:
        self.nombre = nombre
        self.etiqueta = ETIQUETAS[nombre]
        self.base = f"{base_url}/fake-gw/{nombre}/api"
        self.secreto = secreto
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def _pedir(self, metodo: str, path: str, **kwargs: Any) -> dict:
        try:
            response = self.client.request(
                metodo, self.base + path, headers={**outgoing_headers(), **kwargs.pop("headers", {})}, **kwargs
            )
        except httpx.HTTPError as exc:
            raise GatewayNoDisponible(f"{self.nombre}: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise GatewayNoDisponible(f"{self.nombre}: HTTP {response.status_code}")
        if response.status_code >= 400:
            raise GatewayRechazoPedido(f"{self.nombre}: HTTP {response.status_code}")
        return response.json()

    def crear_cobro(self, pedido: PedidoDeCobro) -> CobroIniciado:
        datos = self._pedir(
            "POST",
            "/cobros",
            json={
                "monto": str(pedido.monto),
                "moneda": pedido.moneda,
                "descripcion": pedido.descripcion,
                "return_url": pedido.return_url,
            },
            headers={"X-Idempotency-Key": pedido.clave_idempotencia},
        )
        return CobroIniciado(datos["referencia"], datos["url_pago"])

    def consultar(self, referencia: str) -> EstadoExterno:
        return EstadoExterno(self._pedir("GET", f"/cobros/{referencia}")["estado"])

    def verificar_notificacion(self, headers: Mapping[str, str], cuerpo: bytes) -> Notificacion:
        try:
            return Notificacion(verificar_webhook(self.nombre, headers, cuerpo, self.secreto))
        except FirmaNoValida as exc:
            raise FirmaInvalida(str(exc)) from exc

    def disponible(self) -> bool:
        return True

    def reembolsar(self, referencia: str, monto: Decimal) -> None:
        raise NotImplementedError("Los reembolsos llegan en la Etapa III")


def crear_breaker(nombre: str, client: redis.Redis | None) -> pybreaker.CircuitBreaker:
    """Breaker con estado en Redis; si Redis no responde al crearlo, en memoria (fail-open)."""
    storage: pybreaker.CircuitBreakerStorage
    try:
        if client is None:
            raise redis.RedisError("sin cliente")
        storage = pybreaker.CircuitRedisStorage(pybreaker.STATE_CLOSED, client, namespace=f"payments:breaker:{nombre}")
    except redis.RedisError as exc:
        log.warning("breaker_en_memoria", gateway=nombre, error_type=type(exc).__name__)
        storage = pybreaker.CircuitMemoryStorage(pybreaker.STATE_CLOSED)
    return pybreaker.CircuitBreaker(
        fail_max=FAIL_MAX,
        reset_timeout=RESET_TIMEOUT,
        exclude=[GatewayRechazoPedido],
        state_storage=storage,
        name=nombre,
    )


class GatewayResiliente:
    def __init__(
        self, inner: HttpGateway, breaker: pybreaker.CircuitBreaker, *, esperar: bool = True, intentos: int = 3
    ) -> None:
        self.inner = inner
        self.nombre = inner.nombre
        self.etiqueta = inner.etiqueta
        self.breaker = breaker
        self.esperar = esperar
        self.intentos = intentos

    def _con_reintentos(self, fn: Callable[[], T]) -> Callable[[], T]:
        def llamada() -> T:
            for intento in Retrying(
                stop=stop_after_attempt(self.intentos),
                wait=wait_exponential_jitter(initial=0.5, max=4) if self.esperar else wait_none(),
                retry=retry_if_exception_type(GatewayNoDisponible),
                reraise=True,
            ):
                with intento:
                    if intento.retry_state.attempt_number > 1:
                        log.info("gateway_reintento", gateway=self.nombre, intento=intento.retry_state.attempt_number)
                    return fn()
            raise AssertionError("inalcanzable")  # pragma: no cover

        return llamada

    def _llamar(self, fn: Callable[[], T]) -> T:
        try:
            return self.breaker.call(self._con_reintentos(fn))
        except pybreaker.CircuitBreakerError as exc:
            log.warning("gateway_circuito_abierto", gateway=self.nombre)
            raise GatewayNoDisponible(f"{self.nombre}: circuito abierto") from exc

    def crear_cobro(self, pedido: PedidoDeCobro) -> CobroIniciado:
        # Reintentar es seguro: la misma clave de idempotencia devuelve el mismo cobro.
        return self._llamar(lambda: self.inner.crear_cobro(pedido))

    def consultar(self, referencia: str) -> EstadoExterno:
        return self._llamar(lambda: self.inner.consultar(referencia))

    def verificar_notificacion(self, headers: Mapping[str, str], cuerpo: bytes) -> Notificacion:
        return self.inner.verificar_notificacion(headers, cuerpo)

    def estado_circuito(self) -> str:
        """`cerrado`, `abierto` o `semiabierto` (abierto con el tiempo de espera cumplido)."""
        try:
            estado = self.breaker.current_state
            if estado == pybreaker.STATE_OPEN:
                opened_at = self.breaker._state_storage.opened_at
                if opened_at and datetime.now(UTC) >= opened_at + timedelta(seconds=self.breaker.reset_timeout):
                    return "semiabierto"
                return "abierto"
            return "semiabierto" if estado == pybreaker.STATE_HALF_OPEN else "cerrado"
        except redis.RedisError:
            return "cerrado"

    def disponible(self) -> bool:
        return self.estado_circuito() != "abierto"

    def reembolsar(self, referencia: str, monto: Decimal) -> None:
        self.inner.reembolsar(referencia, monto)


class RegistroDeGateways:
    def __init__(self, gateways: list[GatewayResiliente]) -> None:
        self._gateways = {g.nombre: g for g in gateways}

    def obtener(self, nombre: str) -> GatewayResiliente | None:
        return self._gateways.get(nombre)

    def todos(self) -> list[GatewayResiliente]:
        return list(self._gateways.values())
