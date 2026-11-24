"""Interfaces de persistencia del dominio (implementadas en `infrastructure`).

El parámetro `owner_id` de las operaciones por id admite `None` para el alcance global que el
caso de uso autorizará a un administrador en el siguiente PR. El repositorio no interpreta roles:
solo aplica el filtro que recibe. La coordinación entre la transición del dominio y su persistencia
también queda a cargo de ese caso de uso.
"""

from collections.abc import Sequence
from typing import Protocol

from catalog.domain.evento import DatosEdicionEvento, Evento


class RepositorioEventos(Protocol):
    def listar_publicados(self, page: int, size: int) -> tuple[Sequence[Evento], int]:
        """Página de eventos publicados, ordenada por `fecha_inicio` e `id`, y su total."""
        ...

    def obtener_por_id(self, evento_id: str, owner_id: str | None) -> Evento | None:
        """Evento por id dentro del alcance indicado; `None` si no es visible."""
        ...

    def listar_por_owner(self, owner_id: str, page: int, size: int) -> tuple[Sequence[Evento], int]:
        """Página de los eventos de un propietario concreto, incluidos sus borradores."""
        ...

    def agregar(self, evento: Evento) -> None:
        """Inserta un borrador nuevo; el repositorio no genera identificadores."""
        ...

    def editar(self, evento_id: str, owner_id: str | None, datos: DatosEdicionEvento) -> bool:
        """Actualiza un borrador si la UPDATE condicional afecta una fila."""
        ...

    def publicar(self, evento_id: str, owner_id: str | None) -> bool:
        """Marca `publicado = true` si la UPDATE condicional afecta una fila."""
        ...
