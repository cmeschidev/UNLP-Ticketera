"""Adaptadores del puerto `PasarelaDePagos` (contrato `payments/payment-intents`, design D9).

- `PagosHttp`: `POST /api/v1/intentos-de-pago` (con `Idempotency-Key`) y
  `GET /api/v1/intentos-de-pago/{intento_id}`. Timeout, error de red o 5xx → `PagosNoDisponible`;
  401 → `TokenRechazado` (se renueva el token de servicio y se reintenta una vez); otro 4xx o una
  respuesta fuera de contrato → `PagosRechazo`.
- `PagosResiliente`: reintentos con backoff exponencial (`tenacity`, solo ante
  `PagosNoDisponible`: crear es idempotente por la clave y consultar es una lectura) dentro de un
  `pybreaker` con estado en Redis (`sales:breaker:payments`). Los 4xx no cuentan como falla.
- `TokenDeServicio`: el token de servicio del cliente `sales`. Se obtiene de forma asíncrona antes
  de entrar al hilo; si payments lo rechaza, el hilo pide otro al event loop de la app.

Son sincrónicos (`httpx.Client`) porque los casos de uso corren en un hilo.
"""

import asyncio
from collections.abc import Callable, Coroutine
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar

import httpx
import pybreaker
import redis
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter, wait_none

from sales.domain.compras import EstadoIntento, PedidoDeIntento, ResultadoDePago
from sales.domain.errores import PagosNoDisponible, PagosRechazo, TokenRechazado
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("sales.payments")
T = TypeVar("T")

FAIL_MAX = 5
RESET_TIMEOUT = 30
RUTA = "/api/v1/intentos-de-pago"


