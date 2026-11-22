"""Errores de la capa de aplicación (la API los traduce a códigos HTTP)."""


class AplicacionError(Exception):
    pass


class DatosInvalidos(AplicacionError):
    """El pedido no es válido para la plantilla (422)."""


class Conflicto(AplicacionError):
    """La misma clave de idempotencia con otro cuerpo (409)."""


class NoEncontrado(AplicacionError):
    """El recurso no existe (404)."""


class EnvioNoDisponible(AplicacionError):
    """El servidor de mail no aceptó el envío directo (503): quien lo pidió tiene que reintentar."""
