"""Fábricas de datos de prueba: configuraciones de venta y respuestas de catalog.

Los ids de catalog son texto (etapa1-sales-ids-catalog). Las fábricas aceptan un número por
comodidad y lo guardan como su texto: `config(101)` crea el evento `"101"`.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sales.domain.configuracion import AsientoConfig, ConfiguracionDeVenta, SectorConfig
from sales.domain.valores import EstadoVenta, Precio, TipoSector, VentanaDeVentas

AHORA = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
OWNER = uuid.UUID("11111111-1111-4111-8111-111111111111")


def asientos(base_id: int | str, filas: str = "AB", por_fila: int = 5) -> tuple[AsientoConfig, ...]:
    out, n = [], 0
    for fila in filas:
        for numero in range(1, por_fila + 1):
            out.append(AsientoConfig(str(int(base_id) + n), fila, numero))
            n += 1
    return tuple(out)


def sector_numerado(
    sector_id: int | str = 11, *, precio="15000.00", filas="AB", por_fila=5, nombre="Platea"
) -> SectorConfig:
    a = asientos(int(sector_id) * 1000, filas, por_fila)
    return SectorConfig(str(sector_id), nombre, TipoSector.NUMERADO, len(a), Precio.de(precio), a)


def sector_general(sector_id: int | str = 12, *, capacidad=200, precio="8000.00", nombre="Campo") -> SectorConfig:
    return SectorConfig(str(sector_id), nombre, TipoSector.GENERAL, capacidad, Precio.de(precio))


def config(
    evento_id: int | str = 101,
    *,
    estado: EstadoVenta = EstadoVenta.HABILITADO,
    inicia_en: datetime | None = None,
    sectores: tuple[SectorConfig, ...] | None = None,
    nombre: str = "Recital X",
) -> ConfiguracionDeVenta:
    inicia = inicia_en or AHORA + timedelta(days=30)
    return ConfiguracionDeVenta(
        evento_id=str(evento_id),
        nombre=nombre,
        owner_id=str(OWNER),
        estado=estado,
        inicia_en=inicia,
        finaliza_en=inicia + timedelta(hours=3),
        ventas=VentanaDeVentas(AHORA - timedelta(days=1), inicia),
        sectores=sectores
        if sectores is not None
        else (sector_numerado(int(evento_id) * 10 + 1), sector_general(int(evento_id) * 10 + 2)),
    )


def reprogramar(c: ConfiguracionDeVenta, dias: int) -> ConfiguracionDeVenta:
    d = timedelta(days=dias)
    return replace(
        c,
        inicia_en=c.inicia_en + d,
        finaliza_en=c.finaliza_en + d,
        ventas=VentanaDeVentas(c.ventas.desde, c.ventas.hasta + d),
    )


class CacheFalsa:
    """`CacheDeInventario` en memoria que anota lecturas y escrituras.

    Con `caida=True` se comporta como una caché con Redis caído: no guarda nada y nunca lanza.
    """

    def __init__(self, *, caida: bool = False):
        self.copias: dict = {}
        self.lecturas: list[str] = []
        self.escrituras: list[str] = []
        self.marcas: dict = {}
        self.caida = caida

    def leer(self, evento_id):
        self.lecturas.append(evento_id)
        return None if self.caida else self.copias.get(evento_id)

    def escribir(self, inventario, leido_en, *, esperar=True):
        self.escrituras.append(inventario.evento_id)
        if self.caida or leido_en < self.marcas.get(inventario.evento_id, 0):
            return
        self.copias[inventario.evento_id] = inventario
        self.marcas[inventario.evento_id] = leido_en