class TokenDeServicio:
    """Token actual y cómo renovarlo desde un hilo (en el event loop de la app)."""

    def __init__(
        self,
        token: str,
        renovar: Callable[[str], Coroutine[Any, Any, str]] | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
        *,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.valor = token
        self._renovar = renovar
        self._loop = loop
        self._timeout = timeout_seconds

    def renovar(self) -> str:
        """Descarta el token rechazado y pide otro. Lanza `PagosNoDisponible` si no se puede."""
        if self._renovar is None or self._loop is None:
            raise PagosNoDisponible("payments rechazó el token de servicio y no se puede renovar")
        try:
            futuro = asyncio.run_coroutine_threadsafe(self._renovar(self.valor), self._loop)
            self.valor = futuro.result(self._timeout)
        except Exception as exc:  # noqa: BLE001  (ServiceTokenUnavailable, timeout, loop cerrado)
            raise PagosNoDisponible("no se pudo renovar el token de servicio") from exc
        return self.valor


class PagosHttp:
    def __init__(
        self,
        base_url: str,
        *,
        token: TokenDeServicio,
        timeout_seconds: float = 5.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.token = token
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=min(2.0, timeout_seconds)))

    def _enviar(self, metodo: str, path: str, *, json: dict | None = None, headers: dict | None = None) -> dict:
        try:
            return self._una_vez(metodo, path, json=json, headers=headers)
        except TokenRechazado:
            log.info("payments_token_rechazado")
            self.token.renovar()
            return self._una_vez(metodo, path, json=json, headers=headers)

    def _una_vez(self, metodo: str, path: str, *, json: dict | None, headers: dict | None) -> dict:
        todos = {**outgoing_headers(), **(headers or {}), "Authorization": f"Bearer {self.token.valor}"}
        try:
            response = self.client.request(metodo, self.base + path, json=json, headers=todos)
        except httpx.HTTPError as exc:
            raise PagosNoDisponible(f"payments no respondió: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise PagosNoDisponible(f"payments respondió HTTP {response.status_code}")
        if response.status_code == 401:
            raise TokenRechazado("payments rechazó el token de servicio", status_code=401)
        if response.status_code >= 400:
            raise PagosRechazo(
                f"payments rechazó el pedido con HTTP {response.status_code}", status_code=response.status_code
            )
        try:
            datos = response.json()
        except ValueError as exc:
            raise PagosRechazo("payments respondió un cuerpo que no es JSON") from exc
        if not isinstance(datos, dict):
            raise PagosRechazo("payments respondió un cuerpo fuera de contrato")
        return datos

    def crear_intento(self, pedido: PedidoDeIntento, clave) -> ResultadoDePago:
        cuerpo = {
            "orden_id": pedido.orden_id,
            "cliente_id": pedido.cliente_id,
            "monto": pedido.monto,
            "moneda": pedido.moneda,
            "evento_id": pedido.evento_id,
            "owner_id": pedido.owner_id,
            "evento_nombre": pedido.evento_nombre,
            "fin_evento": pedido.fin_evento.isoformat(),
            "descripcion": pedido.descripcion,
            "return_url": pedido.return_url,
            "vence_en": pedido.vence_en.isoformat(),
        }
        datos = self._enviar("POST", RUTA, json=cuerpo, headers={"Idempotency-Key": str(clave)})
        resultado = _resultado(datos)
        if resultado.orden_id != pedido.orden_id:
            raise PagosRechazo(f"payments respondió el intento de la orden {resultado.orden_id!r}")
        return resultado

    def consultar_intento(self, intento_id: str) -> ResultadoDePago:
        resultado = _resultado(self._enviar("GET", f"{RUTA}/{intento_id}"))
        if resultado.intento_id != intento_id:
            raise PagosRechazo(f"payments respondió otro intento: {resultado.intento_id!r}")
        return resultado


def _fecha(valor: Any) -> datetime:
    fecha = datetime.fromisoformat(str(valor))
    if fecha.tzinfo is None:
        raise ValueError(f"fecha sin zona horaria: {valor!r}")
    return fecha


def _resultado(datos: dict) -> ResultadoDePago:
    try:
        checkout_url = str(datos["checkout_url"])
        if not checkout_url.startswith(("http://", "https://")):
            raise ValueError("checkout_url inválida")
        return ResultadoDePago(
            intento_id=str(datos["intento_id"]),
            orden_id=str(datos["orden_id"]),
            estado=EstadoIntento(datos["estado"]),
            monto=Decimal(str(datos["monto"])),
            moneda=str(datos["moneda"]),
            checkout_url=checkout_url,
            vence_en=_fecha(datos["vence_en"]),
            aprobado_en=_fecha(datos["aprobado_en"]) if datos.get("aprobado_en") else None,
            gateway=datos.get("gateway"),
        )
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise PagosRechazo(f"la respuesta de payments no cumple el contrato: {exc}") from exc


def crear_breaker(client: redis.Redis | None) -> pybreaker.CircuitBreaker:
    """Breaker con estado en Redis; si Redis no responde al crearlo, en memoria (fail-open)."""
    storage: pybreaker.CircuitBreakerStorage
    try:
        if client is None:
            raise redis.RedisError("sin cliente")
        storage = pybreaker.CircuitRedisStorage(pybreaker.STATE_CLOSED, client, namespace="sales:breaker:payments")
    except redis.RedisError as exc:
        log.warning("breaker_en_memoria", dependencia="payments", error_type=type(exc).__name__)
        storage = pybreaker.CircuitMemoryStorage(pybreaker.STATE_CLOSED)
    return pybreaker.CircuitBreaker(
        fail_max=FAIL_MAX,
        reset_timeout=RESET_TIMEOUT,
        exclude=[PagosRechazo],
        state_storage=storage,
        name="payments",
    )


class PagosResiliente:
    def __init__(
        self, inner: PagosHttp, breaker: pybreaker.CircuitBreaker, *, esperar: bool = True, intentos: int = 3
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
                retry=retry_if_exception_type(PagosNoDisponible),
                reraise=True,
            ):
                with intento:
                    if intento.retry_state.attempt_number > 1:
                        log.info("payments_reintento", intento=intento.retry_state.attempt_number)
                    return fn()
            raise AssertionError("inalcanzable")  # pragma: no cover

        return llamada

    def _llamar(self, fn: Callable[[], T]) -> T:
        try:
            return self.breaker.call(self._con_reintentos(fn))
        except pybreaker.CircuitBreakerError as exc:
            log.warning("payments_circuito_abierto")
            raise PagosNoDisponible("circuito abierto hacia payments") from exc
        except redis.RedisError as exc:
            log.warning("breaker_sin_redis", dependencia="payments", error_type=type(exc).__name__)
            return self._con_reintentos(fn)()

    def crear_intento(self, pedido: PedidoDeIntento, clave) -> ResultadoDePago:
        return self._llamar(lambda: self.inner.crear_intento(pedido, clave))

    def consultar_intento(self, intento_id: str) -> ResultadoDePago:
        return self._llamar(lambda: self.inner.consultar_intento(intento_id))

    @property
    def circuito_abierto(self) -> bool:
        try:
            return self.breaker.current_state == pybreaker.STATE_OPEN
        except redis.RedisError:
            return False
