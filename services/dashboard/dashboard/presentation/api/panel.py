"""`GET /api/v1/panel` (solo admin): salud, dependencias y estadísticas de cada servicio."""

from fastapi import APIRouter, Depends, Query, Request

from dashboard.presentation.api.schemas import PanelOut
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1", tags=["panel"])


@router.get(
    "/panel",
    summary="Panel de estado de todos los servicios",
    description="Para cada servicio configurado: su salud y sus dependencias según `/health/ready`, y sus "
    "indicadores según `GET /api/v1/estadisticas` (con el token de servicio del dashboard). Incluye el "
    "estado del mail según Mailpit. Un servicio que no responde, responde con error o devuelve un formato "
    "inválido aparece como no disponible con el motivo. Las respuestas se guardan en memoria unos segundos "
    "(`DASHBOARD_CACHE_SEGUNDOS`); `refrescar=true` consulta de nuevo. Solo `admin`.",
    response_model=PanelOut,
    responses=AUTH_RESPONSES,
)
async def panel(
    request: Request,
    refrescar: bool = Query(default=False, description="Consultar de nuevo, sin usar lo guardado"),
    _: Principal = Depends(require_roles("admin")),
) -> PanelOut:
    return PanelOut.de(await request.app.state.container.armar_panel(refrescar=refrescar))
