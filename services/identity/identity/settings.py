"""Configuración de identity por variables de entorno (valores por defecto para el compose local)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


class SettingsError(ValueError):
    """Una variable tiene un valor inválido. El mensaje nombra la variable."""


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un entero positivo (valor recibido: {raw!r})") from None
    if value <= 0:
        raise SettingsError(f"{name} debe ser un entero positivo (valor recibido: {raw!r})")
    return value


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "si", "sí"):
        return True
    if raw in ("0", "false", "no"):
        return False
    raise SettingsError(f"{name} debe ser true o false (valor recibido: {raw!r})")


def _str(env: Mapping[str, str], name: str, default: str | None) -> str | None:
    raw = (env.get(name) or "").strip()
    return raw or default


@dataclass(frozen=True)
class IdentitySettings:
    database_url: str = "postgresql+psycopg://identity:identity@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_seconds: int = 604800
    refresh_reuse_grace_seconds: int = 30
    signing_key_path: str = "/data/keys/signing.pem"
    cookie_secure: bool = False
    cookie_domain: str | None = None
    admin_email: str = "admin@ticketera.local"
    admin_password: str = "admin1234"
    admin_nombre: str = "Administrador"
    demo_data: bool = True


def load_settings(env: Mapping[str, str] | None = None) -> IdentitySettings:
    env = os.environ if env is None else env
    d = IdentitySettings()
    return IdentitySettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        access_token_ttl_seconds=_int(env, "ACCESS_TOKEN_TTL_SECONDS", d.access_token_ttl_seconds),
        refresh_token_ttl_seconds=_int(env, "REFRESH_TOKEN_TTL_SECONDS", d.refresh_token_ttl_seconds),
        refresh_reuse_grace_seconds=_int(env, "REFRESH_REUSE_GRACE_SECONDS", d.refresh_reuse_grace_seconds),
        signing_key_path=_str(env, "SIGNING_KEY_PATH", d.signing_key_path),
        cookie_secure=_bool(env, "COOKIE_SECURE", d.cookie_secure),
        cookie_domain=_str(env, "COOKIE_DOMAIN", None),
        admin_email=_str(env, "ADMIN_EMAIL", d.admin_email),
        admin_password=_str(env, "ADMIN_PASSWORD", d.admin_password),
        admin_nombre=_str(env, "ADMIN_NOMBRE", d.admin_nombre),
        demo_data=_bool(env, "DEMO_DATA", d.demo_data),
    )
