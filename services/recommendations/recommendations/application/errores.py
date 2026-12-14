"""Errores de la capa de aplicación (la API los traduce a códigos HTTP)."""

from recommendations.domain.errores import ErrorDeCampo


class AplicacionError(Exception):
    pass


class DatosInvalidos(AplicacionError):
    """El pedido no es válido (422), con un error por campo."""

    def __init__(self, mensaje: str, errores: list[ErrorDeCampo] | None = None) -> None:
        super().__init__(mensaje)
        self.errores = errores or [ErrorDeCampo("body", mensaje)]
