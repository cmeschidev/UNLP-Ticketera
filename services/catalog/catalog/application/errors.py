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


class SinPermiso(ApplicationError):
    """403: el principal no tiene el rol que exige el caso de uso.

    La autorización se repite en aplicación para que las páginas Reflex y cualquier llamada
    interna no puedan omitir la dependencia `require_roles` de la API.
    """

    MENSAJE = "No tiene permiso para realizar esta operación"

    def __init__(self) -> None:
        super().__init__(self.MENSAJE)


class FiltroInvalido(ApplicationError):
    """422: la búsqueda del listado público no es válida. `campo` indica el parámetro."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje
