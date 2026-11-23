"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. El `lifespan` siembra el evento demo (`SALES_DEMO_SEED`) y lanza las
tareas de vencimiento de reservas y de consulta de pagos.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ticketera_logging import RequestLogMiddleware, get_logger

from sales.application.inventario import SembrarEventoDemo
from sales.container import Container, get_container
from sales.infrastructure.tareas import TareaPeriodica
from sales.presentation.api import compras, health, inventario, reservas, sesion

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


def consulta_de_pagos(container: Container):
    """Trabajo asíncrono de la tarea de pagos: sin órdenes en curso no pide token ni llama a
    payments; con órdenes, pide el token de servicio en el event loop y corre el caso de uso en un
    hilo. Un error (identity, payments o la base caídos) lo maneja `TareaPeriodica` con backoff."""
    caso = container.consultar_pagos_en_curso()

    async def trabajo() -> int:
        if not await asyncio.to_thread(caso.hay_ordenes_en_curso):
            return 0
        pagos = await container.pagos()
        return await asyncio.to_thread(caso.ejecutar, pagos)

    return trabajo


def tareas(container: Container) -> list[TareaPeriodica]:
    return [
        TareaPeriodica(
            "vencimiento_reservas",
            container.vencer_reservas().ejecutar,
            float(container.settings.reserva_job_intervalo_segundos),
        ),
        TareaPeriodica(
            "consulta_pagos",
            consulta_de_pagos(container),
            float(container.settings.pagos_consulta_intervalo_segundos),
        ),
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
    app.include_router(compras.router)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
