"""Casos de uso del inventario: sincronización con catalog (por evento y el ciclo periódico desde
el listado público) y consulta de disponibilidad.

Son sincrónicos: la API los ejecuta en un hilo (`asyncio.to_thread`).
"""

import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from sales.domain.configuracion import ConfiguracionDeVenta
from sales.domain.errores import ConfiguracionInmutable, ConfiguracionInvalida, EventoNoEncontrado
from sales.domain.inventario import ConciliadorDeInventario, InventarioDeEvento, Resultado
from sales.domain.listado import ParametrosProvisorios, configuracion_desde_listado
from sales.domain.puertos import (
    CacheDeInventario,
    CatalogoDeEventos,
    ListadoDeEventos,
    Reloj,
    SinCache,
    UnidadDeTrabajo,
)
from sales.domain.valores import EstadoVenta, es_id_catalogo
from ticketera_logging import get_logger

log = get_logger("sales.inventario")


class RelojSistema:
    def ahora(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True)
class ResultadoSincronizacion:
    evento_id: str
    estado: EstadoVenta
    sectores: int
    asientos: int
    resultado: Resultado


class FuenteFija:
    """Fuente de una configuración ya armada (por ejemplo, desde el listado de catalog)."""

    def __init__(self, config: ConfiguracionDeVenta) -> None:
        self.config = config

    def obtener_configuracion(self, evento_id: str) -> ConfiguracionDeVenta:
        return self.config


class RefrescarDisponibilidad:
    """Reescribe la copia de la disponibilidad desde la base (write-through, design D2 de
    etapa2-sales-cache-disponibilidad).

    Se llama **después** del commit del cambio, con una lectura nueva, para no dejar en la copia un
    estado que después se revierta. Si el evento no existe no escribe nada. Nunca lanza: el cambio
    ya está confirmado y una falla al refrescar solo deja que la copia vieja venza sola (5 s).
    """

    def __init__(self, lectura: UnidadDeTrabajo | None, cache: CacheDeInventario | None) -> None:
        """`lectura` es la unidad de trabajo del inventario; puede faltar solo sin caché."""
        self.cache = cache or SinCache()
        if lectura is None and not isinstance(self.cache, SinCache):
            raise ValueError("para refrescar la caché hace falta la lectura del inventario")
        self.lectura = lectura

    def ejecutar(self, evento_id: str) -> None:
        if self.lectura is None or isinstance(self.cache, SinCache):
            return
        try:
            leido_en = time.time_ns()  # antes de leer: ordena las escrituras (design D10)
            with self.lectura() as repo:
                inventario = repo.obtener(evento_id)
            if inventario is not None:
                self.cache.escribir(inventario, leido_en)
        except Exception as exc:  # noqa: BLE001 - el refresco nunca cambia el resultado del cambio
            log.warning("cache_refresco_fallido", evento_id=evento_id, error=type(exc).__name__)


