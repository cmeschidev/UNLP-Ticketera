"""Maquinaria común de las etapas de resolución: candidatos, estado reanudable y corrida.

El estado es un JSON junto a la instantánea (`<etapa>-estado.json`, fuera de git) que guarda el
resultado por candidato apenas se resuelve, con escritura atómica. Una corrida interrumpida se
reanuda con el mismo estado: lo ya procesado no se vuelve a consultar.
"""

from __future__ import annotations

import csv
import json
import os
import random
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from ticketera_eventos_ar.construccion.pares import INSTANTANEA_PARES

Resultado = dict[str, Any]
Resolver = Callable[[str], Resultado]


def frecuencias(ruta: Path = INSTANTANEA_PARES, columna: str = "lugar") -> Counter[str]:
    """Cantidad de pares por valor de `columna` en la instantánea de pares."""
    conteo: Counter[str] = Counter()
    with ruta.open(encoding="utf-8", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            conteo[fila[columna]] += 1
    return conteo


def elegir(
    conteo: Counter[str],
    limite: int | None,
    semilla: int,
    excluidos: Iterable[str] = (),
    modo: str = "mixta",
) -> list[str]:
    """Candidatos a procesar: los más frecuentes o, con límite, mitad frecuentes y mitad al azar.

    Sin límite devuelve todos los no excluidos ordenados por (-frecuencia, slug). Con límite y
    modo ``mixta`` (las pruebas controladas), la mitad sale de los más frecuentes y la otra mitad
    de una muestra con semilla del resto. Con modo ``frecuentes`` (resolución dirigida previa a
    la generación) devuelve directamente los `limite` más frecuentes no excluidos.
    """
    disponibles = {slug: n for slug, n in conteo.items() if slug not in set(excluidos)}
    ordenados = sorted(disponibles, key=lambda s: (-disponibles[s], s))
    if limite is None or limite >= len(ordenados):
        return ordenados
    if modo == "frecuentes":
        return ordenados[:limite]
    mitad = (limite + 1) // 2
    frecuentes = ordenados[:mitad]
    resto = ordenados[mitad:]
    elegidos = frecuentes + random.Random(semilla).sample(resto, limite - mitad)
    return sorted(elegidos, key=lambda s: (-disponibles[s], s))


def cargar_estado(ruta: Path, etapa: str) -> dict[str, Resultado]:
    """Resultados ya procesados; un estado de otra etapa o corrupto se descarta con error claro."""
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if datos.get("etapa") != etapa:
        raise ValueError(f"el estado en {ruta} es de la etapa {datos.get('etapa')!r}, no de {etapa!r}")
    return dict(datos.get("resultados") or {})


def guardar_estado(ruta: Path, etapa: str, resultados: dict[str, Resultado]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    contenido = json.dumps({"etapa": etapa, "resultados": resultados}, ensure_ascii=False, sort_keys=True)
    fd, temporal = tempfile.mkstemp(prefix=".estado-", suffix=".json", dir=ruta.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as archivo:
            archivo.write(contenido)
        os.replace(temporal, ruta)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


def procesar(
    candidatos: Sequence[str],
    resolver: Resolver,
    *,
    ruta_estado: Path,
    etapa: str,
    ya_hechos: dict[str, Resultado] | None = None,
) -> dict[str, Resultado]:
    """Resuelve cada candidato no procesado, persistiendo el estado después de cada uno.

    Devuelve los resultados de los candidatos pedidos (sin incluir los ajenos que ya estuvieran
    en el estado de corridas anteriores).
    """
    resultados = dict(ya_hechos or cargar_estado(ruta_estado, etapa))
    salida: dict[str, Resultado] = {}
    for slug in candidatos:
        if slug not in resultados:
            resultados[slug] = resolver(slug)
            guardar_estado(ruta_estado, etapa, resultados)
        salida[slug] = resultados[slug]
    return salida


def resumen(resultados: Iterable[Resultado]) -> dict[str, int]:
    conteo: Counter[str] = Counter(r["estado"] for r in resultados)
    return dict(sorted(conteo.items()))
