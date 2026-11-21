"""`JwksKeyProvider`: caché, nueva consulta ante `kid` desconocido, claves vencidas y single-flight."""

import asyncio
import uuid

import httpx
import pytest
from structlog.contextvars import bind_contextvars

from ticketera_auth import (
    JwksKeyProvider,
    KeyNotFound,
    KeysUnavailable,
    Principal,
    Rejection,
    RejectionReason,
    TokenValidator,
)
from ticketera_auth.testing import generate_keypair, issue_token

JWKS_URL = "http://identity:8001/api/v1/auth/jwks"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeIdentity:
    """JWKS simulado con `httpx.MockTransport`: cuenta las consultas y puede estar caído."""

    def __init__(self, *jwks_keys: dict, delay_s: float = 0) -> None:
        self.keys = list(jwks_keys)
        self.down = False
        self.status_code = 200
        self.delay_s = delay_s
        self.requests: list[httpx.Request] = []

    async def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.down:
            raise httpx.ConnectError("identity caído", request=request)
        return httpx.Response(self.status_code, json={"keys": self.keys})

    @property
    def calls(self) -> int:
        return len(self.requests)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def sleeps():
    return []


@pytest.fixture
def make_provider(clock, sleeps):
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    def _make(identity: FakeIdentity, **kwargs) -> JwksKeyProvider:
        return JwksKeyProvider(
            JWKS_URL, transport=httpx.MockTransport(identity.handler), clock=clock, sleep=fake_sleep, **kwargs
        )

    return _make


def validator_for(provider):
    return TokenValidator(provider, issuer="identity")


# --- 4.1 ----------------------------------------------------------------------------------------


