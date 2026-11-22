"""Hash de contraseñas (Argon2id), clave de firma RSA persistente y emisión de access tokens."""

import base64
import hashlib
import json
import os
import tempfile
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from ticketera_logging import get_logger

from identity.application.ports import AccessToken

log = get_logger("identity.security")


class Argon2Hasher:
    """Argon2id con los parámetros por defecto de argon2-cffi (RFC 9106, perfil de baja memoria)."""

    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        self._hasher = hasher or PasswordHasher()

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False


# --- Clave de firma -----------------------------------------------------------------------------


@contextmanager
def _file_lock(path: Path):
    """Lock exclusivo entre procesos (`flock` en Linux; `msvcrt.locking` en Windows)."""
    with open(path, "a+b") as fh:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def load_or_create_signing_key(path: str | os.PathLike) -> rsa.RSAPrivateKey:
    """Carga la clave RSA de `path` o, si no existe, genera una de 2048 bits.

    La generación toma un lock y escribe a un archivo temporal que se renombra de forma atómica:
    dos procesos que arrancan a la vez terminan usando la misma clave.
    """
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with _file_lock(path.with_name(path.name + ".lock")):
            if not path.exists():
                key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
                pem = key.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
                )
                fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".signing-", suffix=".tmp")
                try:
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(pem)
                    os.chmod(tmp, 0o600)
                    os.replace(tmp, path)
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                log.info("clave_de_firma_generada", path=str(path))
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError(f"{path} no contiene una clave privada RSA")
    return key


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def public_jwk(key: rsa.RSAPrivateKey) -> dict[str, str]:
    """JWK público con `kid` = thumbprint RFC 7638 (SHA-256, base64url). Sin partes privadas."""
    jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    canonical = json.dumps({"e": jwk["e"], "kty": "RSA", "n": jwk["n"]}, separators=(",", ":"), sort_keys=True)
    kid = _b64(hashlib.sha256(canonical.encode("utf-8")).digest())
    return {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256", "n": jwk["n"], "e": jwk["e"]}


class JwtTokenIssuer:
    """Emite access tokens RS256 con los claims del contrato de `ticketera-auth`."""

    def __init__(
        self,
        key: rsa.RSAPrivateKey,
        *,
        issuer: str = "identity",
        ttl_seconds: int = 900,
        service_ttl_seconds: int = 300,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._key = key
        self.jwk = public_jwk(key)
        self.kid = self.jwk["kid"]
        self.issuer = issuer
        self.ttl_seconds = ttl_seconds
        self.service_ttl_seconds = service_ttl_seconds
        self._now = now

    @property
    def jwks(self) -> dict[str, list[dict[str, str]]]:
        return {"keys": [self.jwk]}

    def _firmar(self, sub: str, roles, ttl: int, extra: dict | None = None) -> AccessToken:
        iat = int(self._now())
        claims = {
            "sub": sub,
            "roles": sorted(roles),
            "iat": iat,
            "exp": iat + ttl,
            "iss": self.issuer,
            "jti": str(uuid.uuid4()),
            **(extra or {}),
        }
        token = jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": self.kid})
        return AccessToken(token, ttl)

    def emitir(self, usuario_id: str, roles) -> AccessToken:
        """Token de usuario: sin `token_use` (`ticketera-auth` lo trata como token de usuario)."""
        return self._firmar(usuario_id, roles, self.ttl_seconds)

    def emitir_servicio(self, sub: str, roles) -> AccessToken:
        """Token de servicio: `sub` `svc:<client_id>`, `token_use` `service` y vigencia corta."""
        return self._firmar(sub, roles, self.service_ttl_seconds, {"token_use": "service"})
