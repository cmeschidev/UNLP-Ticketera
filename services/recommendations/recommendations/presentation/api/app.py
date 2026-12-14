"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. Sin tareas en segundo plano en este incremento: la purga de vistas
vencidas corre dentro de `POST /vistas` (ver `application/casos.py`).
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from recommendations.application.errores import DatosInvalidos
from recommendations.container import Container, get_container
from recommendations.domain.errores import CatalogoNoDisponible
from recommendations.presentation.api import cache_stats, health, preferencias, recomendaciones, sesion, vistas
from ticketera_logging import RequestLogMiddleware, get_logger

log = get_logger("recommendations.api")


def _error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CatalogoNoDisponible)
    async def catalogo_no_disponible(_: Request, exc: CatalogoNoDisponible) -> JSONResponse:
        log.warning("catalogo_no_disponible", detalle=str(exc))
        return JSONResponse(
            {"detail": "El catálogo de eventos no está disponible en este momento"},
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    @app.exception_handler(DatosInvalidos)
    async def datos_invalidos(_: Request, exc: DatosInvalidos) -> JSONResponse:
        """Un error por campo, con la forma de los 422 de FastAPI (`loc` empieza con `body`)."""
        detail = [
            {
                "loc": ["body", *(e.campo.split(".") if e.campo != "body" else [])],
                "msg": e.mensaje,
                "type": "value_error",
            }
            for e in exc.errores
        ]
        return JSONResponse({"detail": detail}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - recommendations",
        version="0.1.0",
        description="Recomendaciones de tiketeAR: preferencias de usuario (zona y tipos) y registro "
        "de visualizaciones de eventos. El motor de recomendación llega en incrementos siguientes.",
        lifespan=None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.include_router(preferencias.router)
    app.include_router(vistas.router)
    app.include_router(recomendaciones.router)
    app.include_router(cache_stats.router)
    _error_handlers(app)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
