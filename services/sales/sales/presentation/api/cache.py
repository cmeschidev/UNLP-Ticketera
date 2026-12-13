"""Estadísticas de la caché de sales (design D6 de etapa2-sales-cache-disponibilidad).

Sirven para comparar el stress test con y sin caché. Una falla de Redis no da 5xx: se informa
adentro de la respuesta, con los contadores en `null`.
"""

import asyncio

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1/cache", tags=["cache"])

ROLES_ESTADISTICAS = ("admin", "sales:admin", "sales:stats_reader")


class EstadisticasDatoOut(BaseModel):
    aciertos: int | None = Field(description="Lecturas servidas desde la copia; `null` si Redis no responde.")
    fallos: int | None = Field(description="Lecturas sin copia, que fueron a la base; `null` si Redis no responde.")
    tasa_aciertos: float | None = Field(
        description="`aciertos / (aciertos + fallos)`; `null` sin lecturas o si Redis no responde."
    )


class DatosCacheOut(BaseModel):
    disponibilidad: EstadisticasDatoOut


class EstadisticasCacheOut(BaseModel):
    servicio: str = Field(examples=["sales"])
    habilitada: bool = Field(description="Valor de `SALES_CACHE_HABILITADA`.")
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
    description="Aciertos, fallos y tasa de aciertos de la copia de la disponibilidad, más las fallas de "
    "Redis del proceso. Para un usuario `admin` o `sales:admin`, o un token de servicio con "
    "`sales:stats_reader`. Si Redis no responde, los contadores vienen en `null`.",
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
        servicio="sales",
        habilitada=c.settings.cache_habilitada,
        errores=cache.errores,
        datos=DatosCacheOut(disponibilidad=_dato(contadores)),
    )
