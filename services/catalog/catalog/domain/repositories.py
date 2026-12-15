"""Interfaces de persistencia del dominio (implementadas en `infrastructure`).

El parámetro `owner_id` de las operaciones por id admite `None` para el alcance global. El
repositorio no interpreta roles: solo aplica el filtro que recibe. El caso de uso calcula ese
valor desde el `Principal` autenticado, de modo que `None` nunca provenga del request.

`publicar_atomico` concentra la transición en una sola transacción con bloqueo de fila: la
validación del agregado se ejecuta dentro del lock y la `UPDATE` condicional confirma que el
borrador sigue siendo tal. La edición conserva `last-write-wins` y su `UPDATE` condicional.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Protocol

from catalog.domain.evento import DatosEdicionEvento, Evento
from catalog.domain.sector import Sector


class ResultadoPublicacion(Enum):
    """Resultado de la transición atómica de publicación."""

    PUBLICADO = "publicado"
    NO_ENCONTRADO = "no_encontrado"
    YA_PUBLICADO = "ya_publicado"


@dataclass(frozen=True)
class FiltroEventos:
    """Búsqueda del listado público: texto, rango de fechas, localidad y tipo.

    Llega ya validado por el caso de uso; cada campo en `None` no filtra.
    """

    texto: str | None = None
    desde: date | None = None
    hasta: date | None = None
    provincia: str | None = None
    ciudad: str | None = None
    tipo: str | None = None


class RepositorioEventos(Protocol):
    def listar_publicados(
        self, page: int, size: int, filtro: FiltroEventos | None = None
    ) -> tuple[Sequence[Evento], int]:
        """Página de publicados que cumplen el filtro, ordenada por `fecha_inicio` e `id`, y su total."""
        ...

    def obtener_por_id(self, evento_id: str, owner_id: str | None) -> Evento | None:
        """Evento por id dentro del alcance indicado; `None` si no es visible."""
        ...

    def localidades(self) -> dict[str, list[str]]:
        """Provincias y ciudades con al menos un evento publicado: `{provincia: [ciudades]}`.

        Alimenta los selectores de zona de la landing sin depender de la página cargada.
        Las ciudades sin provincia no se incluyen (la zona se elige provincia → ciudad).
        """
        ...

    def obtener_publicado_por_id(self, evento_id: str) -> Evento | None:
        """Evento publicado por id, sin alcance de propietario; `None` si no existe o es borrador.

        Es la lectura del contrato entre servicios: el filtro de publicación vive en el
        repositorio, así el borrador es indistinguible del inexistente para quien consulta.
        """
        ...

    def listar_por_owner(self, owner_id: str, page: int, size: int) -> tuple[Sequence[Evento], int]:
        """Página de eventos de un propietario concreto, incluyendo borradores."""
        ...

    def agregar(self, evento: Evento) -> None:
        """Inserta un evento y, de forma atómica, sus sectores y asientos."""
        ...

    def editar(
        self,
        evento_id: str,
        owner_id: str | None,
        datos: DatosEdicionEvento,
        sectores: Sequence[Sector] | None = None,
    ) -> bool:
        """Actualiza un borrador y, si `sectores` no es `None`, reemplaza su configuración.

        Solo aplica si el id, el alcance y `publicado = false` coinciden. La actualización de
        metadatos, el reemplazo de sectores y la regeneración de asientos ocurren en una única
        transacción: si algo falla, no se persiste ningún cambio. `None` conserva los sectores.
        """
        ...

    def publicar(self, evento_id: str, owner_id: str | None) -> bool:
        """Publica un borrador solo si el id, el alcance y `publicado = false` coinciden."""
        ...

    def publicar_atomico(
        self,
        evento_id: str,
        owner_id: str | None,
        *,
        validar: Callable[[Evento], None],
    ) -> ResultadoPublicacion:
        """Bloquea la fila, ejecuta `validar` dentro del lock y publica si sigue siendo borrador.

        `validar` es la regla pura del dominio (`Evento.validar_publicacion`); puede propagar
        `PublicacionInvalida` o `EventoYaPublicado` con su `campo`.
        """
        ...
