"""Cliente de los contratos internos de sales (historial y vendidos por evento).

Todo fallo (red, token, 5xx o respuesta fuera de contrato) se traduce a `VentasNoDisponibles`:
el motor degrada sin esas señales y avisa `sales_no_disponible` en la respuesta (ver README).
"""

from __future__ import annotations

from datetime import datetime

import httpx

from recommendations.domain.errores import VentasNoDisponibles
from recommendations.domain.eventos import CompraHistorial
from ticketera_auth import ServiceAuth, ServiceTokenProvider
from ticketera_logging import outgoing_headers


class VentasHttp:
    def __init__(
        self,
        base_url: str,
        tokens: ServiceTokenProvider,
        *,
        timeout_seconds: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.timeout = timeout_seconds
        self._transport = transport
        self._auth = ServiceAuth(tokens)

    async def _get(self, path: str) -> dict:
        try:
            async with httpx.AsyncClient(auth=self._auth, timeout=self.timeout, transport=self._transport) as client:
                response = await client.get(self.base + path, headers=outgoing_headers())
        except httpx.HTTPError as exc:
            raise VentasNoDisponibles(f"sales no respondió: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise VentasNoDisponibles(f"sales respondió HTTP {response.status_code}")
        try:
            datos = response.json()
            if not isinstance(datos, dict):
                raise TypeError("respuesta no es un objeto")
            return datos
        except ValueError as exc:
            raise VentasNoDisponibles("respuesta de sales fuera de contrato") from exc

    async def historial(self, usuario_id: str) -> list[CompraHistorial]:
        datos = await self._get(f"/api/v1/usuarios/{usuario_id}/historial")
        try:
            return [
                CompraHistorial(
                    evento_id=str(c["evento_id"]),
                    tickets=int(c["tickets"]),
                    ultima_compra=datetime.fromisoformat(str(c["ultima_compra"]).replace("Z", "+00:00")),
                )
                for c in datos["compras"]
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise VentasNoDisponibles("historial de sales fuera de contrato") from exc

    async def vendidos_por_evento(self) -> dict[str, int]:
        datos = await self._get("/api/v1/estadisticas/eventos")
        try:
            return {str(e["evento_id"]): int(e["vendidos"]) for e in datos["eventos"]}
        except (KeyError, TypeError, ValueError) as exc:
            raise VentasNoDisponibles("estadísticas de sales fuera de contrato") from exc
