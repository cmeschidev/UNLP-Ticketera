"""Cliente de identity para los datos de la cuenta (etapa2-sales-compra-confirmada, design D5)."""

import httpx
import pytest
from structlog.testing import capture_logs

from sales.domain.comprador import DatosDeCuenta
from sales.infrastructure.identity_client import CuentasHttp

BASE = "http://identity:8001"


def cliente(respuesta) -> tuple[CuentasHttp, list[httpx.Request]]:
    pedidos: list[httpx.Request] = []

    def servidor(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    return CuentasHttp(BASE, client=httpx.Client(transport=httpx.MockTransport(servidor))), pedidos


def test_datos_de_la_cuenta():
    c, pedidos = cliente(httpx.Response(200, json={"id": "u", "email": "juan@example.com", "nombre": "Juan Pérez"}))
    assert c.datos_de("tok-usuario") == DatosDeCuenta("Juan Pérez", "juan@example.com")
    (pedido,) = pedidos
    assert str(pedido.url) == f"{BASE}/api/v1/users/me" and pedido.headers["Authorization"] == "Bearer tok-usuario"


def test_cuenta_sin_nombre():
    c, _ = cliente(httpx.Response(200, json={"email": "juan@example.com", "nombre": ""}))
    assert c.datos_de("t") == DatosDeCuenta("juan", "juan@example.com")


@pytest.mark.parametrize(
    "respuesta",
    [
        httpx.Response(401, json={"detail": "No autenticado"}),
        httpx.Response(503),
        httpx.ReadTimeout("lento"),
        httpx.ConnectError("caído"),
        httpx.Response(200, content=b"no es json"),
        httpx.Response(200, json=["lista"]),
        httpx.Response(200, json={"email": "sin-arroba", "nombre": "X"}),
    ],
)
def test_cualquier_error_devuelve_none(respuesta):
    c, _ = cliente(respuesta)
    with capture_logs() as logs:
        assert c.datos_de("tok-secreto") is None
    assert [e["event"] for e in logs] == ["datos_de_cuenta_no_disponibles"]
    assert "tok-secreto" not in repr(logs)


def test_sin_token_no_llama():
    c, pedidos = cliente(httpx.Response(200, json={}))
    assert c.datos_de("") is None and pedidos == []
