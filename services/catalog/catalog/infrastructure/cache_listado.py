"""Caché del listado público en Redis (ADR-0003, etapa2-catalog-cache-listado).

- Clave `catalog:cache:eventos:v<N>:<parámetros>` con TTL de 60 s. La versión `N` vive en
  `catalog:cache:eventos:version` y `PublicarEvento` la sube: las páginas viejas dejan de leerse y
  vencen solas.
- La lectura es un solo viaje (script de Lua): versión, copia de esa versión e INCR del contador
  `catalog:cache:stats:listado:aciertos|fallos`.
- Ninguna operación hace esperar más que el plazo (`CACHE_TIMEOUT_SEGUNDOS`, 0,5 s), resolución del
  nombre de Redis incluida: corre en un pool propio de pocos hilos. Las escrituras no se esperan.
- Corte en memoria: 5 fallos seguidos lo abren 10 s; después una sola operación prueba.
- Los errores (timeouts incluidos) se cuentan en la memoria del proceso y se loguea
  `cache_no_disponible`; nunca se corta la respuesta.

`CorteDeCache` y `EjecutorConPlazo` son copia de `sales/infrastructure/cache_inventario.py`.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as PlazoVencido
from datetime import date, datetime
from datetime import time as hora
from decimal import Decimal
from typing import Any

import redis

from catalog.application.use_cases import ResultadoListado
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector
from ticketera_logging import get_logger

log = get_logger("catalog.cache")

PREFIJO = "catalog:cache:eventos:v"
CLAVE_VERSION = "catalog:cache:eventos:version"
CLAVE_ACIERTOS = "catalog:cache:stats:listado:aciertos"
CLAVE_FALLOS = "catalog:cache:stats:listado:fallos"
TTL_SEGUNDOS = 60
FALLAS_PARA_CORTAR = 5
SEGUNDOS_DE_CORTE = 10.0
OPERACIONES_EN_CURSO = 8
PLAZO_SEGUNDOS = 0.5
FORMATO = 1

# KEYS: versión, aciertos, fallos. ARGV: prefijo, ":" + parámetros. Devuelve {versión, copia}.
_LEER_Y_CONTAR = """
local v = redis.call('GET', KEYS[1]) or '0'
local d = redis.call('GET', ARGV[1] .. v .. ARGV[2])
if d then redis.call('INCR', KEYS[2]) else redis.call('INCR', KEYS[3]) end
return {v, d}
"""


class CopiaIlegible(ValueError):
    """La copia guardada no se puede leer (formato viejo o dañado): cuenta como fallo."""


# -- serialización ------------------------------------------------------------------------------


def _sector_a_dict(s: Sector) -> dict[str, Any]:
    return {
        "id": s.id,
        "nombre": s.nombre,
        "es_numerado": s.es_numerado,
        "capacidad": s.capacidad,
        "precio": str(s.precio),
        "asientos_por_fila": s.asientos_por_fila,
    }


def _evento_a_dict(e: Evento) -> dict[str, Any]:
    return {
        "id": e.id,
        "nombre": e.nombre,
        "descripcion": e.descripcion,
        "fecha_inicio": e.fecha_inicio.isoformat(),
        "hora_inicio": e.hora_inicio.isoformat(),
        "fecha_fin": e.fecha_fin.isoformat() if e.fecha_fin else None,
        "hora_fin": e.hora_fin.isoformat() if e.hora_fin else None,
        "lugar": e.lugar,
        "direccion": e.direccion,
        "ciudad": e.ciudad,
        "provincia": e.provincia,
        "inicio_venta": e.inicio_venta.isoformat(),
        "owner_id": e.owner_id,
        "publicado": e.publicado,
        "sectores": [_sector_a_dict(s) for s in e.sectores],
        "tipo": e.tipo.value if e.tipo is not None else None,
        "imagen_hero": e.imagen_hero,
        "imagen_tile": e.imagen_tile,
    }


def a_json(resultado: ResultadoListado) -> str:
    return json.dumps(
        {
            "f": FORMATO,
            "page": resultado.page,
            "size": resultado.size,
            "total": resultado.total,
            "eventos": [_evento_a_dict(e) for e in resultado.eventos],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _fecha(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None


def _hora(v: str | None) -> hora | None:
    return hora.fromisoformat(v) if v else None


def desde_json(texto: str | bytes) -> ResultadoListado:
    try:
        d = json.loads(texto)
        if d.get("f") != FORMATO:
            raise CopiaIlegible("formato desconocido")
        eventos = [
            Evento(
                id=e["id"],
                nombre=e["nombre"],
                descripcion=e["descripcion"],
                fecha_inicio=date.fromisoformat(e["fecha_inicio"]),
                hora_inicio=hora.fromisoformat(e["hora_inicio"]),
                fecha_fin=_fecha(e["fecha_fin"]),
                hora_fin=_hora(e["hora_fin"]),
                lugar=e["lugar"],
                direccion=e["direccion"],
                ciudad=e["ciudad"],
                provincia=e["provincia"],
                inicio_venta=datetime.fromisoformat(e["inicio_venta"]),
                owner_id=e["owner_id"],
                publicado=e["publicado"],
                sectores=[
                    Sector(
                        id=s["id"],
                        nombre=s["nombre"],
                        es_numerado=s["es_numerado"],
                        capacidad=s["capacidad"],
                        precio=Decimal(s["precio"]),
                        asientos_por_fila=s["asientos_por_fila"],
                    )
                    for s in e["sectores"]
                ],
                tipo=e["tipo"],
                imagen_hero=e["imagen_hero"],
                imagen_tile=e["imagen_tile"],
            )
            for e in d["eventos"]
        ]
        return ResultadoListado(eventos=eventos, page=d["page"], size=d["size"], total=d["total"])
    except CopiaIlegible:
        raise
    except Exception as exc:  # noqa: BLE001 - cualquier copia que no se pueda armar es ilegible
        raise CopiaIlegible(f"copia ilegible: {type(exc).__name__}") from exc


# -- base de la caché (copia de sales) ------------------------------------------------------------


class CorteDeCache:
    """Corte en memoria. El lock protege solo los cambios de estado: las operaciones contra Redis
    corren en paralelo y ninguna espera a otra.

    - Cerrado: cada falla suma; un éxito vuelve a 0; a las `fallas_para_cortar` seguidas se abre.
    - Abierto: `permitir()` es falso durante `segundos_de_corte`.
    - Prueba: pasado ese tiempo, un solo llamado obtiene el permiso; los demás siguen con la base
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
        self._pool = ThreadPoolExecutor(max_workers=en_curso, thread_name_prefix="catalog-cache")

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


