"""DTOs de la API (Pydantic)."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from catalog.application.use_cases import ResultadoListado
from catalog.domain.errors import DatoInvalido
from catalog.domain.evento import (
    CIUDAD_MAX,
    DESCRIPCION_MAX,
    DIRECCION_MAX,
    LUGAR_MAX,
    NOMBRE_MAX,
    PROVINCIA_MAX,
    DatosEdicionEvento,
    Evento,
    TipoEvento,
    inicio_utc_de,
    normalizar_texto_obligatorio,
)
from catalog.domain.sector import (
    NOMBRE_SECTOR_MAX,
    DatosSector,
    Sector,
)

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
    asientos_por_fila: int | None = Field(
        default=None,
        description="Asientos por fila de un sector numerado; null en uno general",
        examples=[10],
    )

    @classmethod
    def de(cls, sector: Sector) -> SectorOut:
        return cls(
            id=sector.id,
            nombre=sector.nombre,
            es_numerado=sector.es_numerado,
            capacidad=sector.capacidad,
            precio=_importe_como_cadena(sector.precio),
            asientos_por_fila=sector.asientos_por_fila,
        )


class AsientoPreviewOut(BaseModel):
    """Asiento de la previsualización informativa; no es un mecanismo de selección."""

    id: str = Field(examples=["c7b0e7c6-5b8f-5a4a-9f0a-2a8b6d7e1f23"])
    fila: str = Field(examples=["A"])
    numero: int = Field(examples=[1])


class FilaPreviewOut(BaseModel):
    fila: str = Field(examples=["A"])
    asientos: list[AsientoPreviewOut]


class SectorGestionIn(BaseModel):
    """Sector de la configuración de gestión; `id` solo conserva un sector existente del evento."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, examples=["s-1"])
    nombre: str = Field(min_length=1, max_length=NOMBRE_SECTOR_MAX, examples=["VIP"])
    es_numerado: bool = Field(examples=[True])
    capacidad: int = Field(gt=0, examples=[100])
    precio: Decimal = Field(ge=0, examples=["1500.00"])
    asientos_por_fila: int | None = Field(default=None, ge=1, le=100, examples=[10])

    @field_validator("nombre")
    @classmethod
    def nombre_valido(cls, valor: str) -> str:
        try:
            return normalizar_texto_obligatorio(valor, "nombre", NOMBRE_SECTOR_MAX)
        except DatoInvalido as exc:
            raise ValueError(exc.mensaje) from exc

    @field_validator("precio")
    @classmethod
    def precio_finito(cls, valor: Decimal) -> Decimal:
        if not valor.is_finite():
            raise ValueError("El precio debe ser un decimal finito")
        return valor

    @model_validator(mode="after")
    def asientos_coherentes_con_el_tipo(self) -> SectorGestionIn:
        if self.es_numerado and self.asientos_por_fila is None:
            raise ValueError("Un sector numerado requiere asientos por fila")
        if not self.es_numerado and self.asientos_por_fila is not None:
            raise ValueError("Un sector general no tiene asientos por fila")
        return self

    def a_datos(self) -> DatosSector:
        return DatosSector(
            nombre=self.nombre,
            es_numerado=self.es_numerado,
            capacidad=self.capacidad,
            precio=self.precio,
            asientos_por_fila=self.asientos_por_fila,
            id=self.id,
        )


