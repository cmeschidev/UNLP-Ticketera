"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. El `lifespan` siembra el evento demo (`SALES_DEMO_SEED`) y lanza la
tarea de vencimiento de reservas.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ticketera_logging import RequestLogMiddleware, get_logger

from sales.application.inventario import SembrarEventoDemo
from sales.container import Container, get_container
from sales.infrastructure.tareas import TareaPeriodica
from sales.presentation.api import health, inventario, reservas, sesion

log = get_logger("sales.api")


def sembrar_demo(container: Container) -> bool | None:
    """Crea el evento demo si `SALES_DEMO_SEED` está activado. Devuelve None si está desactivado.

    Un error (por ejemplo, la base caída) se registra y no impide arrancar: el seed es idempotente
    y se vuelve a intentar en el próximo arranque."""
    if not container.settings.demo_seed:
        log.info("evento_demo_desactivado")
        return None
    try:
        return SembrarEventoDemo(container.uow, container.settings.demo_owner_id).ejecutar()
    except Exception as exc:  # noqa: BLE001
        log.error("evento_demo_fallo", error_type=type(exc).__name__)
        return False


def tareas(container: Container) -> list[TareaPeriodica]:
    return [
        TareaPeriodica(
            "vencimiento_reservas",
            container.vencer_reservas().ejecutar,
            float(container.settings.reserva_job_intervalo_segundos),
        )
    ]


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = app.state.container
    await asyncio.to_thread(sembrar_demo, container)
    stop = asyncio.Event()
    corriendo = [asyncio.create_task(t.run(stop)) for t in tareas(container)]
    log.info("sales_iniciado")
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(*corriendo, return_exceptions=True)


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - sales",
        version="1.0.0",
        description="Ventas de tiketeAR: inventario y disponibilidad de entradas, reservas, compras y entradas.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(sesion.router)
    app.include_router(inventario.router)
    app.include_router(reservas.router)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
