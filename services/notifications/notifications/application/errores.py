"""Errores de la capa de aplicación (la API los traduce a códigos HTTP)."""

from notifications.domain.errores import ErrorDeCampo


class AplicacionError(Exception):
    pass


class DatosInvalidos(AplicacionError):
    """El pedido no es válido: plantilla, canal, destinatario o parámetros (422).

    `errores` detalla cada problema por campo, para mostrarlo junto al campo en la API y el editor."""

    def __init__(self, mensaje: str, errores: list[ErrorDeCampo] | None = None) -> None:
        super().__init__(mensaje)
        self.errores = errores or [ErrorDeCampo("body", mensaje)]


class Conflicto(AplicacionError):
    """Idempotency-Key con otro cuerpo, nombre repetido, versión desactualizada o plantilla del sistema (409)."""


class NoEncontrado(AplicacionError):
    """El recurso no existe (404)."""