class SectorGestionOut(SectorOut):
    """Sector del detalle de gestión, con totales y una previsualización acotada."""

    cantidad_filas: int = Field(default=0, examples=[10])
    cantidad_asientos: int = Field(default=0, examples=[100])
    preview: list[FilaPreviewOut] = Field(default_factory=list)
    filas_adicionales: int = Field(default=0, examples=[7])

    @classmethod
    def de(cls, sector: Sector) -> SectorGestionOut:
        preview = sector.preview()
        return cls(
            id=sector.id,
            nombre=sector.nombre,
            es_numerado=sector.es_numerado,
            capacidad=sector.capacidad,
            precio=_importe_como_cadena(sector.precio),
            asientos_por_fila=sector.asientos_por_fila,
            cantidad_filas=sector.cantidad_filas,
            cantidad_asientos=sector.cantidad_asientos,
            preview=[]
            if preview is None
            else [
                FilaPreviewOut(
                    fila=fila.fila,
                    asientos=[
                        AsientoPreviewOut(id=asiento.id, fila=asiento.fila, numero=asiento.numero)
                        for asiento in fila.asientos
                    ],
                )
                for fila in preview.filas
            ],
            filas_adicionales=0 if preview is None else preview.filas_adicionales,
        )


MONEDA = "ARS"


class EventoOut(BaseModel):
    id: str = Field(examples=["e-1"])
    nombre: str = Field(examples=["Concierto de primavera"])
    fecha_inicio: date = Field(examples=["2026-12-15"])
    hora_inicio: time = Field(examples=["20:00:00"])
    fecha_fin: date | None = Field(
        default=None,
        description="Fecha local de fin del evento, o null si no se definió",
        examples=["2026-12-15"],
    )
    hora_fin: time | None = Field(
        default=None,
        description="Hora local de fin del evento, o null si no se definió",
        examples=["23:00:00"],
    )
    lugar: str = Field(examples=["Teatro Argentino"])
    direccion: str | None = Field(default=None, examples=["Av. Colón 1234"])
    ciudad: str | None = Field(
        default=None,
        description="Ciudad del evento (localidad estructurada), o null si no se cargó",
        examples=["La Plata"],
    )
    provincia: str | None = Field(
        default=None,
        description="Provincia del evento (localidad estructurada), o null si no se cargó",
        examples=["Buenos Aires"],
    )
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
            fecha_fin=evento.fecha_fin,
            hora_fin=evento.hora_fin,
            lugar=evento.lugar,
            direccion=evento.direccion,
            ciudad=evento.ciudad,
            provincia=evento.provincia,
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


class EventoPublicadoOut(BaseModel):
    """Contrato `catalog/event-contract` para otros servicios: datos de un evento publicado.

    Incluye la configuración mínima para que sales sincronice el inventario sin recorrer el
    listado (`inicio_venta` y `sectores` con su layout), además de los datos del evento en UTC.
    `lugar`, `imagen_hero` e `imagen_tile` son descriptivos: sales los guarda para mostrar las
    entradas del cliente.
    `version_evento` vale hoy siempre 1: un evento publicado no cambia (no se edita ni se
    reprograma), así que no hay contador persistido; el campo queda en el contrato para cuando
    existan cambios posteriores a la publicación.
    """

    evento_id: str = Field(examples=["e-1"])
    owner_id: str = Field(
        description="Id del organizador: el `sub` de su usuario en identity",
        examples=["00000000-0000-4000-8000-000000000101"],
    )
    nombre: str = Field(examples=["Concierto de primavera"])
    estado: Literal["publicado"] = Field(examples=["publicado"])
    inicio: datetime = Field(
        description="Inicio en UTC, convertido desde la hora de Argentina en que se cargó",
        examples=["2026-12-15T23:00:00Z"],
    )
    fin: datetime | None = Field(
        description="Fin en UTC, o null si el evento no tiene fecha de fin",
        examples=["2026-12-16T02:00:00Z", None],
    )
    ciudad: str | None = Field(
        default=None,
        description="Ciudad del evento (localidad estructurada), o null si no se cargó",
        examples=["La Plata"],
    )
    provincia: str | None = Field(
        default=None,
        description="Provincia del evento (localidad estructurada), o null si no se cargó",
        examples=["Buenos Aires"],
    )
    version_evento: int = Field(
        description="Versión del evento publicado; hoy siempre 1 porque publicado no cambia",
        examples=[1],
    )
    inicio_venta: datetime = Field(
        description="Apertura de la venta en UTC",
        examples=["2026-11-01T00:00:00Z"],
    )
    moneda: Literal["ARS"] = Field(
        default=MONEDA, description="Moneda de los precios de `sectores`: siempre pesos argentinos"
    )
    sectores: list[SectorOut] = Field(description="Configuración comercial del evento para sincronizar el inventario")
    lugar: str = Field(examples=["Teatro Argentino"])
    imagen_hero: str | None = Field(
        description="Ruta relativa a los assets de catalog de la imagen horizontal, o null",
        examples=["eventos/jazz-hero.jpg", None],
    )
    imagen_tile: str | None = Field(
        description="Ruta relativa a los assets de catalog del póster 4:5, o null",
        examples=["eventos/jazz-tile.jpg", None],
    )

    @classmethod
    def de(cls, evento: Evento) -> EventoPublicadoOut:
        return cls(
            evento_id=evento.id,
            owner_id=evento.owner_id,
            nombre=evento.nombre,
            estado="publicado",
            inicio=inicio_utc_de(evento.fecha_inicio, evento.hora_inicio),
            fin=(
                None
                if evento.fecha_fin is None or evento.hora_fin is None
                else inicio_utc_de(evento.fecha_fin, evento.hora_fin)
            ),
            version_evento=1,
            ciudad=evento.ciudad,
            provincia=evento.provincia,
            inicio_venta=evento.inicio_venta,
            sectores=[SectorOut.de(sector) for sector in evento.sectores],
            lugar=evento.lugar,
            imagen_hero=evento.imagen_hero,
            imagen_tile=evento.imagen_tile,
        )


