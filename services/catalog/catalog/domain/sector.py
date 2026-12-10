"""Entidad `Sector` y entidad local `Asiento`, pertenecientes al agregado `Evento`.

Este módulo no importa `evento.py` a nivel de módulo: el agregado depende del sector, no al revés.
Los asientos se generan de forma determinista a partir del `id` del sector, su capacidad y la
cantidad de asientos por fila, con el mismo algoritmo y namespace UUID5 que Sales usa hoy para
generar su inventario provisorio. Esto mantiene estables los identificadores existentes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from math import ceil

from catalog.domain.errors import DatoInvalido

NOMBRE_SECTOR_MAX = 100
ASIENTOS_POR_FILA_MIN = 1
ASIENTOS_POR_FILA_MAX = 100
CAPACIDAD_NUMERADO_MAX = 10_000
CAPACIDAD_GENERAL_MAX = 100_000
# Restricción transitoria de rollout: Sales todavía genera filas de 10. El dominio admite 1..100,
# la capa de aplicación rechaza cualquier valor distinto de 10 mientras rija esta restricción.
ASIENTOS_POR_FILA_TRANSITORIO = 10
FILAS_PREVIEW = 3
ASIENTOS_PREVIEW_POR_FILA = 10

# Espacio de nombres de los ids de asiento generados. Es el mismo de `sales.domain.listado`:
# cambiarlo cambiaría todos los ids y rompería la compatibilidad con el inventario existente.
NAMESPACE_ASIENTOS = uuid.UUID("5a1e5c47-0000-4000-8000-00000000a51e")

FILA_MAX = 10


def _validar_texto(valor: str, campo: str, maximo: int) -> str:
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    # Import perezoso: `evento.py` importa este módulo y no queremos un ciclo en el import inicial.
    from catalog.domain.evento import normalizar_texto_obligatorio

    return normalizar_texto_obligatorio(valor, campo, maximo)


def _validar_id(valor: str, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise DatoInvalido(campo, f"El {campo} es obligatorio")
    return valor.strip()


def nombre_de_fila(indice: int) -> str:
    """0 → A, 25 → Z, 26 → AA, 27 → AB… (como columnas de planilla)."""
    letras = ""
    n = indice + 1
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(ord("A") + resto) + letras
    return letras


def id_de_asiento(sector_id: str, fila: str, numero: int) -> str:
    """UUID5 determinista del asiento, compatible con `sales.domain.listado.id_de_asiento`."""
    return str(uuid.uuid5(NAMESPACE_ASIENTOS, f"{sector_id}:{fila}:{numero}"))


@dataclass(frozen=True)
class Asiento:
    """Butaca numerada de un sector. Su `id` es un UUID5 estable por sector, fila y número."""

    id: str
    fila: str
    numero: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _validar_id(self.id, "id"))
        if not isinstance(self.fila, str) or not 1 <= len(self.fila.strip()) <= FILA_MAX:
            raise DatoInvalido("fila", f"La fila debe ser texto de 1 a {FILA_MAX} caracteres")
        object.__setattr__(self, "fila", self.fila.strip())
        if type(self.numero) is not int or self.numero < 1:
            raise DatoInvalido("numero", "El número de asiento debe ser un entero mayor que cero")


@dataclass(frozen=True)
class FilaPreview:
    """Fila de la previsualización informativa de asientos."""

    fila: str
    asientos: tuple[Asiento, ...]


@dataclass(frozen=True)
class PreviewAsientos:
    """Previsualización acotada: no expone la lista completa de asientos."""

    filas: tuple[FilaPreview, ...]
    cantidad_filas: int
    cantidad_asientos: int
    filas_adicionales: int


def _validar_layout(capacidad: int, asientos_por_fila: int) -> None:
    if type(capacidad) is not int or capacidad <= 0:
        raise ValueError("La capacidad debe ser un entero mayor que cero")
    if type(asientos_por_fila) is not int or not ASIENTOS_POR_FILA_MIN <= asientos_por_fila <= ASIENTOS_POR_FILA_MAX:
        raise ValueError(
            f"Los asientos por fila deben ser un entero entre {ASIENTOS_POR_FILA_MIN} y {ASIENTOS_POR_FILA_MAX}"
        )


def generar_asientos(sector_id: str, capacidad: int, asientos_por_fila: int) -> tuple[Asiento, ...]:
    """Genera `capacidad` asientos en filas de `asientos_por_fila`.

    La última fila puede quedar incompleta. Es una función pura: el mismo sector y layout producen
    exactamente los mismos ids, filas y números.
    """
    _validar_layout(capacidad, asientos_por_fila)
    asientos: list[Asiento] = []
    for indice in range(capacidad):
        fila = nombre_de_fila(indice // asientos_por_fila)
        numero = indice % asientos_por_fila + 1
        asientos.append(Asiento(id_de_asiento(sector_id, fila, numero), fila, numero))
    return tuple(asientos)


def preview_asientos(sector_id: str, capacidad: int, asientos_por_fila: int) -> PreviewAsientos:
    """Primeras `FILAS_PREVIEW` filas, con hasta `ASIENTOS_PREVIEW_POR_FILA` asientos por fila."""
    _validar_layout(capacidad, asientos_por_fila)
    cantidad_filas = ceil(capacidad / asientos_por_fila)
    filas: list[FilaPreview] = []
    for indice in range(min(FILAS_PREVIEW, cantidad_filas)):
        fila = nombre_de_fila(indice)
        en_la_fila = min(asientos_por_fila, capacidad - indice * asientos_por_fila)
        asientos = tuple(
            Asiento(id_de_asiento(sector_id, fila, numero), fila, numero)
            for numero in range(1, min(en_la_fila, ASIENTOS_PREVIEW_POR_FILA) + 1)
        )
        filas.append(FilaPreview(fila=fila, asientos=asientos))
    return PreviewAsientos(
        filas=tuple(filas),
        cantidad_filas=cantidad_filas,
        cantidad_asientos=capacidad,
        filas_adicionales=max(0, cantidad_filas - len(filas)),
    )


@dataclass(frozen=True)
class DatosSector:
    """Datos de entrada de un sector de gestión; `id` solo se usa para conservar uno existente."""

    nombre: str
    es_numerado: bool
    capacidad: int
    precio: Decimal
    asientos_por_fila: int | None = None
    id: str | None = None


@dataclass
class Sector:
    """Sector de un evento: se identifica por `id`; su nombre no es único.

    Un sector numerado exige `asientos_por_fila` y tiene asientos generados; uno general exige
    `asientos_por_fila = None` y no tiene asientos.
    """

    id: str
    nombre: str
    es_numerado: bool
    capacidad: int
    precio: Decimal
    asientos_por_fila: int | None = None

    def __post_init__(self) -> None:
        self.id = _validar_id(self.id, "id")
        self.nombre = _validar_texto(self.nombre, "nombre", NOMBRE_SECTOR_MAX)
        if not isinstance(self.es_numerado, bool):
            raise DatoInvalido("es_numerado", "Es numerado debe ser booleano")
        if type(self.capacidad) is not int or self.capacidad <= 0:
            raise DatoInvalido("capacidad", "La capacidad debe ser un entero mayor que cero")
        if not isinstance(self.precio, Decimal) or not self.precio.is_finite() or self.precio < 0:
            raise DatoInvalido("precio", "El precio debe ser un Decimal finito no negativo")

        if self.es_numerado:
            if self.capacidad > CAPACIDAD_NUMERADO_MAX:
                raise DatoInvalido(
                    "capacidad",
                    f"La capacidad de un sector numerado no puede superar {CAPACIDAD_NUMERADO_MAX}",
                )
            if type(self.asientos_por_fila) is not int or not (
                ASIENTOS_POR_FILA_MIN <= self.asientos_por_fila <= ASIENTOS_POR_FILA_MAX
            ):
                raise DatoInvalido(
                    "asientos_por_fila",
                    "Los asientos por fila deben ser un entero entre 1 y 100",
                )
        else:
            if self.capacidad > CAPACIDAD_GENERAL_MAX:
                raise DatoInvalido(
                    "capacidad",
                    f"La capacidad de un sector general no puede superar {CAPACIDAD_GENERAL_MAX}",
                )
            if self.asientos_por_fila is not None:
                raise DatoInvalido("asientos_por_fila", "Un sector general no tiene asientos por fila")

    def generar_asientos(self) -> tuple[Asiento, ...]:
        """Asientos del sector numerado; un sector general no tiene asientos."""
        if not self.es_numerado or self.asientos_por_fila is None:
            return ()
        return generar_asientos(self.id, self.capacidad, self.asientos_por_fila)

    @property
    def cantidad_asientos(self) -> int:
        return self.capacidad if self.es_numerado else 0

    @property
    def cantidad_filas(self) -> int:
        if not self.es_numerado or self.asientos_por_fila is None:
            return 0
        return ceil(self.capacidad / self.asientos_por_fila)

    def preview(self) -> PreviewAsientos | None:
        """Previsualización acotada de las primeras filas; `None` para sectores generales."""
        if not self.es_numerado or self.asientos_por_fila is None:
            return None
        return preview_asientos(self.id, self.capacidad, self.asientos_por_fila)
