"""`Dinero`: importe exacto (Decimal con 2 decimales) en una moneda. Nunca float."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from payments.domain.errores import DatoInvalido

MONEDAS = frozenset({"ARS"})
CENTAVO = Decimal("0.01")


def redondear(valor: Decimal) -> Decimal:
    """Redondea a centavos, hacia arriba desde la mitad."""
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, order=True)
class Dinero:
    monto: Decimal
    moneda: str = "ARS"

    def __post_init__(self) -> None:
        if self.moneda not in MONEDAS:
            raise DatoInvalido("moneda", f"Moneda no soportada: {self.moneda!r} (solo ARS)")
        if not isinstance(self.monto, Decimal) or not self.monto.is_finite():
            raise DatoInvalido("monto", "El monto debe ser un número decimal")
        if self.monto != self.monto.quantize(CENTAVO):
            raise DatoInvalido("monto", "El monto admite hasta 2 decimales")
        object.__setattr__(self, "monto", self.monto.quantize(CENTAVO))

    @classmethod
    def de(cls, raw: str | Decimal | int, moneda: str = "ARS") -> "Dinero":
        try:
            valor = raw if isinstance(raw, Decimal) else Decimal(str(raw))
        except InvalidOperation:
            raise DatoInvalido("monto", "El monto debe ser un número decimal") from None
        return cls(valor, moneda)

    @classmethod
    def cero(cls, moneda: str = "ARS") -> "Dinero":
        return cls(Decimal("0.00"), moneda)

    def _misma_moneda(self, otro: "Dinero") -> None:
        if otro.moneda != self.moneda:
            raise DatoInvalido("moneda", "No se pueden operar importes de monedas distintas")

    def __add__(self, otro: "Dinero") -> "Dinero":
        self._misma_moneda(otro)
        return Dinero(self.monto + otro.monto, self.moneda)

    def __sub__(self, otro: "Dinero") -> "Dinero":
        self._misma_moneda(otro)
        return Dinero(self.monto - otro.monto, self.moneda)

    @property
    def es_positivo(self) -> bool:
        return self.monto > 0

    def __str__(self) -> str:
        return f"{self.monto:.2f}"
