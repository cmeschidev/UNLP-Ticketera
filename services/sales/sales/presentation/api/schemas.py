"""DTOs de la API (Pydantic)."""

from datetime import datetime
from typing import Literal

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
    code: str | None = Field(default=None, description="Código del error, por ejemplo `EVENT_NOT_FOUND`")


class SincronizacionOut(BaseModel):
    evento_id: int
    estado: Literal["PENDIENTE", "HABILITADO", "SUSPENDIDO", "CANCELADO"]
    sectores: int = Field(description="Cantidad de sectores del evento")
    asientos: int = Field(description="Cantidad de asientos numerados del evento")
    resultado: Literal["creado", "actualizado", "sin_cambios"]


class AsientoOut(BaseModel):
    asiento_evento_id: int
    fila: str
    numero: int
    estado: Literal["DISPONIBLE", "RESERVADO", "VENDIDO"]


class SectorOut(BaseModel):
    sector_evento_id: int
    nombre: str
    tipo_sector: Literal["NUMERADO", "GENERAL"]
    precio: str = Field(description="Precio unitario en ARS con 2 decimales", examples=["15000.00"])
    capacidad: int
    disponibles: int
    asientos: list[AsientoOut] | None = Field(
        default=None, description="Asientos ordenados por fila y número; `null` en los sectores generales"
    )


class DisponibilidadOut(BaseModel):
    evento_id: int
    nombre: str
    estado: Literal["PENDIENTE", "HABILITADO", "SUSPENDIDO", "CANCELADO"]
    inicia_en: datetime
    finaliza_en: datetime
    ventas_desde: datetime
    ventas_hasta: datetime
    a_la_venta: bool = Field(description="HABILITADO y dentro de [ventas_desde, ventas_hasta)")
    sectores: list[SectorOut]
