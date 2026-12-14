"""Caché en memoria del proceso, con una sola consulta en vuelo por clave.

Guarda el último resultado de cada consulta por `ttl` segundos (también los de no disponible). Si
varias tareas piden la misma clave mientras se consulta, todas esperan esa misma consulta: diez
admins con el panel abierto generan una sola consulta por servicio. `refrescar` descarta lo guardado,
pero se suma a una consulta que ya esté en vuelo.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any


class CacheDeConsultas:
    def __init__(self, ttl_segundos: float, reloj: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl_segundos
        self.reloj = reloj
        self._valores: dict[str, tuple[float, Any]] = {}
        self._en_vuelo: dict[str, asyncio.Task] = {}

    async def obtener(self, clave: str, producir: Callable[[], Awaitable[Any]], *, refrescar: bool = False) -> Any:
        if not refrescar and (guardado := self._valores.get(clave)) is not None:
            momento, valor = guardado
            if self.reloj() - momento < self.ttl:
                return valor
        tarea = self._en_vuelo.get(clave)
        if tarea is None:
            tarea = asyncio.ensure_future(producir())
            self._en_vuelo[clave] = tarea

            def guardar(t: asyncio.Task, clave: str = clave) -> None:
                self._en_vuelo.pop(clave, None)
                if not t.cancelled() and t.exception() is None:
                    self._valores[clave] = (self.reloj(), t.result())

            tarea.add_done_callback(guardar)
        # shield: si un pedido se cancela, la consulta sigue para los demás que la esperan.
        return await asyncio.shield(tarea)
