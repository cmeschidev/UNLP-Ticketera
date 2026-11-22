"""Errores del dominio de sales. Cada uno tiene el código que expone la API."""


class ErrorDeSales(Exception):
    code = "SALES_ERROR"


class EventoNoEncontrado(ErrorDeSales):
    """El evento no existe (en sales o en catalog)."""

    code = "EVENT_NOT_FOUND"


class ConfiguracionInvalida(ErrorDeSales):
    """La configuración de venta que informó catalog no cumple el contrato."""

    code = "CATALOG_INVALID_CONFIGURATION"


class ConfiguracionInmutable(ErrorDeSales):
    """Catalog cambió sectores o asientos de un evento ya sincronizado."""

    code = "IMMUTABLE_CONFIGURATION"


class CatalogoNoDisponible(ErrorDeSales):
    """Catalog (o el token de servicio, o el lock del evento) no está disponible: se puede reintentar."""

    code = "CATALOG_UNAVAILABLE"


class CatalogoRechazo(ErrorDeSales):
    """Catalog rechazó la consulta con un 4xx distinto de 404: error de contrato, no se reintenta."""

    code = "CATALOG_REJECTED"
