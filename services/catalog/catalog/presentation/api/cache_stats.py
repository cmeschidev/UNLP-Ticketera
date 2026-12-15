"""`GET /api/v1/cache/estadisticas` de catalog (formato común del ADR-0003, dato `listado`).

Sirve para comparar el stress test con y sin caché. Una falla de Redis no da 5xx: se informa
adentro de la respuesta, con los contadores en `null`.
"""

import asyncio

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1/cache", tags=["cache"])

ROLES_ESTADISTICAS = ("admin", "catalog:admin", "catalog:stats_reader")


class EstadisticasDatoOut(BaseModel):
    aciertos: int | None = Field(description="Lecturas servidas desde la copia; `null` si Redis no responde.")
    fallos: int | None = Field(description="Lecturas sin copia, que fueron a la base; `null` si Redis no responde.")
    tasa_aciertos: float | None = Field(
        description="`aciertos / (aciertos + fallos)`; `null` sin lecturas o si Redis no responde."
    )


class DatosCacheOut(BaseModel):
    listado: EstadisticasDatoOut


class EstadisticasCacheOut(BaseModel):
    servicio: str = Field(examples=["catalog"])
    habilitada: bool = Field(description="Valor de `CATALOG_CACHE_HABILITADA`.")
    errores: int = Field(description="Fallas de Redis de este proceso desde que arrancó.")
    datos: DatosCacheOut


def _dato(contadores: tuple[int, int] | None) -> EstadisticasDatoOut:
    if contadores is None:
        return EstadisticasDatoOut(aciertos=None, fallos=None, tasa_aciertos=None)
    aciertos, fallos = contadores
    total = aciertos + fallos
    return EstadisticasDatoOut(aciertos=aciertos, fallos=fallos, tasa_aciertos=aciertos / total if total else None)


@router.get(
    "/estadisticas",
    summary="Estadísticas de la caché",
    description="Aciertos, fallos y tasa de aciertos de la caché del listado público, más las fallas de "
    "Redis del proceso. Para un usuario `admin` o `catalog:admin`, o un token de servicio con "
    "`catalog:stats_reader`. Si Redis no responde, los contadores vienen en `null`.",
    response_model=EstadisticasCacheOut,
    responses={**AUTH_RESPONSES},
)
async def estadisticas(
    request: Request, principal: Principal = Depends(require_roles(*ROLES_ESTADISTICAS, servicios=True))
) -> EstadisticasCacheOut:
    c = request.app.state.container
    cache = c.cache_redis
    contadores = await asyncio.to_thread(cache.contadores)
    return EstadisticasCacheOut(
        servicio="catalog",
        habilitada=c.settings.cache_habilitada,
        errores=cache.errores,
        datos=DatosCacheOut(listado=_dato(contadores)),
    )
