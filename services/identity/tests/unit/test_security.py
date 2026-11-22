"""4.4: Argon2id, clave de firma persistente, `kid` RFC 7638 y tokens válidos para ticketera-auth."""

import threading
import time

import jwt
import pytest

from identity.infrastructure.security import Argon2Hasher, JwtTokenIssuer, load_or_create_signing_key, public_jwk
from ticketera_auth import Principal, StaticKeyProvider, TokenValidator


@pytest.fixture(scope="module")
def key(tmp_path_factory):
    return load_or_create_signing_key(tmp_path_factory.mktemp("keys") / "signing.pem")


def test_hash_argon2id_sin_la_contrasenia():
    hasher = Argon2Hasher()

    h = hasher.hash("secreta123")

    assert h.startswith("$argon2id$") and "secreta123" not in h
    assert hasher.verify(h, "secreta123") is True
    assert hasher.verify(h, "otra") is False
    assert hasher.verify("no-es-un-hash", "secreta123") is False


def test_la_clave_se_reutiliza_entre_instancias(tmp_path):
    path = tmp_path / "keys" / "signing.pem"

    primera = load_or_create_signing_key(path)
    segunda = load_or_create_signing_key(path)

    assert public_jwk(primera)["kid"] == public_jwk(segunda)["kid"]
    assert path.read_bytes().startswith(b"-----BEGIN PRIVATE KEY-----")


def test_dos_generaciones_concurrentes_dejan_una_sola_clave(tmp_path):
    path = tmp_path / "signing.pem"
    barrier = threading.Barrier(4)
    kids: list[str] = []

    def generar():
        barrier.wait()
        kids.append(public_jwk(load_or_create_signing_key(path))["kid"])

    threads = [threading.Thread(target=generar) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(set(kids)) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["signing.pem", "signing.pem.lock"]


def test_kid_rfc7638(key):
    jwk = public_jwk(key)

    assert set(jwk) == {"kty", "kid", "use", "alg", "n", "e"}
    assert jwk["use"] == "sig" and jwk["alg"] == "RS256"
    assert not {"d", "p", "q", "dp", "dq", "qi"} & set(jwk)
    # Thumbprint calculado con la implementación de PyJWT como referencia.
    import base64
    import hashlib
    import json

    from jwt.algorithms import RSAAlgorithm

    ref = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    canonical = json.dumps({"e": ref["e"], "kty": "RSA", "n": ref["n"]}, separators=(",", ":"), sort_keys=True)
    assert jwk["kid"] == base64.urlsafe_b64encode(hashlib.sha256(canonical.encode()).digest()).rstrip(b"=").decode()


async def test_token_emitido_valida_con_ticketera_auth(key):
    issuer = JwtTokenIssuer(key)

    access = issuer.emitir("u-1", {"event_owner", "customer"})

    assert access.expires_in == 900
    header = jwt.get_unverified_header(access.token)
    assert header["kid"] == issuer.kid and header["alg"] == "RS256"
    claims = jwt.decode(access.token, options={"verify_signature": False})
    assert claims["roles"] == ["customer", "event_owner"] and claims["iss"] == "identity"
    assert claims["exp"] - claims["iat"] == 900
    result = await TokenValidator(StaticKeyProvider(issuer.jwks), issuer="identity").validate(access.token)
    assert isinstance(result, Principal) and result.user_id == "u-1"
    assert result.roles == {"customer", "event_owner"}


def test_repr_del_access_token_no_lo_expone(key):
    access = JwtTokenIssuer(key).emitir("u-1", set())
    assert access.token not in repr(access)


def test_ttl_configurable(key):
    issuer = JwtTokenIssuer(key, ttl_seconds=60, now=lambda: 1_000_000.0)
    claims = jwt.decode(issuer.emitir("u", set()).token, options={"verify_signature": False})
    assert (claims["iat"], claims["exp"]) == (1_000_000, 1_000_060)
    assert time.time() > 0


# --- 3.1: tokens de servicio ----------------------------------------------------------------------


async def test_token_de_servicio_valida_y_tiene_sus_claims(key):
    issuer = JwtTokenIssuer(key, service_ttl_seconds=300)

    access = issuer.emitir_servicio("svc:sales", {"payments:client"})

    assert access.expires_in == 300
    claims = jwt.decode(access.token, key.public_key(), algorithms=["RS256"], issuer="identity")
    assert claims["sub"] == "svc:sales"
    assert claims["roles"] == ["payments:client"]
    assert claims["token_use"] == "service"
    assert claims["exp"] == claims["iat"] + 300
    assert claims["jti"]
    result = await TokenValidator(StaticKeyProvider(issuer.jwks), issuer="identity").validate(access.token)
    assert isinstance(result, Principal) and result.user_id == "svc:sales"


def test_dos_tokens_de_servicio_tienen_distinto_jti(key):
    issuer = JwtTokenIssuer(key)

    a, b = (issuer.emitir_servicio("svc:sales", {"payments:client"}) for _ in range(2))

    decode = lambda t: jwt.decode(t, options={"verify_signature": False})  # noqa: E731
    assert decode(a.token)["jti"] != decode(b.token)["jti"]


def test_token_de_usuario_no_tiene_token_use(key):
    claims = jwt.decode(JwtTokenIssuer(key).emitir("u-1", {"customer"}).token, options={"verify_signature": False})

    assert "token_use" not in claims
