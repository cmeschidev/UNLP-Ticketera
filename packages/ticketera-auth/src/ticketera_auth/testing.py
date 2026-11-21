"""Utilidades para que los servicios testeen su autenticación sin levantar identity.

```python
from ticketera_auth import JwtAuthenticator, load_config
from ticketera_auth.testing import StaticKeyProvider, generate_keypair, issue_token

keypair = generate_keypair()
authenticator = JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider([keypair.public_jwk]))
token = issue_token(keypair, sub="u-1", roles=["event_owner"])
```
"""

import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from ticketera_auth.config import DEFAULT_ISSUER
from ticketera_auth.keys import StaticKeyProvider

__all__ = ["StaticKeyProvider", "TestKeypair", "generate_keypair", "issue_token"]

_DEFAULT = object()
_HMAC = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}


@dataclass(frozen=True)
class TestKeypair:
    __test__ = False  # no es una clase de tests para pytest

    kid: str
    private_key: rsa.RSAPrivateKey
    public_jwk: dict[str, str]

    @property
    def public_pem(self) -> bytes:
        return self.private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    @property
    def jwks(self) -> dict[str, list[dict[str, str]]]:
        """Documento JWKS con la clave pública, como lo publica identity."""
        return {"keys": [self.public_jwk]}


def generate_keypair(kid: str = "test") -> TestKeypair:
    """Genera un par RSA 2048 y su JWK público (`kty`, `kid`, `use`, `alg`, `n`, `e`)."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_jwk = {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256", "n": jwk["n"], "e": jwk["e"]}
    return TestKeypair(kid=kid, private_key=private_key, public_jwk=public_jwk)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _encode_unchecked(payload: Mapping[str, Any], header: Mapping[str, Any], alg: str, key: Any) -> str:
    """Firma `none`/`HS*` a mano: PyJWT no deja usar una clave pública PEM como secreto HMAC."""
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(payload).encode())}"
    if alg == "none":
        return f"{signing_input}."
    secret = key if isinstance(key, bytes) else str(key).encode()
    signature = hmac.new(secret, signing_input.encode("ascii"), _HMAC[alg]).digest()
    return f"{signing_input}.{_b64(signature)}"


def issue_token(
    signing_key: TestKeypair | rsa.RSAPrivateKey | bytes | str | None,
    *,
    sub: str = "u-test",
    roles: Iterable[str] = ("customer",),
    ttl_seconds: float = 900,
    issued_at: float | None = None,
    iss: str = DEFAULT_ISSUER,
    kid: Any = _DEFAULT,
    alg: str = "RS256",
    omit: Iterable[str] = (),
    **claims: Any,
) -> str:
    """Emite un access token con los claims de identity.

    - `ttl_seconds` negativo emite un token ya vencido; `issued_at` fija el `iat` (epoch).
    - `kid` por defecto es el del `TestKeypair` (o `"test"`); `kid=None` lo omite del header.
    - `alg` permite `none` o `HS256` (con `signing_key` como secreto) para probar rechazos.
    - `omit` quita claims (`omit=["roles"]`) y `**claims` agrega o reemplaza otros.
    """
    now = time.time() if issued_at is None else issued_at
    payload: dict[str, Any] = {
        "sub": sub,
        "roles": list(roles),
        "iat": int(now),
        "exp": int(now + ttl_seconds),
        "iss": iss,
        "jti": uuid.uuid4().hex,
        **claims,
    }
    for name in omit:
        payload.pop(name, None)

    if isinstance(signing_key, TestKeypair):
        default_kid, key = signing_key.kid, signing_key.private_key
    else:
        default_kid, key = "test", signing_key
    kid = default_kid if kid is _DEFAULT else kid

    header: dict[str, Any] = {"alg": alg, "typ": "JWT"}
    if kid is not None:
        header["kid"] = kid
    if alg == "none" or alg in _HMAC:
        return _encode_unchecked(payload, header, alg, key)
    return jwt.encode(payload, key, algorithm=alg, headers={k: v for k, v in header.items() if k != "alg"})
