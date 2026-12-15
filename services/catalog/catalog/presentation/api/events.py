"""`GET /api/v1/events`: listado público de eventos publicados del catálogo, con búsqueda opcional.

`GET /api/v1/events/{evento_id}`: consulta entre servicios de un evento publicado (contrato
`catalog/event-contract`), con token de servicio `catalog:reader` o usuario `admin`, incluida la
configuración comercial mínima para sincronizar el inventario sin recorrer el listado.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response

from catalog.application.use_cases import TEXTO_BUSQUEDA_MAX, ListarEventos, ObtenerEventoPublicado
from catalog.domain.evento import CIUDAD_MAX, PROVINCIA_MAX, TipoEvento
from catalog.presentation.api.schemas import ErrorConCampoOut, ErrorOut, EventoPublicadoOut, PaginaEventos
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1", tags=["events"])

# ADR-0003: el listado cambia solo al publicar; un cliente puede reusar su copia 10 s.
CACHE_CONTROL_LISTADO = "public, max-age=10"

RESPUESTAS = {
    422: {
        "model": ErrorConCampoOut,
        "description": "Parámetros de paginación o de búsqueda inválidos (por ejemplo, `desde` posterior a `hasta`)",
    },
    503: {"model": ErrorOut, "description": "Catálogo no disponible"},
    500: {"model": ErrorOut, "description": "Error interno"},
}

RESPUESTAS_DETALLE = {
    **AUTH_RESPONSES,
    404: {"model": ErrorOut, "description": "Evento inexistente o en borrador"},
    503: {"model": ErrorOut, "description": "Catálogo no disponible"},
    500: {"model": ErrorOut, "description": "Error interno"},
}


@router.get(
    "/events",
    summary="Listar eventos publicados",
    description=(
        "Devuelve una página de eventos publicados del catálogo, ordenada por fecha e id. Sin filtros "
        "incluye todos los publicados; `q`, `desde`, `hasta`, `provincia`, `ciudad` y `tipo` acotan "
        "la búsqueda y se combinan entre sí."
    ),
    response_model=PaginaEventos,
    responses=RESPUESTAS,
)
def listar_eventos(
    request: Request,
    response: Response,
    page: int = Query(default=1, ge=1, description="Número de página, empezando en 1"),
    size: int = Query(default=20, ge=1, le=100, description="Cantidad de eventos por página"),
    q: str | None = Query(
        default=None,
        min_length=1,
        max_length=TEXTO_BUSQUEDA_MAX,
        description="Texto que coincide, sin distinguir mayúsculas, con el nombre o el lugar del evento",
    ),
    desde: date | None = Query(default=None, description="Fecha de inicio mínima (inclusiva), AAAA-MM-DD"),
    hasta: date | None = Query(default=None, description="Fecha de inicio máxima (inclusiva), AAAA-MM-DD"),
    provincia: str | None = Query(
        default=None,
        max_length=PROVINCIA_MAX,
        description="Provincia del evento (localidad estructurada), sin distinguir mayúsculas",
    ),
    ciudad: str | None = Query(
        default=None,
        max_length=CIUDAD_MAX,
        description="Ciudad del evento (localidad estructurada), sin distinguir mayúsculas",
    ),
    tipo: TipoEvento | None = Query(default=None, description="Tipo de evento, uno de los seis vigentes"),
) -> PaginaEventos:
    contenedor = request.app.state.container
    resultado = ListarEventos(contenedor.repositorio_eventos, contenedor.cache_listado)(
        page=page,
        size=size,
        texto=q,
        desde=desde,
        hasta=hasta,
        provincia=provincia,
        ciudad=ciudad,
        tipo=tipo.value if tipo is not None else None,
    )
    response.headers["Cache-Control"] = CACHE_CONTROL_LISTADO
    return PaginaEventos.de(resultado)


@router.get(
    "/events/{evento_id}",
    summary="Consultar un evento publicado por id",
    description=(
        "Devuelve los datos actuales de un evento publicado para otros servicios, con `inicio` y `fin` "
        "en UTC (`fin` es null si el evento no tiene fecha de fin), la apertura de venta, los sectores "
        "para sincronizar el inventario sin recorrer el listado, el lugar y las rutas de imagen. Exige un "
        "token de servicio con el rol `catalog:reader` o un usuario `admin`. Un evento inexistente o en "
        "borrador responde 404."
    ),
    response_model=EventoPublicadoOut,
    responses=RESPUESTAS_DETALLE,
)
def consultar_evento(
    evento_id: str,
    request: Request,
    principal: Principal = Depends(require_roles("admin", "catalog:reader", servicios=True)),
) -> EventoPublicadoOut:
    contenedor = request.app.state.container
    evento = ObtenerEventoPublicado(contenedor.repositorio_eventos)(evento_id)
    return EventoPublicadoOut.de(evento)
