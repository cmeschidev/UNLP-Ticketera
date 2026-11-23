"""`ConfiguracionDeVenta`: la foto de un evento que informa catalog, ya validada.

Construir una configuración valida el contrato; si algo no cumple, lanza `ConfiguracionInvalida`.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sales.domain.errores import ConfiguracionInvalida
from sales.domain.valores import EstadoVenta, Precio, TipoSector, VentanaDeVentas

MAX_BIGINT = 2**63 - 1


def _id(valor: object, nombre: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 < valor <= MAX_BIGINT:
        raise ConfiguracionInvalida(f"{nombre} debe ser un entero positivo (valor recibido: {valor!r})")
    return valor


def _texto(valor: object, nombre: str, maximo: int) -> str:
    if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > maximo:
        raise ConfiguracionInvalida(f"{nombre} debe ser un texto de 1 a {maximo} caracteres")
    return valor.strip()


@dataclass(frozen=True)
class AsientoConfig:
    asiento_evento_id: int
    fila: str
    numero: int

    def __post_init__(self) -> None:
        _id(self.asiento_evento_id, "asiento_evento_id")
        object.__setattr__(self, "fila", _texto(self.fila, "fila", 10))
        if isinstance(self.numero, bool) or not isinstance(self.numero, int) or self.numero < 0:
            raise ConfiguracionInvalida(f"numero de asiento inválido: {self.numero!r}")


@dataclass(frozen=True)
class SectorConfig:
    sector_evento_id: int
    nombre: str
    tipo: TipoSector
    capacidad: int
    precio: Precio
    asientos: tuple[AsientoConfig, ...] = ()

    def __post_init__(self) -> None:
        _id(self.sector_evento_id, "sector_evento_id")
        object.__setattr__(self, "nombre", _texto(self.nombre, "nombre del sector", 100))
        if not isinstance(self.tipo, TipoSector):
            raise ConfiguracionInvalida(f"tipo de sector desconocido: {self.tipo!r}")
        if isinstance(self.capacidad, bool) or not isinstance(self.capacidad, int) or self.capacidad < 0:
            raise ConfiguracionInvalida(f"capacidad inválida en el sector {self.sector_evento_id}: {self.capacidad!r}")
        if self.tipo is TipoSector.NUMERADO and self.capacidad != len(self.asientos):
            raise ConfiguracionInvalida(
                f"el sector numerado {self.sector_evento_id} tiene capacidad {self.capacidad} "
                f"y {len(self.asientos)} asientos"
            )
        if self.tipo is TipoSector.GENERAL and self.asientos:
            raise ConfiguracionInvalida(f"el sector general {self.sector_evento_id} no puede tener asientos")
        ubicaciones = {(a.fila, a.numero) for a in self.asientos}
        if len(ubicaciones) != len(self.asientos):
            raise ConfiguracionInvalida(f"el sector {self.sector_evento_id} repite fila y número de asiento")


@dataclass(frozen=True)
class ConfiguracionDeVenta:
    evento_id: int
    nombre: str
    owner_id: uuid.UUID
    estado: EstadoVenta
    inicia_en: datetime
    finaliza_en: datetime
    ventas: VentanaDeVentas
    sectores: tuple[SectorConfig, ...] = field(default=())

    def __post_init__(self) -> None:
        _id(self.evento_id, "evento_id")
        object.__setattr__(self, "nombre", _texto(self.nombre, "nombre del evento", 200))
        if not isinstance(self.owner_id, uuid.UUID):
            raise ConfiguracionInvalida("owner_id debe ser un UUID")
        if self.inicia_en.tzinfo is None or self.finaliza_en.tzinfo is None:
            raise ConfiguracionInvalida("las fechas del evento deben tener zona horaria")
        if not self.inicia_en < self.finaliza_en:
            raise ConfiguracionInvalida("inicia_en debe ser anterior a finaliza_en")
        if not self.ventas.hasta <= self.inicia_en:
            raise ConfiguracionInvalida("ventas_hasta no puede ser posterior a inicia_en")
        sectores = [s.sector_evento_id for s in self.sectores]
        if len(set(sectores)) != len(sectores):
            raise ConfiguracionInvalida("hay sectores con el mismo sector_evento_id")
        asientos = [a.asiento_evento_id for s in self.sectores for a in s.asientos]
        if len(set(asientos)) != len(asientos):
            raise ConfiguracionInvalida("hay asientos con el mismo asiento_evento_id")

    @property
    def cantidad_asientos(self) -> int:
        return sum(len(s.asientos) for s in self.sectores)
