"""Errores del dominio de Catálogo."""


class DomainError(Exception):
    """Base de los errores del dominio."""


class DatoInvalido(DomainError):
    """Un dato no cumple las reglas del dominio. `campo` indica cuál."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje


class EventoNoEditable(DomainError):
    """El agregado no admite la operación solicitada."""


class EventoYaPublicado(EventoNoEditable):
    """Un evento publicado no se edita ni se publica dos veces."""

    MENSAJE = "El evento ya está publicado"

    def __init__(self) -> None:
        super().__init__(self.MENSAJE)


class PublicacionInvalida(DomainError):
    """Una regla de publicación no se cumple. `campo` indica cuál."""

    def __init__(self, campo: str, mensaje: str | None = None) -> None:
        self.campo = campo
        self.mensaje = mensaje or f"El {campo} no permite publicar el evento"
        super().__init__(self.mensaje)


class EventoNoEncontrado(DomainError):
    """No hay evento visible para el alcance de la consulta."""

    MENSAJE = "Evento no encontrado"

    def __init__(self) -> None:
        super().__init__(self.MENSAJE)
