"""Validación de nombres de servicio.

El nombre de un servicio se usa como nombre de rol y de schema en PostgreSQL, por lo que
solo se aceptan identificadores simples en minúsculas.
"""

import re

SERVICE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
RESERVED_NAMES = frozenset({"public", "postgres", "information_schema"})
RESERVED_PREFIXES = ("pg_",)


class InvalidServiceName(ValueError):
    """El nombre no puede usarse como rol ni schema de un servicio."""

    def __init__(self, name: str, reason: str) -> None:
        super().__init__(f"Nombre de servicio inválido {name!r}: {reason}")
        self.name = name
        self.reason = reason


def validate_service_name(name: str) -> str:
    """Devuelve el nombre si es válido; si no, lanza `InvalidServiceName`."""
    if not SERVICE_NAME_RE.fullmatch(name):
        raise InvalidServiceName(
            name,
            "debe empezar con una letra minúscula y contener solo minúsculas, dígitos o '_' "
            "(máximo 63 caracteres)",
        )
    if name in RESERVED_NAMES or name.startswith(RESERVED_PREFIXES):
        raise InvalidServiceName(name, "es un nombre reservado de PostgreSQL")
    return name


def parse_services(value: str | None) -> list[str]:
    """Convierte una lista separada por comas (variable SERVICES) en nombres validados.

    Ignora espacios y elementos vacíos y elimina duplicados conservando el orden. Valida todos
    los nombres antes de devolver, para no modificar la base si alguno es inválido.
    """
    names: list[str] = []
    for raw in (value or "").split(","):
        name = raw.strip()
        if name and name not in names:
            names.append(validate_service_name(name))
    return names
