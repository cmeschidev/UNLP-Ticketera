"""DTOs de la API (Pydantic)."""

from datetime import datetime

from pydantic import BaseModel, Field

from recommendations.domain.preferencias import TipoEvento


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: bool


class SesionOut(BaseModel):
    user_id: str
    roles: list[str]


class ErrorOut(BaseModel):
    detail: str


class PreferenciaOut(BaseModel):
    usuario_id: str
    provincia: str | None = Field(description="Provincia de interés, o `null` si no se eligió ninguna")
    ciudad: str | None = Field(description="Ciudad de interés, o `null` si no se eligió ninguna")
    tipos: list[TipoEvento] = Field(description="Tipos de evento de interés (puede estar vacía)")


class PreferenciaIn(BaseModel):
    provincia: str | None = Field(default=None, max_length=100, description="Provincia de interés")
    ciudad: str | None = Field(default=None, max_length=100, description="Ciudad de interés")
    tipos: list[TipoEvento] = Field(default_factory=list, description="Tipos de evento de interés")


class VistaIn(BaseModel):
    evento_id: str = Field(description="Id del evento de catalog que se miró", examples=["900001"])


class EventoResumenOut(BaseModel):
    id: str
    nombre: str
    fecha_inicio: str = Field(description="Fecha de inicio (hora de Argentina, ISO)")
    inicio: datetime = Field(description="Inicio del evento en UTC")
    lugar: str | None = None
    ciudad: str | None = None
    provincia: str | None = None
    tipo: str | None = None
    owner_id: str | None = None
    precio_desde: str | None = None
    imagen_tile: str | None = None


class RecomendacionOut(BaseModel):
    evento: EventoResumenOut
    puntaje: float = Field(description="Puntaje normalizado de la estrategia, entre 0 y 1")
    motivos: list[str] = Field(description="Señales reales que puntúan, en orden de aporte")


class EstrategiaOut(BaseModel):
    clave: str = Field(examples=["populares_en_tu_zona"])
    titulo: str = Field(examples=["Populares en tu zona"])
    recomendaciones: list[RecomendacionOut] = Field(default_factory=list)


class RecomendacionesOut(BaseModel):
    estrategias: list[EstrategiaOut]
    avisos: list[str] = Field(
        default_factory=list, description="`sales_no_disponible` si sales no respondió y se degradó"
    )


class DatoCacheStatsOut(BaseModel):
    aciertos: int
    fallos: int
    tasa_aciertos: float | None = Field(
        default=None, description="aciertos / (aciertos + fallos); `null` si todavía no hubo lecturas"
    )


class CacheStatsOut(BaseModel):
    servicio: str = Field(examples=["recommendations"])
    habilitada: bool
    errores: int = Field(description="Fallos de Redis contados en el proceso (incluye timeouts)")
    datos: dict[str, DatoCacheStatsOut] = Field(default_factory=dict)


class VistaOut(BaseModel):
    evento_id: str
    vista_en: datetime = Field(description="Momento de la visualización (UTC)")
