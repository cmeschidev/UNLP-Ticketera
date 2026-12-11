"""Cliente de notifications: envío directo del código de verificación (etapa2-sales-checkout-invitado, D5)."""

import json
import uuid

import httpx
import pytest
from structlog.testing import capture_logs

from sales.domain.comprador import EnvioDeCodigo
from sales.domain.errores import NotificacionesNoDisponibles, PagosNoDisponible
from sales.infrastructure.notifications_client import NotificacionesHttp, NotificadorSinToken
from sales.infrastructure.payments_client import TokenDeServicio

BASE = "http://notifications:8005"
ENVIO = EnvioDeCodigo(
    email="ana@example.com",
    nombre="Ana",
    vigencia_minutos=10,
    clave=uuid.UUID("77777777-7777-4777-8777-777777777777"),
    codigo="123456",
)


class Notifications:
    """Notifications simulado: responde en orden y registra los pedidos."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.pedidos: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        r = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r, json={"id": "e-1", "estado": "pendiente"})


class TokenRenovable(TokenDeServicio):
    def __init__(self, nuevo="t-2", falla=False):
        super().__init__("t-1")
        self.nuevo, self.falla, self.renovaciones = nuevo, falla, 0

    def renovar(self) -> str:
        self.renovaciones += 1
        if self.falla:
            raise PagosNoDisponible("sin identity")
        self.valor = self.nuevo
        return self.valor


def cliente(servidor, token=None) -> NotificacionesHttp:
    return NotificacionesHttp(
        BASE, token=token or TokenRenovable(), client=httpx.Client(transport=httpx.MockTransport(servidor))
    )


def test_envio_aceptado():
    servidor = Notifications(202)
    cliente(servidor).enviar_codigo(ENVIO)
    (pedido,) = servidor.pedidos
    assert pedido.method == "POST" and str(pedido.url) == f"{BASE}/api/v1/envios"
    assert pedido.headers["Idempotency-Key"] == str(ENVIO.clave)
    assert pedido.headers["Authorization"] == "Bearer t-1"
    assert json.loads(pedido.content) == {
        "plantilla": "verificacion-email",
        "canal": "email",
        "destinatario": {"email": "ana@example.com"},
        "parametros": {"codigo": "123456", "vigencia_minutos": 10, "nombre": "Ana"},
    }


@pytest.mark.parametrize("falla", [httpx.ReadTimeout("lento"), httpx.ConnectError("caído"), 503])
def test_reintenta_una_vez_con_la_misma_clave(falla):
    servidor = Notifications(falla, 202)
    cliente(servidor).enviar_codigo(ENVIO)
    assert len(servidor.pedidos) == 2
    assert {p.headers["Idempotency-Key"] for p in servidor.pedidos} == {str(ENVIO.clave)}


def test_falla_persistente():
    servidor = Notifications(500)
    with pytest.raises(NotificacionesNoDisponibles):
        cliente(servidor).enviar_codigo(ENVIO)
    assert len(servidor.pedidos) == 2


def test_token_rechazado_se_renueva_una_vez():
    token = TokenRenovable()
    servidor = Notifications(401, 202)
    cliente(servidor, token).enviar_codigo(ENVIO)
    assert token.renovaciones == 1
    assert [p.headers["Authorization"] for p in servidor.pedidos] == ["Bearer t-1", "Bearer t-2"]


def test_token_rechazado_dos_veces():
    servidor = Notifications(401)
    with pytest.raises(NotificacionesNoDisponibles):
        cliente(servidor).enviar_codigo(ENVIO)
    assert len(servidor.pedidos) == 2


def test_token_que_no_se_puede_renovar():
    with pytest.raises(NotificacionesNoDisponibles):
        cliente(Notifications(401), TokenRenovable(falla=True)).enviar_codigo(ENVIO)


@pytest.mark.parametrize("status", [403, 409, 422])
def test_rechazo_de_contrato_no_se_reintenta(status):
    servidor = Notifications(status)
    with pytest.raises(NotificacionesNoDisponibles):
        cliente(servidor).enviar_codigo(ENVIO)
    assert len(servidor.pedidos) == 1


def test_sin_token_de_servicio():
    with pytest.raises(NotificacionesNoDisponibles):
        NotificadorSinToken().enviar_codigo(ENVIO)


def test_el_codigo_no_va_a_los_logs():
    with capture_logs() as logs:
        with pytest.raises(NotificacionesNoDisponibles):
            cliente(Notifications(500)).enviar_codigo(ENVIO)
        with pytest.raises(NotificacionesNoDisponibles):
            cliente(Notifications(422)).enviar_codigo(ENVIO)
    assert logs and "123456" not in repr(logs)
    assert "123456" not in repr(ENVIO)
