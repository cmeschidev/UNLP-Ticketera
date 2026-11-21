"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from ticketera_logging import RequestLogMiddleware, get_logger

from sales.container import Container, get_container
from sales.presentation.api import health, sesion

log = get_logger("sales.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("sales_iniciado")
    yield


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="Ticketera - sales",
        version="1.0.0",
        description="Ventas de la Ticketera: reservas, compras y entradas.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