# -- caché del listado ----------------------------------------------------------------------------


class CacheDeListadoRedis:
    """Implementación de `CacheDeListado` sobre el Redis compartido del compose."""

    def __init__(
        self,
        client: redis.Redis,
        *,
        ttl_segundos: int = TTL_SEGUNDOS,
        plazo_segundos: float = PLAZO_SEGUNDOS,
        reloj: Callable[[], float] = time.monotonic,
        ejecutor: EjecutorConPlazo | None = None,
    ) -> None:
        self.client = client
        self.ttl = ttl_segundos
        self.plazo = plazo_segundos
        self.corte = CorteDeCache(reloj=reloj)
        self.ejecutor = ejecutor or EjecutorConPlazo()
        self._lock = threading.Lock()
        self._errores = 0

    @property
    def errores(self) -> int:
        with self._lock:
            return self._errores

    def _error(self, operacion: str, exc: BaseException) -> None:
        with self._lock:
            self._errores += 1
        log.warning("cache_no_disponible", operacion=operacion, error=type(exc).__name__)

    def _llamar(self, operacion: str, fn: Callable[[], Any]) -> tuple[bool, Any]:
        if not self.corte.permitir():
            return False, None  # corte abierto (o ya hay una prueba): directo a la base, sin error nuevo
        try:
            resultado = self.ejecutor.correr(fn, self.plazo)
        except Exception as exc:  # noqa: BLE001 - Redis, plazo o lo inesperado: nunca corta el pedido
            self.corte.falla()
            self._error(operacion, exc)
            return False, None
        self.corte.exito()
        return True, resultado

    def _en_segundo_plano(self, operacion: str, fn: Callable[[], Any]) -> None:
        """Como `_llamar`, sin esperar el resultado. Sin lugar libre en el pool, se descarta."""
        if not self.corte.permitir():
            return

        def al_terminar(exc: BaseException | None) -> None:
            if exc is None:
                self.corte.exito()
            else:
                self.corte.falla()
                self._error(operacion, exc)

        try:
            lanzada = self.ejecutor.lanzar(fn, al_terminar)
        except Exception as exc:  # noqa: BLE001 - nunca corta el pedido
            self.corte.falla()
            self._error(operacion, exc)
            return
        if not lanzada:
            self.corte.soltar()
            log.info("cache_escritura_descartada", operacion=operacion, motivo="sin_lugar")

    # -- puerto ---------------------------------------------------------------------------------

    def leer(self, parametros: str) -> tuple[ResultadoListado | None, int | None]:
        ok, valor = self._llamar(
            "leer",
            lambda: self.client.eval(
                _LEER_Y_CONTAR, 3, CLAVE_VERSION, CLAVE_ACIERTOS, CLAVE_FALLOS, PREFIJO, ":" + parametros
            ),
        )
        if not ok:
            return None, None
        try:
            version = int(valor[0])
        except (TypeError, ValueError, IndexError):
            return None, None
        copia = valor[1] if len(valor) > 1 else None
        if copia is None:
            return None, version
        try:
            resultado = desde_json(copia)
        except CopiaIlegible as exc:
            # Redis la contó como acierto; una copia que no sirve es un fallo.
            log.warning("cache_copia_ilegible", motivo=str(exc))
            self._llamar("recontar", self._acierto_a_fallo)
            return None, version
        return resultado, version

    def _acierto_a_fallo(self) -> None:
        pipe = self.client.pipeline()
        pipe.decr(CLAVE_ACIERTOS)
        pipe.incr(CLAVE_FALLOS)
        pipe.execute()

    def escribir(self, version: int, parametros: str, resultado: ResultadoListado) -> None:
        clave = f"{PREFIJO}{version}:{parametros}"
        texto = a_json(resultado)
        self._en_segundo_plano("escribir", lambda: self.client.set(clave, texto, ex=self.ttl))

    def subir_version(self) -> None:
        ok, _ = self._llamar("subir_version", lambda: self.client.incr(CLAVE_VERSION))
        if not ok:
            log.warning("cache_version_no_subida", motivo="redis_no_disponible")

    def contadores(self) -> tuple[int, int] | None:
        """(aciertos, fallos) de todos los procesos, o `None` si Redis no responde."""
        ok, valores = self._llamar("estadisticas", lambda: self.client.mget(CLAVE_ACIERTOS, CLAVE_FALLOS))
        if not ok:
            return None
        return tuple(int(v or 0) for v in valores)  # type: ignore[return-value]
