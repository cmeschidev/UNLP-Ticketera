"""DTOs de la API (Pydantic)."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from catalog.application.use_cases import ResultadoListado
from catalog.domain.errors import DatoInvalido
from catalog.domain.evento import (
    DESCRIPCION_MAX,
    DIRECCION_MAX,
    LUGAR_MAX,
    NOMBRE_MAX,
    DatosEdicionEvento,
    Evento,
    TipoEvento,
    normalizar_texto_obligatorio,
)
from catalog.domain.sector import Sector

_LONGITUDES_TEXTO = {
    "nombre": NOMBRE_MAX,
    "descripcion": DESCRIPCION_MAX,
    "lugar": LUGAR_MAX,
    "direccion": DIRECCION_MAX,
}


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


class ErrorConCampoOut(ErrorOut):
    """Error con el campo que lo originó, para las respuestas 409 y 422 de dominio."""

    campo: str | None = None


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


MONEDA = "ARS"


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
    tipo: TipoEvento | None = Field(default=None, description="Tipo del evento, o null si no tiene", examples=["jazz"])
    imagen_hero: str | None = Field(
        default=None,
        description="Ruta relativa a los assets de catalog de la imagen horizontal, o null",
        examples=[None],
    )
    imagen_tile: str | None = Field(
        default=None,
        description="Ruta relativa a los assets de catalog del póster 4:5, o null",
        examples=["eventos/jazz-tile.jpg"],
    )
    owner_id: str = Field(
        description="Id del organizador: el `sub` de su usuario en identity",
        examples=["00000000-0000-4000-8000-000000000101"],
    )
    moneda: Literal["ARS"] = Field(
        default=MONEDA, description="Moneda de `precio_desde` y de cada `precio`: siempre pesos argentinos"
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
            tipo=evento.tipo,
            imagen_hero=evento.imagen_hero,
            imagen_tile=evento.imagen_tile,
            owner_id=evento.owner_id,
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


class EventoGestionIn(BaseModel):
    """Cuerpo de alta y edición: solo campos editables, sin identidad ni estado."""

    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=1, max_length=NOMBRE_MAX, examples=["Concierto de primavera"])
    descripcion: str = Field(min_length=1, max_length=DESCRIPCION_MAX, examples=["Una noche de jazz"])
    lugar: str = Field(min_length=1, max_length=LUGAR_MAX, examples=["Teatro Argentino"])
    direccion: str = Field(min_length=1, max_length=DIRECCION_MAX, examples=["Av. Colón 1234"])
    fecha_inicio: date = Field(examples=["2026-12-15"])
    hora_inicio: time = Field(examples=["20:00:00"])
    inicio_venta: datetime = Field(examples=["2026-11-01T00:00:00Z"])
    tipo: TipoEvento | None = Field(
        default=None,
        description="Tipo del evento; opcional en el borrador y obligatorio para publicar",
        examples=["jazz"],
    )

    @field_validator("nombre", "descripcion", "lugar", "direccion")
    @classmethod
    def texto_obligatorio_valido(cls, valor: str, info: ValidationInfo) -> str:
        campo = info.field_name
        try:
            return normalizar_texto_obligatorio(
                valor,
                campo,
                _LONGITUDES_TEXTO[campo],
                permitir_saltos=campo == "descripcion",
            )
        except DatoInvalido as exc:
            raise ValueError(exc.mensaje) from exc

    @field_validator("inicio_venta")
    @classmethod
    def inicio_venta_con_zona(cls, valor: datetime) -> datetime:
        """La venta sin zona horaria se rechaza en el contrato HTTP, antes del dominio."""
        if valor.tzinfo is None or valor.utcoffset() is None:
            raise ValueError("La venta debe incluir zona horaria")
        return valor

    def a_datos(self) -> DatosEdicionEvento:
        return DatosEdicionEvento(
            nombre=self.nombre,
            descripcion=self.descripcion,
            lugar=self.lugar,
            direccion=self.direccion,
            fecha_inicio=self.fecha_inicio,
            hora_inicio=self.hora_inicio,
            inicio_venta=self.inicio_venta,
            tipo=self.tipo,
        )


class EventoGestionOut(BaseModel):
    """Contrato de gestión: el público más `descripcion`, `owner_id` y `estado` derivado."""

    id: str = Field(examples=["9f1c1d0e-5a2b-4c7f-9c3a-2b6f0e1d4a77"])
    nombre: str = Field(examples=["Concierto de primavera"])
    descripcion: str | None = Field(default=None, examples=[None])
    fecha_inicio: date = Field(examples=["2026-12-15"])
    hora_inicio: time = Field(examples=["20:00:00"])
    lugar: str = Field(examples=["Teatro Argentino"])
    direccion: str | None = Field(default=None, examples=["Av. Colón 1234"])
    inicio_venta: datetime = Field(examples=["2026-11-01T00:00:00Z"])
    tipo: TipoEvento | None = Field(default=None, examples=["jazz"])
    owner_id: str = Field(examples=["3f9a4c2e-1b5d-4e6f-8a90-1234567890ab"])
    estado: Literal["borrador", "publicado"] = Field(examples=["borrador"])
    precio_desde: str | None = Field(
        description="Precio mínimo con dos decimales, o null si el evento no tiene sectores",
        examples=[None],
    )
    sectores: list[SectorOut]

    @classmethod
    def de(cls, evento: Evento) -> EventoGestionOut:
        # La gestión no expone las imágenes (solo las define la semilla en la Etapa I) ni la moneda, y
        # declara `owner_id` por su cuenta.
        publico = EventoOut.de(evento).model_dump(exclude={"imagen_hero", "imagen_tile", "owner_id", "moneda"})
        return cls(
            **publico,
            descripcion=evento.descripcion,
            owner_id=evento.owner_id,
            estado="publicado" if evento.publicado else "borrador",
        )


class PaginaEventosPropios(BaseModel):
    """Página de "Mis eventos": incluye borradores y publicados del propietario."""

    items: list[EventoGestionOut]
    page: int = Field(examples=[1])
    size: int = Field(examples=[20])
    total: int = Field(examples=[1])

    @classmethod
    def de(cls, resultado: ResultadoListado) -> PaginaEventosPropios:
        return cls(
            items=[EventoGestionOut.de(evento) for evento in resultado.eventos],
            page=resultado.page,
            size=resultado.size,
            total=resultado.total,
        )
