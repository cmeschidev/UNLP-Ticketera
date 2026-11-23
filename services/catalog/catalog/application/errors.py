"""Errores de la capa de aplicación de catalog: la API los traduce a códigos HTTP."""

from __future__ import annotations


class ApplicationError(Exception):
    """Base de los errores de los casos de uso."""


class CatalogoNoDisponible(ApplicationError):
    """503: fallo identificable de PostgreSQL (conexión o timeout).

    Lo lanza la infraestructura al traducir el error del driver. Los casos de uso lo propagan
    sin capturarlo ni envolver otras excepciones, para no convertir fallos inesperados en 503.
    """

    MENSAJE = "Catálogo no disponible"

    def __init__(self) -> None:
        super().__init__(self.MENSAJE)
