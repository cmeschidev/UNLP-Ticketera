"""Agregado `Liquidacion`: lo disponible de un owner, transferido (de forma simulada) en un pago."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from payments.domain.errores import DatoInvalido


@dataclass(frozen=True)
class LineaLiquidacion:
    evento_id: str
    monto: Decimal


@dataclass(frozen=True)
class Liquidacion:
    owner_id: str
    lineas: tuple[LineaLiquidacion, ...]
    creada_en: datetime
    estado: str = "pagada"  # Etapa I: la transferencia es simulada y se da por pagada al crearse
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        if not self.lineas or any(linea.monto <= 0 for linea in self.lineas):
            raise DatoInvalido("monto", "Una liquidación tiene al menos una línea y montos positivos")

    @property
    def monto(self) -> Decimal:
        return sum((linea.monto for linea in self.lineas), Decimal("0.00"))
