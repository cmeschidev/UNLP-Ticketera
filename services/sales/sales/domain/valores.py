"""Value objects del inventario de sales."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from sales.domain.errores import ConfiguracionInvalida

# Ids que vienen de catalog (evento, sector y asiento): texto opaco, como `VARCHAR(36)` en catalog
# (design D2 de etapa1-sales-ids-catalog). Cubre UUIDs y los ids actuales (`e-1`, `s-1`).
PATRON_ID_CATALOGO = r"^[A-Za-z0-9_-]{1,36}$"
MAX_OWNER_ID = 64
_ID_CATALOGO = re.compile(PATRON_ID_CATALOGO)

IdCatalogo = str  # alias: un id de catalog es un str que cumple PATRON_ID_CATALOGO


def es_id_catalogo(valor: object) -> bool:
    return isinstance(valor, str) and _ID_CATALOGO.fullmatch(valor) is not None


def id_catalogo(valor: object, nombre: str = "id") -> IdCatalogo:
    """Valida un id de catalog; lanza `ConfiguracionInvalida` si no cumple el formato."""
    if not es_id_catalogo(valor):
        raise ConfiguracionInvalida(
            f"{nombre} debe ser un texto de 1 a 36 letras, dígitos, '-' o '_' (valor recibido: {valor!r})"
        )
    return str(valor)


def owner_id(valor: object) -> str:
    """Valida el owner del evento: texto de 1 a 64 caracteres (como en catalog y payments)."""
    if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > MAX_OWNER_ID:
        raise ConfiguracionInvalida(f"owner_id debe ser un texto de 1 a {MAX_OWNER_ID} caracteres")
    return valor.strip()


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

# Cierre fijo de la venta digital: ninguna entrada se vende dentro de la hora previa al inicio del
# evento. Es una regla fija de negocio de sales (no un campo de catalog): el cierre efectivo es
# `min(ventas_hasta, inicia_en - CIERRE_VENTA_ANTICIPACION)`.
CIERRE_VENTA_ANTICIPACION = timedelta(hours=1)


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
