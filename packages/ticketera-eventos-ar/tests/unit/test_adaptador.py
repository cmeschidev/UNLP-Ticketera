"""Adaptador: todo evento del dataset produce un cuerpo que valida contra un espejo de `EventoGestionIn`.

El espejo copia los campos, límites y validadores de `catalog/presentation/api/schemas.py` sin importar
catalog, para que el paquete no dependa de un servicio.
"""

import unicodedata
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum

from fabrica import EVENTO
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from ticketera_eventos_ar.carga.adaptador import adaptar, direccion
from ticketera_eventos_ar.carga.plan import planificar
from ticketera_eventos_ar.lectura import abrir
from ticketera_eventos_ar.modelo import ZONA


class TipoEvento(StrEnum):
    CONCIERTO = "concierto"
    JAZZ = "jazz"
    TEATRO = "teatro"
    ELECTRONICA = "electronica"
    FOLK = "folk"
    DANZA = "danza"


LONGITUDES = {"nombre": 200, "descripcion": 1000, "lugar": 200, "direccion": 200}


def _texto(valor: str, campo: str, maximo: int, permitir_saltos: bool = False) -> str:
    texto = unicodedata.normalize("NFC", valor)
    if permitir_saltos:
        texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = texto.strip()
    permitidos = {"\n"} if permitir_saltos else set()
    if not texto or len(texto) > maximo:
        raise ValueError(f"{campo}: longitud inválida")
    if any(unicodedata.category(c) == "Cc" and c not in permitidos for c in texto):
        raise ValueError(f"{campo}: caracteres no permitidos")
    if not any(c.isalnum() for c in texto):
        raise ValueError(f"{campo}: sin letras ni números")
    return texto


class SectorGestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    nombre: str = Field(min_length=1, max_length=100)
    es_numerado: bool
    capacidad: int = Field(gt=0)
    precio: Decimal = Field(ge=0)
    asientos_por_fila: int | None = Field(default=None, ge=1, le=100)

    @field_validator("nombre")
    @classmethod
    def nombre_valido(cls, valor: str) -> str:
        return _texto(valor, "nombre", 100)

    @model_validator(mode="after")
    def asientos_coherentes(self):
        if self.es_numerado and self.asientos_por_fila is None:
            raise ValueError("Un sector numerado requiere asientos por fila")
        if not self.es_numerado and self.asientos_por_fila is not None:
            raise ValueError("Un sector general no tiene asientos por fila")
        return self


class EventoGestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=1, max_length=200)
    descripcion: str = Field(min_length=1, max_length=1000)
    lugar: str = Field(min_length=1, max_length=200)
    direccion: str = Field(min_length=1, max_length=200)
    ciudad: str | None = Field(default=None, max_length=100)
    provincia: str | None = Field(default=None, max_length=100)
    fecha_inicio: date
    hora_inicio: time
    inicio_venta: datetime
    tipo: TipoEvento | None = None
    sectores: list[SectorGestionIn] | None = None

    @field_validator("nombre", "descripcion", "lugar", "direccion")
    @classmethod
    def texto_valido(cls, valor: str, info: ValidationInfo) -> str:
        campo = info.field_name
        return _texto(valor, campo, LONGITUDES[campo], permitir_saltos=campo == "descripcion")

    @field_validator("inicio_venta")
    @classmethod
    def con_zona(cls, valor: datetime) -> datetime:
        if valor.tzinfo is None or valor.utcoffset() is None:
            raise ValueError("La venta debe incluir zona horaria")
        return valor


AHORA = datetime(2026, 12, 9, 15, 0, tzinfo=ZONA)


def test_todo_evento_del_dataset_valida_contra_el_contrato():
    with abrir() as lector:
        eventos = lector.eventos()
    for p in planificar(eventos, ahora=AHORA, factor_precios=1.3, tope_numerados=400).eventos:
        cuerpo = EventoGestionIn.model_validate(adaptar(p.evento))
        assert cuerpo.tipo is not None
        assert (cuerpo.ciudad, cuerpo.provincia) == (p.evento.lugar.ciudad, p.evento.lugar.provincia)
        assert cuerpo.inicio_venta < datetime.combine(cuerpo.fecha_inicio, cuerpo.hora_inicio, tzinfo=ZONA)
        assert all((s.capacidad % 10 == 0) for s in cuerpo.sectores if s.es_numerado)


def test_cuarteto_llega_como_concierto():
    with abrir() as lector:
        (ev, *_) = lector.eventos(genero="musica/cuarteto")
    assert adaptar(ev)["tipo"] == "concierto"


def test_cuerpo_del_evento_de_la_fabrica():
    cuerpo = adaptar(EVENTO)
    assert cuerpo["nombre"] == EVENTO.titulo
    assert cuerpo["lugar"] == "Teatro Gran Rex"
    assert cuerpo["direccion"] == "Av. Corrientes 857, Ciudad Autónoma de Buenos Aires"
    assert cuerpo["fecha_inicio"] == "2027-03-13" and cuerpo["hora_inicio"] == "21:00:00"
    assert cuerpo["inicio_venta"] == "2027-02-01T10:00:00-03:00"
    assert cuerpo["sectores"] == [
        {"nombre": "Platea", "es_numerado": True, "capacidad": 1000, "precio": "45000", "asientos_por_fila": 10},
        {"nombre": "Pullman", "es_numerado": False, "capacidad": 1500, "precio": "30000"},
    ]


def test_direccion_con_provincia_y_recortada():
    otro = replace(EVENTO.lugar, direccion="Laprida 1223", ciudad="Rosario", provincia="Santa Fe")
    assert direccion(replace(EVENTO, lugar=otro)) == "Laprida 1223, Rosario, Santa Fe"
    larga = replace(EVENTO.lugar, direccion="x" * 250)
    assert len(direccion(replace(EVENTO, lugar=larga))) <= 200


def test_general_sin_asientos_por_fila():
    generales = [s for s in adaptar(EVENTO)["sectores"] if not s["es_numerado"]]
    assert generales and all("asientos_por_fila" not in s for s in generales)
