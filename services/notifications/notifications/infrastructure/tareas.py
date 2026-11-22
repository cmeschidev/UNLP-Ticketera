"""Tarea periódica del servicio (la entrega de notificaciones pendientes), lanzada en el `lifespan`.

Cada ciclo corre el trabajo (sincrónico) en un hilo. Un error no mata la tarea: espera con backoff
exponencial hasta `max_backoff` y vuelve a intentar.
"""

import asyncio
import contextlib
from collections.abc import Callable
from dataclasses import dataclass

from ticketera_logging import get_logger

log = get_logger("notifications.tareas")


@dataclass
class TareaPeriodica:
    nombre: str
    trabajo: Callable[[], object]
    intervalo: float
    max_backoff: float = 60.0

    async def run(self, stop: asyncio.Event) -> None:
        espera = self.intervalo
        while not stop.is_set():
            try:
                resultado = await asyncio.to_thread(self.trabajo)
                if resultado:
                    log.info("tarea_ejecutada", tarea=self.nombre, procesados=resultado)
                espera = self.intervalo
            except Exception as exc:  # noqa: BLE001 - la base o Redis caídos no tienen que matar la tarea
                espera = min(max(espera * 2, 1.0), self.max_backoff)
                log.warning("tarea_fallida", tarea=self.nombre, error_type=type(exc).__name__, reintento_en=espera)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=espera)
