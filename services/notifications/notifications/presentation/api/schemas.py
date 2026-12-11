"""DTOs de la API (Pydantic)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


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
    """Quién recibe el envío: el `email` o el `telefono` (E.164) según el canal; `user_id` es opcional."""

    user_id: str | None = Field(default=None, min_length=1, max_length=64)
    email: str | None = Field(default=None, max_length=320, examples=["persona@ticketera.local"])
    telefono: str | None = Field(default=None, max_length=32, examples=["+5492215550101"])


Canal = Literal["email", "sms"]


class EnvioDirectoIn(BaseModel):
    plantilla: str = Field(min_length=1, max_length=64, examples=["completar-registro"])
    canal: Canal = Field(default="email")
    destinatario: DestinatarioIn
    parametros: dict[str, Any] = Field(default_factory=dict, examples=[{"link": "http://localhost:3001/..."}])


class EnvioAceptadoOut(BaseModel):
    envio_id: str
    estado: str = Field(examples=["pendiente"])
    creada_en: datetime


class EnvioOut(BaseModel):
    envio_id: str
    plantilla: str
    canal: str
    destino: str | None
    user_id: str | None
    estado: str
    enviada_en: datetime | None


class EnvioDetalleOut(EnvioOut):
    plantilla_version: int | None
    origen: str
    stream: str | None
    event_id: str | None
    event_type: str | None
    cliente: str | None
    parametros: dict[str, Any]
    intentos: int
    proximo_intento_en: datetime | None
    ultimo_error: str | None
    creada_en: datetime


class EnviosOut(BaseModel):
    items: list[EnvioDetalleOut]
    siguiente: str | None


# --- plantillas ---


class VariableIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=64, examples=["evento_nombre"])
    requerida: bool = True
    secreta: bool = False
    descripcion: str = Field(default="", max_length=200)


class VarianteEmailIn(BaseModel):
    asunto: str = Field(min_length=1, max_length=300)
    html: str = Field(min_length=1, max_length=50_000)
    texto: str = Field(min_length=1, max_length=20_000)


class VarianteSmsIn(BaseModel):
    texto: str = Field(min_length=1, max_length=1000)


class VariantesIn(BaseModel):
    email: VarianteEmailIn | None = None
    sms: VarianteSmsIn | None = None


class PlantillaIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=64, examples=["recordatorio-evento"])
    descripcion: str = Field(default="", max_length=500)
    variables: list[VariableIn] = Field(default_factory=list, max_length=50)
    variantes: VariantesIn


class PlantillaCambioIn(BaseModel):
    version: int = Field(ge=1, description="La versión leída: si cambió, 409")
    descripcion: str = Field(default="", max_length=500)
    variables: list[VariableIn] = Field(default_factory=list, max_length=50)
    variantes: VariantesIn
    activa: bool = True


class PlantillaResumenOut(BaseModel):
    nombre: str
    descripcion: str
    canales: list[str]
    activa: bool
    sistema: bool
    version: int


class PlantillasOut(BaseModel):
    items: list[PlantillaResumenOut]


class PlantillaOut(PlantillaResumenOut):
    variables: list[VariableIn]
    variantes: VariantesIn
    actualizada_en: datetime | None
    actualizada_por: str | None


class VistaPreviaIn(BaseModel):
    canal: Canal
    parametros: dict[str, Any] = Field(default_factory=dict)


class VistaPreviaOut(BaseModel):
    canal: str
    asunto: str | None = None
    html: str | None = Field(default=None, description="Con el logo como data: URI, listo para un iframe")
    texto: str
