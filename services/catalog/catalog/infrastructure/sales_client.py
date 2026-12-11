"""Notificación de publicación a sales: `PUT /api/v1/events/{evento_id}/inventory`.

Catalog es la fuente de verdad de la publicación; la notificación es *best-effort*. Si sales o
identity no responden, se registra un aviso y el evento queda publicado igual: el ciclo periódico
de sales reconcilia el inventario cuando vuelva a leer el listado público. Por eso este cliente
nunca propaga errores al handler que publica.
"""

import httpx

from ticketera_auth import ServiceAuth, ServiceTokenProvider
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("catalog.sales")


class NotificadorSales:
    def __init__(
        self,
        base_url: str,
        tokens: ServiceTokenProvider,
        *,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.tokens = tokens
        self.timeout = timeout
        self.transport = transport

    async def notificar_publicacion(self, evento_id: str) -> bool:
        """Pide a sales que sincronice el evento. Devuelve `False` si no se pudo notificar."""
        url = f"{self.base_url}/api/v1/events/{evento_id}/inventory"
        try:
            async with httpx.AsyncClient(
                auth=ServiceAuth(self.tokens),
                timeout=self.timeout,
                transport=self.transport,
            ) as cliente:
                respuesta = await cliente.put(url, headers=outgoing_headers())
        except Exception as exc:  # noqa: BLE001 - la notificación nunca invalida la publicación
            log.warning("publicacion_no_notificada", evento_id=evento_id, motivo=type(exc).__name__)
            return False
        if not respuesta.is_success:
            log.warning("publicacion_no_notificada", evento_id=evento_id, status=respuesta.status_code)
            return False
        log.info("publicacion_notificada", evento_id=evento_id, status=respuesta.status_code)
        return True
