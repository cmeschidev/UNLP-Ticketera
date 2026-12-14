"""Errores del dominio de recommendations."""

from dataclasses import dataclass


class DomainError(Exception):
    """Base de los errores de dominio."""


@dataclass(frozen=True)
class ErrorDeCampo:
    campo: str
    mensaje: str


class PreferenciaInvalida(DomainError):
    """Un dato de preferencias no supera la validación del dominio."""

    def __init__(self, errores: list[ErrorDeCampo]) -> None:
        super().__init__(errores[0].mensaje if errores else "preferencia inválida")
        self.errores = errores


class CatalogoNoDisponible(DomainError):
    """Catalog no respondió o está fuera de contrato: el endpoint responde 503."""


class VentasNoDisponibles(DomainError):
    """Sales no respondió: el motor degrada (sin historial ni populares) y avisa en la respuesta."""


class VistaInvalida(DomainError):
    """El registro de una visualización no supera la validación del dominio."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje
