"""`GET /api/v1/sesion`: el usuario del access token, validado con la clave pública de identity."""

from fastapi import APIRouter, Depends

from recommendations.presentation.api.schemas import ErrorOut, SesionOut
from ticketera_auth import AUTH_RESPONSES, Principal, current_user

router = APIRouter(prefix="/api/v1", tags=["sesion"])


@router.get(
    "/sesion",
    summary="Usuario autenticado",
    description="Devuelve el id y los roles del access token. Sirve para comprobar que el servicio "
    "valida los tokens de identity.",
    response_model=SesionOut,
    responses={
        **AUTH_RESPONSES,
        503: {"model": ErrorOut, "description": "No se pudieron obtener las claves de identity"},
    },
)
async def sesion(principal: Principal = Depends(current_user)) -> SesionOut:
    return SesionOut(user_id=principal.user_id, roles=sorted(principal.roles))