class SincronizarInventario:
    """Aplica la configuración vigente de catalog, todo o nada y serializado por evento.

    El advisory lock del evento se toma **antes** de consultar a catalog y se libera al terminar la
    escritura local, para que una consulta vieja no pise una nueva. Un evento `CANCELADO` en sales
    sigue `CANCELADO`: la sincronización no lo reactiva.
    """

    def __init__(
        self, uow: UnidadDeTrabajo, reloj: Reloj | None = None, cache: CacheDeInventario | None = None
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.cache = cache or SinCache()

    def ejecutar(self, evento_id: str, catalogo: CatalogoDeEventos) -> ResultadoSincronizacion:
        with self.uow() as repo:
            repo.bloquear_evento(evento_id)
            config = catalogo.obtener_configuracion(evento_id)
            if config.descriptivos is not None and config.descriptivos.descartadas:
                log.warning(
                    "imagen_de_catalog_descartada", evento_id=evento_id, campos=list(config.descriptivos.descartadas)
                )
            actual = repo.obtener(evento_id)
            if actual is not None and actual.estado is EstadoVenta.CANCELADO:
                config = replace(config, estado=EstadoVenta.CANCELADO)
            resultado = ConciliadorDeInventario.conciliar(actual, config)
            ahora = self.reloj.ahora()
            if resultado is Resultado.CREADO:
                repo.crear(config, ahora)
            elif resultado is Resultado.ACTUALIZADO:
                repo.actualizar(config, ahora)
        if resultado in (Resultado.CREADO, Resultado.ACTUALIZADO):
            RefrescarDisponibilidad(self.uow, self.cache).ejecutar(evento_id)
        log.info(
            "inventario_sincronizado",
            evento_id=evento_id,
            resultado=resultado.value,
            estado=config.estado.value,
            sectores=len(config.sectores),
            asientos=config.cantidad_asientos,
        )
        return ResultadoSincronizacion(
            evento_id, config.estado, len(config.sectores), config.cantidad_asientos, resultado
        )


@dataclass(frozen=True)
class Disponibilidad:
    inventario: InventarioDeEvento
    a_la_venta: bool


class ConsultarDisponibilidad:
    """Disponibilidad desde la copia de pocos segundos; sin copia, desde la base, y la deja escrita.

    `a_la_venta` se calcula en cada consulta con la hora actual: la copia guarda el agregado, no el
    resultado (design D4 de etapa2-sales-cache-disponibilidad).
    """

    def __init__(
        self, lectura: UnidadDeTrabajo, cache: CacheDeInventario | None = None, reloj: Reloj | None = None
    ) -> None:
        self.lectura = lectura
        self.cache = cache or SinCache()
        self.reloj = reloj or RelojSistema()

    def ejecutar(self, evento_id: str) -> Disponibilidad:
        inventario = self.cache.leer(evento_id)
        if inventario is None:
            leido_en = time.time_ns()  # antes de leer: no pisa un refresco posterior (design D10)
            with self.lectura() as repo:
                inventario = repo.obtener(evento_id)
            if inventario is None:
                raise EventoNoEncontrado(f"sales no tiene el evento {evento_id}")
            # Sin esperar: la consulta ya pagó el plazo de la lectura de la copia (design D9).
            self.cache.escribir(inventario, leido_en, esperar=False)
        return Disponibilidad(inventario, inventario.a_la_venta(self.reloj.ahora()))


@dataclass(frozen=True)
class ResultadoCiclo:
    creados: int = 0
    actualizados: int = 0
    sin_cambios: int = 0
    salteados: int = 0
    suspendidos: int = 0

    @property
    def cambios(self) -> int:
        return self.creados + self.actualizados + self.suspendidos


class SincronizarCatalogo:
    """Ciclo periódico: sincroniza cada evento del listado de catalog y suspende los `HABILITADO`
    que dejaron de publicarse (design D3 y D5 de etapa1-sales-eventos-catalog).

    Cada evento se sincroniza por separado, con su lock: uno inválido o con un cambio comercial se
    saltea con un aviso y no frena a los demás. La suspensión solo corre si se leyó el listado
    completo, para que una página fallida no suspenda eventos.
    """

    def __init__(
        self,
        uow: UnidadDeTrabajo,
        listado: ListadoDeEventos,
        provisorios: ParametrosProvisorios,
        reloj: Reloj | None = None,
        cache: CacheDeInventario | None = None,
    ) -> None:
        self.uow = uow
        self.listado = listado
        self.provisorios = provisorios
        self.reloj = reloj or RelojSistema()
        self.cache = cache or SinCache()

    def ejecutar(self) -> int:
        """Devuelve la cantidad de eventos creados, actualizados o suspendidos (para el log de la tarea)."""
        return self.ciclo().cambios

    def ciclo(self) -> ResultadoCiclo:
        listado = self.listado.listar()
        conteo = {"creados": 0, "actualizados": 0, "sin_cambios": 0, "salteados": 0}
        presentes: set[str] = set()
        for item in listado.eventos:
            evento_id = item.get("id") if hasattr(item, "get") else None
            if es_id_catalogo(evento_id):
                presentes.add(evento_id)  # publicado, aunque sea inválido: no se suspende
            try:
                config = configuracion_desde_listado(item, self.provisorios)
                r = SincronizarInventario(self.uow, self.reloj, self.cache).ejecutar(
                    config.evento_id, FuenteFija(config)
                )
            except (ConfiguracionInvalida, ConfiguracionInmutable) as exc:
                conteo["salteados"] += 1
                log.warning("evento_de_catalog_salteado", evento_id=evento_id, code=exc.code, motivo=str(exc))
                continue
            clave = {Resultado.CREADO: "creados", Resultado.ACTUALIZADO: "actualizados"}.get(r.resultado, "sin_cambios")
            conteo[clave] += 1
        suspendidos = 0
        if listado.completo:
            with self.uow() as repo:
                habilitados = repo.eventos_habilitados()
            for evento_id in sorted(set(habilitados) - presentes):
                if SuspenderEvento(self.uow, self.reloj, self.cache).ejecutar(evento_id):
                    suspendidos += 1
        else:
            log.warning("listado_de_catalog_incompleto", eventos=len(listado.eventos))
        resultado = ResultadoCiclo(**conteo, suspendidos=suspendidos)
        log.info("ciclo_de_catalog", **{k: getattr(resultado, k) for k in (*conteo, "suspendidos")})
        return resultado


class SuspenderEvento:
    """Pasa a `SUSPENDIDO` un evento `HABILITADO` que dejó de publicarse, bajo el lock del evento."""

    def __init__(
        self, uow: UnidadDeTrabajo, reloj: Reloj | None = None, cache: CacheDeInventario | None = None
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.cache = cache or SinCache()

    def ejecutar(self, evento_id: str) -> bool:
        with self.uow() as repo:
            repo.bloquear_evento(evento_id)
            suspendido = repo.suspender(evento_id, self.reloj.ahora())
        if suspendido:
            RefrescarDisponibilidad(self.uow, self.cache).ejecutar(evento_id)
            log.info("evento_suspendido", evento_id=evento_id, motivo="no_publicado_en_catalog")
        return suspendido
