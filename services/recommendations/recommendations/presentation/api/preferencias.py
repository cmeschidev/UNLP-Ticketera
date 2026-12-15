"""Preferencias del usuario: `GET`/`PUT /api/v1/preferencias`.

La identidad sale siempre del token (`current_user`): el cuerpo nunca trae un `usuario_id`,
así nadie puede leer ni pisar las preferencias de otro. Sin preferencias guardadas, el `GET`
devuelve los valores por defecto (zona en `null`, sin tipos).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request

from recommendations.application import casos as uc
from recommendations.application.errores import DatosInvalidos
from recommendations.domain.preferencias import DatosPreferencia, Preferencia
from recommendations.presentation.api.schemas import PreferenciaIn, PreferenciaOut
from ticketera_auth import AUTH_RESPONSES, Principal, current_user
from ticketera_logging import get_logger

log = get_logger("recommendations.api.preferencias")

router = APIRouter(prefix="/api/v1", tags=["preferencias"])


def _salida(p: Preferencia) -> PreferenciaOut:
    return PreferenciaOut(usuario_id=p.usuario_id, provincia=p.provincia, ciudad=p.ciudad, tipos=list(p.tipos))


@router.get(
    "/preferencias",
    summary="Preferencias del usuario autenticado",
    description="Provincia, ciudad y tipos de evento del usuario del token; si nunca guardó, "
    "zona en `null` y lista de tipos vacía.",
    response_model=PreferenciaOut,
    responses=AUTH_RESPONSES,
)
async def obtener_preferencias(
    request: Request,
    principal: Principal = Depends(current_user),
) -> PreferenciaOut:
    c = request.app.state.container
    preferencia = await asyncio.to_thread(c.caso(uc.ObtenerPreferencias).ejecutar, principal.user_id)
    return _salida(preferencia)


@router.put(
    "/preferencias",
    summary="Guardar las preferencias del usuario autenticado",
    description="Reemplaza provincia, ciudad y tipos del usuario del token (upsert). Los tipos "
    "deben ser de la lista vigente de catalog; la zona vacía o en `null` la quita.",
    response_model=PreferenciaOut,
    responses={**AUTH_RESPONSES, 422: {"description": "Datos inválidos (por campo, en `detail[].loc`)"}},
)
async def guardar_preferencias(
    datos: PreferenciaIn,
    request: Request,
    principal: Principal = Depends(current_user),
) -> PreferenciaOut:
    c = request.app.state.container
    entrada = DatosPreferencia(
        provincia=datos.provincia,
        ciudad=datos.ciudad,
        tipos=[t.value for t in datos.tipos],
    )
    try:
        guardada = await asyncio.to_thread(c.caso(uc.GuardarPreferencias).ejecutar, principal.user_id, entrada)
    except DatosInvalidos:
        raise
    log.info("preferencias_guardadas", usuario_id=principal.user_id, tipos=len(guardada.tipos))
    return _salida(guardada)
