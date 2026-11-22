"""Eventos de dominio que payments publica en el stream `payments.pago`."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

STREAM_PAGO = "payments.pago"
PAGO_APROBADO = "payments.pago.aprobado"
PAGO_VENCIDO = "payments.pago.vencido"


@dataclass(frozen=True)
class EventoDominio:
    event_type: str
    occurred_at: datetime
    data: dict
    version: int = 1
    stream: str = STREAM_PAGO
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))


def pago_aprobado(
    *, intento_id: str, orden_id: str, monto: str, moneda: str, gateway: str, aprobado_en: datetime
) -> EventoDominio:
    return EventoDominio(
        PAGO_APROBADO,
        aprobado_en,
        {
            "intento_id": intento_id,
            "orden_id": orden_id,
            "monto": monto,
            "moneda": moneda,
            "gateway": gateway,
            "aprobado_en": aprobado_en.isoformat(),
        },
    )


def pago_vencido(*, intento_id: str, orden_id: str, ahora: datetime) -> EventoDominio:
    return EventoDominio(PAGO_VENCIDO, ahora, {"intento_id": intento_id, "orden_id": orden_id})
