"""`GET /api/v1/events`: listado público de eventos publicados del catálogo, con búsqueda opcional."""

from datetime import date

from fastapi import APIRouter, Query, Request

from catalog.application.use_cases import TEXTO_BUSQUEDA_MAX, ListarEventos
from catalog.presentation.api.schemas import ErrorConCampoOut, ErrorOut, PaginaEventos

router = APIRouter(prefix="/api/v1", tags=["events"])

RESPUESTAS = {
    422: {
        "model": ErrorConCampoOut,
        "description": "Parámetros de paginación o de búsqueda inválidos (por ejemplo, `desde` posterior a `hasta`)",
    },
    503: {"model": ErrorOut, "description": "Catálogo no disponible"},
    500: {"model": ErrorOut, "description": "Error interno"},
}


@router.get(
    "/events",
    summary="Listar eventos publicados",
    description=(
        "Devuelve una página de eventos publicados del catálogo, ordenada por fecha e id. Sin filtros "
        "incluye todos los publicados; `q`, `desde` y `hasta` acotan la búsqueda y se combinan entre sí."
    ),
    response_model=PaginaEventos,
    responses=RESPUESTAS,
)
def listar_eventos(
    request: Request,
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
) -> PaginaEventos:
    contenedor = request.app.state.container
    resultado = ListarEventos(contenedor.repositorio_eventos)(page=page, size=size, texto=q, desde=desde, hasta=hasta)
    return PaginaEventos.de(resultado)
