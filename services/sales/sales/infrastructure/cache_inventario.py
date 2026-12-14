"""Caché de la disponibilidad en Redis (ADR-0003, design D1, D3, D9, D10 y D11 de
etapa2-sales-cache-disponibilidad).

Guarda el agregado `InventarioDeEvento` completo, no la respuesta HTTP: `a_la_venta` se calcula
afuera con la hora actual. La copia es el hash `sales:cache:disponibilidad:<evento_id>` (`d`: JSON,
`v`: marca de la lectura de la base) y vence a los 5 s.

Ninguna operación lanza ni hace esperar más de `CACHE_TIMEOUT_SEGUNDOS`, resolución del nombre de
Redis incluida: corre en un pool propio de pocos hilos y, si no termina a tiempo, se cuenta el
error, se loguea `cache_no_disponible` y se sigue con la base. Un corte en memoria deja de usar
Redis después de 5 fallas seguidas y, a los 10 s, vuelve a probar con una sola operación.
"""

import json
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as PlazoVencido
from datetime import datetime
from typing import Any

import redis

from sales.domain.errores import ErrorDeSales
from sales.domain.inventario import AsientoInventario, InventarioDeEvento, SectorInventario
from sales.domain.valores import EstadoAsiento, EstadoVenta, Precio, TipoSector, VentanaDeVentas
from ticketera_logging import get_logger

log = get_logger("sales.cache")

PREFIJO = "sales:cache:disponibilidad:"
CLAVE_ACIERTOS = "sales:cache:stats:disponibilidad:aciertos"
CLAVE_FALLOS = "sales:cache:stats:disponibilidad:fallos"
TTL_SEGUNDOS = 5
FALLAS_PARA_CORTAR = 5
SEGUNDOS_DE_CORTE = 10
OPERACIONES_EN_CURSO = 8
PLAZO_SEGUNDOS = 0.5
FORMATO = 1

# Copia (campo `d` del hash) e INCR del contador que corresponda, en un solo viaje y de forma
# atómica. Una clave de otro tipo (una copia `string` de una versión anterior) cuenta como fallo.
_LEER_Y_CONTAR = """
local d = false
if redis.call('TYPE', KEYS[1]).ok == 'hash' then d = redis.call('HGET', KEYS[1], 'd') end
if d then redis.call('INCR', KEYS[2]) else redis.call('INCR', KEYS[3]) end
return d
"""

# Escribe la copia solo si no hay una marca más nueva (design D10). Las marcas son números de 20
# dígitos y se comparan como texto, para no perder precisión en los números de Lua.
_ESCRIBIR_ORDENADO = """
local tipo = redis.call('TYPE', KEYS[1]).ok
if tipo == 'hash' then
  local v = redis.call('HGET', KEYS[1], 'v')
  if v and v > ARGV[1] then return 0 end
elseif tipo ~= 'none' then
  redis.call('DEL', KEYS[1])
end
redis.call('HSET', KEYS[1], 'v', ARGV[1], 'd', ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[3])
return 1
"""


def marca_de_lectura(leido_en: int) -> str:
    """Marca de 20 dígitos, comparable como texto (design D10)."""
    return f"{leido_en:020d}"


class CopiaIlegible(ValueError):
    """La copia guardada no tiene el formato esperado."""


def a_json(inv: InventarioDeEvento) -> str:
    """Inventario -> JSON compacto: los asientos como `[id, fila, numero, estado]`."""
    return json.dumps(
        {
            "f": FORMATO,
            "evento_id": inv.evento_id,
            "nombre": inv.nombre,
            "owner_id": inv.owner_id,
            "estado": inv.estado.value,
            "inicia_en": inv.inicia_en.isoformat(),
            "finaliza_en": inv.finaliza_en.isoformat(),
            "ventas": [inv.ventas.desde.isoformat(), inv.ventas.hasta.isoformat()],
            "sectores": [
                {
                    "id": s.sector_evento_id,
                    "nombre": s.nombre,
                    "tipo": s.tipo.value,
                    "capacidad": s.capacidad,
                    "precio": str(s.precio.valor),
                    "reservada": s.cantidad_reservada,
                    "vendida": s.cantidad_vendida,
                    "asientos": [[a.asiento_evento_id, a.fila, a.numero, a.estado.value] for a in s.asientos],
                }
                for s in inv.sectores
            ],
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )


def desde_json(texto: str | bytes) -> InventarioDeEvento:
    """JSON -> inventario. Lanza `CopiaIlegible` si el formato no es el esperado."""
    try:
        d = json.loads(texto)
        if d.get("f") != FORMATO:
            raise CopiaIlegible(f"formato de copia desconocido: {d.get('f')!r}")
        return InventarioDeEvento(
            evento_id=d["evento_id"],
            nombre=d["nombre"],
            owner_id=d["owner_id"],
            estado=EstadoVenta(d["estado"]),
            inicia_en=datetime.fromisoformat(d["inicia_en"]),
            finaliza_en=datetime.fromisoformat(d["finaliza_en"]),
            ventas=VentanaDeVentas(datetime.fromisoformat(d["ventas"][0]), datetime.fromisoformat(d["ventas"][1])),
            sectores=tuple(
                SectorInventario(
                    sector_evento_id=s["id"],
                    nombre=s["nombre"],
                    tipo=TipoSector(s["tipo"]),
                    capacidad=s["capacidad"],
                    precio=Precio.de(s["precio"]),
                    cantidad_reservada=s["reservada"],
                    cantidad_vendida=s["vendida"],
                    asientos=tuple(AsientoInventario(a[0], a[1], a[2], EstadoAsiento(a[3])) for a in s["asientos"]),
                )
                for s in d["sectores"]
            ),
        )
    except CopiaIlegible:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, ErrorDeSales) as exc:
        raise CopiaIlegible(f"copia ilegible: {type(exc).__name__}") from exc


