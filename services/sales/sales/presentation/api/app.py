"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con el JWKS de identity) registran cada request en
la bitácora de solicitudes. El `lifespan` lanza las tareas de sincronización con el listado de
catalog, de vencimiento de reservas, de consulta de pagos y de envío de las confirmaciones de compra.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from sales.container import Container, get_container
from sales.infrastructure.tareas import TareaPeriodica
from sales.presentation.api import (
    cache,
    comprador,
    compras,
    health,
    interno,
    inventario,
    invitado,
    reservas,
    sesion,
)
from ticketera_logging import RequestLogMiddleware, get_logger

log = get_logger("sales.api")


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


def envio_de_confirmaciones(container: Container):
    """Trabajo asíncrono de la tarea `confirmaciones` (design D3 de etapa2-sales-compra-confirmada):
    reclama los envíos en un hilo; sin envíos no pide el token de servicio. Con envíos, arma el
    adaptador de notifications en el event loop y envía en un hilo."""
    caso = container.enviar_confirmaciones()

    async def trabajo() -> int:
        envios = await asyncio.to_thread(caso.reclamar)
        if not envios:
            return 0
        notificador = await container.notificador()
        return await asyncio.to_thread(caso.enviar, envios, notificador)

    return trabajo


def sincronizacion_catalogo(container: Container):
    """Trabajo asíncrono de la tarea de sincronización: pide el token de servicio en el event
    loop (para la consulta individual) y corre el ciclo desde el listado en un hilo."""

    async def trabajo() -> int:
        caso = await container.sincronizar_catalogo()
        return await asyncio.to_thread(caso.ejecutar)

    return trabajo


def tareas(container: Container) -> list[TareaPeriodica]:
    """La sincronización con catalog corre primero al arrancar y después cada
    `CATALOG_SYNC_INTERVALO_SEGUNDOS`; si catalog no responde, reintenta con backoff."""
    return [
        TareaPeriodica(
            "sincronizacion_catalog",
            sincronizacion_catalogo(container),
            float(container.settings.catalog_sync_intervalo_segundos),
        ),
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
        TareaPeriodica(
            "confirmaciones",
            envio_de_confirmaciones(container),
            float(container.settings.confirmaciones_intervalo_segundos),
        ),
    ]


def avisar_verificacion_apagada(settings) -> None:
    """Con la verificación del email apagada (solo fuera de producción), el arranque lo deja en el log
    (design D6 de etapa2-sales-checkout-invitado)."""
    if not settings.verificacion_email:
        log.warning("verificacion_email_desactivada", entorno=settings.entorno)


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = app.state.container
    stop = asyncio.Event()
    corriendo = [asyncio.create_task(t.run(stop)) for t in tareas(container)]
    log.info("sales_iniciado")
    avisar_verificacion_apagada(container.settings)
    _ = container.cache_inventario  # la arma al arrancar: apagada, loguea `cache_deshabilitada`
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
    app.include_router(invitado.router)
    app.include_router(comprador.router)
    app.include_router(compras.router)
    app.include_router(interno.router)
    app.include_router(cache.router)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    return app
