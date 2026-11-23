"""Errores del dominio de Catálogo."""


class DomainError(Exception):
    """Base de los errores del dominio."""


class DatoInvalido(DomainError):
    """Un dato no cumple las reglas del dominio. `campo` indica cuál."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje
