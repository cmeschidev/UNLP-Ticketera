"""Registro de visualizaciones: `POST /api/v1/vistas`.

La identidad sale siempre del token. La deduplicación es por (usuario, evento, minuto):
miradas repetidas dentro del mismo minuto devuelven 200 con la misma vista y no crean filas.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request

from recommendations.application import casos as uc
from recommendations.presentation.api.schemas import VistaIn, VistaOut
from ticketera_auth import AUTH_RESPONSES, Principal, current_user
from ticketera_logging import get_logger

log = get_logger("recommendations.api.vistas")

router = APIRouter(prefix="/api/v1", tags=["vistas"])


@router.post(
    "/vistas",
    summary="Registrar una visualización de un evento",
    description="Registra que el usuario del token miró el evento. Repetir dentro del mismo "
    "minuto no duplica el registro (deduplicación por usuario, evento y minuto).",
    response_model=VistaOut,
    responses={**AUTH_RESPONSES, 422: {"description": "Datos inválidos (por campo, en `detail[].loc`)"}},
)
async def registrar_vista(
    datos: VistaIn,
    request: Request,
    principal: Principal = Depends(current_user),
) -> VistaOut:
    c = request.app.state.container
    vista = await asyncio.to_thread(c.caso(uc.RegistrarVista).ejecutar, principal.user_id, datos.evento_id)
    log.info("vista_registrada", usuario_id=principal.user_id, evento_id=vista.evento_id)
    return VistaOut(evento_id=vista.evento_id, vista_en=vista.vista_en)
