"""7.1 de etapa1-payments-core: el bucle de las tareas periódicas."""

import asyncio

from payments.infrastructure.tareas import TareaPeriodica


async def test_la_tarea_corre_y_se_detiene():
    llamadas = []
    stop = asyncio.Event()
    tarea = TareaPeriodica("t", lambda: llamadas.append(1), intervalo=0.01)

    corriendo = asyncio.create_task(tarea.run(stop))
    await asyncio.sleep(0.1)
    stop.set()
    await asyncio.wait_for(corriendo, 1)

    assert len(llamadas) >= 3


async def test_un_error_no_mata_la_tarea_y_aplica_backoff():
    llamadas = []
    stop = asyncio.Event()

    def trabajo():
        llamadas.append(1)
        if len(llamadas) == 1:
            raise RuntimeError("base caída")

    tarea = TareaPeriodica("t", trabajo, intervalo=0.01, max_backoff=0.05)
    corriendo = asyncio.create_task(tarea.run(stop))
    await asyncio.sleep(1.3)  # tras la falla espera 1 s (backoff mínimo) y vuelve a intentar
    stop.set()
    await asyncio.wait_for(corriendo, 2)

    assert len(llamadas) >= 2
