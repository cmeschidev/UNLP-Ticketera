"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from ticketera_logging import RequestLogMiddleware, get_logger

from payments.application import casos as uc
from payments.application.errores import (
    Conflicto,
    DatosInvalidos,
    MedioNoDisponible,
    NoEncontrado,
    NotificacionRechazada,
    SinPermiso,
)
from payments.container import Container, get_container
from payments.infrastructure.tareas import TareaPeriodica
from payments.fake_gateways import api as fake_gateways_api
from payments.presentation.api import health, pagos, sesion, simulador

log = get_logger("payments.api")


def tareas(container: Container) -> list[TareaPeriodica]:
    s = container.settings
    return [
        TareaPeriodica("relay_outbox", container.relay.publicar_pendientes, 1.0, max_backoff=30.0),
        TareaPeriodica("vencimiento", container.caso(uc.VencerIntentos), s.intervalo_vencimiento_segundos),
        TareaPeriodica("conciliacion", container.caso(uc.ConciliarCobros), s.intervalo_conciliacion_segundos),
        TareaPeriodica("liberacion", container.caso(uc.LiberarFondos), s.intervalo_liberacion_segundos),
    ]


@asynccontextmanager
async def lifespan(app: FastAPI):
    container: Container = app.state.container
    await asyncio.to_thread(container.fallas.inicializar, container.settings.fallas_iniciales)
    stop = asyncio.Event()
    corriendo = [asyncio.create_task(t.run(stop)) for t in tareas(container)]
    log.info("payments_iniciado", simulador=container.settings.simulador)
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(*corriendo, return_exceptions=True)


def _error_handlers(app: FastAPI) -> None:
    def handler(codigo: int, headers: dict[str, str] | None = None):
        async def responder(_: Request, exc: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, codigo, headers=headers)

        return responder

    app.add_exception_handler(NoEncontrado, handler(status.HTTP_404_NOT_FOUND))
    app.add_exception_handler(Conflicto, handler(status.HTTP_409_CONFLICT))
    app.add_exception_handler(SinPermiso, handler(status.HTTP_403_FORBIDDEN))
    app.add_exception_handler(MedioNoDisponible, handler(status.HTTP_503_SERVICE_UNAVAILABLE))
    app.add_exception_handler(NotificacionRechazada, handler(status.HTTP_401_UNAUTHORIZED))

    @app.exception_handler(DatosInvalidos)
    async def datos_invalidos(_: Request, exc: DatosInvalidos) -> JSONResponse:
        detail = [{"loc": ["body", campo], "msg": msg, "type": "value_error"} for campo, msg in exc.errores.items()]
        return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - payments",
        version="1.0.0",
        description="Pagos de tiketeAR: cobros y devoluciones.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.include_router(fake_gateways_api.router)
    for router in pagos.ROUTERS:
        app.include_router(router)
    if container.settings.simulador:  # sin la variable, las rutas no existen
        app.include_router(simulador.router)
    _error_handlers(app)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
