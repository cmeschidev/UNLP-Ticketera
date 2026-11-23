"""`GET /api/v1/events`: listado público de eventos publicados del catálogo."""

from fastapi import APIRouter, Query, Request

from catalog.application.use_cases import ListarEventos
from catalog.presentation.api.schemas import ErrorOut, PaginaEventos

router = APIRouter(prefix="/api/v1", tags=["events"])

RESPUESTAS = {
    422: {"description": "Parámetros de paginación inválidos"},
    503: {"model": ErrorOut, "description": "Catálogo no disponible"},
    500: {"model": ErrorOut, "description": "Error interno"},
}


@router.get(
    "/events",
    summary="Listar eventos publicados",
    description="Devuelve una página de eventos publicados del catálogo, ordenada por fecha e id.",
    response_model=PaginaEventos,
    responses=RESPUESTAS,
)
def listar_eventos(
    request: Request,
    page: int = Query(default=1, ge=1, description="Número de página, empezando en 1"),
    size: int = Query(default=20, ge=1, le=100, description="Cantidad de eventos por página"),
) -> PaginaEventos:
    contenedor = request.app.state.container
    resultado = ListarEventos(contenedor.repositorio_eventos)(page=page, size=size)
    return PaginaEventos.de(resultado)
