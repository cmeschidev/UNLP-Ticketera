"""App FastAPI del dashboard, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en la
bitácora de solicitudes.
"""

from fastapi import FastAPI

from dashboard.container import Container, get_container
from dashboard.presentation.api import health, panel
from ticketera_logging import RequestLogMiddleware


def create_app(container: Container | None = None) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - dashboard",
        version="1.0.0",
        description="Dashboard de estado de tiketeAR: salud, dependencias y estadísticas de cada servicio, "
        "consultadas por HTTP con un formato común. Solo para administradores.",
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(panel.router)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
