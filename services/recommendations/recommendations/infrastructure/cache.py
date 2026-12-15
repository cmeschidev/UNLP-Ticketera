"""Caché compartida en Redis (ADR-0003) y envoltorios de proveedores.

Reglas aplicadas, espejo de sales (`cache_inventario.py`):
- Ninguna operación hace esperar más que el plazo (`RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS`,
  0,5 s), resolución del nombre de Redis incluida: corre en un pool propio de pocos hilos y, si no
  termina a tiempo, cuenta el error y sigue con la fuente original. La caché nunca es requisito.
- Corte en memoria del proceso: 5 fallos seguidos lo abren 10 s sin consultar Redis; después una
  sola operación prueba y el resto sigue sin Redis hasta que la prueba termine.
- La lectura y su contador `recommendations:cache:stats:<dato>:aciertos|fallos` viajan juntos (un
  script de Lua); las escrituras corren en segundo plano y nadie las espera.
- Estadísticas por dato también en memoria del proceso (las que expone el endpoint).
- Apagada (`RECOMMENDATIONS_CACHE_HABILITADA=false`), el container ni la arma.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as PlazoVencido
from datetime import date
from typing import Any

import redis

from recommendations.domain.errores import CatalogoNoDisponible
from recommendations.domain.eventos import ResultadoCandidatos
from recommendations.domain.puertos import ClienteVentas, ProveedorDeCandidatos, Reloj
from recommendations.infrastructure.serializacion import candidatos_a_json, candidatos_desde_json
from ticketera_logging import get_logger

log = get_logger("recommendations.cache")

FALLAS_PARA_CORTAR = 5
SEGUNDOS_DE_CORTE = 10.0
OPERACIONES_EN_CURSO = 8
PLAZO_SEGUNDOS = 0.5

# GET de la clave e INCR del contador que corresponda, en un solo viaje.
_LEER_Y_CONTAR = """
local v = redis.call('GET', KEYS[1])
if v then redis.call('INCR', KEYS[2]) else redis.call('INCR', KEYS[3]) end
return v
"""


class CorteDeCache:
    """Corte en memoria. El lock protege solo los cambios de estado: las operaciones contra Redis
    corren en paralelo y ninguna espera a otra.

    - Cerrado: cada falla suma; un éxito vuelve a 0; a las `fallas_para_cortar` seguidas se abre.
    - Abierto: `permitir()` es falso durante `segundos_de_corte`.
    - Prueba: pasado ese tiempo, un solo llamado obtiene el permiso; los demás siguen sin Redis
      hasta que la prueba termine. Si anda, se cierra; si falla, se abre otra vez.
    """

    def __init__(
        self,
        *,
        fallas_para_cortar: int = FALLAS_PARA_CORTAR,
        segundos_de_corte: float = SEGUNDOS_DE_CORTE,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self.fallas_para_cortar = fallas_para_cortar
        self.segundos_de_corte = segundos_de_corte
        self.reloj = reloj
        self._lock = threading.Lock()
        self._fallas = 0
        self._abierto_en: float | None = None
        self._probando = False

    @property
    def estado(self) -> str:
        with self._lock:
            if self._abierto_en is None:
                return "cerrado"
            return "probando" if self._probando else "abierto"

    def permitir(self) -> bool:
        with self._lock:
            if self._abierto_en is None:
                return True
            if self._probando or self.reloj() - self._abierto_en < self.segundos_de_corte:
                return False
            self._probando = True  # este llamado es la única prueba
            return True

    def soltar(self) -> None:
        """Devuelve el permiso de prueba sin resultado (la operación no llegó a correr)."""
        with self._lock:
            self._probando = False

    def exito(self) -> None:
        with self._lock:
            self._fallas = 0
            self._abierto_en = None
            self._probando = False

    def falla(self) -> None:
        with self._lock:
            if self._probando:
                self._probando = False
                self._abierto_en = self.reloj()
                return
            self._fallas += 1
            if self._abierto_en is None and self._fallas >= self.fallas_para_cortar:
                self._abierto_en = self.reloj()
                log.warning("cache_breaker_abierto", reapertura_segundos=self.segundos_de_corte)


class EjecutorConPlazo:
    """Corre operaciones de Redis con un plazo total para quien espera.

    Un pool de `en_curso` hilos y un semáforo del mismo tamaño, que se suelta cuando el hilo
    termina y no cuando vence el plazo: con Redis colgado nunca hay más de `en_curso` operaciones
    vivas ni nada en cola. Quien no consigue lugar dentro de su plazo sigue sin Redis.
    """

    def __init__(self, en_curso: int = OPERACIONES_EN_CURSO) -> None:
        self.en_curso = en_curso
        self._lugares = threading.BoundedSemaphore(en_curso)
        self._pool = ThreadPoolExecutor(max_workers=en_curso, thread_name_prefix="recommendations-cache")

    def correr(self, fn: Callable[[], Any], plazo: float) -> Any:
        """Devuelve el resultado de `fn` o lanza su error; `TimeoutError` si no termina en `plazo`."""
        limite = time.monotonic() + plazo
        if not self._lugares.acquire(timeout=plazo):
            raise TimeoutError("caché saturada: todas las operaciones en curso")
        try:
            futuro = self._pool.submit(fn)
        except BaseException:
            self._lugares.release()
            raise
        futuro.add_done_callback(lambda _: self._lugares.release())
        try:
            return futuro.result(timeout=max(0.0, limite - time.monotonic()))
        except PlazoVencido:
            raise TimeoutError(f"la caché no respondió en {plazo} s") from None

    def lanzar(self, fn: Callable[[], Any], al_terminar: Callable[[BaseException | None], None]) -> bool:
        """Corre `fn` en segundo plano, sin que nadie la espere. Si no hay un lugar libre ya mismo,
        no la corre y devuelve `False`: nunca se encola trabajo."""
        if not self._lugares.acquire(blocking=False):
            return False

        def fin(futuro) -> None:
            self._lugares.release()
            al_terminar(futuro.exception())

        try:
            self._pool.submit(fn).add_done_callback(fin)
        except BaseException:
            self._lugares.release()
            raise
        return True


class CacheRedis:
    """`CacheDeDatos` sobre el Redis del compose. Nunca lanza: ante un fallo devuelve miss."""

    def __init__(
        self,
        cliente: redis.Redis,
        corte: CorteDeCache | None = None,
        *,
        plazo_segundos: float = PLAZO_SEGUNDOS,
        ejecutor: EjecutorConPlazo | None = None,
    ) -> None:
        self.cliente = cliente
        self.corte = corte or CorteDeCache()
        self.plazo = plazo_segundos
        self.ejecutor = ejecutor or EjecutorConPlazo()
        self._lock = threading.Lock()
        self._errores = 0
        self._conteos: dict[str, dict[str, int]] = {}

    # -- estadísticas ------------------------------------------------------
    @property
    def errores(self) -> int:
        with self._lock:
            return self._errores

    def _contar(self, dato: str, acierto: bool) -> None:
        """Solo en memoria: el contador de Redis se incrementa con la lectura misma."""
        with self._lock:
            cont = self._conteos.setdefault(dato, {"aciertos": 0, "fallos": 0})
            cont["aciertos" if acierto else "fallos"] += 1

    def estadisticas(self) -> dict:
        with self._lock:
            conteos = {dato: dict(cont) for dato, cont in self._conteos.items()}
            errores = self._errores
        datos = {}
        for dato, cont in sorted(conteos.items()):
            total = cont["aciertos"] + cont["fallos"]
            datos[dato] = {
                "aciertos": cont["aciertos"],
                "fallos": cont["fallos"],
                "tasa_aciertos": (cont["aciertos"] / total) if total else None,
            }
        return {"habilitada": True, "errores": errores, "datos": datos}

    # -- operaciones -------------------------------------------------------
    def _error(self, dato: str, exc: BaseException) -> None:
        with self._lock:
            self._errores += 1
        log.warning("cache_no_disponible", dato=dato, error_type=type(exc).__name__)

    def _llamar(self, dato: str, fn: Callable[[], Any]) -> tuple[bool, Any]:
        """Corre `fn` con el plazo. Con el corte abierto, ni lo intenta (sin error nuevo)."""
        if not self.corte.permitir():
            return False, None
        try:
            resultado = self.ejecutor.correr(fn, self.plazo)
        except Exception as exc:  # noqa: BLE001 - Redis, plazo o lo inesperado: nunca corta el pedido
            self.corte.falla()
            self._error(dato, exc)
            return False, None
        self.corte.exito()
        return True, resultado

    def _en_segundo_plano(self, dato: str, fn: Callable[[], Any]) -> None:
        """Como `_llamar`, sin esperar el resultado. Sin lugar libre en el pool, se descarta."""
        if not self.corte.permitir():
            return

        def al_terminar(exc: BaseException | None) -> None:
            if exc is None:
                self.corte.exito()
            else:
                self.corte.falla()
                self._error(dato, exc)

        try:
            lanzada = self.ejecutor.lanzar(fn, al_terminar)
        except Exception as exc:  # noqa: BLE001 - nunca corta el pedido
            self.corte.falla()
            self._error(dato, exc)
            return
        if not lanzada:
            self.corte.soltar()
            log.info("cache_escritura_descartada", dato=dato, motivo="sin_lugar")

    def obtener(self, clave: str, dato: str) -> str | None:
        prefijo = f"recommendations:cache:stats:{dato}:"
        ok, valor = self._llamar(
            dato, lambda: self.cliente.eval(_LEER_Y_CONTAR, 3, clave, prefijo + "aciertos", prefijo + "fallos")
        )
        acierto = ok and valor is not None
        self._contar(dato, acierto)
        return valor if acierto else None

    def guardar(self, clave: str, valor: str, ttl_segundos: int) -> None:
        self._en_segundo_plano("escrituras", lambda: self.cliente.set(clave, valor, ex=max(1, ttl_segundos)))

    def borrar_con_patron(self, patron: str) -> None:
        def borrar() -> None:
            cursor = 0
            while True:
                cursor, claves = self.cliente.scan(cursor=cursor, match=patron, count=200)
                if claves:
                    self.cliente.delete(*claves)
                if int(cursor) == 0:
                    break

        self._llamar("invalidaciones", borrar)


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
        crudo = await asyncio.to_thread(self.cache.obtener, clave, "candidatos")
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
            ultimo = await asyncio.to_thread(self._ultimo_conocido, clave)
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

        crudo = await asyncio.to_thread(self.cache.obtener, "recommendations:cache:ventas", "ventas")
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
