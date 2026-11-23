"""DTOs de la API (Pydantic)."""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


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


class DestinatarioIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    email: EmailStr


class EnvioDirectoIn(BaseModel):
    plantilla: str = Field(min_length=1, max_length=64, examples=["completar-registro"])
    destinatario: DestinatarioIn
    parametros: dict[str, str] = Field(default_factory=dict, examples=[{"link": "http://localhost:3001/..."}])


class EnvioOut(BaseModel):
    envio_id: str
    plantilla: str
    user_id: str
    estado: str
    enviada_en: datetime | None


class EnvioDetalleOut(EnvioOut):
    origen: str
    stream: str | None
    event_id: str | None
    event_type: str | None
    cliente: str | None
    parametros: dict[str, str]
    intentos: int
    proximo_intento_en: datetime | None
    ultimo_error: str | None
    creada_en: datetime


class EnviosOut(BaseModel):
    items: list[EnvioDetalleOut]
    siguiente: str | None
