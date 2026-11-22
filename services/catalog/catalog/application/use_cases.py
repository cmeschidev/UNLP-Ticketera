"""Casos de uso de catalog: orquestan el dominio a través de los puertos.

`ListarEventos` normaliza `page` y `size` como protección adicional para llamadas internas
(por ejemplo, desde la página Reflex). La futura API `GET /api/v1/events` hará validación
estricta con FastAPI (`Query(ge=1, le=100)` → 422 para parámetros fuera de rango) en la
tarea 3.1; esta normalización no la reemplaza ni se implementa todavía la API aquí.

El repositorio aplica el filtro de publicados, el orden por `fecha_inicio` e `id`, la
paginación y el `total` general, según el puerto `RepositorioEventos`. El caso de uso no los
rehace: filtrar u ordenar después de paginar rompería el orden entre páginas y el `total`.
`CatalogoNoDisponible` (y cualquier otra excepción) se propaga sin envolvimiento.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from catalog.domain.evento import Evento
from catalog.domain.repositories import RepositorioEventos

PAGINA_POR_DEFECTO = 1
TAMANIO_POR_DEFECTO = 20
TAMANIO_MAXIMO_PAGINA = 100


@dataclass(frozen=True)
class ResultadoListado:
    """Página de entidades del dominio con la paginación ya normalizada.

    No es un DTO ni una vista intermedia: la presentación construirá `PaginaEventos`
    directamente desde estos `Evento` cuando se implemente la tarea 3.1.
    """

    eventos: Sequence[Evento]
    page: int
    size: int
    total: int


class ListarEventos:
    """Devuelve una página de eventos publicados y el total de publicados."""

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(
        self,
        *,
        page: int = PAGINA_POR_DEFECTO,
        size: int = TAMANIO_POR_DEFECTO,
    ) -> ResultadoListado:
        page = max(1, page)
        size = min(max(1, size), TAMANIO_MAXIMO_PAGINA)
        eventos, total = self.repositorio.listar_publicados(page, size)
        return ResultadoListado(eventos=eventos, page=page, size=size, total=total)
