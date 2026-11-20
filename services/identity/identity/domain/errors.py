"""Errores del dominio de Identidad y Acceso."""


class DomainError(Exception):
    """Base de los errores del dominio."""


class DatoInvalido(DomainError):
    """Un dato no cumple las reglas del dominio. `campo` indica cuál."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje


class EmailInvalido(DatoInvalido):
    def __init__(self, mensaje: str = "El email no es válido") -> None:
        super().__init__("email", mensaje)


class PasswordInvalida(DatoInvalido):
    def __init__(self, mensaje: str) -> None:
        super().__init__("password", mensaje)


class RolInvalido(DatoInvalido):
    def __init__(self, mensaje: str = "El rol no es válido") -> None:
        super().__init__("rol", mensaje)


class OperacionNoPermitida(DomainError):
    """Una regla del agregado impide la operación (por ejemplo, desactivarse a sí mismo)."""
