"""Entidad `Sector`, perteneciente al agregado `Evento`.

Este módulo no importa `evento.py`: el agregado depende del sector, no al revés.
"""

from dataclasses import dataclass
from decimal import Decimal

from catalog.domain.errors import DatoInvalido

NOMBRE_SECTOR_MAX = 100


def _validar_texto(valor: str, campo: str, maximo: int) -> str:
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    texto = valor.strip()
    if not 1 <= len(texto) <= maximo:
        raise DatoInvalido(campo, f"El {campo} debe tener entre 1 y {maximo} caracteres")
    return texto


def _validar_id(valor: str, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise DatoInvalido(campo, f"El {campo} es obligatorio")
    return valor.strip()


@dataclass
class Sector:
    """Sector de un evento: se identifica por `id`; su nombre no es único."""

    id: str
    nombre: str
    es_numerado: bool
    capacidad: int
    precio: Decimal

    def __post_init__(self) -> None:
        self.id = _validar_id(self.id, "id")
        self.nombre = _validar_texto(self.nombre, "nombre", NOMBRE_SECTOR_MAX)
        if not isinstance(self.es_numerado, bool):
            raise DatoInvalido("es_numerado", "Es numerado debe ser booleano")
        if type(self.capacidad) is not int or self.capacidad <= 0:
            raise DatoInvalido("capacidad", "La capacidad debe ser un entero mayor que cero")
        if not isinstance(self.precio, Decimal) or not self.precio.is_finite() or self.precio < 0:
            raise DatoInvalido("precio", "El precio debe ser un Decimal finito no negativo")
