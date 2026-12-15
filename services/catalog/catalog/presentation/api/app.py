"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. Los handlers de error devuelven mensajes genéricos.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from catalog.application.errors import CatalogoNoDisponible, FiltroInvalido, SinPermiso
from catalog.container import Container, get_container
from catalog.domain.errors import DatoInvalido, EventoNoEncontrado, EventoYaPublicado, PublicacionInvalida
from catalog.presentation.api import cache_stats, events, health, owner_events, sesion
from catalog.presentation.api.schemas import ErrorConCampoOut, ErrorOut
from ticketera_logging import REQUEST_ID_HEADER, RequestLogMiddleware, get_logger, outgoing_headers
from ticketera_logging.context import is_valid_request_id, new_request_id

log = get_logger("catalog.api")

DETALLE_ERROR_INTERNO = "Error interno"


def _request_id(request: Request) -> str:
    """Reutiliza el id del middleware; si no hay, toma el header válido o genera uno."""
    propuesto = outgoing_headers().get(REQUEST_ID_HEADER)
    if propuesto:
        return propuesto
    cabecera = request.headers.get(REQUEST_ID_HEADER)
    if is_valid_request_id(cabecera):
        return cabecera
    return new_request_id()


def _respuesta_error(
    request: Request,
    *,
    detalle: str,
    codigo: int,
    evento: str,
    tipo_error: str,
    campo: str | None = None,
) -> JSONResponse:
    identificador = _request_id(request)
    log.error(
        evento,
        error_type=tipo_error,
        status_code=codigo,
        request_id=identificador,
    )
    cuerpo = (
        ErrorConCampoOut(detail=detalle, campo=campo).model_dump()
        if campo is not None
        else ErrorOut(detail=detalle).model_dump()
    )
    return JSONResponse(
        cuerpo,
        status_code=codigo,
        headers={REQUEST_ID_HEADER: identificador},
    )


def _error_handlers(app: FastAPI) -> None:
    @app.exception_handler(SinPermiso)
    async def sin_permiso(request: Request, exc: SinPermiso) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=SinPermiso.MENSAJE,
            codigo=status.HTTP_403_FORBIDDEN,
            evento="sin_permiso",
            tipo_error=type(exc).__name__,
        )

    @app.exception_handler(EventoNoEncontrado)
    async def evento_no_encontrado(request: Request, exc: EventoNoEncontrado) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=EventoNoEncontrado.MENSAJE,
            codigo=status.HTTP_404_NOT_FOUND,
            evento="evento_no_encontrado",
            tipo_error=type(exc).__name__,
        )

    @app.exception_handler(EventoYaPublicado)
    async def evento_ya_publicado(request: Request, exc: EventoYaPublicado) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=EventoYaPublicado.MENSAJE,
            codigo=status.HTTP_409_CONFLICT,
            evento="evento_ya_publicado",
            tipo_error=type(exc).__name__,
            campo="publicado",
        )

    @app.exception_handler(PublicacionInvalida)
    async def publicacion_invalida(request: Request, exc: PublicacionInvalida) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=exc.mensaje,
            codigo=status.HTTP_409_CONFLICT,
            evento="publicacion_invalida",
            tipo_error=type(exc).__name__,
            campo=exc.campo,
        )

    @app.exception_handler(DatoInvalido)
    async def dato_invalido(request: Request, exc: DatoInvalido) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=exc.mensaje,
            codigo=status.HTTP_422_UNPROCESSABLE_ENTITY,
            evento="dato_invalido",
            tipo_error=type(exc).__name__,
            campo=exc.campo,
        )

    @app.exception_handler(FiltroInvalido)
    async def filtro_invalido(request: Request, exc: FiltroInvalido) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=exc.mensaje,
            codigo=status.HTTP_422_UNPROCESSABLE_ENTITY,
            evento="filtro_invalido",
            tipo_error=type(exc).__name__,
            campo=exc.campo,
        )

    @app.exception_handler(CatalogoNoDisponible)
    async def catalogo_no_disponible(request: Request, exc: CatalogoNoDisponible) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=CatalogoNoDisponible.MENSAJE,
            codigo=status.HTTP_503_SERVICE_UNAVAILABLE,
            evento="catalogo_no_disponible",
            tipo_error=type(exc).__name__,
        )

    @app.exception_handler(Exception)
    async def error_inesperado(request: Request, exc: Exception) -> JSONResponse:
        return _respuesta_error(
            request,
            detalle=DETALLE_ERROR_INTERNO,
            codigo=status.HTTP_500_INTERNAL_SERVER_ERROR,
            evento="error_inesperado",
            tipo_error=type(exc).__name__,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("catalog_iniciado")
    app.state.container.cache_listado  # noqa: B018 - avisa al arrancar si la caché está apagada
    yield


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - catalog",
        version="1.0.0",
        description="Catálogo de eventos de tiketeAR: eventos, lugares, sectores y precios.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.include_router(events.router)
    app.include_router(owner_events.router)
    app.include_router(cache_stats.router)
    _error_handlers(app)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
