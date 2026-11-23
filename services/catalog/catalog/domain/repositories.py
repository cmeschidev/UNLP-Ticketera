"""Interfaces de persistencia del dominio (implementadas en `infrastructure`)."""

from collections.abc import Sequence
from typing import Protocol

from catalog.domain.evento import Evento


class RepositorioEventos(Protocol):
    def listar_publicados(self, page: int, size: int) -> tuple[Sequence[Evento], int]:
        """Página de eventos publicados, ordenada por `fecha_inicio` e `id`, y su total."""
        ...
