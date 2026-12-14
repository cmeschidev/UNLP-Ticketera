"""Clientes HTTP de catalog/sales: paginación, contrato y traducción de errores, con MockTransport."""

import httpx
import pytest

from recommendations.domain.errores import CatalogoNoDisponible, VentasNoDisponibles
from recommendations.infrastructure.catalogo_http import CatalogoHttp
from recommendations.infrastructure.ventas_http import VentasHttp


class TokensFalsos:
    async def get_token(self):
        return "token-de-servicio"

    def invalidate(self, token):
        pass


def item_json(id, **over):
    datos = {
        "id": id,
        "nombre": f"Evento {id}",
        "fecha_inicio": "2026-12-20",
        "hora_inicio": "21:00:00",
        "lugar": "Teatro",
        "direccion": None,
        "ciudad": "La Plata",
        "provincia": "Buenos Aires",
        "inicio_venta": "2026-12-01T00:00:00Z",
        "precio_desde": "100.00",
        "tipo": "jazz",
        "owner_id": "o-1",
        "imagen_tile": None,
    }
    datos.update(over)
    return datos


async def test_catalogo_pagina_y_convierte_hora_argentina():
    paginas = {1: [item_json("e-1"), item_json("e-2")], 2: [item_json("e-3")]}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token-de-servicio"
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"items": paginas[page], "page": page, "size": 100, "total": 3})

    cliente = CatalogoHttp("http://catalog:8002", TokensFalsos(), transport=httpx.MockTransport(handler))
    from datetime import date

    resultado = await cliente.obtener_eventos(date(2026, 12, 13), 500)
    eventos = resultado.eventos
    assert resultado.parcial is False
    assert [e.id for e in eventos] == ["e-1", "e-2", "e-3"]
    assert eventos[0].inicio.hour == 0 and eventos[0].inicio.day == 21  # 21:00 ART = 00:00 UTC del día siguiente
    assert eventos[0].tipo == "jazz" and eventos[0].ciudad == "La Plata"


async def test_catalogo_caido_es_no_disponible():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={})

    cliente = CatalogoHttp("http://catalog:8002", TokensFalsos(), transport=httpx.MockTransport(handler))
    from datetime import date

    with pytest.raises(CatalogoNoDisponible):
        await cliente.obtener_eventos(date(2026, 12, 13), 500)


async def test_ventas_historial_y_estadisticas():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token-de-servicio"
        if "historial" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "usuario_id": "u-1",
                    "compras": [{"evento_id": "e-1", "tickets": 3, "ultima_compra": "2026-12-01T10:00:00Z"}],
                },
            )
        return httpx.Response(200, json={"eventos": [{"evento_id": "e-1", "vendidos": 42}]})

    cliente = VentasHttp("http://sales:8003", TokensFalsos(), transport=httpx.MockTransport(handler))
    historial = await cliente.historial("u-1")
    assert historial[0].evento_id == "e-1" and historial[0].tickets == 3
    assert await cliente.vendidos_por_evento() == {"e-1": 42}


async def test_ventas_fuera_de_contrato_degrada():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"otra": "cosa"})

    cliente = VentasHttp("http://sales:8003", TokensFalsos(), transport=httpx.MockTransport(handler))
    with pytest.raises(VentasNoDisponibles):
        await cliente.vendidos_por_evento()
