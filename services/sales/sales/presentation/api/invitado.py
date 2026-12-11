"""`GET /api/v1/invitado/sesion`: entrega la cookie del comprador invitado a la página (design D4 de
etapa2-sales-reserva-invitado).

La página del evento reserva sobre el websocket de Reflex, que no puede escribir una cookie
`HttpOnly`. Cuando emite un token, manda al navegador a este endpoint con el token en `token` (el
registro de pedidos enmascara ese parámetro); el endpoint escribe la cookie y redirige a la reserva.
Solo la escribe si el token se emitió hace menos de 2 minutos, para acotar el uso del link si quedó
en el historial.
"""

import asyncio

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import RedirectResponse

from sales.presentation.invitado import RUTA_ENTREGA, entregar_token, ruta_de_sales

router = APIRouter(tags=["invitado"])


@router.get(
    RUTA_ENTREGA,
    status_code=status.HTTP_303_SEE_OTHER,
    summary="Entregar el token de invitado a la página",
    description="Guarda la cookie `tiketear_invitado` (`HttpOnly`, `SameSite=Lax`) con un token de invitado emitido "
    "hace menos de 2 minutos y redirige con 303 a `next` en la interfaz de sales. Con un token desconocido, vencido o "
    "más viejo, redirige sin guardar la cookie. `next` tiene que ser una ruta relativa de sales (empieza con `/` y no "
    "con `//`); si no, redirige a `/`.",
    response_class=RedirectResponse,
    responses={303: {"description": "Redirección a la interfaz de sales, con la cookie si correspondía"}},
)
async def entregar(
    request: Request,
    token: str | None = Query(default=None, max_length=256, description="Token de invitado recién emitido"),
    next: str | None = Query(default=None, max_length=2000, description="Ruta de sales a la que volver"),  # noqa: A002
) -> RedirectResponse:
    c = request.app.state.container
    response = RedirectResponse(c.settings.sales_ui_url + ruta_de_sales(next), status.HTTP_303_SEE_OTHER)
    response.headers["Cache-Control"] = "no-store"
    if token and await asyncio.to_thread(c.token_para_entregar().ejecutar, token):
        entregar_token(response, token, c.settings, header=False)
    return response
