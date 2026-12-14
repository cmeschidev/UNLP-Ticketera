"""Casos de uso de los contratos internos para recommendations: historial y vendidos por evento.

Son lecturas agregadas en SQL (una sola consulta cada una, sin N+1): el servicio de
recomendaciones los consume con su token de servicio para personalizar y para popularidad,
sin acceder a la base de sales.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager

from sales.domain.puertos import CompraResumen, RepositorioHistorial

LecturaHistorial = Callable[[], AbstractContextManager[RepositorioHistorial]]


class ConsultarHistorialCompras:
    def __init__(self, lectura: LecturaHistorial) -> None:
        self.lectura = lectura

    def ejecutar(self, usuario_id: uuid.UUID) -> list[CompraResumen]:
        with self.lectura() as repo:
            return repo.compras_de_usuario(usuario_id)


class ConsultarVendidosPorEvento:
    def __init__(self, lectura: LecturaHistorial) -> None:
        self.lectura = lectura

    def ejecutar(self) -> list[tuple[str, int]]:
        with self.lectura() as repo:
            return repo.vendidos_por_evento()
