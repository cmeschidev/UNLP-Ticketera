"""Errores del dominio de notificaciones."""


class DomainError(Exception):
    """Base de los errores de dominio."""


class TransicionInvalida(DomainError):
    """La notificación no admite la transición pedida desde su estado actual."""


class PlantillaInvalida(DomainError):
    """La plantilla no existe, no admite el uso pedido o le faltan parámetros."""


class EventoInvalido(DomainError):
    """El mensaje no tiene un envoltorio válido o sus datos no alcanzan para notificar."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class VersionNoSoportada(EventoInvalido):
    """El tipo de evento tiene regla, pero no para esta versión."""
