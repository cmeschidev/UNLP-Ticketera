"""Configuración de identity por variables de entorno (valores por defecto para el compose local)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from identity.domain.cliente_servicio import roles_de_servicio, validar_client_id
from identity.domain.errors import DatoInvalido
from identity.domain.values import ADMIN, Rol

SECRETO_MINIMO = 16
ROLE_MANAGER = "identity:role_manager"  # rol de servicio para pedir y quitar roles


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
class ConfigClienteServicio:
    """Un cliente de servicio declarado por variables de entorno. El secreto no sale en el repr."""

    client_id: str
    secret: str = field(repr=False)
    roles: frozenset[str]
    managed_roles: frozenset[str] = frozenset()  # roles que puede pedir y quitar a un usuario


def env_prefix(client_id: str) -> str:
    """`payments-simulador` -> `SERVICE_CLIENT_PAYMENTS_SIMULADOR`."""
    return "SERVICE_CLIENT_" + client_id.upper().replace("-", "_")


def _managed_roles(env: Mapping[str, str], prefix: str, roles: frozenset[str]) -> frozenset[str]:
    name = f"{prefix}_MANAGED_ROLES"
    raw = [r.strip() for r in (env.get(name) or "").split(",") if r.strip()]
    try:
        managed = frozenset(Rol.crear(r).valor for r in raw)
    except DatoInvalido as exc:
        raise SettingsError(f"{name}: {exc.mensaje}") from None
    if ADMIN in managed:
        raise SettingsError(f"{name}: un servicio no puede administrar el rol {ADMIN!r}")
    if managed and ROLE_MANAGER not in roles:
        raise SettingsError(f"{name}: el cliente necesita el rol {ROLE_MANAGER!r} en {prefix}_ROLES")
    return managed


def _service_clients(env: Mapping[str, str]) -> tuple[ConfigClienteServicio, ...]:
    raw = (env.get("SERVICE_CLIENTS") or "").strip()
    ids = [i.strip() for i in raw.split(",") if i.strip()]
    if len(set(ids)) != len(ids):
        raise SettingsError(f"SERVICE_CLIENTS tiene client_id repetidos (valor recibido: {raw!r})")
    clientes = []
    for client_id in ids:
        try:
            validar_client_id(client_id)
        except DatoInvalido as exc:
            raise SettingsError(f"SERVICE_CLIENTS: {client_id!r} no es válido. {exc.mensaje}") from None
        prefix = env_prefix(client_id)
        secret = (env.get(f"{prefix}_SECRET") or "").strip()
        if not secret:
            raise SettingsError(f"{prefix}_SECRET es obligatoria para el cliente de servicio {client_id!r}")
        if len(secret) < SECRETO_MINIMO:
            raise SettingsError(f"{prefix}_SECRET debe tener al menos {SECRETO_MINIMO} caracteres")
        roles_raw = [r.strip() for r in (env.get(f"{prefix}_ROLES") or "").split(",") if r.strip()]
        if not roles_raw:
            raise SettingsError(f"{prefix}_ROLES debe tener al menos un rol <servicio>:<rol>")
        try:
            roles = roles_de_servicio(roles_raw)
        except DatoInvalido as exc:
            raise SettingsError(f"{prefix}_ROLES: {exc.mensaje}") from None
        clientes.append(ConfigClienteServicio(client_id, secret, roles, _managed_roles(env, prefix, roles)))
    return tuple(clientes)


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
    service_clients: tuple[ConfigClienteServicio, ...] = ()
    service_token_ttl_seconds: int = 300
    notifications_url: str = "http://notifications:8005"
    # Cliente de servicio con el que identity firma su propio token para notifications
    notifications_client_id: str = "identity"
    # Límite de login (Redis, ventana fija): se puede subir para el stress test, nunca apagar
    login_intentos_por_ip: int = 30
    login_ventana_ip_segundos: int = 60
    login_fallos_por_email: int = 5
    login_ventana_email_segundos: int = 900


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
        service_clients=_service_clients(env),
        service_token_ttl_seconds=_int(env, "SERVICE_TOKEN_TTL_SECONDS", d.service_token_ttl_seconds),
        notifications_url=_str(env, "NOTIFICATIONS_URL", d.notifications_url),
        login_intentos_por_ip=_int(env, "LOGIN_INTENTOS_POR_IP", d.login_intentos_por_ip),
        login_ventana_ip_segundos=_int(env, "LOGIN_VENTANA_IP_SEGUNDOS", d.login_ventana_ip_segundos),
        login_fallos_por_email=_int(env, "LOGIN_FALLOS_POR_EMAIL", d.login_fallos_por_email),
        login_ventana_email_segundos=_int(env, "LOGIN_VENTANA_EMAIL_SEGUNDOS", d.login_ventana_email_segundos),
    )
