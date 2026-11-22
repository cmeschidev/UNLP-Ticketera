"""Configuración de la autenticación, leída de variables de entorno `AUTH_*`.

Todos los valores tienen un default que funciona con el `docker-compose.yml` local: el JWKS se
consulta de servicio a servicio (nombre del contenedor `identity`) y las URLs que sigue el
navegador usan `localhost`.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache

DEFAULT_ISSUER = "identity"
DEFAULT_JWKS_URL = "http://identity:8001/api/v1/auth/jwks"
DEFAULT_IDENTITY_PUBLIC_URL = "http://localhost:8001"
DEFAULT_IDENTITY_UI_URL = "http://localhost:3001"
DEFAULT_ALLOWED_ORIGINS = frozenset(f"http://localhost:{port}" for port in range(3001, 3010))


class AuthConfigError(ValueError):
    """Una variable `AUTH_*` tiene un valor inválido. El mensaje nombra la variable."""


@dataclass(frozen=True)
class AuthConfig:
    issuer: str = DEFAULT_ISSUER
    jwks_url: str = DEFAULT_JWKS_URL
    jwks_ttl_seconds: float = 300
    jwks_min_interval_seconds: float = 30
    jwks_timeout_seconds: float = 2
    identity_public_url: str = DEFAULT_IDENTITY_PUBLIC_URL
    identity_ui_url: str = DEFAULT_IDENTITY_UI_URL
    allowed_origins: frozenset[str] = field(default=DEFAULT_ALLOWED_ORIGINS)


def _get(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name)
    if value is None or not value.strip():
        return None
    return value.strip()


def _positive_number(env: Mapping[str, str], name: str, default: float) -> float:
    raw = _get(env, name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise AuthConfigError(f"{name} debe ser un número positivo de segundos (valor recibido: {raw!r})") from None
    if not value > 0 or value == float("inf"):
        raise AuthConfigError(f"{name} debe ser un número positivo de segundos (valor recibido: {raw!r})")
    return value


def _url(env: Mapping[str, str], name: str, default: str) -> str:
    raw = _get(env, name)
    if raw is None:
        return default
    if not raw.startswith(("http://", "https://")):
        raise AuthConfigError(f"{name} debe ser una URL http:// o https:// (valor recibido: {raw!r})")
    return raw.rstrip("/")


def _origins(env: Mapping[str, str], name: str) -> frozenset[str]:
    raw = _get(env, name)
    if raw is None:
        return DEFAULT_ALLOWED_ORIGINS
    origins = frozenset(o.strip().rstrip("/") for o in raw.split(",") if o.strip())
    for origin in origins:
        if not origin.startswith(("http://", "https://")):
            raise AuthConfigError(
                f"{name} debe ser una lista de orígenes http(s) separados por comas (valor inválido: {origin!r})"
            )
    return origins


def load_config(env: Mapping[str, str] | None = None) -> AuthConfig:
    """Lee las variables `AUTH_*` (por defecto de `os.environ`).

    Lanza `AuthConfigError` con el nombre de la variable si un valor es inválido.
    """
    env = os.environ if env is None else env
    return AuthConfig(
        issuer=_get(env, "AUTH_ISSUER") or DEFAULT_ISSUER,
        jwks_url=_url(env, "AUTH_JWKS_URL", DEFAULT_JWKS_URL),
        jwks_ttl_seconds=_positive_number(env, "AUTH_JWKS_TTL_SECONDS", 300),
        jwks_min_interval_seconds=_positive_number(env, "AUTH_JWKS_MIN_INTERVAL_SECONDS", 30),
        jwks_timeout_seconds=_positive_number(env, "AUTH_JWKS_TIMEOUT_SECONDS", 2),
        identity_public_url=_url(env, "AUTH_IDENTITY_PUBLIC_URL", DEFAULT_IDENTITY_PUBLIC_URL),
        identity_ui_url=_url(env, "AUTH_IDENTITY_UI_URL", DEFAULT_IDENTITY_UI_URL),
        allowed_origins=_origins(env, "AUTH_ALLOWED_ORIGINS"),
    )


@lru_cache(maxsize=1)
def get_auth_config() -> AuthConfig:
    """Configuración del proceso, leída una sola vez.

    Es también la dependencia FastAPI que usan `current_user` y `require_roles`: en los tests
    se reemplaza con `app.dependency_overrides[get_auth_config]`.
    """
    return load_config()