class CorteDeCache:
    """Corte en memoria (design D11). El lock protege solo los cambios de estado: las operaciones
    contra Redis corren en paralelo y ninguna espera a otra.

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


class EjecutorConPlazo:
    """Corre operaciones de Redis con un plazo total para quien espera (design D9).

    Un pool de `en_curso` hilos y un semáforo del mismo tamaño, que se suelta cuando el hilo
    termina y no cuando vence el plazo: con Redis colgado nunca hay más de `en_curso` operaciones
    vivas ni nada en cola. Quien no consigue lugar dentro de su plazo sigue sin Redis.
    """

    def __init__(self, en_curso: int = OPERACIONES_EN_CURSO) -> None:
        self.en_curso = en_curso
        self._lugares = threading.BoundedSemaphore(en_curso)
        self._pool = ThreadPoolExecutor(max_workers=en_curso, thread_name_prefix="sales-cache")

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


class CacheDeInventarioRedis:
    """Implementación de `CacheDeInventario` sobre el Redis compartido del compose."""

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
        self._leer_y_contar = client.register_script(_LEER_Y_CONTAR)
        self._escribir_ordenado = client.register_script(_ESCRIBIR_ORDENADO)

    @property
    def errores(self) -> int:
        with self._lock:
            return self._errores

    def _error(self, operacion: str, evento_id: str | None, exc: BaseException) -> None:
        with self._lock:
            self._errores += 1
        log.warning("cache_no_disponible", operacion=operacion, evento_id=evento_id, error=type(exc).__name__)

    def _llamar(self, operacion: str, evento_id: str | None, fn: Callable[[], Any]) -> tuple[bool, Any]:
        if not self.corte.permitir():
            return False, None  # corte abierto (o ya hay una prueba): directo a la base, sin error nuevo
        try:
            resultado = self.ejecutor.correr(fn, self.plazo)
        except Exception as exc:  # noqa: BLE001 - Redis, plazo o lo inesperado: nunca corta el pedido
            self.corte.falla()
            self._error(operacion, evento_id, exc)
            return False, None
        self.corte.exito()
        return True, resultado

    def leer(self, evento_id: str) -> InventarioDeEvento | None:
        clave = PREFIJO + evento_id
        ok, valor = self._llamar(
            "leer", evento_id, lambda: self._leer_y_contar(keys=[clave, CLAVE_ACIERTOS, CLAVE_FALLOS])
        )
        if not ok or valor is None:
            return None
        try:
            return desde_json(valor)
        except CopiaIlegible as exc:
            # La lectura se contó como acierto; una copia que no sirve es un fallo.
            log.warning("cache_copia_ilegible", evento_id=evento_id, motivo=str(exc))
            self._llamar("recontar", evento_id, self._acierto_a_fallo)
            return None

    def _acierto_a_fallo(self) -> None:
        pipe = self.client.pipeline()
        pipe.decr(CLAVE_ACIERTOS)
        pipe.incr(CLAVE_FALLOS)
        pipe.execute()

    def escribir(self, inventario: InventarioDeEvento, leido_en: int, *, esperar: bool = True) -> None:
        texto = a_json(inventario)
        clave = PREFIJO + inventario.evento_id

        def operacion():
            return self._escribir_ordenado(keys=[clave], args=[marca_de_lectura(leido_en), texto, self.ttl])

        if esperar:
            self._llamar("escribir", inventario.evento_id, operacion)
        else:
            self._en_segundo_plano("escribir", inventario.evento_id, operacion)

    def _en_segundo_plano(self, operacion: str, evento_id: str | None, fn: Callable[[], Any]) -> None:
        """Como `_llamar`, sin esperar el resultado. Sin lugar libre en el pool, se descarta: la
        copia vence sola y la escritura ordenada evita que una tardía pise una más nueva."""
        if not self.corte.permitir():
            return

        def al_terminar(exc: BaseException | None) -> None:
            if exc is None:
                self.corte.exito()
            else:
                self.corte.falla()
                self._error(operacion, evento_id, exc)

        try:
            lanzada = self.ejecutor.lanzar(fn, al_terminar)
        except Exception as exc:  # noqa: BLE001 - nunca corta el pedido
            self.corte.falla()
            self._error(operacion, evento_id, exc)
            return
        if not lanzada:
            self.corte.soltar()
            log.info("cache_escritura_descartada", operacion=operacion, evento_id=evento_id, motivo="sin_lugar")

    def contadores(self) -> tuple[int, int] | None:
        """(aciertos, fallos), o `None` si Redis no responde."""
        ok, valores = self._llamar("estadisticas", None, lambda: self.client.mget(CLAVE_ACIERTOS, CLAVE_FALLOS))
        if not ok:
            return None
        return tuple(int(v or 0) for v in valores)  # type: ignore[return-value]
