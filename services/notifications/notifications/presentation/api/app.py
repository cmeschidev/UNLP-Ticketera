"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. El `lifespan` arranca el consumidor de eventos y el worker de entrega (que
despierta con el aviso de Redis o, si no llega, por sondeo). Con `NOTIFICATIONS_SMS_SIMULADOR` monta el
gateway SMS simulado (`/fake-sms/api`) y vacía su bandeja al arrancar.
"""

import asyncio
import contextlib
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from notifications.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from notifications.container import Container, get_container
from notifications.fake_sms import api as fake_sms_api
from notifications.presentation.api import envios, estadisticas, health, plantillas, sesion
from ticketera_logging import RequestLogMiddleware, get_logger

log = get_logger("notifications.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    container: Container = app.state.container
    stop = asyncio.Event()
    if container.settings.sms_simulador:
        with contextlib.suppress(redis.RedisError):
            await asyncio.to_thread(container.bandeja_sms.vaciar)
    corriendo = [
        asyncio.create_task(container.consumidor.run(stop)),
        asyncio.create_task(container.worker_entrega.run(stop)),
    ]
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
        return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - notifications",
        version="1.0.0",
        description="Notificaciones de tiketeAR: cola de envíos por email y SMS (a partir de eventos o de "
        "pedidos directos de otros servicios) y plantillas administrables con variables.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.include_router(estadisticas.router)
    app.include_router(envios.router)
    app.include_router(plantillas.router)
    if container.settings.sms_simulador:
        app.include_router(fake_sms_api.router)
    _error_handlers(app)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
