"""`GET /api/v1/cache/estadisticas` (formato del ADR-0003, igual en todos los servicios).

Autorización: usuario `admin` o `recommendations:admin`, o token de servicio con el rol
`recommendations:stats_reader`. Sin caché habilitada responde `habilitada: false` y contadores
en cero (la caché apagada lee siempre de la fuente).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from recommendations.presentation.api.schemas import CacheStatsOut, DatoCacheStatsOut
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1", tags=["cache"])

_solo_stats = require_roles("admin", "recommendations:admin", "recommendations:stats_reader", servicios=True)


@router.get(
    "/cache/estadisticas",
    summary="Estadísticas de la caché del motor",
    description="Contadores de aciertos y fallos por dato (candidatos, resultados, ventas) del "
    "proceso, con el formato común del ADR-0003.",
    response_model=CacheStatsOut,
    responses=AUTH_RESPONSES,
)
async def estadisticas_cache(
    request: Request,
    principal: Principal = Depends(_solo_stats),
) -> CacheStatsOut:
    c = request.app.state.container
    cache = c.cache
    if cache is None:
        return CacheStatsOut(servicio="recommendations", habilitada=False, errores=0, datos={})
    datos = cache.estadisticas()
    return CacheStatsOut(
        servicio="recommendations",
        habilitada=bool(datos["habilitada"]),
        errores=int(datos["errores"]),
        datos={
            nombre: DatoCacheStatsOut(
                aciertos=int(v["aciertos"]), fallos=int(v["fallos"]), tasa_aciertos=v["tasa_aciertos"]
            )
            for nombre, v in datos["datos"].items()
        },
    )
