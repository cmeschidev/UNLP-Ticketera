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


def respuesta_catalog(c: ConfiguracionDeVenta, estado: str | None = None) -> dict:
    """Cuerpo de `GET /api/v1/events/{id}/sales-configuration` (contrato supuesto, design D14)."""
    inverso = {
        EstadoVenta.HABILITADO: "publicado",
        EstadoVenta.SUSPENDIDO: "suspendido",
        EstadoVenta.CANCELADO: "cancelado",
    }
    return {
        "evento_id": c.evento_id,
        "nombre": c.nombre,
        "owner_id": str(c.owner_id),
        "estado": estado or inverso.get(c.estado, "borrador"),
        "inicia_en": c.inicia_en.isoformat(),
        "finaliza_en": c.finaliza_en.isoformat(),
        "ventas_desde": c.ventas.desde.isoformat(),
        "ventas_hasta": c.ventas.hasta.isoformat(),
        "sectores": [
            {
                "sector_evento_id": s.sector_evento_id,
                "nombre": s.nombre,
                "tipo": s.tipo.value,
                "capacidad": s.capacidad,
                "precio": str(s.precio),
            }
            for s in c.sectores
        ],
    }


def pagina_asientos(sector: SectorConfig, page: int, page_size: int) -> dict:
    items = sector.asientos[(page - 1) * page_size : page * page_size]
    return {
        "items": [{"asiento_evento_id": a.asiento_evento_id, "fila": a.fila, "numero": a.numero} for a in items],
        "page": page,
        "page_size": page_size,
        "total": len(sector.asientos),
    }
