"""Utilidades para que los servicios testeen su autenticación sin levantar identity.

```python
from ticketera_auth import JwtAuthenticator, load_config
from ticketera_auth.testing import StaticKeyProvider, generate_keypair, issue_token

keypair = generate_keypair()
authenticator = JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider([keypair.public_jwk]))
token = issue_token(keypair, sub="u-1", roles=["event_owner"])

# token de servicio y un identity simulado para el cliente de tokens
service_token = issue_service_token(keypair, "sales", ["payments:client"])
identity = fake_token_endpoint(keypair, {"sales": ("secreto-de-sales-123", ["payments:client"])})
provider = ServiceTokenProvider(config, transport=identity)  # identity.requests cuenta los pedidos
```
"""

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from ticketera_auth.config import DEFAULT_ISSUER
from ticketera_auth.keys import StaticKeyProvider

__all__ = [
    "FakeTokenEndpoint",
    "StaticKeyProvider",
    "TestKeypair",
    "fake_token_endpoint",
    "generate_keypair",
    "issue_service_token",
    "issue_token",
]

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


def issue_service_token(
    signing_key: TestKeypair | rsa.RSAPrivateKey,
    client_id: str = "sales",
    roles: Iterable[str] = ("payments:client",),
    *,
    ttl_seconds: float = 300,
    **claims: Any,
) -> str:
    """Emite un token de servicio como el de identity (`sub` `svc:<client_id>`, `token_use` `service`)."""
    return issue_token(
        signing_key, sub=f"svc:{client_id}", roles=roles, ttl_seconds=ttl_seconds, token_use="service", **claims
    )


class FakeTokenEndpoint(httpx.MockTransport):
    """`POST /api/v1/oauth/token` simulado: responde como identity y cuenta los pedidos.

    - `clients`: `{client_id: (secreto, roles)}`; credenciales por HTTP Basic o en el cuerpo.
    - `down=True` simula identity caído (error de conexión); `status`/`error` fuerzan una respuesta.
    - `delay` (segundos) demora cada respuesta, para probar pedidos concurrentes.
    """

    def __init__(
        self,
        keypair: TestKeypair,
        clients: Mapping[str, tuple[str, Iterable[str]]],
        *,
        expires_in: int = 300,
        delay: float = 0,
    ) -> None:
        self.keypair = keypair
        self.clients = {cid: (secret, list(roles)) for cid, (secret, roles) in clients.items()}
        self.expires_in = expires_in
        self.delay = delay
        self.down = False
        self.requests: list[httpx.Request] = []
        self.issued: list[str] = []
        super().__init__(self._handle)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.down:
            raise httpx.ConnectError("identity no responde", request=request)
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        client_id, secret = form.get("client_id"), form.get("client_secret")
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            try:
                client_id, _, secret = base64.b64decode(auth[6:]).decode().partition(":")
            except (binascii.Error, UnicodeDecodeError):
                return httpx.Response(400, json={"error": "invalid_request"})
        if form.get("grant_type") != "client_credentials":
            return httpx.Response(400, json={"error": "unsupported_grant_type"})
        registrado = self.clients.get(client_id or "")
        if registrado is None or registrado[0] != secret:
            return httpx.Response(401, json={"error": "invalid_client"})
        token = issue_service_token(self.keypair, client_id, registrado[1], ttl_seconds=self.expires_in)
        self.issued.append(token)
        return httpx.Response(200, json={"access_token": token, "token_type": "Bearer", "expires_in": self.expires_in})


def fake_token_endpoint(
    keypair: TestKeypair, clients: Mapping[str, tuple[str, Iterable[str]]], **kwargs: Any
) -> FakeTokenEndpoint:
    """Transporte httpx que simula el endpoint de token de identity (ver `FakeTokenEndpoint`)."""
    return FakeTokenEndpoint(keypair, clients, **kwargs)
