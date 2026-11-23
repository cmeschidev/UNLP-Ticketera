import time

import jwt
from jwt import PyJWK

from ticketera_auth.testing import generate_keypair, issue_token


def _decode(token, keypair, **kwargs):
    return jwt.decode(token, PyJWK(keypair.public_jwk).key, algorithms=["RS256"], **kwargs)


def test_jwk_publico_tiene_el_formato_de_identity(keypair):
    assert set(keypair.public_jwk) == {"kty", "kid", "use", "alg", "n", "e"}
    assert keypair.public_jwk["kty"] == "RSA"
    assert keypair.public_jwk["kid"] == "k1"
    assert keypair.public_jwk["alg"] == "RS256"
    assert keypair.jwks == {"keys": [keypair.public_jwk]}


def test_token_emitido_se_decodifica_con_el_jwk_publico(keypair):
    token = issue_token(keypair, sub="u-1", roles=["customer", "admin"])

    claims = _decode(token, keypair, issuer="identity")
    assert claims["sub"] == "u-1"
    assert claims["roles"] == ["customer", "admin"]
    assert claims["exp"] - claims["iat"] == 900
    assert isinstance(claims["jti"], str) and claims["jti"]
    assert jwt.get_unverified_header(token) == {"alg": "RS256", "typ": "JWT", "kid": "k1"}


def test_overrides_se_reflejan_en_el_token(keypair):
    now = time.time()
    token = issue_token(
        keypair,
        sub="u-2",
        roles=["catalog:moderator"],
        ttl_seconds=60,
        issued_at=now,
        iss="otro",
        kid="k9",
        jti="fijo",
        extra="x",
    )

    claims = _decode(token, keypair, issuer="otro")
    assert claims["iat"] == int(now) and claims["exp"] == int(now + 60)
    assert claims["jti"] == "fijo" and claims["extra"] == "x"
    assert claims["roles"] == ["catalog:moderator"]
    assert jwt.get_unverified_header(token)["kid"] == "k9"


def test_token_vencido_y_claims_omitidos(keypair):
    token = issue_token(keypair, ttl_seconds=-120, omit=["roles"])

    claims = _decode(token, keypair, options={"verify_exp": False})
    assert "roles" not in claims
    assert claims["exp"] < time.time() - 100


def test_sin_kid_y_otros_algoritmos(keypair):
    assert "kid" not in jwt.get_unverified_header(issue_token(keypair, kid=None))
    assert jwt.get_unverified_header(issue_token(None, alg="none"))["alg"] == "none"
    hs = issue_token(b"s" * 32, alg="HS256")
    assert jwt.decode(hs, b"s" * 32, algorithms=["HS256"], options={"verify_exp": False})["sub"] == "u-test"


def test_cada_par_es_distinto():
    assert generate_keypair().public_jwk["n"] != generate_keypair().public_jwk["n"]


def test_issue_service_token(keypair):
    from ticketera_auth.testing import issue_service_token

    claims = _decode(issue_service_token(keypair, "sales", ["payments:client"]), keypair, issuer="identity")

    assert claims["sub"] == "svc:sales" and claims["roles"] == ["payments:client"]
    assert claims["token_use"] == "service" and claims["exp"] - claims["iat"] == 300


async def test_fake_token_endpoint_responde_como_identity(keypair):
    import httpx

    from ticketera_auth.testing import fake_token_endpoint

    identity = fake_token_endpoint(keypair, {"sales": ("secreto-de-sales-123", ["payments:client"])})
    async with httpx.AsyncClient(transport=identity) as client:
        ok = await client.post(
            "http://id/token", data={"grant_type": "client_credentials"}, auth=("sales", "secreto-de-sales-123")
        )
        mal = await client.post("http://id/token", data={"grant_type": "client_credentials"}, auth=("sales", "otro"))
        grant = await client.post(
            "http://id/token", data={"grant_type": "password"}, auth=("sales", "secreto-de-sales-123")
        )

    assert ok.status_code == 200 and _decode(ok.json()["access_token"], keypair)["sub"] == "svc:sales"
    assert (mal.status_code, mal.json()) == (401, {"error": "invalid_client"})
    assert grant.json() == {"error": "unsupported_grant_type"}
    assert len(identity.requests) == 3
