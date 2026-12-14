"""Mapeo de un evento del listado público de catalog a `ConfiguracionDeVenta`, con los datos
provisorios que el listado todavía no trae (etapa1-sales-eventos-catalog, design D2).

El listado (`GET /api/v1/events`) trae id, nombre, `fecha_inicio` + `hora_inicio` (sin zona),
`inicio_venta`, el `owner_id` (el id del organizador en identity), la `moneda` (siempre `ARS`) y los
sectores con `id`, `nombre`, `es_numerado`, `capacidad` y `precio`. Los eventos nuevos agregan
`fecha_fin` + `hora_fin`; los anteriores y los del dataset no las traen. Sales completa:

- el inicio en hora de Argentina (UTC−3 fijo: Argentina no usa horario de verano);
- el fin, `fecha_fin` + `hora_fin` si catalog los trae; si no, inicio + la duración provisoria;
  la venta, de `inicio_venta` al inicio del evento en la ventana persistida. El cierre efectivo
  (una hora antes del inicio) es una regla fija de sales que se aplica al informar la
  disponibilidad y al reservar; no es un campo de catalog;
- el estado `HABILITADO` (el listado solo trae eventos publicados);
- el owner provisorio, solo si el listado no trae `owner_id` (un catalog anterior a
  etapa1-catalog-owner-moneda);
- los asientos de un sector numerado, generados desde la capacidad en filas de `asientos_por_fila`
  (o 10 si el listado no lo trae), con ids `uuid5` estables por sector, fila y número.

El lugar, `imagen_hero` e `imagen_tile` son datos descriptivos para mis entradas: una ruta de
imagen inválida queda nula sin rechazar el evento. Si el ítem no trae `lugar` (la consulta
individual de un catalog anterior), la configuración no informa los descriptivos y sales conserva
los guardados.

Sales cobra en pesos: un evento con una `moneda` distinta de `ARS` es inválido. Sin `moneda`, asume
`ARS`. Cada evento se convierte por separado: uno inválido lanza `ConfiguracionInvalida` sin afectar a
los demás.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sales.domain.configuracion import AsientoConfig, ConfiguracionDeVenta, DatosDescriptivos, SectorConfig
from sales.domain.errores import ConfiguracionInvalida
from sales.domain.valores import EstadoVenta, Precio, TipoSector, VentanaDeVentas, id_catalogo

HORA_ARGENTINA = timezone(timedelta(hours=-3), "ART")
ASIENTOS_POR_FILA = 10
ASIENTOS_POR_FILA_MIN = 1
ASIENTOS_POR_FILA_MAX = 100
# Espacio de nombres de los ids de asiento generados: cambiarlo cambia todos los ids.
NAMESPACE_ASIENTOS = uuid.UUID("5a1e5c47-0000-4000-8000-00000000a51e")
MONEDA = "ARS"


@dataclass(frozen=True)
class ParametrosProvisorios:
    """Datos que sales completa mientras catalog no los publique."""

    duracion: timedelta
    owner_id: str


def nombre_de_fila(indice: int) -> str:
    """0 → A, 25 → Z, 26 → AA, 27 → AB… (como columnas de planilla)."""
    letras = ""
    n = indice + 1
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(ord("A") + resto) + letras
    return letras


def id_de_asiento(sector_id: str, fila: str, numero: int) -> str:
    return str(uuid.uuid5(NAMESPACE_ASIENTOS, f"{sector_id}:{fila}:{numero}"))


def asientos_generados(
    sector_id: str, capacidad: int, asientos_por_fila: int = ASIENTOS_POR_FILA
) -> tuple[AsientoConfig, ...]:
    """Filas de `asientos_por_fila` asientos (la última con el resto), numerados desde 1."""
    out = []
    for i in range(capacidad):
        fila, numero = nombre_de_fila(i // asientos_por_fila), i % asientos_por_fila + 1
        out.append(AsientoConfig(id_de_asiento(sector_id, fila, numero), fila, numero))
    return tuple(out)


def _inicio(fecha: Any, hora: Any) -> datetime:
    return datetime.combine(date.fromisoformat(str(fecha)), time.fromisoformat(str(hora)), HORA_ARGENTINA)


def _fin(item: Mapping[str, Any], inicia: datetime, evento_id: str) -> datetime | None:
    """Fin real del evento si catalog lo trae; si no, `None` para usar la duración provisoria.

    Un fin a medias o no posterior al inicio es un contrato inválido: se rechaza el evento entero.
    """
    fecha_fin = item.get("fecha_fin")
    hora_fin = item.get("hora_fin")
    if fecha_fin is None and hora_fin is None:
        return None
    if fecha_fin is None or hora_fin is None:
        raise ConfiguracionInvalida(f"el evento {evento_id} trae solo una parte del fin")
    fin = _inicio(fecha_fin, hora_fin)
    if fin <= inicia:
        raise ConfiguracionInvalida(f"el fin del evento {evento_id} no es posterior a su inicio")
    return fin


def _instante(valor: Any) -> datetime:
    fecha = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    if fecha.tzinfo is None:
        raise ConfiguracionInvalida(f"inicio_venta sin zona horaria: {valor!r}")
    return fecha


def _sector(datos: Mapping[str, Any]) -> SectorConfig:
    sector_id = id_catalogo(datos["id"], "id de sector")
    capacidad = datos["capacidad"]
    if isinstance(capacidad, bool) or not isinstance(capacidad, int) or capacidad < 0:
        raise ConfiguracionInvalida(f"capacidad inválida en el sector {sector_id}: {capacidad!r}")
    numerado = datos["es_numerado"]
    if not isinstance(numerado, bool):
        raise ConfiguracionInvalida(f"es_numerado inválido en el sector {sector_id}: {numerado!r}")
    tipo = TipoSector.NUMERADO if numerado else TipoSector.GENERAL
    asientos = asientos_generados(sector_id, capacidad, _asientos_por_fila(datos, sector_id)) if numerado else ()
    return SectorConfig(sector_id, datos["nombre"], tipo, capacidad, Precio.de(datos["precio"]), asientos)


def _asientos_por_fila(datos: Mapping[str, Any], sector_id: str) -> int:
    """Layout del sector numerado; 10 si el listado no lo trae (contrato anterior)."""
    valor = datos.get("asientos_por_fila")
    if valor is None:
        return ASIENTOS_POR_FILA
    if (
        isinstance(valor, bool)
        or not isinstance(valor, int)
        or not (ASIENTOS_POR_FILA_MIN <= valor <= ASIENTOS_POR_FILA_MAX)
    ):
        raise ConfiguracionInvalida(f"asientos_por_fila inválido en el sector {sector_id}: {valor!r}")
    return valor


def _descriptivos(item: Mapping[str, Any]) -> DatosDescriptivos | None:
    if "lugar" not in item:
        return None
    return DatosDescriptivos.desde_catalog(item["lugar"], item.get("imagen_hero"), item.get("imagen_tile"))


def configuracion_desde_listado(item: Mapping[str, Any], provisorios: ParametrosProvisorios) -> ConfiguracionDeVenta:
    """Convierte un evento del listado; lanza `ConfiguracionInvalida` si no cumple el contrato."""
    try:
        evento_id = id_catalogo(item["id"], "id de evento")
        inicia = _inicio(item["fecha_inicio"], item["hora_inicio"])
        fin = _fin(item, inicia, evento_id)
        desde = _instante(item["inicio_venta"])
        if not desde < inicia:
            raise ConfiguracionInvalida(f"la venta del evento {evento_id} empieza después de su inicio")
        moneda = item.get("moneda", MONEDA)
        if moneda != MONEDA:
            raise ConfiguracionInvalida(f"el evento {evento_id} tiene precios en {moneda!r} y sales cobra en {MONEDA}")
        sectores = tuple(_sector(s) for s in item["sectores"])
        return ConfiguracionDeVenta(
            evento_id=evento_id,
            nombre=item["nombre"],
            owner_id=item.get("owner_id") or provisorios.owner_id,
            estado=EstadoVenta.HABILITADO,
            inicia_en=inicia,
            finaliza_en=fin if fin is not None else inicia + provisorios.duracion,
            ventas=VentanaDeVentas(desde, inicia),
            sectores=sectores,
            descriptivos=_descriptivos(item),
        )
    except ConfiguracionInvalida:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ConfiguracionInvalida(f"evento del listado fuera de contrato: {type(exc).__name__}: {exc}") from exc
