"""Errores de los casos de uso (la API y las páginas los traducen)."""


class ApplicationError(Exception):
    pass


class NoEncontrado(ApplicationError):
    """404."""


class Conflicto(ApplicationError):
    """409: misma clave de idempotencia con otro cuerpo, orden con intento o regla del agregado."""


class DatosInvalidos(ApplicationError):
    """422 con un mensaje por campo."""

    def __init__(self, errores: dict[str, str]) -> None:
        super().__init__("; ".join(f"{k}: {v}" for k, v in errores.items()))
        self.errores = errores


class SinPermiso(ApplicationError):
    """El usuario no puede ver u operar ese recurso (por ejemplo, el checkout de otro cliente)."""


class MedioNoDisponible(ApplicationError):
    """El gateway no está disponible (circuito abierto o falló tras los reintentos)."""


class NotificacionRechazada(ApplicationError):
    """401: webhook sin firma válida."""
