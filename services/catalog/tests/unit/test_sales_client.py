"""Cliente de notificación a sales: `PUT /inventory` con token de servicio y fallos silenciosos."""

import httpx
import pytest

from catalog.infrastructure.sales_client import NotificadorSales
from ticketera_auth import ServiceTokenUnavailable


class Tokens:
    def __init__(self, falla: Exception | None = None) -> None:
        self.falla = falla
        self.contador = 0
        self.invalidados: list[str] = []

    async def get_token(self) -> str:
        if self.falla is not None:
            raise self.falla
        self.contador += 1
        return f"token-{self.contador}"

    def invalidate(self, token: str) -> None:
        self.invalidados.append(token)


def notificador(handler, tokens: Tokens | None = None) -> tuple[NotificadorSales, Tokens]:
    tokens = tokens or Tokens()
    return (
        NotificadorSales("http://sales:8003/", tokens, transport=httpx.MockTransport(handler)),
        tokens,
    )


async def test_notifica_con_put_al_inventario_y_token_de_servicio():
    pedidos: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        return httpx.Response(200, json={"evento_id": "e-1"})

    n, _ = notificador(handler)

    assert await n.notificar_publicacion("e-1") is True
    assert len(pedidos) == 1
    pedido = pedidos[0]
    assert pedido.method == "PUT"
    assert str(pedido.url) == "http://sales:8003/api/v1/events/e-1/inventory"
    assert pedido.headers["authorization"] == "Bearer token-1"


async def test_un_401_descarta_el_token_y_reintenta_una_vez():
    respuestas = iter([httpx.Response(401), httpx.Response(200, json={})])
    autorizaciones: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        # httpx reutiliza el request en el reintento: se guarda el header en cada intento.
        autorizaciones.append(request.headers["authorization"])
        return next(respuestas)

    n, tokens = notificador(handler)

    assert await n.notificar_publicacion("e-1") is True
    assert autorizaciones == ["Bearer token-1", "Bearer token-2"]
    assert tokens.invalidados == ["token-1"]


@pytest.mark.parametrize("status", [307, 400, 404, 409, 502, 503])
async def test_una_respuesta_de_error_no_propaga_la_falla(status):
    n, _ = notificador(lambda request: httpx.Response(status))

    assert await n.notificar_publicacion("e-1") is False


async def test_sin_token_de_servicio_no_llama_a_sales_y_devuelve_false():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - no debe llamarse
        raise AssertionError("no debió pedirse el inventario")

    n, _ = notificador(handler, Tokens(ServiceTokenUnavailable("identity caído")))

    assert await n.notificar_publicacion("e-1") is False


async def test_un_error_de_red_no_propaga_la_falla():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin conexión")

    n, _ = notificador(handler)

    assert await n.notificar_publicacion("e-1") is False
