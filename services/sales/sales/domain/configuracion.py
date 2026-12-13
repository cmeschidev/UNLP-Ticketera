"""`ConfiguracionDeVenta`: la foto de un evento que informa catalog, ya validada.

Construir una configuración valida el contrato; si algo no cumple, lanza `ConfiguracionInvalida`.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

from sales.domain.errores import ConfiguracionInvalida
from sales.domain.valores import (
    EstadoVenta,
    IdCatalogo,
    Precio,
    TipoSector,
    VentanaDeVentas,
    id_catalogo,
    owner_id,
)


def _texto(valor: object, nombre: str, maximo: int) -> str:
    if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > maximo:
        raise ConfiguracionInvalida(f"{nombre} debe ser un texto de 1 a {maximo} caracteres")
    return valor.strip()


LUGAR_MAX = 200
IMAGEN_MAX = 200
# La misma lista de permitidos que catalog: segmentos en minúscula separados por "/", con extensión
# de imagen; sin esquema, sin "/" inicial, sin "\\" y sin "..".
_RUTA_IMAGEN = re.compile(r"[a-z0-9_-]+(?:/[a-z0-9_-]+)*\.(?:jpg|png|webp|svg)")


def ruta_de_imagen_valida(valor: object) -> bool:
    return isinstance(valor, str) and len(valor) <= IMAGEN_MAX and _RUTA_IMAGEN.fullmatch(valor) is not None


@dataclass(frozen=True)
class DatosDescriptivos:
    """Lugar y rutas de imagen del evento: se muestran en mis entradas y no son configuración comercial.

    Las rutas son relativas a los assets de catalog. `descartadas` nombra los campos que catalog
    informó con una ruta inválida y quedaron nulos, para que la aplicación lo registre; no cuenta
    al comparar.
    """

    lugar: str | None = None
    imagen_hero: str | None = None
    imagen_tile: str | None = None
    descartadas: tuple[str, ...] = field(default=(), compare=False)

    @classmethod
    def desde_catalog(cls, lugar: object, imagen_hero: object, imagen_tile: object) -> "DatosDescriptivos":
        """Normaliza lo que informa catalog: lugar vacío o inválido y rutas inválidas quedan nulos."""
        texto = lugar.strip()[:LUGAR_MAX] if isinstance(lugar, str) else ""
        descartadas: list[str] = []
        rutas: dict[str, str | None] = {}
        for campo, valor in (("imagen_hero", imagen_hero), ("imagen_tile", imagen_tile)):
            if valor is None or ruta_de_imagen_valida(valor):
                rutas[campo] = valor  # type: ignore[assignment]  # None o una ruta válida
            else:
                rutas[campo] = None
                descartadas.append(campo)
        return cls(texto or None, rutas["imagen_hero"], rutas["imagen_tile"], tuple(descartadas))


@dataclass(frozen=True)
class AsientoConfig:
    asiento_evento_id: IdCatalogo
    fila: str
    numero: int

    def __post_init__(self) -> None:
        id_catalogo(self.asiento_evento_id, "asiento_evento_id")
        object.__setattr__(self, "fila", _texto(self.fila, "fila", 10))
        if isinstance(self.numero, bool) or not isinstance(self.numero, int) or self.numero < 0:
            raise ConfiguracionInvalida(f"numero de asiento inválido: {self.numero!r}")


@dataclass(frozen=True)
class SectorConfig:
    sector_evento_id: IdCatalogo
    nombre: str
    tipo: TipoSector
    capacidad: int
    precio: Precio
    asientos: tuple[AsientoConfig, ...] = ()

    def __post_init__(self) -> None:
        id_catalogo(self.sector_evento_id, "sector_evento_id")
        object.__setattr__(self, "nombre", _texto(self.nombre, "nombre del sector", 100))
        if not isinstance(self.tipo, TipoSector):
            raise ConfiguracionInvalida(f"tipo de sector desconocido: {self.tipo!r}")
        if isinstance(self.capacidad, bool) or not isinstance(self.capacidad, int) or self.capacidad < 0:
            raise ConfiguracionInvalida(f"capacidad inválida en el sector {self.sector_evento_id}: {self.capacidad!r}")
        if self.tipo is TipoSector.NUMERADO and self.capacidad != len(self.asientos):
            raise ConfiguracionInvalida(
                f"el sector numerado {self.sector_evento_id} tiene capacidad {self.capacidad} "
                f"y {len(self.asientos)} asientos"
            )
        if self.tipo is TipoSector.GENERAL and self.asientos:
            raise ConfiguracionInvalida(f"el sector general {self.sector_evento_id} no puede tener asientos")
        ubicaciones = {(a.fila, a.numero) for a in self.asientos}
        if len(ubicaciones) != len(self.asientos):
            raise ConfiguracionInvalida(f"el sector {self.sector_evento_id} repite fila y número de asiento")


@dataclass(frozen=True)
class ConfiguracionDeVenta:
    evento_id: IdCatalogo
    nombre: str
    owner_id: str
    estado: EstadoVenta
    inicia_en: datetime
    finaliza_en: datetime
    ventas: VentanaDeVentas
    sectores: tuple[SectorConfig, ...] = field(default=())
    # None: catalog no informó lugar ni imágenes (un catalog anterior) y se conserva lo guardado.
    descriptivos: DatosDescriptivos | None = None

    def __post_init__(self) -> None:
        id_catalogo(self.evento_id, "evento_id")
        object.__setattr__(self, "nombre", _texto(self.nombre, "nombre del evento", 200))
        object.__setattr__(self, "owner_id", owner_id(self.owner_id))
        if self.inicia_en.tzinfo is None or self.finaliza_en.tzinfo is None:
            raise ConfiguracionInvalida("las fechas del evento deben tener zona horaria")
        if not self.inicia_en < self.finaliza_en:
            raise ConfiguracionInvalida("inicia_en debe ser anterior a finaliza_en")
        if not self.ventas.hasta <= self.inicia_en:
            raise ConfiguracionInvalida("ventas_hasta no puede ser posterior a inicia_en")
        sectores = [s.sector_evento_id for s in self.sectores]
        if len(set(sectores)) != len(sectores):
            raise ConfiguracionInvalida("hay sectores con el mismo sector_evento_id")
        asientos = [a.asiento_evento_id for s in self.sectores for a in s.asientos]
        if len(set(asientos)) != len(asientos):
            raise ConfiguracionInvalida("hay asientos con el mismo asiento_evento_id")

    @property
    def cantidad_asientos(self) -> int:
        return sum(len(s.asientos) for s in self.sectores)