class EventoGestionIn(BaseModel):
    """Cuerpo de alta y edición: solo campos editables, sin identidad ni estado."""

    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=1, max_length=NOMBRE_MAX, examples=["Concierto de primavera"])
    descripcion: str = Field(min_length=1, max_length=DESCRIPCION_MAX, examples=["Una noche de jazz"])
    lugar: str = Field(min_length=1, max_length=LUGAR_MAX, examples=["Teatro Argentino"])
    direccion: str = Field(min_length=1, max_length=DIRECCION_MAX, examples=["Av. Colón 1234"])
    ciudad: str | None = Field(
        default=None,
        max_length=CIUDAD_MAX,
        description="Ciudad del evento (localidad estructurada); opcional, vacío o null la deja sin cargar",
        examples=["La Plata"],
    )
    provincia: str | None = Field(
        default=None,
        max_length=PROVINCIA_MAX,
        description="Provincia del evento (localidad estructurada); opcional, vacío o null la deja sin cargar",
        examples=["Buenos Aires"],
    )
    fecha_inicio: date = Field(examples=["2026-12-15"])
    hora_inicio: time = Field(examples=["20:00:00"])
    fecha_fin: date | None = Field(
        default=None,
        description="Fecha local de fin; opcional, y debe venir junto con `hora_fin`. En edición, "
        "omitir ambos conserva el fin guardado; enviar ambos en null lo quita.",
        examples=["2026-12-15"],
    )
    hora_fin: time | None = Field(
        default=None,
        description="Hora local de fin; opcional, y debe venir junto con `fecha_fin`",
        examples=["23:00:00"],
    )
    inicio_venta: datetime = Field(examples=["2026-11-01T00:00:00Z"])
    tipo: TipoEvento | None = Field(
        default=None,
        description="Tipo del evento; opcional en el borrador y obligatorio para publicar",
        examples=["jazz"],
    )
    sectores: list[SectorGestionIn] | None = Field(
        default=None,
        description="Configuración de sectores. Ausente o null conserva la actual; [] la elimina; "
        "una lista la reemplaza. Solo la gestiona el dueño del evento.",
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

    @field_validator("ciudad", "provincia")
    @classmethod
    def localidad_opcional_valida(cls, valor: str | None, info: ValidationInfo) -> str | None:
        """Localidad opcional: recorta, convierte vacío en None y rechaza caracteres de control."""
        if valor is None:
            return None
        maximo = CIUDAD_MAX if info.field_name == "ciudad" else PROVINCIA_MAX
        try:
            texto = normalizar_texto_obligatorio(valor, info.field_name or "", maximo)
        except DatoInvalido:
            if not valor.strip():
                return None
            raise
        return texto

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
            fecha_fin=self.fecha_fin,
            hora_fin=self.hora_fin,
            ciudad=self.ciudad,
            provincia=self.provincia,
        )

    def incluye_ciudad(self) -> bool:
        """`True` si el cuerpo trae `ciudad` (aunque sea en null): omitirla conserva la guardada."""
        return "ciudad" in self.model_fields_set

    def incluye_provincia(self) -> bool:
        """`True` si el cuerpo trae `provincia` (aunque sea en null): omitirla la conserva."""
        return "provincia" in self.model_fields_set

    def incluye_fin(self) -> bool:
        """`True` si el cuerpo trae `fecha_fin` y/o `hora_fin` (aunque sea en `null`).

        Permite distinguir «omitido» de «enviado en null» al editar: omitir conserva el fin
        guardado; enviarlo en null lo quita.
        """
        return "fecha_fin" in self.model_fields_set or "hora_fin" in self.model_fields_set

    def a_sectores(self) -> list[DatosSector] | None:
        """`None` conserva los sectores actuales; `[]` los elimina; una lista los reemplaza."""
        if self.sectores is None:
            return None
        return [sector.a_datos() for sector in self.sectores]


