"""El panel: lo que el dashboard sabe de cada servicio y del mail en un momento dado."""

from dataclasses import dataclass, field
from datetime import datetime

from ticketera_estadisticas import Dependencia, Indicador

# Motivos de no disponible
TIMEOUT = "timeout"
ERROR_CONEXION = "error de conexión"
FORMATO_INVALIDO = "formato inválido"
SIN_TOKEN = "sin token de servicio"
SIN_ESTADISTICAS = "todavía no publica estadísticas"


def error_http(codigo: int) -> str:
    return f"error HTTP {codigo}"


@dataclass(frozen=True)
class ConsultaSalud:
    """Resultado de `/health/ready`: `salud` es `ok` (200) o `degradado` (503 con cuerpo válido)."""

    obtenido_en: datetime
    disponible: bool
    motivo: str | None = None
    salud: str | None = None
    dependencias: tuple[Dependencia, ...] = ()


@dataclass(frozen=True)
class ConsultaEstadisticas:
    """Resultado de `GET /api/v1/estadisticas`, validado con el contrato compartido."""

    obtenido_en: datetime
    disponibles: bool
    motivo: str | None = None
    version: str | None = None
    dependencias: tuple[Dependencia, ...] = ()
    indicadores: tuple[Indicador, ...] = ()


@dataclass(frozen=True)
class ConsultaMail:
    """Estado del mail según Mailpit: `ok`, `caido` o `sin_chequeo` (URL vacía)."""

    obtenido_en: datetime
    estado: str
    motivo: str | None = None


@dataclass(frozen=True)
class EstadoDeServicio:
    nombre: str
    url: str
    salud: ConsultaSalud
    estadisticas: ConsultaEstadisticas

    @property
    def disponible(self) -> bool:
        return self.salud.disponible

    @property
    def dependencias(self) -> tuple[Dependencia, ...]:
        """Las de `/health/ready` y, sin repetir nombres, las que suma el contrato."""
        nombres = {d.nombre for d in self.salud.dependencias}
        return self.salud.dependencias + tuple(d for d in self.estadisticas.dependencias if d.nombre not in nombres)


@dataclass(frozen=True)
class Panel:
    generado_en: datetime
    mail: ConsultaMail
    servicios: tuple[EstadoDeServicio, ...] = field(default_factory=tuple)
