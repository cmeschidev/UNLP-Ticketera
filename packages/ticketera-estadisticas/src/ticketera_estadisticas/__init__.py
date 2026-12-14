"""Contrato compartido del estado y las estadísticas de un servicio de tiketeAR.

Cada servicio publica su `EstadoServicio` en `GET /api/v1/estadisticas` (`RUTA`). Lo leen el token de
servicio del dashboard, con `<servicio>:stats_reader` (`rol_lector`), y los usuarios con `admin` o
`<servicio>:admin` (`roles_de_lectura`). El contrato es solo el formato: no tiene lógica de dominio.
"""

from ticketera_estadisticas.contrato import (
    RUTA,
    Dependencia,
    EstadoDependencia,
    EstadoServicio,
    Indicador,
    Numero,
    Salud,
    Tabla,
    TipoDependencia,
    rol_lector,
    roles_de_lectura,
)

__all__ = [
    "RUTA",
    "Dependencia",
    "EstadoDependencia",
    "EstadoServicio",
    "Indicador",
    "Numero",
    "Salud",
    "Tabla",
    "TipoDependencia",
    "rol_lector",
    "roles_de_lectura",
]
