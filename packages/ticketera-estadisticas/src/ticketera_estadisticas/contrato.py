"""Modelos del contrato: estado del servicio, dependencias e indicadores (números y tablas)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RUTA = "/api/v1/estadisticas"
_SERVICIO = re.compile(r"^[a-z0-9_]+$")


def rol_lector(servicio: str) -> str:
    """Rol del token de servicio que lee las estadísticas de `servicio` (por ejemplo `sales:stats_reader`)."""
    _validar_servicio(servicio)
    return f"{servicio}:stats_reader"


def roles_de_lectura(servicio: str) -> tuple[str, str]:
    """Roles de usuario que leen las estadísticas de `servicio`: `admin` y `<servicio>:admin`."""
    _validar_servicio(servicio)
    return ("admin", f"{servicio}:admin")


def _validar_servicio(servicio: str) -> None:
    if not _SERVICIO.match(servicio):
        raise ValueError(f"nombre de servicio inválido: {servicio!r}")


class Salud(StrEnum):
    OK = "ok"
    DEGRADADO = "degradado"
    CAIDO = "caido"


class TipoDependencia(StrEnum):
    BASE = "base"
    REDIS = "redis"
    GATEWAY = "gateway"
    SMTP = "smtp"
    OTRO = "otro"


class EstadoDependencia(StrEnum):
    OK = "ok"
    CAIDO = "caido"


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Dependencia(_Modelo):
    nombre: str = Field(min_length=1, max_length=60)
    tipo: TipoDependencia
    estado: EstadoDependencia
    detalle: str | None = Field(default=None, max_length=200)


class Numero(_Modelo):
    tipo: Literal["numero"] = "numero"
    clave: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")
    etiqueta: str = Field(min_length=1, max_length=100)
    valor: float | None
    unidad: str | None = Field(default=None, max_length=20)
    nota: str | None = Field(default=None, max_length=200)


class Tabla(_Modelo):
    tipo: Literal["tabla"] = "tabla"
    clave: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")
    etiqueta: str = Field(min_length=1, max_length=100)
    columnas: list[str] = Field(min_length=1)
    filas: list[list[str | float | int | None]] = Field(default_factory=list)
    nota: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _filas_completas(self) -> Tabla:
        for i, fila in enumerate(self.filas):
            if len(fila) != len(self.columnas):
                raise ValueError(
                    f"la fila {i} de {self.clave!r} tiene {len(fila)} celdas y la tabla {len(self.columnas)} columnas"
                )
        return self


Indicador = Annotated[Numero | Tabla, Field(discriminator="tipo")]


class EstadoServicio(_Modelo):
    servicio: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    version: str = Field(min_length=1, max_length=40)
    salud: Salud
    calculado_en: datetime
    dependencias: list[Dependencia] = Field(default_factory=list)
    indicadores: list[Indicador] = Field(default_factory=list)

    @field_validator("calculado_en")
    @classmethod
    def _en_utc(cls, valor: datetime) -> datetime:
        if valor.tzinfo is None or valor.utcoffset() is None:
            raise ValueError("calculado_en necesita zona horaria")
        return valor.astimezone(UTC)

    @model_validator(mode="after")
    def _claves_unicas(self) -> EstadoServicio:
        vistas: set[str] = set()
        for indicador in self.indicadores:
            if indicador.clave in vistas:
                raise ValueError(f"clave de indicador repetida: {indicador.clave!r}")
            vistas.add(indicador.clave)
        return self
