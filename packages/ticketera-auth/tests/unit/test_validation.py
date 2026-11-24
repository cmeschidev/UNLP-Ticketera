"""Escenarios de "Validación del access token"."""

import base64
import hashlib
import hmac
import json
import time

import pytest

from ticketera_auth import Principal, Rejection, RejectionReason, StaticKeyProvider, TokenSource, TokenValidator
from ticketera_auth.testing import issue_token

EXPIRED = Rejection(RejectionReason.EXPIRED)
INVALID = Rejection(RejectionReason.INVALID)


@pytest.fixture
def validator(keypair):
    return TokenValidator(StaticKeyProvider(keypair.jwks), issuer="identity")


async def test_token_valido(validator, keypair):
    token = issue_token(keypair, sub="u-1", roles=["customer", "event_owner"], jti="j-1")

    result = await validator.validate(token, TokenSource.COOKIE)

    assert result == Principal("u-1", frozenset({"customer", "event_owner"}), "j-1", TokenSource.COOKIE)


async def test_token_vencido(validator, keypair):
    assert await validator.validate(issue_token(keypair, ttl_seconds=-40)) == EXPIRED


async def test_token_vencido_dentro_de_la_tolerancia(validator, keypair):
    assert isinstance(await validator.validate(issue_token(keypair, ttl_seconds=-10)), Principal)


async def test_iat_en_el_futuro_dentro_de_la_tolerancia(validator, keypair):
    assert isinstance(await validator.validate(issue_token(keypair, issued_at=time.time() + 10)), Principal)


async def test_firma_ajena(validator, other_keypair):
    # Mismo kid que la clave publicada, pero firmado con otra clave privada.
    assert await validator.validate(issue_token(other_keypair)) == INVALID


async def test_alg_none(validator):
    assert await validator.validate(issue_token(None, alg="none", kid="k1")) == INVALID


async def test_hs256(validator):
    assert await validator.validate(issue_token(b"secreto", alg="HS256", kid="k1")) == INVALID


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


async def test_hs256_firmado_con_la_clave_publica_como_secreto(validator, keypair):
    """Confusión de algoritmo: el HMAC usa como secreto la clave pública PEM publicada."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT", "kid": "k1"}
    payload = {"sub": "atacante", "roles": ["admin"], "iat": now, "exp": now + 900, "iss": "identity", "jti": "x"}
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(payload).encode())}"
    signature = hmac.new(keypair.public_pem, signing_input.encode(), hashlib.sha256).digest()

    assert await validator.validate(f"{signing_input}.{_b64(signature)}") == INVALID


async def test_iss_incorrecto(validator, keypair):
    assert await validator.validate(issue_token(keypair, iss="otro-emisor")) == INVALID


@pytest.mark.parametrize("claim", ["roles", "sub", "iat", "exp", "jti", "iss"])
async def test_falta_un_claim_requerido(validator, keypair, claim):
    assert await validator.validate(issue_token(keypair, omit=[claim])) == INVALID


@pytest.mark.parametrize("roles", ["admin", [1, 2], [None], {"admin": True}])
async def test_roles_que_no_son_lista_de_strings(validator, keypair, roles):
    token = issue_token(keypair, omit=["roles"], **{"roles": roles})
    assert await validator.validate(token) == INVALID


@pytest.mark.parametrize("kid", [None, "desconocido"])
async def test_kid_ausente_o_desconocido(validator, keypair, kid):
    assert await validator.validate(issue_token(keypair, kid=kid)) == INVALID


@pytest.mark.parametrize("token", ["", "basura", "a.b.c", "x" * 50])
async def test_token_malformado(validator, token):
    assert await validator.validate(token) == INVALID


async def test_roles_vacios_son_validos(validator, keypair):
    result = await validator.validate(issue_token(keypair, roles=[]))
    assert isinstance(result, Principal) and result.roles == frozenset()


# --- Tipo de token (etapa1-platform-service-tokens) ----------------------------------------------

from ticketera_auth.principal import PrincipalKind  # noqa: E402


async def test_token_sin_token_use_es_de_usuario(validator, keypair):
    result = await validator.validate(issue_token(keypair, sub="u-1"))

    assert result.kind is PrincipalKind.USUARIO and not result.is_service


async def test_token_use_user_es_de_usuario(validator, keypair):
    result = await validator.validate(issue_token(keypair, token_use="user"))

    assert result.kind is PrincipalKind.USUARIO


async def test_token_de_servicio(validator, keypair):
    token = issue_token(keypair, sub="svc:sales", roles=["payments:client"], token_use="service")

    result = await validator.validate(token, TokenSource.HEADER)

    assert result.is_service and result.user_id == "svc:sales" and result.roles == {"payments:client"}


@pytest.mark.parametrize("token_use", ["admin", "", 1, ["service"]])
async def test_token_use_desconocido_es_invalido(validator, keypair, token_use):
    assert await validator.validate(issue_token(keypair, token_use=token_use)) == INVALID


async def test_token_de_servicio_en_la_cookie_es_invalido(validator, keypair):
    token = issue_token(keypair, sub="svc:sales", roles=["payments:client"], token_use="service")

    assert await validator.validate(token, TokenSource.COOKIE) == INVALID


# --- Datos del usuario: email opcional --------------------------------------------------------


async def test_token_con_email(validator, keypair):
    result = await validator.validate(issue_token(keypair, email="cliente@ticketera.local"))

    assert isinstance(result, Principal) and result.email == "cliente@ticketera.local"


async def test_token_sin_email(validator, keypair):
    result = await validator.validate(issue_token(keypair))

    assert isinstance(result, Principal) and result.email == ""


@pytest.mark.parametrize("valor", [42, ["a@b.c"], None, {"x": 1}])
async def test_email_que_no_es_texto_queda_vacio(validator, keypair, valor):
    result = await validator.validate(issue_token(keypair, email=valor))

    assert isinstance(result, Principal) and result.email == ""


async def test_token_de_servicio_sin_email(validator, keypair):
    from ticketera_auth.testing import issue_service_token

    result = await validator.validate(issue_service_token(keypair, "sales", email="x@y.z"))

    assert isinstance(result, Principal) and result.is_service and result.email == ""
