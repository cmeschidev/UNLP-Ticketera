"""Ledger de doble entrada: cuentas, asientos y transacciones inmutables.

| Origen | Debe | Haber |
|---|---|---|
| pago aprobado | `caja:gateway:<gw>` monto | `owner:<id>:retenido` (o `disponible`) neto; `tiketear:comisiones` comisión |
| liberación | `owner:<id>:retenido` saldo del evento | `owner:<id>:disponible` |
| liquidación | `owner:<id>:disponible` saldo | `egresos:liquidaciones` |

Cada asiento puede llevar el `evento_id` como dimensión, para calcular el saldo retenido o
disponible de un evento. Una corrección es una transacción inversa: nunca se modifica una.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from payments.domain.dinero import CENTAVO
from payments.domain.errores import TransaccionDesbalanceada

COMISIONES = "tiketear:comisiones"
EGRESOS = "egresos:liquidaciones"


def cuenta_caja(gateway: str) -> str:
    return f"caja:gateway:{gateway}"


def cuenta_retenido(owner_id: str) -> str:
    return f"owner:{owner_id}:retenido"


def cuenta_disponible(owner_id: str) -> str:
    return f"owner:{owner_id}:disponible"


@dataclass(frozen=True)
class Asiento:
    cuenta: str
    debe: Decimal = Decimal("0.00")
    haber: Decimal = Decimal("0.00")
    evento_id: str | None = None

    def __post_init__(self) -> None:
        for valor in (self.debe, self.haber):
            if valor < 0 or valor != valor.quantize(CENTAVO):
                raise TransaccionDesbalanceada("Cada importe de un asiento es positivo y con 2 decimales")
        if (self.debe > 0) == (self.haber > 0):
            raise TransaccionDesbalanceada("Cada asiento va al debe o al haber, no a los dos ni a ninguno")


@dataclass(frozen=True)
class Transaccion:
    origen_tipo: str
    origen_id: str
    descripcion: str
    asientos: tuple[Asiento, ...]
    creada_en: datetime
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        if len(self.asientos) < 2:
            raise TransaccionDesbalanceada("Una transacción tiene al menos dos asientos")
        debe = sum((a.debe for a in self.asientos), Decimal(0))
        haber = sum((a.haber for a in self.asientos), Decimal(0))
        if debe != haber:
            raise TransaccionDesbalanceada(f"Debe ({debe}) y haber ({haber}) no coinciden")

    @property
    def total(self) -> Decimal:
        return sum((a.debe for a in self.asientos), Decimal(0))

    def inversa(self, *, motivo: str, ahora: datetime) -> "Transaccion":
        """Transacción que anula esta: mismos importes con debe y haber intercambiados."""
        asientos = tuple(Asiento(a.cuenta, debe=a.haber, haber=a.debe, evento_id=a.evento_id) for a in self.asientos)
        return Transaccion("correccion", self.id, motivo, asientos, ahora)


def transaccion_pago(
    *,
    intento_id: str,
    gateway: str,
    owner_id: str,
    evento_id: str,
    monto: Decimal,
    comision: Decimal,
    neto: Decimal,
    en_disponible: bool,
    ahora: datetime,
) -> Transaccion:
    cuenta_owner = cuenta_disponible(owner_id) if en_disponible else cuenta_retenido(owner_id)
    asientos = [Asiento(cuenta_caja(gateway), debe=monto, evento_id=evento_id)]
    if neto > 0:
        asientos.append(Asiento(cuenta_owner, haber=neto, evento_id=evento_id))
    if comision > 0:
        asientos.append(Asiento(COMISIONES, haber=comision, evento_id=evento_id))
    return Transaccion("pago", intento_id, f"Pago aprobado del intento {intento_id}", tuple(asientos), ahora)


def transaccion_liberacion(*, evento_id: str, owner_id: str, monto: Decimal, ahora: datetime) -> Transaccion:
    return Transaccion(
        "liberacion",
        evento_id,
        f"Liberación de lo retenido del evento {evento_id}",
        (
            Asiento(cuenta_retenido(owner_id), debe=monto, evento_id=evento_id),
            Asiento(cuenta_disponible(owner_id), haber=monto, evento_id=evento_id),
        ),
        ahora,
    )


def transaccion_liquidacion(
    *, liquidacion_id: str, owner_id: str, lineas: list[tuple[str, Decimal]], ahora: datetime
) -> Transaccion:
    asientos: list[Asiento] = []
    for evento_id, monto in lineas:
        asientos.append(Asiento(cuenta_disponible(owner_id), debe=monto, evento_id=evento_id))
        asientos.append(Asiento(EGRESOS, haber=monto, evento_id=evento_id))
    return Transaccion(
        "liquidacion", liquidacion_id, f"Liquidación {liquidacion_id} al owner {owner_id}", tuple(asientos), ahora
    )
