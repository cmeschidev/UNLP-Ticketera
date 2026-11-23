"""Configuración del evento demo que sales siembra al arrancar mientras catalog no sincroniza
eventos reales (design D11)."""

import uuid
from datetime import datetime, timedelta

from sales.domain.configuracion import AsientoConfig, ConfiguracionDeVenta, SectorConfig
from sales.domain.valores import EstadoVenta, Precio, TipoSector, VentanaDeVentas

# Ids de texto con valores numéricos (design D6): las URLs no cambian y el downgrade sigue posible.
DEMO_EVENTO_ID = "900001"
DEMO_PLATEA_ID = "900101"
DEMO_CAMPO_ID = "900102"
DEMO_PRIMER_ASIENTO_ID = 9001001


def configuracion_demo(ahora: datetime, owner_id: uuid.UUID | str) -> ConfiguracionDeVenta:
    """Evento habilitado con la venta abierta desde ayer y por 30 días, "Platea" numerada (filas
    A–E × asientos 1–10) y "Campo" general de capacidad 200."""
    base = ahora.replace(second=0, microsecond=0)
    inicia = base + timedelta(days=30)
    asientos = tuple(
        AsientoConfig(str(DEMO_PRIMER_ASIENTO_ID + i * 10 + (numero - 1)), fila, numero)
        for i, fila in enumerate("ABCDE")
        for numero in range(1, 11)
    )
    return ConfiguracionDeVenta(
        evento_id=DEMO_EVENTO_ID,
        nombre="Recital demo tiketeAR",
        owner_id=str(owner_id),
        estado=EstadoVenta.HABILITADO,
        inicia_en=inicia,
        finaliza_en=inicia + timedelta(hours=3),
        ventas=VentanaDeVentas(base - timedelta(days=1), inicia),
        sectores=(
            SectorConfig(DEMO_PLATEA_ID, "Platea", TipoSector.NUMERADO, len(asientos), Precio.de("15000.00"), asientos),
            SectorConfig(DEMO_CAMPO_ID, "Campo", TipoSector.GENERAL, 200, Precio.de("8000.00")),
        ),
    )
