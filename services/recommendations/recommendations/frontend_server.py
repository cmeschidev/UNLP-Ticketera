"""Servidor de la interfaz en producción (:3006): sirve el frontend ya compilado.

Mismo patrón que notifications: el frontend se compila en el build (`reflex export`) y este
módulo lo sirve mientras la API corre con `reflex run --env prod --backend-only` en :8006.
"""

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route


def create_app() -> Starlette:
    from reflex.utils.exec import get_frontend_mount

    async def ping(_):
        return PlainTextResponse("ok")

    return Starlette(routes=[Route("/_frontend_health", ping), get_frontend_mount()])
