"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. El `lifespan` arranca el consumidor de eventos y la entrega periódica.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from notifications.application import casos as uc
from notifications.application.errores import Conflicto, DatosInvalidos, EnvioNoDisponible, NoEncontrado
from notifications.container import Container, get_container
from notifications.infrastructure.tareas import TareaPeriodica
from notifications.presentation.api import envios, health, sesion
from ticketera_logging import RequestLogMiddleware, get_logger

log = get_logger("notifications.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    container: Container = app.state.container
    stop = asyncio.Event()
    entrega = TareaPeriodica(
        "entrega",
        container.caso(uc.EntregarPendientes),
        container.settings.intervalo_entrega_segundos,
        max_backoff=60.0,
    )
    corriendo = [asyncio.create_task(container.consumidor.run(stop)), asyncio.create_task(entrega.run(stop))]
    log.info("notifications_iniciado", streams=container.consumidor.streams)
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(*corriendo, return_exceptions=True)


def _error_handlers(app: FastAPI) -> None:
    def handler(codigo: int):
        async def responder(_: Request, exc: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, codigo)

        return responder

    app.add_exception_handler(NoEncontrado, handler(status.HTTP_404_NOT_FOUND))
    app.add_exception_handler(Conflicto, handler(status.HTTP_409_CONFLICT))
    app.add_exception_handler(EnvioNoDisponible, handler(status.HTTP_503_SERVICE_UNAVAILABLE))

    @app.exception_handler(DatosInvalidos)
    async def datos_invalidos(_: Request, exc: DatosInvalidos) -> JSONResponse:
        detail = [{"loc": ["body"], "msg": str(exc), "type": "value_error"}]
        return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - notifications",
        version="1.0.0",
        description="Notificaciones de tiketeAR: avisos por email a partir de eventos y envíos directos.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.include_router(envios.router)
    _error_handlers(app)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
