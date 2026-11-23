"""Casos de uso del inventario: sincronización con catalog, consulta de disponibilidad y datos demo.

Son sincrónicos: la API los ejecuta en un hilo (`asyncio.to_thread`).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sales.domain.demo import configuracion_demo
from sales.domain.errores import EventoNoEncontrado
from sales.domain.inventario import ConciliadorDeInventario, InventarioDeEvento, Resultado
from sales.domain.puertos import CatalogoDeEventos, Reloj, UnidadDeTrabajo
from sales.domain.valores import EstadoVenta
from ticketera_logging import get_logger

log = get_logger("sales.inventario")


class RelojSistema:
    def ahora(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True)
class ResultadoSincronizacion:
    evento_id: int
    estado: EstadoVenta
    sectores: int
    asientos: int
    resultado: Resultado


class SincronizarInventario:
    """Aplica la configuración vigente de catalog, todo o nada y serializado por evento.

    El advisory lock del evento se toma **antes** de consultar a catalog y se libera al terminar la
    escritura local, para que una consulta vieja no pise una nueva.
    """

    def __init__(self, uow: UnidadDeTrabajo, reloj: Reloj | None = None) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()

    def ejecutar(self, evento_id: int, catalogo: CatalogoDeEventos) -> ResultadoSincronizacion:
        with self.uow() as repo:
            repo.bloquear_evento(evento_id)
            config = catalogo.obtener_configuracion(evento_id)
            resultado = ConciliadorDeInventario.conciliar(repo.obtener(evento_id), config)
            ahora = self.reloj.ahora()
            if resultado is Resultado.CREADO:
                repo.crear(config, ahora)
            elif resultado is Resultado.ACTUALIZADO:
                repo.actualizar(config, ahora)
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
    def __init__(self, lectura: UnidadDeTrabajo, reloj: Reloj | None = None) -> None:
        self.lectura = lectura
        self.reloj = reloj or RelojSistema()

    def ejecutar(self, evento_id: int) -> Disponibilidad:
        with self.lectura() as repo:
            inventario = repo.obtener(evento_id)
        if inventario is None:
            raise EventoNoEncontrado(f"sales no tiene el evento {evento_id}")
        return Disponibilidad(inventario, inventario.a_la_venta(self.reloj.ahora()))


class SembrarEventoDemo:
    """Crea el evento demo si no existe; si ya existe no lo toca. Seguro con réplicas simultáneas."""

    def __init__(self, uow: UnidadDeTrabajo, owner_id: uuid.UUID, reloj: Reloj | None = None) -> None:
        self.uow = uow
        self.owner_id = owner_id
        self.reloj = reloj or RelojSistema()

    def ejecutar(self) -> bool:
        ahora = self.reloj.ahora()
        config = configuracion_demo(ahora, self.owner_id)
        with self.uow() as repo:
            repo.bloquear_evento(config.evento_id)
            creado = repo.crear(config, ahora)
        log.info("evento_demo", evento_id=config.evento_id, creado=creado)
        return creado
