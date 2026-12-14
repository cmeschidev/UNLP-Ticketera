"""Esquemas de la API del dashboard."""

from datetime import datetime

from pydantic import BaseModel, Field

from dashboard.domain.panel import EstadoDeServicio, Panel
from ticketera_estadisticas import Dependencia, Indicador


class HealthOut(BaseModel):
    status: str = Field(examples=["ok"])


class ServicioOut(BaseModel):
    nombre: str = Field(examples=["sales"])
    url: str = Field(examples=["http://sales:8003"])
    disponible: bool = Field(description="Si respondió su `/health/ready`")
    motivo: str | None = Field(description="Por qué no está disponible", examples=["timeout"])
    salud: str | None = Field(description="`ok` (200) o `degradado` (503)", examples=["ok"])
    dependencias: list[Dependencia]
    salud_obtenida_en: datetime
    version: str | None = Field(description="Versión informada en sus estadísticas", examples=["0.3.0"])
    indicadores: list[Indicador]
    indicadores_motivo: str | None = Field(
        description="Por qué no hay indicadores", examples=["todavía no publica estadísticas"]
    )
    estadisticas_obtenidas_en: datetime

    @classmethod
    def de(cls, s: EstadoDeServicio) -> "ServicioOut":
        return cls(
            nombre=s.nombre,
            url=s.url,
            disponible=s.disponible,
            motivo=s.salud.motivo,
            salud=s.salud.salud,
            dependencias=list(s.dependencias),
            salud_obtenida_en=s.salud.obtenido_en,
            version=s.estadisticas.version,
            indicadores=list(s.estadisticas.indicadores),
            indicadores_motivo=s.estadisticas.motivo,
            estadisticas_obtenidas_en=s.estadisticas.obtenido_en,
        )


class MailOut(BaseModel):
    estado: str = Field(description="`ok`, `caido` o `sin_chequeo`", examples=["ok"])
    motivo: str | None = None
    obtenido_en: datetime


class PanelOut(BaseModel):
    generado_en: datetime
    mail: MailOut
    servicios: list[ServicioOut]

    @classmethod
    def de(cls, panel: Panel) -> "PanelOut":
        m = panel.mail
        return cls(
            generado_en=panel.generado_en,
            mail=MailOut(estado=m.estado, motivo=m.motivo, obtenido_en=m.obtenido_en),
            servicios=[ServicioOut.de(s) for s in panel.servicios],
        )
