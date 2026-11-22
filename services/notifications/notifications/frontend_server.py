"""Servidor de la interfaz en producción (:3005): sirve el frontend ya compilado.

`reflex run --env prod` corre frontend y backend en un mismo puerto y vuelve a compilar el
frontend en cada arranque. En el contenedor, el frontend se compila una vez en el build
(`reflex export --frontend-only`) y este módulo lo sirve con el mismo mount que usa Reflex
(`get_frontend_mount`), mientras la API corre con `reflex run --env prod --backend-only` en :8005.

Uso: `granian --interface asgi --factory notifications.frontend_server:create_app --port 3005`
"""

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route


def create_app() -> Starlette:
    from reflex.utils.exec import get_frontend_mount

    async def ping(_):
        return PlainTextResponse("ok")

    return Starlette(routes=[Route("/_frontend_health", ping), get_frontend_mount()])
