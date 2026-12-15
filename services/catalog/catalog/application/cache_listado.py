"""Puerto de la caché del listado público (ADR-0003, etapa2-catalog-cache-listado).

`ListarEventos` y `PublicarEvento` dependen de este puerto; la implementación sobre Redis vive en
`catalog.infrastructure.cache_listado`. Con `CATALOG_CACHE_HABILITADA=false` el container usa
`SinCacheDeListado`, que nunca toca Redis.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from catalog.application.use_cases import ResultadoListado
    from catalog.domain.repositories import FiltroEventos


class CacheDeListado(Protocol):
    """Ninguna operación lanza: ante cualquier falla se comporta como un miss."""

    def leer(self, parametros: str) -> tuple[ResultadoListado | None, int | None]:
        """(página cacheada o `None`, versión del catálogo leída o `None` si Redis no respondió)."""
        ...

    def escribir(self, version: int, parametros: str, resultado: ResultadoListado) -> None:
        """Guarda la página en la versión leída, sin hacer esperar a quien llama."""
        ...

    def subir_version(self) -> None:
        """Sube la versión del catálogo: las páginas guardadas dejan de leerse."""
        ...


class SinCacheDeListado:
    """Caché apagada: siempre miss, no escribe ni invalida nada."""

    def leer(self, parametros: str) -> tuple[None, None]:
        return None, None

    def escribir(self, version: int, parametros: str, resultado: ResultadoListado) -> None:
        return None

    def subir_version(self) -> None:
        return None


def parametros_de_clave(page: int, size: int, filtro: FiltroEventos | None) -> str:
    """Parte de la clave que identifica la página: `p<page>:s<size>:<filtro>`, con los filtros ya
    normalizados (`todos` sin filtros, o un hash corto de sus valores)."""
    if filtro is None:
        resumen = "todos"
    else:
        valores = {
            "texto": filtro.texto,
            "desde": filtro.desde.isoformat() if filtro.desde else None,
            "hasta": filtro.hasta.isoformat() if filtro.hasta else None,
            "provincia": filtro.provincia,
            "ciudad": filtro.ciudad,
            "tipo": filtro.tipo,
        }
        crudo = json.dumps(valores, sort_keys=True, ensure_ascii=False)
        resumen = hashlib.sha1(crudo.encode("utf-8")).hexdigest()[:16]
    return f"p{page}:s{size}:{resumen}"
