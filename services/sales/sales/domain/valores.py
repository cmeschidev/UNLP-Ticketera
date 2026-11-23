"""Value objects del inventario de sales."""

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from sales.domain.errores import ConfiguracionInvalida


class EstadoVenta(StrEnum):
    PENDIENTE = "PENDIENTE"
    HABILITADO = "HABILITADO"
    SUSPENDIDO = "SUSPENDIDO"
    CANCELADO = "CANCELADO"

    @classmethod
    def desde_catalog(cls, estado: str) -> "EstadoVenta":
        """`publicado` → HABILITADO, `suspendido` → SUSPENDIDO, `cancelado` → CANCELADO; otro → PENDIENTE."""
        return _ESTADOS_CATALOG.get((estado or "").strip().lower(), cls.PENDIENTE)


_ESTADOS_CATALOG = {
    "publicado": EstadoVenta.HABILITADO,
    "suspendido": EstadoVenta.SUSPENDIDO,
    "cancelado": EstadoVenta.CANCELADO,
}


class TipoSector(StrEnum):
    NUMERADO = "NUMERADO"
    GENERAL = "GENERAL"


class EstadoAsiento(StrEnum):
    DISPONIBLE = "DISPONIBLE"
    RESERVADO = "RESERVADO"
    VENDIDO = "VENDIDO"


CENTAVO = Decimal("0.01")


@dataclass(frozen=True, order=True)
class Precio:
    """Precio unitario en ARS, con 2 decimales (redondeo HALF_UP) y mayor o igual a 0."""

    valor: Decimal

    @classmethod
    def de(cls, valor: Decimal | str | int | float) -> "Precio":
        try:
            d = Decimal(str(valor))
        except (InvalidOperation, ValueError):
            raise ConfiguracionInvalida(f"precio inválido: {valor!r}") from None
        if not d.is_finite() or d < 0:
            raise ConfiguracionInvalida(f"precio inválido: {valor!r}")
        return cls(d.quantize(CENTAVO, rounding=ROUND_HALF_UP))

    def __str__(self) -> str:
        return f"{self.valor:.2f}"


@dataclass(frozen=True)
class VentanaDeVentas:
    """Ventana de ventas `[desde, hasta)`: `desde` inclusive, `hasta` exclusivo."""

    desde: datetime
    hasta: datetime

    def __post_init__(self) -> None:
        if self.desde.tzinfo is None or self.hasta.tzinfo is None:
            raise ConfiguracionInvalida("las fechas de la ventana de ventas deben tener zona horaria")
        if not self.desde < self.hasta:
            raise ConfiguracionInvalida("ventas_desde debe ser anterior a ventas_hasta")

    def contiene(self, momento: datetime) -> bool:
        return self.desde <= momento < self.hasta


class EstadoReserva(StrEnum):
    PENDIENTE = "PENDIENTE"
    PROCESANDO_PAGO = "PROCESANDO_PAGO"
    CONFIRMADA = "CONFIRMADA"
    VENCIDA = "VENCIDA"
    CANCELADA = "CANCELADA"


class ResultadoIntento(StrEnum):
    EXITO = "EXITO"
    REPETIDA = "REPETIDA"
    RECHAZADO = "RECHAZADO"
    ERROR = "ERROR"
