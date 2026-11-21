"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from ticketera_logging import RequestLogMiddleware, get_logger

from payments.container import Container, get_container
from payments.presentation.api import health, sesion

log = get_logger("payments.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("payments_iniciado")
    yield


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="Ticketera - payments",
        version="1.0.0",
        description="Pagos de la Ticketera: cobros y devoluciones.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
