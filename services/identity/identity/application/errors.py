"""Errores de los casos de uso (la API los traduce a códigos HTTP)."""


class ApplicationError(Exception):
    pass


class NoEncontrado(ApplicationError):
    """404."""


class Conflicto(ApplicationError):
    """409: email existente o una regla del agregado."""


class NoPermitido(ApplicationError):
    """403: el actor no puede hacer esa operación sobre ese rol o esa cuenta."""


class SolicitudYaDecidida(Conflicto):
    """409 con el estado actual de la solicitud."""

    def __init__(self, estado: str) -> None:
        super().__init__(f"La solicitud ya está {estado}")
        self.estado = estado


class DatosInvalidos(ApplicationError):
    """422 con un mensaje por campo."""

    def __init__(self, errores: dict[str, str]) -> None:
        super().__init__("; ".join(f"{k}: {v}" for k, v in errores.items()))
        self.errores = errores


class CredencialesInvalidas(ApplicationError):
    """401 con un mensaje único: email inexistente, contraseña incorrecta o cuenta inactiva."""

    MENSAJE = "Email o contraseña incorrectos"

    def __init__(self) -> None:
        super().__init__(self.MENSAJE)


class LimiteExcedido(ApplicationError):
    """429 con `Retry-After`."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("Demasiados intentos de login")
        self.retry_after = max(1, int(retry_after))


class SesionInvalida(ApplicationError):
    """No hay un refresh token válido: falta, venció, fue revocado o reutilizado."""


class ClienteInvalido(ApplicationError):
    """401 `invalid_client`: cliente inexistente, inactivo o secreto incorrecto (indistinguibles)."""


class TokenRecuperacionInvalido(ApplicationError):
    """400 con un mensaje único: token inexistente, usado, vencido o de una cuenta desactivada."""

    MENSAJE = "El link no es válido o venció. Pedí uno nuevo."

    def __init__(self) -> None:
        super().__init__(self.MENSAJE)
