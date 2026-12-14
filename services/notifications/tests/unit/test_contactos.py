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
    """`GET /api/v1/users/{id}/contact` y `GET /api/v1/users/contacts?role=admin` (los `admins`, o el cuerpo
    `lista` tal cual); `respuestas` fuerza códigos en los próximos pedidos."""

    def __init__(self, contactos: dict[str, str], admins: list[str] | None = None) -> None:
        self.contactos = contactos
        self.admins = admins or []
        self.lista: object | None = None
        self.respuestas: list[int] = []
        self.pedidos: list[httpx.Request] = []
        self.timeout = False
        super().__init__(self._handler)

    def _contacto(self, user_id: str) -> dict:
        return {"user_id": user_id, "email": self.contactos[user_id], "nombre": "Ana", "registro_pendiente": True}

    def _handler(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        if self.timeout:
            raise httpx.ReadTimeout("lento", request=request)
        if self.respuestas:
            return httpx.Response(self.respuestas.pop(0), json={"detail": "x"})
        if request.url.path == "/api/v1/users/contacts":
            if self.lista is not None:
                return httpx.Response(200, json=self.lista)
            return httpx.Response(200, json=[self._contacto(u) for u in self.admins])
        user_id = request.url.path.split("/")[-2]
        if user_id not in self.contactos:
            return httpx.Response(404, json={"detail": "no existe"})
        return httpx.Response(200, json=self._contacto(user_id))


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
    assert pedido.url.path == "/api/v1/users/u-1/contact"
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


# --- contactos de los admins ---


def test_contactos_de_los_admins(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-a1": "a1@x.com", "u-a2": "a2@x.com"}, admins=["u-a1", "u-a2"])
    admins = directorio(provider, identity).contactos_admin()
    assert [(c.user_id, c.email, c.nombre) for c in admins] == [
        ("u-a1", "a1@x.com", "Ana"),
        ("u-a2", "a2@x.com", "Ana"),
    ]
    [pedido] = identity.pedidos
    assert (pedido.url.path, pedido.url.params["role"]) == ("/api/v1/users/contacts", "admin")
    assert pedido.headers["Authorization"].startswith("Bearer ")


def test_sin_admins_es_una_lista_vacia(tokens):
    _, provider = tokens
    assert directorio(provider, IdentityFake({})).contactos_admin() == []


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"user_id": "u-a1", "email": "a1@x.com"},  # no es una lista
        [{"user_id": "u-a1", "email": "a1@x.com"}, {"user_id": "u-a2"}],  # uno sin email
        [{"user_id": "u-a1", "email": "sin-arroba"}],
        [{"email": "a1@x.com"}],  # sin user_id
        ["texto"],
    ],
)
def test_lista_invalida_es_transitoria(tokens, cuerpo):
    _, provider = tokens
    identity = IdentityFake({})
    identity.lista = cuerpo
    with pytest.raises(FallaTransitoria, match="respuesta inválida"):
        directorio(provider, identity, intentos=1).contactos_admin()


def test_lista_con_5xx_se_reintenta(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-a1": "a1@x.com"}, admins=["u-a1"])
    identity.respuestas = [502]
    assert [c.user_id for c in directorio(provider, identity).contactos_admin()] == ["u-a1"]
    assert len(identity.pedidos) == 2


def test_un_404_de_la_lista_es_transitorio(tokens):
    _, provider = tokens
    identity = IdentityFake({})
    identity.respuestas = [404]
    with pytest.raises(FallaTransitoria, match="404"):
        directorio(provider, identity, intentos=1).contactos_admin()


def test_lista_con_401_renueva_el_token(tokens):
    endpoint, provider = tokens
    identity = IdentityFake({"u-a1": "a1@x.com"}, admins=["u-a1"])
    identity.respuestas = [401]
    assert len(directorio(provider, identity).contactos_admin()) == 1
    assert len(endpoint.requests) == 2


def test_el_circuito_es_comun_a_las_dos_consultas(tokens):
    _, provider = tokens
    identity = IdentityFake({"u-1": "ana@x.com"}, admins=["u-1"])
    identity.respuestas = [503] * 20
    d = directorio(provider, identity, intentos=1)
    for _ in range(5):
        with pytest.raises(FallaTransitoria):
            d.contacto("u-1")
    with pytest.raises(FallaTransitoria, match="circuito abierto"):
        d.contactos_admin()
