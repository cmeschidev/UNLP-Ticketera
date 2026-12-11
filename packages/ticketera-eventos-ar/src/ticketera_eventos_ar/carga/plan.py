"""Planificación pura de una carga: qué eventos, cuáles en borrador y con qué fechas, precios y numerados.

No hace red ni lee el reloj: recibe `ahora` para que los tests usen fechas fijas.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from ticketera_eventos_ar.modelo import ASIENTOS_POR_FILA, PRECIO_MULTIPLO, ZONA, Evento, Sector

SEMANA = 7
ANIO_DE_SEMANAS = 364
PRIMER_EVENTO_DESDE = 7  # días después de la carga
PRIMER_EVENTO_HASTA = 13


@dataclass(frozen=True)
class EventoPlanificado:
    evento: Evento  # con fechas, precios y numerados ya ajustados
    borrador: bool


@dataclass(frozen=True)
class Plan:
    eventos: tuple[EventoPlanificado, ...]
    corrimiento_dias: int


def elegir(eventos: list[Evento], cantidad: int | None, rng: random.Random) -> list[Evento]:
    """Subconjunto reproducible y proporcional por tipo de catalog (resto mayor). `None` elige todos."""
    ordenados = sorted(eventos, key=lambda e: e.id)
    if cantidad is None or cantidad >= len(ordenados):
        return ordenados
    por_tipo: dict[str, list[Evento]] = defaultdict(list)
    for e in ordenados:
        por_tipo[e.genero.tipo_catalog].append(e)
    tipos = sorted(por_tipo)
    total = len(ordenados)
    cuotas = {t: cantidad * len(por_tipo[t]) / total for t in tipos}
    asignado = {t: math.floor(cuotas[t]) for t in tipos}
    faltan = cantidad - sum(asignado.values())
    for t in sorted(tipos, key=lambda t: (-(cuotas[t] - asignado[t]), t))[:faltan]:
        asignado[t] += 1
    elegidos = [e for t in tipos for e in rng.sample(por_tipo[t], asignado[t])]
    return sorted(elegidos, key=lambda e: e.id)


def cantidad_de_borradores(total: int, porcentaje: float) -> int:
    return int(Decimal(str(total * porcentaje / 100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def corrimiento(eventos: list[Evento], ahora: datetime, estacionalidad: bool) -> int:
    """Días a sumar a todos los eventos: múltiplo de 7 (o de 364 con estacionalidad)."""
    if not eventos:
        return 0
    hoy = ahora.astimezone(ZONA).date()
    primero = min(e.fecha for e in eventos)
    if not estacionalidad:
        dias = (hoy + timedelta(days=PRIMER_EVENTO_DESDE) - primero).days
        return math.ceil(dias / SEMANA) * SEMANA
    k = 0
    while not all(_correr(e.inicio, k * ANIO_DE_SEMANAS) > ahora for e in eventos):
        k += 1
    return k * ANIO_DE_SEMANAS


def _correr(momento: datetime, dias: int) -> datetime:
    """Suma días conservando la hora local de Buenos Aires."""
    local = momento.astimezone(ZONA).replace(tzinfo=None) + timedelta(days=dias)
    return local.replace(tzinfo=ZONA)


def ajustar_precio(precio: int, factor: Decimal | float) -> int:
    """Multiplica y redondea al múltiplo de 500 más cercano, con un mínimo de 500."""
    multiplos = (Decimal(precio) * Decimal(str(factor)) / PRECIO_MULTIPLO).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return max(PRECIO_MULTIPLO, int(multiplos) * PRECIO_MULTIPLO)


def topar_numerados(sectores: tuple[Sector, ...], tope: int | None) -> tuple[Sector, ...]:
    """Reduce las filas de los numerados para no superar `tope` asientos, con al menos una fila por sector."""
    numerados = [i for i, s in enumerate(sectores) if s.es_numerado]
    filas = {i: sectores[i].filas or 0 for i in numerados}
    if tope is None or sum(filas.values()) * ASIENTOS_POR_FILA <= tope:
        return sectores
    objetivo = max(tope // ASIENTOS_POR_FILA, len(numerados))
    total = sum(filas.values())
    cuotas = {i: objetivo * filas[i] / total for i in numerados}
    nuevas = {i: max(1, math.floor(cuotas[i])) for i in numerados}
    restantes = objetivo - sum(nuevas.values())
    for i in sorted(numerados, key=lambda i: (-(cuotas[i] - math.floor(cuotas[i])), i))[: max(restantes, 0)]:
        nuevas[i] += 1
    while restantes < 0:  # el mínimo de una fila se pasó del objetivo: se descuenta de los más grandes
        mayor = max((i for i in numerados if nuevas[i] > 1), key=lambda i: (nuevas[i], -i))
        nuevas[mayor] -= 1
        restantes += 1
    return tuple(
        replace(s, filas=nuevas[i], asientos_por_fila=ASIENTOS_POR_FILA) if i in nuevas else s
        for i, s in enumerate(sectores)
    )


def ajustar(evento: Evento, dias: int, ahora: datetime, factor: Decimal | float, tope: int | None) -> Evento:
    inicio = _correr(evento.inicio, dias)
    venta = max(_correr(evento.inicio_venta, dias), ahora.astimezone(ZONA))
    sectores = tuple(replace(s, precio=ajustar_precio(s.precio, factor)) for s in evento.sectores)
    return replace(
        evento,
        fecha=inicio.date(),
        hora=inicio.time(),
        inicio_venta=venta,
        sectores=topar_numerados(sectores, tope),
    )


def planificar(
    eventos: list[Evento],
    *,
    ahora: datetime,
    cantidad: int | None = None,
    semilla: int = 0,
    borradores: float = 5,
    estacionalidad: bool = False,
    factor_precios: Decimal | float = 1,
    tope_numerados: int | None = None,
) -> Plan:
    if ahora.tzinfo is None:
        raise ValueError("`ahora` necesita zona horaria")
    rng = random.Random(semilla)
    elegidos = elegir(eventos, cantidad, rng)
    en_borrador = {e.id for e in rng.sample(elegidos, cantidad_de_borradores(len(elegidos), borradores))}
    dias = corrimiento(elegidos, ahora, estacionalidad)
    return Plan(
        eventos=tuple(
            EventoPlanificado(ajustar(e, dias, ahora, factor_precios, tope_numerados), e.id in en_borrador)
            for e in elegidos
        ),
        corrimiento_dias=dias,
    )
