"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from catalog.container import Container, get_container
from catalog.presentation.api import events, health, sesion
from ticketera_logging import RequestLogMiddleware, get_logger

log = get_logger("catalog.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("catalog_iniciado")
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
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
