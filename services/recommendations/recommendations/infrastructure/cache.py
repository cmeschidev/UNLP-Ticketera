"""Caché compartida en Redis (ADR-0003) y envoltorios de proveedores.

Reglas aplicadas, espejo de catalog/sales:
- Si Redis falla (o el breaker en memoria está abierto), se lee de la fuente original y se
  sigue: la caché nunca es requisito. Los timeouts cuentan como error en las estadísticas.
- Circuit breaker en memoria del proceso: 5 fallos seguidos lo abren 10 s sin consultar Redis.
- Estadísticas por dato (aciertos/fallos en memoria del proceso; también se incrementan las
  claves `recommendations:cache:stats:<dato>:aciertos|fallos` en Redis si responde).
- Apagada (`RECOMMENDATIONS_CACHE_HABILITADA=false`), el container ni la arma.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from datetime import date

import redis

from recommendations.domain.errores import CatalogoNoDisponible
from recommendations.domain.eventos import ResultadoCandidatos
from recommendations.domain.puertos import ClienteVentas, ProveedorDeCandidatos, Reloj
from recommendations.infrastructure.serializacion import candidatos_a_json, candidatos_desde_json
from ticketera_logging import get_logger

log = get_logger("recommendations.cache")

FALLOS_PARA_ABRIR = 5
REAPERTURA_SEGUNDOS = 10.0


class BreakerEnMemoria:
    """Deja de consultar Redis tras varios fallos seguidos; vuelve a probar a los 10 s."""

    def __init__(self, reloj: Callable[[], float] = time.monotonic) -> None:
        self._reloj = reloj
        self._fallos = 0
        self._abierto_hasta = 0.0

    def permite(self) -> bool:
        return self._reloj() >= self._abierto_hasta

    def registrar_exito(self) -> None:
        self._fallos = 0
        self._abierto_hasta = 0.0

    def registrar_fallo(self) -> None:
        self._fallos += 1
        if self._fallos >= FALLOS_PARA_ABRIR:
            self._abierto_hasta = self._reloj() + REAPERTURA_SEGUNDOS
            self._fallos = 0
            log.warning("cache_breaker_abierto", reapertura_segundos=REAPERTURA_SEGUNDOS)


class CacheRedis:
    """`CacheDeDatos` sobre el Redis del compose. Nunca lanza: ante un fallo devuelve miss."""

    def __init__(self, cliente: redis.Redis, breaker: BreakerEnMemoria | None = None) -> None:
        self.cliente = cliente
        self.breaker = breaker or BreakerEnMemoria()
        self.errores = 0
        self._conteos: dict[str, dict[str, int]] = {}

    # -- estadísticas ------------------------------------------------------
    def _contar(self, dato: str, acierto: bool) -> None:
        cont = self._conteos.setdefault(dato, {"aciertos": 0, "fallos": 0})
        cont["aciertos" if acierto else "fallos"] += 1
        with contextlib.suppress(Exception):  # la estadística en Redis es best-effort
            self.cliente.incr(f"recommendations:cache:stats:{dato}:{'aciertos' if acierto else 'fallos'}")

    def estadisticas(self) -> dict:
        datos = {}
        for dato, cont in sorted(self._conteos.items()):
            total = cont["aciertos"] + cont["fallos"]
            datos[dato] = {
                "aciertos": cont["aciertos"],
                "fallos": cont["fallos"],
                "tasa_aciertos": (cont["aciertos"] / total) if total else None,
            }
        return {"habilitada": True, "errores": self.errores, "datos": datos}

    # -- operaciones -------------------------------------------------------
    def _operar(self, dato: str, fn):
        """Corre `fn` contra Redis; ante un fallo cuenta el error y devuelve `None`."""
        if not self.breaker.permite():
            return None
        try:
            valor = fn()
        except Exception as exc:  # noqa: BLE001 - cualquier falla de Redis es un miss
            self.errores += 1
            self.breaker.registrar_fallo()
            log.warning("cache_no_disponible", dato=dato, error_type=type(exc).__name__)
            return None
        self.breaker.registrar_exito()
        return valor

    def obtener(self, clave: str, dato: str) -> str | None:
        if not self.breaker.permite():
            self._contar(dato, False)
            return None
        try:
            valor = self.cliente.get(clave)
        except Exception as exc:  # noqa: BLE001 - un timeout de caché cuenta como error (ADR-0003)
            self.errores += 1
            self.breaker.registrar_fallo()
            log.warning("cache_no_disponible", dato=dato, error_type=type(exc).__name__)
            self._contar(dato, False)
            return None
        self.breaker.registrar_exito()
        self._contar(dato, valor is not None)
        return valor

    def guardar(self, clave: str, valor: str, ttl_segundos: int) -> None:
        self._operar("escrituras", lambda: self.cliente.set(clave, valor, ex=max(1, ttl_segundos)))

    def borrar_con_patron(self, patron: str) -> None:
        def borrar() -> None:
            cursor = 0
            while True:
                cursor, claves = self.cliente.scan(cursor=cursor, match=patron, count=200)
                if claves:
                    self.cliente.delete(*claves)
                if int(cursor) == 0:
                    break

        self._operar("invalidaciones", borrar)


def clave_candidatos(
    desde: date, maximo: int, desde_futuro: date | None, provincia: str | None, ciudad: str | None
) -> str:
    return (
        f"recommendations:cache:candidatos:{desde.isoformat()}:{maximo}:"
        f"{desde_futuro.isoformat() if desde_futuro else '-'}:{provincia or '-'}:{ciudad or '-'}"
    )


class ProveedorConCache:
    """Cachea la pasada de candidatos (compartida entre usuarios) y guarda la última buena.

    Ante una caída de catalog, si hay una pasada reciente (≤ `antiguedad_maxima_segundos`),
    la devuelve marcada `desde_cache` para que el motor avise; la ventana de venta se
    revalida al puntuar (el motor compara contra la hora actual, no contra la de la copia).
    Las respuestas parciales no se guardan como si fueran completas: sí quedan como
    último conocido solo si no había ninguno, también marcadas parciales al servirse.
    """

    def __init__(
        self,
        interno: ProveedorDeCandidatos,
        cache: CacheRedis,
        reloj: Reloj,
        *,
        ttl_segundos: int = 60,
        antiguedad_maxima_segundos: int = 300,
    ) -> None:
        self.interno = interno
        self.cache = cache
        self.reloj = reloj
        self.ttl = ttl_segundos
        self.antiguedad_maxima = antiguedad_maxima_segundos

    async def obtener_eventos(
        self,
        desde: date,
        maximo: int,
        *,
        desde_futuro: date | None = None,
        provincia: str | None = None,
        ciudad: str | None = None,
    ) -> ResultadoCandidatos:
        clave = clave_candidatos(desde, maximo, desde_futuro, provincia, ciudad)
        crudo = self.cache.obtener(clave, "candidatos")
        if crudo is not None:
            try:
                return ResultadoCandidatos(eventos=candidatos_desde_json(crudo))
            except Exception:  # noqa: BLE001 - copia corrupta: se ignora y se va a la fuente
                log.warning("cache_de_candidatos_corrupta", clave=clave)
        try:
            resultado = await self.interno.obtener_eventos(
                desde, maximo, desde_futuro=desde_futuro, provincia=provincia, ciudad=ciudad
            )
        except CatalogoNoDisponible:
            ultimo = self._ultimo_conocido(clave)
            if ultimo is not None:
                return ultimo
            raise
        if not resultado.parcial:
            valor = candidatos_a_json(resultado.eventos)
            self.cache.guardar(clave, valor, self.ttl)
            self.cache.guardar(
                clave + ":ultimo",
                f"{self.reloj.ahora().timestamp()}\n{valor}",
                max(self.ttl, self.antiguedad_maxima),
            )
        return resultado

    def _ultimo_conocido(self, clave: str) -> ResultadoCandidatos | None:
        crudo = self.cache.obtener(clave + ":ultimo", "candidatos")
        if crudo is None:
            return None
        try:
            marca, valor = crudo.split("\n", 1)
            edad = self.reloj.ahora().timestamp() - float(marca)
            eventos = candidatos_desde_json(valor)
        except (ValueError, TypeError):
            return None
        if edad > self.antiguedad_maxima:
            log.warning("fallback_de_candidatos_vencido", edad_segundos=int(edad))
            return None
        log.warning("fallback_a_ultimos_candidatos", edad_segundos=int(edad))
        return ResultadoCandidatos(eventos=eventos, parcial=True, desde_cache=True)


class VentasConCache:
    """Reutiliza el agregado de vendidos entre solicitudes (60 s); el historial no se cachea
    (es personal y cambia con cada compra: manda el TTL y la fuente)."""

    def __init__(self, interno: ClienteVentas, cache: CacheRedis, *, ttl_segundos: int = 60) -> None:
        self.interno = interno
        self.cache = cache
        self.ttl = ttl_segundos

    async def historial(self, usuario_id: str):
        return await self.interno.historial(usuario_id)

    async def vendidos_por_evento(self) -> dict[str, int]:
        import json

        crudo = self.cache.obtener("recommendations:cache:ventas", "ventas")
        if crudo is not None:
            try:
                return {str(k): int(v) for k, v in json.loads(crudo).items()}
            except Exception:  # noqa: BLE001 - copia corrupta: se ignora
                log.warning("cache_de_ventas_corrupta")
        vendidos = await self.interno.vendidos_por_evento()
        self.cache.guardar(
            "recommendations:cache:ventas",
            json.dumps({str(k): int(v) for k, v in vendidos.items()}),
            self.ttl,
        )
        return vendidos
