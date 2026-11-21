"""Claves públicas de identity: `JwksKeyProvider` (JWKS por HTTP con caché) y `StaticKeyProvider`.

Reglas de `JwksKeyProvider.get_key(kid)` (design, decisión 4):

- si el `kid` está en memoria y el caché no venció, se devuelve sin consultar;
- si se puede consultar (pasó el intervalo mínimo desde la última consulta, o venció el TTL
  después de una consulta exitosa), se consulta el JWKS una sola vez aunque haya requests
  concurrentes (single-flight con `asyncio.Lock`);
- si el `kid` está en memoria, aunque el TTL haya vencido, se usa (identity caído);
- si nunca se obtuvieron claves, `KeysUnavailable` (503); si no, `KeyNotFound` (401).
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from typing import Any, Protocol

import httpx
from jwt import PyJWK
from jwt.exceptions import PyJWKError

from ticketera_logging import get_logger, outgoing_headers

ALGORITHM = "RS256"

log = get_logger("ticketera_auth.keys")


class KeyNotFound(Exception):
    """Identity no publica ninguna clave con ese `kid`."""


class KeysUnavailable(Exception):
    """No hay claves de identity en memoria y el JWKS no se pudo obtener."""


class KeyProvider(Protocol):
    async def get_key(self, kid: str) -> PyJWK:
        """Devuelve la clave pública del `kid`, o lanza `KeyNotFound` / `KeysUnavailable`."""
        ...


def parse_jwks(data: Any) -> dict[str, PyJWK]:
    """Convierte un documento JWKS en `{kid: PyJWK}` con las claves RSA de firma RS256.

    Las claves que no sirven (otro tipo, otro uso, otro algoritmo, sin `kid`) se ignoran. Un
    documento sin la lista `keys` lanza `ValueError`.
    """
    if not isinstance(data, Mapping) or not isinstance(data.get("keys"), list):
        raise ValueError("El JWKS no tiene la lista 'keys'")
    keys: dict[str, PyJWK] = {}
    for jwk in data["keys"]:
        if not isinstance(jwk, Mapping):
            continue
        kid = jwk.get("kid")
        if not isinstance(kid, str) or not kid or jwk.get("kty") != "RSA":
            continue
        if jwk.get("use", "sig") != "sig" or jwk.get("alg", ALGORITHM) != ALGORITHM:
            continue
        try:
            keys[kid] = PyJWK(dict(jwk), algorithm=ALGORITHM)
        except PyJWKError:
            log.warning("jwks_clave_ignorada", kid=kid)
    return keys


class StaticKeyProvider:
    """Claves fijas, sin requests de red. Para tests y para servicios sin identity."""

    def __init__(self, jwks: Mapping[str, Any] | Iterable[Mapping[str, Any]]) -> None:
        document = jwks if isinstance(jwks, Mapping) else {"keys": list(jwks)}
        self._keys = parse_jwks(document)

    async def get_key(self, kid: str) -> PyJWK:
        try:
            return self._keys[kid]
        except KeyError:
            raise KeyNotFound(kid) from None


class JwksKeyProvider:
    def __init__(
        self,
        jwks_url: str,
        *,
        ttl_seconds: float = 300,
        min_interval_seconds: float = 30,
        timeout_seconds: float = 2,
        retry_backoff_seconds: Sequence[float] = (0.2, 0.4),
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.jwks_url = jwks_url
        self.ttl_seconds = ttl_seconds
        self.min_interval_seconds = min_interval_seconds
        self.timeout_seconds = timeout_seconds
        self.retry_backoff_seconds = tuple(retry_backoff_seconds)
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._keys: dict[str, PyJWK] = {}
        self._fetched_at: float | None = None  # última consulta exitosa
        self._attempted_at: float | None = None  # última consulta, exitosa o no
        self._last_ok = False
        self._generation = 0  # cantidad de consultas hechas; detecta si otro request ya consultó

    @classmethod
    def from_config(cls, config: Any, **kwargs: Any) -> "JwksKeyProvider":
        return cls(
            config.jwks_url,
            ttl_seconds=config.jwks_ttl_seconds,
            min_interval_seconds=config.jwks_min_interval_seconds,
            timeout_seconds=config.jwks_timeout_seconds,
            **kwargs,
        )

    def _is_fresh(self, now: float) -> bool:
        return self._fetched_at is not None and now - self._fetched_at < self.ttl_seconds

    def _can_fetch(self, now: float) -> bool:
        if self._attempted_at is None:
            return True
        elapsed = now - self._attempted_at
        if elapsed >= self.min_interval_seconds:
            return True
        # Después de una falla se espera el intervalo mínimo (circuit breaker simple); después de
        # una consulta exitosa alcanza con que venza el TTL.
        return self._last_ok and elapsed >= self.ttl_seconds

    async def get_key(self, kid: str) -> PyJWK:
        now = self._clock()
        key = self._keys.get(kid)
        if key is not None and self._is_fresh(now):
            return key

        if self._can_fetch(now):
            generation = self._generation
            async with self._lock:
                if self._generation == generation:  # nadie consultó mientras esperábamos el lock
                    await self._refresh()

        key = self._keys.get(kid)
        if key is not None:
            return key
        if self._fetched_at is None:
            raise KeysUnavailable()
        raise KeyNotFound(kid)

    async def _refresh(self) -> None:
        try:
            keys = parse_jwks(await self._fetch())
        except (httpx.HTTPError, ValueError) as exc:
            self._finish_attempt(ok=False)
            log.warning("jwks_consulta_fallida", url=self.jwks_url, error_type=type(exc).__name__)
            return
        self._keys = keys
        self._finish_attempt(ok=True)
        log.info("jwks_actualizado", url=self.jwks_url, kids=sorted(keys))

    def _finish_attempt(self, *, ok: bool) -> None:
        self._generation += 1
        self._attempted_at = self._clock()
        self._last_ok = ok
        if ok:
            self._fetched_at = self._attempted_at

    async def _fetch(self) -> Any:
        """GET del JWKS (idempotente) con timeout y reintentos con backoff."""
        delays = (*self.retry_backoff_seconds, None)
        async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self._transport) as client:
            for delay in delays:
                try:
                    response = await client.get(self.jwks_url, headers=outgoing_headers())
                    response.raise_for_status()
                    return response.json()
                except (httpx.HTTPError, ValueError):
                    if delay is None:
                        raise
                    await self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover
