"""Errores del dominio de notificaciones."""

from dataclasses import dataclass


class DomainError(Exception):
    """Base de los errores de dominio."""


class TransicionInvalida(DomainError):
    """La notificación no admite la transición pedida desde su estado actual."""


@dataclass(frozen=True)
class ErrorDeCampo:
    """Un problema puntual de una plantilla o de un pedido: dónde (`campo`) y qué (`mensaje`)."""

    campo: str
    mensaje: str


class PlantillaInvalida(DomainError):
    """La plantilla no existe, no es válida, no admite el uso pedido o le faltan parámetros.

    `errores` detalla cada problema por campo (por ejemplo `variantes.email.html`), para que la API y el
    editor los muestren junto al campo."""

    def __init__(self, mensaje: str, errores: list[ErrorDeCampo] | None = None) -> None:
        super().__init__(mensaje)
        self.errores = errores or [ErrorDeCampo("plantilla", mensaje)]


class DestinoInvalido(DomainError):
    """El destinatario del pedido no sirve para el canal (falta, email inválido o teléfono no E.164)."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo


class EventoInvalido(DomainError):
    """El mensaje no tiene un envoltorio válido o sus datos no alcanzan para notificar."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class VersionNoSoportada(EventoInvalido):
    """El tipo de evento tiene regla, pero no para esta versión."""
