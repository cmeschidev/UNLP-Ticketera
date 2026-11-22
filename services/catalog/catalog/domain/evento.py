"""Agregado `Evento`; su `Sector` local vive en `catalog.domain.sector`.

El dominio valida la forma de los datos y las reglas acordadas para este cambio: tipos, textos,
capacidad y precio. No compara fechas, no rechaza eventos pasados y no exige nombres de sector
únicos; esas decisiones están en `design.md` del change `etapa1-catalog-listar-eventos`.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal

from catalog.domain.errors import DatoInvalido
from catalog.domain.sector import Sector

NOMBRE_MAX = 200
LUGAR_MAX = 200
DIRECCION_MAX = 300


def _validar_texto(valor: str, campo: str, maximo: int) -> str:
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    texto = valor.strip()
    if not 1 <= len(texto) <= maximo:
        raise DatoInvalido(campo, f"El {campo} debe tener entre 1 y {maximo} caracteres")
    return texto


def _validar_opcional(valor: str | None, campo: str, maximo: int | None = None) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    texto = valor.strip()
    if maximo is not None and len(texto) > maximo:
        raise DatoInvalido(campo, f"El {campo} no puede superar {maximo} caracteres")
    return texto or None


def _validar_id(valor: str, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise DatoInvalido(campo, f"El {campo} es obligatorio")
    return valor.strip()


@dataclass
class Evento:
    """Evento del catálogo, con sus sectores como entidades locales."""

    id: str
    nombre: str
    descripcion: str | None
    fecha_inicio: date
    hora_inicio: time
    lugar: str
    direccion: str | None
    inicio_venta: datetime
    organizador_id: str
    publicado: bool
    sectores: list[Sector] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.id = _validar_id(self.id, "id")
        self.organizador_id = _validar_id(self.organizador_id, "organizador_id")
        self.nombre = _validar_texto(self.nombre, "nombre", NOMBRE_MAX)
        self.lugar = _validar_texto(self.lugar, "lugar", LUGAR_MAX)
        self.descripcion = _validar_opcional(self.descripcion, "descripcion")
        self.direccion = _validar_opcional(self.direccion, "direccion", DIRECCION_MAX)
        if not isinstance(self.fecha_inicio, date):
            raise DatoInvalido("fecha_inicio", "Debe ser una fecha")
        if not isinstance(self.hora_inicio, time):
            raise DatoInvalido("hora_inicio", "Debe ser una hora")
        if not isinstance(self.inicio_venta, datetime):
            raise DatoInvalido("inicio_venta", "Debe ser una fecha y hora")
        if not isinstance(self.publicado, bool):
            raise DatoInvalido("publicado", "Debe ser booleano")
        if not isinstance(self.sectores, (list, tuple)):
            raise DatoInvalido("sectores", "Debe ser una lista de sectores")
        self.sectores = list(self.sectores)
        for sector in self.sectores:
            if not isinstance(sector, Sector):
                raise DatoInvalido("sectores", "Cada sector debe ser un Sector")

    def esta_publicado(self) -> bool:
        """Filtro de publicados: el catálogo solo muestra eventos publicados."""
        return self.publicado

    @property
    def precio_desde(self) -> Decimal | None:
        """Precio mínimo de sus sectores, o `None` si no tiene sectores."""
        if not self.sectores:
            return None
        return min(sector.precio for sector in self.sectores)
