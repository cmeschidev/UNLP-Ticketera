"""App FastAPI del servicio, montada dentro de la app Reflex con `api_transformer`.

`RequestLogMiddleware` + `JwtAuthenticator` (con la clave propia) registran cada request en la
bitácora. El `lifespan` asegura el admin inicial y los datos demo y lanza el relay del outbox.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from ticketera_logging import RequestLogMiddleware, get_logger

from identity.application.errors import Conflicto, DatosInvalidos, LimiteExcedido, NoEncontrado
from identity.application.errors import CredencialesInvalidas
from identity.container import Container, get_container
from identity.presentation.api import auth, health, oauth, users

log = get_logger("identity.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    container: Container = app.state.container
    await asyncio.to_thread(container.bootstrap)
    stop = asyncio.Event()
    relay = asyncio.create_task(container.relay.run(stop))
    log.info("identity_iniciado")
    try:
        yield
    finally:
        stop.set()
        await relay


def _error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NoEncontrado)
    async def no_encontrado(_: Request, exc: NoEncontrado):
        return JSONResponse({"detail": str(exc)}, status.HTTP_404_NOT_FOUND)

    @app.exception_handler(Conflicto)
    async def conflicto(_: Request, exc: Conflicto):
        return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(DatosInvalidos)
    async def datos_invalidos(_: Request, exc: DatosInvalidos):
        detail = [{"loc": ["body", campo], "msg": msg, "type": "value_error"} for campo, msg in exc.errores.items()]
        return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(CredencialesInvalidas)
    async def credenciales(_: Request, exc: CredencialesInvalidas):
        return JSONResponse({"detail": CredencialesInvalidas.MENSAJE}, status.HTTP_401_UNAUTHORIZED)

    @app.exception_handler(LimiteExcedido)
    async def limite(_: Request, exc: LimiteExcedido):
        return JSONResponse(
            {"detail": "Demasiados intentos de login"},
            status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(exc.retry_after)},
        )


def create_app(container: Container | None = None, *, run_lifespan: bool = True) -> FastAPI:
    container = container or get_container()
    app = FastAPI(
        title="tiketeAR - identity",
        version="1.0.0",
        description="Usuarios, sesiones y roles de tiketeAR. Emite los JWT que validan los demás servicios.",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.container = container
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(oauth.router)
    _error_handlers(app)
    app.add_middleware(RequestLogMiddleware, authenticator=container.authenticator())
    # Va por fuera de la bitácora: le saca el `Authorization: Basic` al endpoint de token.
    app.add_middleware(oauth.BasicCredentialsMiddleware)
    return app
