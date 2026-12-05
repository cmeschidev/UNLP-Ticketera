"""Comisión de tiketeAR: porcentaje más un monto fijo, congelada en el intento al crearlo."""

from dataclasses import dataclass
from decimal import Decimal

from payments.domain.dinero import Dinero, redondear
from payments.domain.errores import DatoInvalido


@dataclass(frozen=True)
class ComisionAplicada:
    porcentaje: Decimal
    fija: Dinero
    comision: Dinero
    neto: Dinero  # lo que le corresponde al owner


@dataclass(frozen=True)
class PoliticaDeComision:
    porcentaje: Decimal
    fija: Dinero

    def aplicar(self, monto: Dinero) -> ComisionAplicada:
        comision = Dinero(redondear(monto.monto * self.porcentaje / Decimal(100)) + self.fija.monto, monto.moneda)
        if comision.monto > monto.monto:
            raise DatoInvalido("monto", f"El monto ({monto}) no cubre la comisión de tiketeAR ({comision})")
        return ComisionAplicada(self.porcentaje, self.fija, comision, monto - comision)
