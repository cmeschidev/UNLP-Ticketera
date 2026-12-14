"""Cliente HTTP del envío directo de notifications, con `httpx.MockTransport`."""

import json

import httpx
import pytest

from identity.application.ports import NotificacionesNoDisponibles
from identity.infrastructure.notificaciones import NotificacionesHttp

LINK = "http://localhost:3001/restablecer?token=secreto-del-link"


def cliente(respuestas, token="tok"):
    pedidos: list[httpx.Request] = []
    pendientes = list(respuestas)

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        r = pendientes.pop(0)
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r, json={})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return NotificacionesHttp("http://notifications:8005/", token=lambda: token, client=http), pedidos


def enviar(notificador):
    notificador.enviar_recuperacion(email="ana@example.com", nombre="Ana", link=LINK, clave="clave-1")


def test_pedido_aceptado():
    notificador, pedidos = cliente([202])

    enviar(notificador)

    [pedido] = pedidos
    assert str(pedido.url) == "http://notifications:8005/api/v1/envios"
    assert pedido.headers["Authorization"] == "Bearer tok" and pedido.headers["Idempotency-Key"] == "clave-1"
    assert json.loads(pedido.content) == {
        "plantilla": "recuperar-contrasena",
        "canal": "email",
        "destinatario": {"email": "ana@example.com"},
        "parametros": {"nombre": "Ana", "link": LINK, "vigencia_minutos": 30},
    }


@pytest.mark.parametrize("primera", [503, httpx.ConnectError("caído"), httpx.ReadTimeout("lento")])
def test_reintenta_una_vez_con_la_misma_clave(primera):
    notificador, pedidos = cliente([primera, 202])

    enviar(notificador)

    assert [p.headers["Idempotency-Key"] for p in pedidos] == ["clave-1", "clave-1"]


def test_dos_fallas_seguidas():
    notificador, pedidos = cliente([500, httpx.ConnectError("caído")])

    with pytest.raises(NotificacionesNoDisponibles) as exc:
        enviar(notificador)
    assert len(pedidos) == 2 and "secreto" not in str(exc.value)


@pytest.mark.parametrize("codigo", [401, 403, 422])
def test_un_4xx_no_se_reintenta(codigo):
    notificador, pedidos = cliente([codigo])

    with pytest.raises(NotificacionesNoDisponibles) as exc:
        enviar(notificador)
    assert len(pedidos) == 1 and str(codigo) in str(exc.value)


def test_sin_token_de_servicio():
    notificador, pedidos = cliente([], token=None)

    with pytest.raises(NotificacionesNoDisponibles):
        enviar(notificador)
    assert pedidos == []


def test_el_link_no_va_al_log(capsys):
    notificador, _ = cliente([503, 503])

    with pytest.raises(NotificacionesNoDisponibles):
        enviar(notificador)
    salida = capsys.readouterr()
    assert "secreto-del-link" not in salida.out + salida.err
