"""DTOs de la API (Pydantic)."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from pydantic import BaseModel, Field

from catalog.application.use_cases import ResultadoListado
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector


def _importe_como_cadena(importe: Decimal) -> str:
    """Serializa un importe con dos decimales fijos, sin pasar por `float`."""
    return f"{importe:.2f}"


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


class SectorOut(BaseModel):
    id: str = Field(examples=["s-1"])
    nombre: str = Field(examples=["Platea numerada"])
    es_numerado: bool = Field(examples=[True])
    capacidad: int = Field(examples=[100])
    precio: str = Field(description="Decimal con dos decimales, como cadena", examples=["100.00"])

    @classmethod
    def de(cls, sector: Sector) -> SectorOut:
        return cls(
            id=sector.id,
            nombre=sector.nombre,
            es_numerado=sector.es_numerado,
            capacidad=sector.capacidad,
            precio=_importe_como_cadena(sector.precio),
        )


class EventoOut(BaseModel):
    id: str = Field(examples=["e-1"])
    nombre: str = Field(examples=["Concierto de primavera"])
    fecha_inicio: date = Field(examples=["2026-12-15"])
    hora_inicio: time = Field(examples=["20:00:00"])
    lugar: str = Field(examples=["Teatro Argentino"])
    direccion: str | None = Field(default=None, examples=["Av. Colón 1234"])
    inicio_venta: datetime = Field(examples=["2026-11-01T00:00:00Z"])
    precio_desde: str | None = Field(
        description="Precio mínimo con dos decimales, o null si el evento no tiene sectores",
        examples=["100.00", None],
    )
    sectores: list[SectorOut]

    @classmethod
    def de(cls, evento: Evento) -> EventoOut:
        return cls(
            id=evento.id,
            nombre=evento.nombre,
            fecha_inicio=evento.fecha_inicio,
            hora_inicio=evento.hora_inicio,
            lugar=evento.lugar,
            direccion=evento.direccion,
            inicio_venta=evento.inicio_venta,
            precio_desde=None if evento.precio_desde is None else _importe_como_cadena(evento.precio_desde),
            sectores=[SectorOut.de(sector) for sector in evento.sectores],
        )


class PaginaEventos(BaseModel):
    items: list[EventoOut]
    page: int = Field(examples=[1])
    size: int = Field(examples=[20])
    total: int = Field(examples=[1])

    @classmethod
    def de(cls, resultado: ResultadoListado) -> PaginaEventos:
        return cls(
            items=[EventoOut.de(evento) for evento in resultado.eventos],
            page=resultado.page,
            size=resultado.size,
            total=resultado.total,
        )
