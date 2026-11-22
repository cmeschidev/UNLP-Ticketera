"""DTOs de la API (Pydantic)."""

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: bool
    redis: bool


class SesionOut(BaseModel):
    user_id: str
    roles: list[str]


class ErrorOut(BaseModel):
    detail: str


# --- Pagos (etapa1-payments-core) -----------------------------------------------------------------

from datetime import datetime  # noqa: E402

from pydantic import AwareDatetime, Field  # noqa: E402


class IntentoIn(BaseModel):
    orden_id: str = Field(min_length=1, max_length=128, examples=["orden-123"])
    cliente_id: str = Field(min_length=1, max_length=64)
    monto: str = Field(max_length=20, description="Decimal con hasta 2 decimales, como string", examples=["15000.00"])
    moneda: str = Field(examples=["ARS"])
    evento_id: str = Field(min_length=1, max_length=64, examples=["7"])
    owner_id: str = Field(min_length=1, max_length=64)
    evento_nombre: str = Field(min_length=1, max_length=200, examples=["Recital X"])
    fin_evento: AwareDatetime
    descripcion: str = Field(max_length=300, examples=["2 entradas Campo"])
    return_url: str = Field(max_length=500, examples=["http://localhost:3003/compra/orden-123"])
    vence_en: AwareDatetime | None = None


class IntentoOut(BaseModel):
    intento_id: str
    orden_id: str
    estado: str = Field(description="pendiente | en_gateway | aprobado | vencido")
    monto: str
    moneda: str
    gateway: str | None = Field(description="Gateway del pago aprobado")
    checkout_url: str
    vence_en: datetime
    aprobado_en: datetime | None


class WebhookOut(BaseModel):
    resultado: str


class RetencionOut(BaseModel):
    evento_id: str
    owner_id: str
    evento_nombre: str
    fin_evento: datetime
    libera_en: datetime
    estado: str = Field(description="retenida | liberada | bloqueada")
    monto_retenido: str


class CambioFinIn(BaseModel):
    fin_evento: AwareDatetime


class LineaOut(BaseModel):
    evento_id: str
    monto: str


class LiquidacionOut(BaseModel):
    liquidacion_id: str
    owner_id: str
    monto: str
    estado: str
    creada_en: datetime
    lineas: list[LineaOut]


class EventoSaldoOut(RetencionOut):
    monto_disponible: str


class SaldoOwnerOut(BaseModel):
    retenido: str
    disponible: str
    liquidado: str
    eventos: list[EventoSaldoOut]
    liquidaciones: list[LiquidacionOut]
