"""Errores del dominio de pagos."""


class DomainError(Exception):
    """Base de los errores del dominio."""


class DatoInvalido(DomainError):
    """Un dato no cumple las reglas del dominio. `campo` indica cuál."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje


class TransicionInvalida(DomainError):
    """El estado actual del agregado no admite la operación (por ejemplo, retener una liberada)."""


class TransaccionDesbalanceada(DomainError):
    """El debe y el haber de una transacción del ledger no coinciden."""