async def test_clave_en_memoria_no_consulta(make_provider, clock, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    provider = make_provider(identity)
    await provider.get_key("k1")

    clock.advance(299)
    key = await provider.get_key("k1")

    assert key.key_id == "k1"
    assert identity.calls == 1


async def test_ttl_vencido_vuelve_a_consultar(make_provider, clock, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    provider = make_provider(identity)
    await provider.get_key("k1")

    clock.advance(301)
    await provider.get_key("k1")

    assert identity.calls == 2


async def test_kid_nuevo_aparece_despues_de_consultar(make_provider, clock, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    provider = make_provider(identity)
    await provider.get_key("k1")
    nueva = generate_keypair("k2")
    identity.keys.append(nueva.public_jwk)

    clock.advance(31)  # pasó el intervalo mínimo
    result = await validator_for(provider).validate(issue_token(nueva, sub="u-2"))

    assert isinstance(result, Principal) and result.user_id == "u-2"
    assert identity.calls == 2


async def test_kid_que_no_aparece_es_invalido(make_provider, clock, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    provider = make_provider(identity)
    await provider.get_key("k1")

    clock.advance(31)
    with pytest.raises(KeyNotFound):
        await provider.get_key("inventado")
    result = await validator_for(provider).validate(issue_token(keypair, kid="inventado"))

    assert result == Rejection(RejectionReason.INVALID)
    assert identity.calls == 2  # la segunda validación está dentro del intervalo mínimo


async def test_identity_caido_con_claves_anteriores_se_acepta(make_provider, clock, sleeps, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    provider = make_provider(identity)
    await provider.get_key("k1")
    identity.down = True

    clock.advance(400)  # venció el TTL
    result = await validator_for(provider).validate(issue_token(keypair))

    assert isinstance(result, Principal)
    assert identity.calls == 1 + 3  # la consulta inicial, y una con 2 reintentos
    assert sleeps == [0.2, 0.4]


async def test_identity_caido_sin_claves_keys_unavailable(make_provider, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    identity.down = True
    provider = make_provider(identity)

    with pytest.raises(KeysUnavailable):
        await provider.get_key("k1")
    result = await validator_for(provider).validate(issue_token(keypair))

    assert result == Rejection(RejectionReason.KEYS_UNAVAILABLE)


@pytest.mark.parametrize("status_code", [500, 503, 404])
async def test_respuesta_de_error_cuenta_como_falla(make_provider, keypair, status_code):
    identity = FakeIdentity(keypair.public_jwk)
    identity.status_code = status_code
    provider = make_provider(identity)

    with pytest.raises(KeysUnavailable):
        await provider.get_key("k1")
    assert identity.calls == 3


async def test_nueva_consulta_despues_del_intervalo(make_provider, clock, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    identity.down = True
    provider = make_provider(identity)
    with pytest.raises(KeysUnavailable):
        await provider.get_key("k1")
    calls_after_failure = identity.calls

    identity.down = False
    clock.advance(10)
    with pytest.raises(KeysUnavailable):  # todavía dentro del intervalo: no consulta
        await provider.get_key("k1")
    assert identity.calls == calls_after_failure

    clock.advance(21)
    assert (await provider.get_key("k1")).key_id == "k1"
    assert identity.calls == calls_after_failure + 1


async def test_propaga_x_request_id(make_provider, keypair):
    identity = FakeIdentity(keypair.public_jwk)
    bind_contextvars(request_id="rid-123")

    await make_provider(identity).get_key("k1")

    assert identity.requests[0].headers["X-Request-ID"] == "rid-123"
    assert identity.requests[0].url == JWKS_URL


async def test_ignora_claves_que_no_son_rsa_de_firma(make_provider, keypair):
    otras = [
        {"kty": "EC", "kid": "ec", "crv": "P-256", "x": "a", "y": "b"},
        {**generate_keypair("enc").public_jwk, "use": "enc"},
        {**generate_keypair("rs512").public_jwk, "alg": "RS512"},
        {"kty": "RSA", "n": "x", "e": "AQAB"},  # sin kid
    ]
    provider = make_provider(FakeIdentity(keypair.public_jwk, *otras))

    assert (await provider.get_key("k1")).key_id == "k1"
    for kid in ("ec", "enc", "rs512"):
        with pytest.raises(KeyNotFound):
            await provider.get_key(kid)


async def test_jwks_sin_lista_keys_es_una_falla(clock, keypair):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"otra": []}))

    async def no_sleep(_):
        return None

    provider = JwksKeyProvider(JWKS_URL, transport=transport, clock=clock, sleep=no_sleep)
    with pytest.raises(KeysUnavailable):
        await provider.get_key("k1")


# --- 4.2: single-flight -------------------------------------------------------------------------


async def test_20_validaciones_concurrentes_con_cache_vacio_hacen_una_consulta(make_provider, keypair):
    identity = FakeIdentity(keypair.public_jwk, delay_s=0.02)
    validator = validator_for(make_provider(identity))
    tokens = [issue_token(keypair, sub=f"u-{i}") for i in range(20)]

    results = await asyncio.gather(*(validator.validate(t) for t in tokens))

    assert identity.calls == 1
    assert all(isinstance(r, Principal) for r in results)
    assert sorted(r.user_id for r in results) == sorted(f"u-{i}" for i in range(20))


async def test_100_kid_inventados_dentro_del_intervalo_no_consultan(make_provider, clock, keypair):
    identity = FakeIdentity(keypair.public_jwk, delay_s=0.01)
    provider = make_provider(identity)
    validator = validator_for(provider)
    await provider.get_key("k1")

    clock.advance(5)
    tokens = [issue_token(keypair, kid=uuid.uuid4().hex) for _ in range(100)]
    results = await asyncio.gather(*(validator.validate(t) for t in tokens))

    assert identity.calls == 1
    assert results == [Rejection(RejectionReason.INVALID)] * 100


async def test_concurrentes_con_identity_caido_hacen_un_solo_intento(make_provider, keypair):
    identity = FakeIdentity(keypair.public_jwk, delay_s=0.01)
    identity.down = True
    validator = validator_for(make_provider(identity))

    results = await asyncio.gather(*(validator.validate(issue_token(keypair)) for _ in range(20)))

    assert identity.calls == 3  # un intento con sus 2 reintentos, no 20
    assert results == [Rejection(RejectionReason.KEYS_UNAVAILABLE)] * 20
