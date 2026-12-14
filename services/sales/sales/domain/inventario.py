"""Agregado `InventarioDeEvento` y servicio de dominio `ConciliadorDeInventario`.

El inventario de un evento es su estado de venta local más sus sectores y, en los numerados, sus
asientos. La configuración comercial (sectores, tipos, capacidades, precios y asientos) es
inmutable en la Etapa I: solo cambian el estado, el nombre, el owner, las fechas y los nombres de
los sectores.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sales.domain.configuracion import ConfiguracionDeVenta, DatosDescriptivos
from sales.domain.errores import ConfiguracionInmutable
from sales.domain.valores import (
    CIERRE_VENTA_ANTICIPACION,
    EstadoAsiento,
    EstadoVenta,
    Precio,
    TipoSector,
    VentanaDeVentas,
)


@dataclass(frozen=True)
class AsientoInventario:
    asiento_evento_id: str
    fila: str
    numero: int
    estado: EstadoAsiento = EstadoAsiento.DISPONIBLE


@dataclass(frozen=True)
class SectorInventario:
    sector_evento_id: str
    nombre: str
    tipo: TipoSector
    capacidad: int
    precio: Precio
    cantidad_reservada: int = 0
    cantidad_vendida: int = 0
    asientos: tuple[AsientoInventario, ...] = ()

    @property
    def disponibles(self) -> int:
        return self.capacidad - self.cantidad_reservada - self.cantidad_vendida


@dataclass(frozen=True)
class InventarioDeEvento:
    evento_id: str
    nombre: str
    owner_id: str
    estado: EstadoVenta
    inicia_en: datetime
    finaliza_en: datetime
    ventas: VentanaDeVentas
    sectores: tuple[SectorInventario, ...] = field(default=())
    descriptivos: DatosDescriptivos = field(default_factory=DatosDescriptivos)

    @property
    def cierra_venta_en(self) -> datetime:
        """Cierre efectivo de la venta: la ventana persistida o una hora antes del inicio, lo primero."""
        return min(self.ventas.hasta, self.inicia_en - CIERRE_VENTA_ANTICIPACION)

    def a_la_venta(self, ahora: datetime) -> bool:
        return self.estado is EstadoVenta.HABILITADO and self.ventas.desde <= ahora < self.cierra_venta_en

    @property
    def cantidad_asientos(self) -> int:
        return sum(len(s.asientos) for s in self.sectores)

    @classmethod
    def desde_configuracion(cls, config: ConfiguracionDeVenta) -> "InventarioDeEvento":
        """Inventario inicial: cantidades en 0 y todos los asientos disponibles."""
        return cls(
            evento_id=config.evento_id,
            nombre=config.nombre,
            owner_id=config.owner_id,
            estado=config.estado,
            inicia_en=config.inicia_en,
            finaliza_en=config.finaliza_en,
            ventas=config.ventas,
            sectores=tuple(
                SectorInventario(
                    sector_evento_id=s.sector_evento_id,
                    nombre=s.nombre,
                    tipo=s.tipo,
                    capacidad=s.capacidad,
                    precio=s.precio,
                    asientos=tuple(AsientoInventario(a.asiento_evento_id, a.fila, a.numero) for a in s.asientos),
                )
                for s in config.sectores
            ),
            descriptivos=config.descriptivos or DatosDescriptivos(),
        )


class Resultado(StrEnum):
    CREADO = "creado"
    ACTUALIZADO = "actualizado"
    SIN_CAMBIOS = "sin_cambios"


def _firma_comercial(sectores) -> dict[str, tuple]:
    return {
        s.sector_evento_id: (
            s.tipo,
            s.capacidad,
            s.precio,
            frozenset((a.asiento_evento_id, a.fila, a.numero) for a in s.asientos),
        )
        for s in sectores
    }


class ConciliadorDeInventario:
    """Decide qué hacer con una configuración de catalog frente al inventario local."""

    @staticmethod
    def conciliar(actual: InventarioDeEvento | None, config: ConfiguracionDeVenta) -> Resultado:
        if actual is None:
            return Resultado.CREADO
        if _firma_comercial(actual.sectores) != _firma_comercial(config.sectores):
            raise ConfiguracionInmutable(
                f"la configuración comercial del evento {config.evento_id} cambió (sectores, capacidades, "
                "precios o asientos) y no se puede modificar en la Etapa I"
            )
        datos_actuales = (
            actual.nombre,
            actual.owner_id,
            actual.estado,
            actual.inicia_en,
            actual.finaliza_en,
            actual.ventas,
            {s.sector_evento_id: s.nombre for s in actual.sectores},
            # Un catalog que no informa lugar ni imágenes conserva lo guardado: no cuenta como cambio.
            actual.descriptivos if config.descriptivos is not None else None,
        )
        datos_nuevos = (
            config.nombre,
            config.owner_id,
            config.estado,
            config.inicia_en,
            config.finaliza_en,
            config.ventas,
            {s.sector_evento_id: s.nombre for s in config.sectores},
            config.descriptivos,
        )
        return Resultado.SIN_CAMBIOS if datos_actuales == datos_nuevos else Resultado.ACTUALIZADO
