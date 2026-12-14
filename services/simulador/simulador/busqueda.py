"""Textos de búsqueda: artistas, lugares y ciudades del dataset de eventos, más textos sin resultados."""

from __future__ import annotations

import itertools
import random
from collections.abc import Sequence
from pathlib import Path

from ticketera_eventos_ar.lectura import Lector

# Largo máximo de `q` en el listado de catalog.
LARGO_MAXIMO = 100


def terminos_del_dataset(ruta: Path | str | None = None) -> list[str]:
    """Artistas, lugares y ciudades del dataset versionado, sin repetidos y en orden estable."""
    with Lector() if ruta is None else Lector(ruta) as lector:
        textos = [a.nombre for a in lector.artistas()]
        lugares = lector.lugares()
    textos += [lugar.nombre for lugar in lugares] + [lugar.ciudad for lugar in lugares]
    vistos: dict[str, None] = {}
    for texto in textos:
        texto = (texto or "").strip()[:LARGO_MAXIMO]
        if texto:
            vistos.setdefault(texto, None)
    return list(vistos)


class Buscador:
    """Elige textos de búsqueda: con la proporción configurada, uno que no coincide con ningún evento."""

    def __init__(self, terminos: Sequence[str], proporcion_sin_resultado: float, corrida: str, rng: random.Random):
        if not terminos and proporcion_sin_resultado < 1:
            raise ValueError("no hay términos de búsqueda")
        self.terminos = list(terminos)
        self.proporcion_sin_resultado = proporcion_sin_resultado
        self.corrida = corrida
        self.rng = rng
        self._contador = itertools.count(1)

    def elegir(self) -> tuple[str, bool]:
        """Devuelve el texto y si es uno elegido para no tener resultados."""
        if self.rng.random() < self.proporcion_sin_resultado:
            return f"zzz-{self.corrida}-{next(self._contador)}", True
        return self.rng.choice(self.terminos), False
