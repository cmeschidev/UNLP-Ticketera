"""Gestión de eventos del organizador: `/api/v1/owner/events*`.

La autorización de rol vive en `require_roles`; la propiedad y el alcance global se deciden en
los casos de uso desde el `Principal` verificado. Ningún parámetro del request elige `owner_id`.
Los tokens de servicio quedan fuera porque `require_roles` no admite `servicios=True`.
"""

import asyncio

from fastapi import APIRouter, Depends, Query, Request, status

from catalog.application.use_cases import (
    CrearEvento,
    EditarEvento,
    ListarEventosPropios,
    ObtenerEvento,
    PublicarEvento,
)
from catalog.presentation.api.schemas import (
    ErrorConCampoOut,
    ErrorOut,
    EventoGestionIn,
    EventoGestionOut,
    PaginaEventosPropios,
)
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1/owner", tags=["owner-events"])

_RESPUESTAS_BASE = {
    **AUTH_RESPONSES,
    503: {"model": ErrorOut, "description": "Catálogo no disponible"},
    500: {"model": ErrorOut, "description": "Error interno"},
}
RESPUESTAS_COLECCION = {
    **_RESPUESTAS_BASE,
    422: {"model": ErrorConCampoOut, "description": "Datos de entrada inválidos"},
}
RESPUESTAS_DETALLE = {
    **_RESPUESTAS_BASE,
    404: {"model": ErrorOut, "description": "Evento no visible para el solicitante"},
}
RESPUESTAS_EDICION = {
    **_RESPUESTAS_BASE,
    404: {"model": ErrorOut, "description": "Evento no visible para el solicitante"},
    409: {"model": ErrorConCampoOut, "description": "El evento ya está publicado"},
    422: {"model": ErrorConCampoOut, "description": "Datos de entrada inválidos"},
}
RESPUESTAS_PUBLICACION = {
    **_RESPUESTAS_BASE,
    404: {"model": ErrorOut, "description": "Evento no visible para el solicitante"},
    409: {"model": ErrorConCampoOut, "description": "El evento ya está publicado o no es válido"},
}


@router.post(
    "/events",
    summary="Crear un evento en borrador",
    description="Crea un borrador completo, con sus sectores y asientos, propiedad del organizador "
    "autenticado, en una sola transacción.",
    status_code=status.HTTP_201_CREATED,
    response_model=EventoGestionOut,
    responses=RESPUESTAS_COLECCION,
)
def crear_evento(
    request: Request,
    datos: EventoGestionIn,
    principal: Principal = Depends(require_roles("event_owner")),
) -> EventoGestionOut:
    contenedor = request.app.state.container
    evento = CrearEvento(contenedor.repositorio_eventos)(principal, datos.a_datos(), datos.a_sectores())
    return EventoGestionOut.de(evento)


@router.get(
    "/events",
    summary="Listar mis eventos",
    description="Devuelve los borradores y publicados del organizador autenticado. Un administrador "
    "sin el rol `event_owner` recibe 403: no existe listado global.",
    response_model=PaginaEventosPropios,
    responses=RESPUESTAS_COLECCION,
)
def listar_mis_eventos(
    request: Request,
    principal: Principal = Depends(require_roles("event_owner")),
    page: int = Query(default=1, ge=1, description="Número de página, empezando en 1"),
    size: int = Query(default=20, ge=1, le=100, description="Cantidad de eventos por página"),
) -> PaginaEventosPropios:
    contenedor = request.app.state.container
    resultado = ListarEventosPropios(contenedor.repositorio_eventos)(principal, page=page, size=size)
    return PaginaEventosPropios.de(resultado)


@router.get(
    "/events/{evento_id}",
    summary="Obtener el detalle de un evento",
    description="Un organizador ve solo el suyo; un administrador ve cualquier evento por id, "
    "sin cambiar su propietario.",
    response_model=EventoGestionOut,
    responses=RESPUESTAS_DETALLE,
)
def obtener_evento(
    evento_id: str,
    request: Request,
    principal: Principal = Depends(require_roles("admin", "event_owner")),
) -> EventoGestionOut:
    contenedor = request.app.state.container
    evento = ObtenerEvento(contenedor.repositorio_eventos)(principal, evento_id)
    return EventoGestionOut.de(evento)


@router.put(
    "/events/{evento_id}",
    summary="Editar un borrador",
    description="Solo edita borradores visibles para el solicitante; no modifica id, propietario "
    "ni estado. Los metadatos y los sectores se guardan en una sola transacción. Un organizador "
    "ajeno recibe 404 y un administrador que envía `sectores` recibe 403. Omitir `fecha_fin` y "
    "`hora_fin` conserva el fin guardado; enviarlos en null lo quita.",
    response_model=EventoGestionOut,
    responses=RESPUESTAS_EDICION,
)
def editar_evento(
    evento_id: str,
    datos: EventoGestionIn,
    request: Request,
    principal: Principal = Depends(require_roles("admin", "event_owner")),
) -> EventoGestionOut:
    contenedor = request.app.state.container
    evento = EditarEvento(contenedor.repositorio_eventos)(
        principal,
        evento_id,
        datos.a_datos(),
        datos.a_sectores(),
        conservar_fin=not datos.incluye_fin(),
        conservar_ciudad=not datos.incluye_ciudad(),
        conservar_provincia=not datos.incluye_provincia(),
    )
    return EventoGestionOut.de(evento)


@router.post(
    "/events/{evento_id}/publish",
    summary="Publicar un borrador",
    description="Valida y publica el borrador en una sola transacción. Un evento publicado o "
    "inválido responde 409 con el campo correspondiente.",
    response_model=EventoGestionOut,
    responses=RESPUESTAS_PUBLICACION,
)
async def publicar_evento(
    evento_id: str,
    request: Request,
    principal: Principal = Depends(require_roles("admin", "event_owner")),
) -> EventoGestionOut:
    contenedor = request.app.state.container
    caso_de_uso = PublicarEvento(
        contenedor.repositorio_eventos, reloj=contenedor.reloj_publicacion, cache=contenedor.cache_listado
    )
    evento = await asyncio.to_thread(caso_de_uso, principal, evento_id)
    await contenedor.notificador_sales.notificar_publicacion(evento.id)
    return EventoGestionOut.de(evento)
