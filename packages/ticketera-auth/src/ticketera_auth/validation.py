"""Fuente y validación del access token.

El token, o cualquier parte de él, nunca se loguea ni aparece en un mensaje de error: un
rechazo se describe solo con su motivo (`RejectionReason`).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from ticketera_auth.keys import ALGORITHM, KeyNotFound, KeyProvider, KeysUnavailable
from ticketera_auth.principal import Principal, PrincipalKind, TokenSource

ACCESS_TOKEN_COOKIE = "access_token"
LEEWAY_SECONDS = 30
REQUIRED_CLAIMS = ("sub", "roles", "iat", "exp", "jti")
# Claim `token_use`: sin claim (o `user`) es un token de usuario; `service`, uno de servicio.
TOKEN_USE = {None: PrincipalKind.USUARIO, "user": PrincipalKind.USUARIO, "service": PrincipalKind.SERVICIO}


class RejectionReason(StrEnum):
    EXPIRED = "expired"
    INVALID = "invalid"
    KEYS_UNAVAILABLE = "keys_unavailable"
    ORIGIN_NOT_ALLOWED = "origin_not_allowed"
    TOKEN_TYPE_NOT_ALLOWED = "token_type_not_allowed"


@dataclass(frozen=True)
class Rejection:
    reason: RejectionReason


@dataclass(frozen=True)
class ExtractedToken:
    token: str
    source: TokenSource

    def __repr__(self) -> str:  # el token no tiene que aparecer en ningún log ni traceback
        return f"ExtractedToken(source={self.source.value!r})"


def parse_cookie_header(cookie_header: str | None) -> dict[str, str]:
    """Parsea un header `Cookie` (`a=1; b=2`) de forma tolerante.

    No usa `http.cookies.SimpleCookie` porque deja de parsear todo el header si encuentra una
    cookie con caracteres que no acepta, y en el navegador conviven cookies de otras apps del
    mismo host. Si una cookie se repite, gana la primera (la de `Path` más específico).
    """
    cookies: dict[str, str] = {}
    if not cookie_header:
        return cookies
    for chunk in cookie_header.split(";"):
        name, sep, value = chunk.partition("=")
        name = name.strip()
        if not sep or not name or name in cookies:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        cookies[name] = value
    return cookies


def extract_token(headers: Mapping[str, str]) -> ExtractedToken | Rejection | None:
    """Obtiene el access token de los headers del request (nombres en minúsculas).

    - Con header `authorization`, debe ser `Bearer <token>`; si no, `Rejection(INVALID)` sin
      mirar la cookie.
    - Sin header, se usa la cookie `access_token` (vacía cuenta como ausente).
    - Sin ninguno de los dos, `None`: el request es anónimo.
    """
    authorization = headers.get("authorization")
    if authorization is not None:
        scheme, _, token = authorization.strip().partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token or " " in token:
            return Rejection(RejectionReason.INVALID)
        return ExtractedToken(token, TokenSource.HEADER)

    token = parse_cookie_header(headers.get("cookie")).get(ACCESS_TOKEN_COOKIE)
    if token:
        return ExtractedToken(token, TokenSource.COOKIE)
    return None


class TokenValidator:
    """Valida access tokens RS256 de identity con las claves de un `KeyProvider`."""

    def __init__(self, key_provider: KeyProvider, *, issuer: str, leeway: float = LEEWAY_SECONDS) -> None:
        self.key_provider = key_provider
        self.issuer = issuer
        self.leeway = leeway

    async def validate(self, token: str, source: TokenSource = TokenSource.HEADER) -> Principal | Rejection:
        invalid = Rejection(RejectionReason.INVALID)
        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError:
            return invalid
        kid = header.get("kid")
        # Solo RS256: un token `none` o `HS256` se rechaza sin intentar otro algoritmo.
        if header.get("alg") != ALGORITHM or not isinstance(kid, str) or not kid:
            return invalid

        try:
            key = await self.key_provider.get_key(kid)
        except KeyNotFound:
            return invalid
        except KeysUnavailable:
            return Rejection(RejectionReason.KEYS_UNAVAILABLE)

        try:
            claims = jwt.decode(
                token,
                key.key,
                algorithms=[ALGORITHM],
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": list(REQUIRED_CLAIMS), "verify_aud": False},
            )
        except ExpiredSignatureError:
            return Rejection(RejectionReason.EXPIRED)
        except InvalidTokenError:
            return invalid

        sub, roles, jti = claims.get("sub"), claims.get("roles"), claims.get("jti")
        if not isinstance(sub, str) or not sub or not isinstance(jti, str) or not jti:
            return invalid
        if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
            return invalid
        token_use = claims.get("token_use")
        kind = TOKEN_USE.get(token_use) if token_use is None or isinstance(token_use, str) else None
        if kind is None:
            return invalid
        # Los servicios mandan su token solo en el header: uno de servicio en la cookie no vale.
        if kind is PrincipalKind.SERVICIO and source is TokenSource.COOKIE:
            return invalid
        email = claims.get("email")
        email = email if isinstance(email, str) and kind is PrincipalKind.USUARIO else ""
        return Principal(user_id=sub, roles=frozenset(roles), jti=jti, source=source, kind=kind, email=email)
