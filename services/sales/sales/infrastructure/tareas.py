"""Tareas periódicas del servicio, lanzadas en el `lifespan` de la API (mismo patrón que payments).

| Tarea | Intervalo | Trabajo |
|---|---|---|
| vencimiento de reservas | `RESERVA_JOB_INTERVALO_SEGUNDOS` (60) | vence las `PENDIENTE` vencidas y libera su inventario |

Cada ciclo corre el trabajo (sincrónico) en un hilo. Un error (la base o Redis caídos) no mata la
tarea: espera con backoff exponencial hasta `max_backoff` y vuelve a intentar. Con varias réplicas,
cada reserva se procesa una sola vez porque el caso de uso la bloquea y vuelve a mirar su estado.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from ticketera_logging import get_logger

log = get_logger("sales.tareas")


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
            except Exception as exc:  # noqa: BLE001  (una falla no tiene que matar la tarea)
                espera = min(max(espera * 2, 1.0), self.max_backoff)
                log.warning("tarea_fallida", tarea=self.nombre, error_type=type(exc).__name__, reintento_en=espera)
            try:
                await asyncio.wait_for(stop.wait(), timeout=espera)
            except TimeoutError:
                pass
