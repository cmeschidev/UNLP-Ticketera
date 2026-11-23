"""`DirectorioIdentity` con identity simulado (`httpx.MockTransport`) y el endpoint de token de prueba."""

import httpx
import pytest

from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria
from notifications.infrastructure.contactos import DirectorioIdentity
from notifications.infrastructure.resiliencia import crear_breaker
from ticketera_auth import ServiceClientConfig, ServiceTokenProvider
from ticketera_auth.testing import fake_token_endpoint, generate_keypair

KEYPAIR = generate_keypair("k-contactos")
SECRETO = "dev-notifications-secret"


class IdentityFake(httpx.MockTransport):
    """`GET /api/v1/usuarios/{id}/contacto`; `respuestas` fuerza códigos en los próximos pedidos."""

    def __init__(self, contactos: dict[str, str]) -> None:
        self.contactos = contactos
        self.respuestas: list[int] = []
        self.pedidos: list[httpx.Request] = []
        self.timeout = False
        super().__init__(self._handler)

    def _handler(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        if self.timeout:
            raise httpx.ReadTimeout("lento", request=request)
        if self.respuestas:
            return httpx.Response(self.respuestas.pop(0), json={"detail": "x"})
        user_id = request.url.path.split("/")[-2]
        if user_id not in self.contactos:
            return httpx.Response(404, json={"detail": "no existe"})
        return httpx.Response(
            200,
            json={"user_id": user_id, "email": self.contactos[user_id], "nombre": "Ana", "registro_pendiente": True},
        )


@pytest.fixture
def tokens():
    endpoint = fake_token_endpoint(KEYPAIR, {"notifications": (SECRETO, ["identity:contact_reader"])})
    provider = ServiceTokenProvider(
        ServiceClientConfig(client_id="notifications", client_secret=SECRETO), transport=endpoint
    )
    return endpoint, provider


def directorio(provider, identity, **kw) -> DirectorioIdentity:
    return DirectorioIdentity(
        "http://identity:8001", provider, crear_breaker("identity", None), transport=identity, esperar=False, **kw
    )


def test_contacto_con_token_de_servicio(tokens):
    endpoint, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    c = directorio(provider, identity).contacto("u-1")
    assert (c.user_id, c.email, c.nombre) == ("u-1", "ana@x.com", "Ana")
    [pedido] = identity.pedidos
    assert pedido.url.path == "/api/v1/usuarios/u-1/contacto"
    assert pedido.headers["Authorization"].startswith("Bearer ")
    assert len(endpoint.requests) == 1


def test_inexistente_es_falla_definitiva_sin_reintentos(tokens):
    _, provider = tokens
    identity = IdentityFake({})
    with pytest.raises(FallaDefinitiva, match="destinatario_inexistente"):
        directorio(provider, identity).contacto("u-x")
    assert len(identity.pedidos) == 1


def test_5xx_se_reintenta_y_despues_es_transitoria(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    identity.respuestas = [503, 503, 503]
    with pytest.raises(FallaTransitoria, match="503"):
        directorio(provider, identity).contacto("u-1")
    assert len(identity.pedidos) == 3


def test_un_5xx_y_despues_ok(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    identity.respuestas = [500]
    assert directorio(provider, identity).contacto("u-1").email == "ana@x.com"


def test_timeout_es_transitoria(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    identity.timeout = True
    with pytest.raises(FallaTransitoria, match="ReadTimeout"):
        directorio(provider, identity, intentos=1).contacto("u-1")


def test_401_renueva_el_token_una_vez(tokens):
    endpoint, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    identity.respuestas = [401]
    assert directorio(provider, identity).contacto("u-1").email == "ana@x.com"
    assert len(endpoint.requests) == 2  # el token descartado y uno nuevo


def test_sin_token_de_servicio_es_transitoria(tokens):
    endpoint, provider = tokens
    endpoint.down = True
    with pytest.raises(FallaTransitoria, match="sin token"):
        directorio(provider, IdentityFake({}), intentos=1).contacto("u-1")


def test_circuito_abierto_no_llama_a_identity(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    identity.respuestas = [503] * 20
    d = directorio(provider, identity, intentos=1)
    for _ in range(5):
        with pytest.raises(FallaTransitoria):
            d.contacto("u-1")
    pedidos = len(identity.pedidos)
    with pytest.raises(FallaTransitoria, match="circuito abierto"):
        d.contacto("u-1")
    assert len(identity.pedidos) == pedidos


def test_404_no_abre_el_circuito(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"})
    d = directorio(provider, identity)
    for _ in range(6):
        with pytest.raises(FallaDefinitiva):
            d.contacto("u-nadie")
    assert d.contacto("u-1").email == "ana@x.com"
