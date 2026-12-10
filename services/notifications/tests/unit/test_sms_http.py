"""`CanalSmsHttp` contra un gateway falso (httpx.MockTransport)."""

import httpx
import pytest

from notifications.domain.canales import Canal
from notifications.domain.plantillas import MensajeRenderizado
from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria
from notifications.infrastructure.resiliencia import crear_breaker
from notifications.infrastructure.sms_http import CanalSmsHttp

SMS = MensajeRenderizado(canal=Canal.SMS, texto="tiketeAR: hola")


def canal(manejador) -> tuple[CanalSmsHttp, list[httpx.Request]]:
    pedidos: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        return manejador(request)

    c = CanalSmsHttp("http://gw/fake-sms/api/", crear_breaker("sms", None), transport=httpx.MockTransport(handler))
    return c, pedidos


def test_entregado():
    c, pedidos = canal(lambda r: httpx.Response(202, json={"mensaje_id": "m-1"}))
    c.enviar("+5492215550101", SMS)
    [p] = pedidos
    assert str(p.url) == "http://gw/fake-sms/api/mensajes"
    assert p.read() == b'{"para":"+5492215550101","texto":"tiketeAR: hola"}'


def test_4xx_es_destinatario_rechazado_y_no_abre_el_circuito():
    c, _ = canal(lambda r: httpx.Response(404, json={"detail": "Número inexistente"}))
    for _ in range(8):
        with pytest.raises(FallaDefinitiva, match="destinatario_rechazado"):
            c.enviar("+5492215550000", SMS)


@pytest.mark.parametrize("respuesta", [httpx.Response(503), httpx.Response(500)])
def test_5xx_es_transitoria(respuesta):
    c, _ = canal(lambda r: respuesta)
    with pytest.raises(FallaTransitoria, match=str(respuesta.status_code)):
        c.enviar("+5492215550101", SMS)


def test_timeout_es_transitoria_y_abre_el_circuito():
    def lento(request):
        raise httpx.ReadTimeout("timeout", request=request)

    c, pedidos = canal(lento)
    with pytest.raises(FallaTransitoria, match="ReadTimeout"):
        c.enviar("+5492215550101", SMS)
    for _ in range(4):  # la quinta falla seguida abre el circuito
        with pytest.raises(FallaTransitoria):
            c.enviar("+5492215550101", SMS)
    with pytest.raises(FallaTransitoria, match="circuito abierto"):
        c.enviar("+5492215550101", SMS)
    assert len(pedidos) == 5  # con el circuito abierto no se llama al gateway