class EventoGestionOut(BaseModel):
    """Contrato de gestión: el público más `descripcion`, `owner_id` y `estado` derivado."""

    id: str = Field(examples=["9f1c1d0e-5a2b-4c7f-9c3a-2b6f0e1d4a77"])
    nombre: str = Field(examples=["Concierto de primavera"])
    descripcion: str | None = Field(default=None, examples=[None])
    fecha_inicio: date = Field(examples=["2026-12-15"])
    hora_inicio: time = Field(examples=["20:00:00"])
    fecha_fin: date | None = Field(default=None, examples=["2026-12-15"])
    hora_fin: time | None = Field(default=None, examples=["23:00:00"])
    lugar: str = Field(examples=["Teatro Argentino"])
    direccion: str | None = Field(default=None, examples=["Av. Colón 1234"])
    ciudad: str | None = Field(default=None, examples=["La Plata"])
    provincia: str | None = Field(default=None, examples=["Buenos Aires"])
    inicio_venta: datetime = Field(examples=["2026-11-01T00:00:00Z"])
    tipo: TipoEvento | None = Field(default=None, examples=["jazz"])
    owner_id: str = Field(examples=["3f9a4c2e-1b5d-4e6f-8a90-1234567890ab"])
    estado: Literal["borrador", "publicado"] = Field(examples=["borrador"])
    precio_desde: str | None = Field(
        description="Precio mínimo con dos decimales, o null si el evento no tiene sectores",
        examples=[None],
    )
    sectores: list[SectorGestionOut]

    @classmethod
    def de(cls, evento: Evento) -> EventoGestionOut:
        # La gestión no expone las imágenes (solo las define la semilla en la Etapa I) ni la moneda, y
        # declara `owner_id` por su cuenta.
        publico = EventoOut.de(evento).model_dump(
            exclude={"imagen_hero", "imagen_tile", "owner_id", "moneda", "sectores"}
        )
        return cls(
            **publico,
            descripcion=evento.descripcion,
            owner_id=evento.owner_id,
            estado="publicado" if evento.publicado else "borrador",
            sectores=[SectorGestionOut.de(sector) for sector in evento.sectores],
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
