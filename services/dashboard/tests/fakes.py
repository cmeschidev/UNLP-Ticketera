"""Servicios falsos en el transporte de httpx y un proveedor de tokens de servicio falso."""

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime

import httpx

from ticketera_auth import ServiceTokenUnavailable

AHORA = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)


def estado(servicio: str, **cambios) -> dict:
    datos = {
        "servicio": servicio,
        "version": "0.3.0",
        "salud": "ok",
        "calculado_en": AHORA.isoformat(),
        "dependencias": [{"nombre": "gateway-mp", "tipo": "gateway", "estado": "ok"}],
        "indicadores": [
            {"tipo": "numero", "clave": "eventos", "etiqueta": "Eventos vigentes", "valor": 1234, "unidad": "eventos"},
            {
                "tipo": "tabla",
                "clave": "proximos",
                "etiqueta": "Próximos",
                "columnas": ["evento", "capacidad"],
                "filas": [["Recital", 500]],
            },
        ],
    }
    datos.update(cambios)
    return datos


class TokensFalsos:
    """Imita a `ServiceTokenProvider`: guarda el token hasta que se invalida, serializa los pedidos con
    un lock, tarda `demora` segundos en emitir uno nuevo, o falla como identity caída."""

    def __init__(self, caido: bool = False, demora: float = 0.0) -> None:
        self.caido = caido
        self.demora = demora
        self.emitidos = 0
        self.invalidados: list[str] = []
        self._vigente: str | None = None
        self._lock = asyncio.Lock()

    async def get_token(self) -> str:
        if self._vigente:
            return self._vigente
        async with self._lock:
            if self._vigente:
                return self._vigente
            if self.demora:
                await asyncio.sleep(self.demora)
            if self.caido:
                raise ServiceTokenUnavailable("identity no responde")
            self.emitidos += 1
            self._vigente = f"t-{self.emitidos}"
            return self._vigente

    def invalidate(self, token: str) -> None:
        self.invalidados.append(token)
        if self._vigente == token:
            self._vigente = None


class Servicios:
    """Responde por host: `salud[host]` y `estadisticas[host]` son (status, cuerpo) o una excepción o
    un número de segundos de demora (`demora[host]`). Cuenta las consultas por (host, ruta)."""

    def __init__(self) -> None:
        self.salud: dict[str, object] = {}
        self.estadisticas: dict[str, object] = {}
        self.demora: dict[str, float] = {}
        self.mailpit: object = (200, "ok")
        self.consultas: Counter = Counter()
        self.autorizaciones: list[str | None] = []

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._responder)

    async def _responder(self, request: httpx.Request) -> httpx.Response:
        host, ruta = request.url.host, request.url.path
        self.consultas[(host, ruta)] += 1
        if host in self.demora:
            await asyncio.sleep(self.demora[host])
        if host == "mailpit":
            respuesta = self.mailpit
        elif ruta == "/health/ready":
            respuesta = self.salud.get(host, (200, {"status": "ok", "database": True, "redis": True}))
        elif ruta == "/api/v1/estadisticas":
            self.autorizaciones.append(request.headers.get("authorization"))
            respuesta = self.estadisticas.get(host, (404, {"detail": "Not Found"}))
        else:
            respuesta = (404, {})
        if isinstance(respuesta, Exception):
            raise respuesta
        status, cuerpo = respuesta
        contenido = cuerpo if isinstance(cuerpo, str | bytes) else json.dumps(cuerpo)
        return httpx.Response(status, content=contenido, request=request)
