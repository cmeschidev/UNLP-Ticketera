"""Envío de webhooks firmados desde los gateways simulados a `POST /api/v1/webhooks/<gateway>`.

Como un gateway real, reintenta con backoff si payments no responde 2xx (hasta 5 intentos). Si
el gateway está configurado para perder webhooks, no manda nada.
"""

import asyncio
from collections.abc import Awaitable, Callable

import httpx

from payments.fake_gateways.fallas import FallasStore
from payments.fake_gateways.protocolo import armar_webhook
from ticketera_logging import get_logger

log = get_logger("payments.fake_gateways")

INTENTOS = 5
_pendientes: set[asyncio.Task] = set()  # referencias fuertes a los envíos en curso


class EnviadorDeWebhooks:
    def __init__(
        self,
        base_url: str,
        secretos: dict[str, str],
        fallas: FallasStore,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        espera_inicial: float = 0.5,
        sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        self.base_url = base_url
        self.secretos = secretos
        self.fallas = fallas
        self.transport = transport
        self.espera_inicial = espera_inicial
        self.sleep = sleep

    async def enviar(self, gateway: str, referencia: str, estado: str) -> bool:
        """Manda el webhook con reintentos. Devuelve si payments lo aceptó."""
        if (await asyncio.to_thread(self.fallas.obtener, gateway)).perder_webhooks:
            log.info("webhook_perdido_a_proposito", gateway=gateway, referencia=referencia)
            return False
        url = f"{self.base_url}/api/v1/webhooks/{gateway}"
        espera = self.espera_inicial
        async with httpx.AsyncClient(timeout=5, transport=self.transport) as client:
            for intento in range(1, INTENTOS + 1):
                cuerpo, headers = armar_webhook(gateway, referencia, estado, self.secretos[gateway])
                try:
                    response = await client.post(url, content=cuerpo, headers=headers)
                    if response.is_success:
                        log.info("webhook_entregado", gateway=gateway, referencia=referencia, intento=intento)
                        return True
                    log.warning(
                        "webhook_rechazado",
                        gateway=gateway,
                        referencia=referencia,
                        status_code=response.status_code,
                        intento=intento,
                    )
                except httpx.HTTPError as exc:
                    log.warning(
                        "webhook_no_entregado",
                        gateway=gateway,
                        referencia=referencia,
                        error_type=type(exc).__name__,
                        intento=intento,
                    )
                if intento < INTENTOS:
                    await self.sleep(espera)
                    espera *= 2
        return False

    def enviar_en_segundo_plano(self, gateway: str, referencia: str, estado: str) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(self.enviar(gateway, referencia, estado))
        _pendientes.add(task)
        task.add_done_callback(_pendientes.discard)
        return task
