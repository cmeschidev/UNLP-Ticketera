"""`GET /api/v1/estadisticas`: el estado de identity con el contrato de `ticketera-estadisticas`.

Lo leen el token de servicio con `identity:stats_reader` (el dashboard) y los usuarios con `admin` o
`identity:admin`. Con la base caída responde 200 con salud `caido` y sin indicadores. El cálculo es el de
`identity.presentation.estado`, compartido con la página `/admin/estado`.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status

from identity.presentation.estado import SERVICIO, estado_de_identity
from ticketera_auth import AUTH_RESPONSES, Principal, current_principal
from ticketera_estadisticas import RUTA, EstadoServicio, rol_lector, roles_de_lectura

router = APIRouter(tags=["estadisticas"])


async def lector_de_estadisticas(principal: Principal = Depends(current_principal)) -> Principal:
    """Servicio con `identity:stats_reader`, o usuario con `admin` o `identity:admin`.

    El rol de servicio no vale en un token de usuario: una persona con `identity:stats_reader` recibe 403.
    """
    permitidos = {rol_lector(SERVICIO)} if principal.is_service else set(roles_de_lectura(SERVICIO))
    if not principal.has_any_role(permitidos):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso para leer las estadísticas de identity")
    return principal


@router.get(
    RUTA,
    summary="Estado y estadísticas de identity (dashboard)",
    response_model=EstadoServicio,
    responses=AUTH_RESPONSES,
)
async def estadisticas(request: Request, _: Principal = Depends(lector_de_estadisticas)) -> EstadoServicio:
    return await estado_de_identity(request.app.state.container)
