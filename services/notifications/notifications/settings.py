"""Configuración de notifications por variables de entorno (valores por defecto para el compose local).

Un valor inválido hace fallar el arranque con un `SettingsError` que nombra la variable.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass


class SettingsError(ValueError):
    """Una variable tiene un valor inválido. El mensaje nombra la variable."""


def _str(env: Mapping[str, str], name: str, default: str) -> str:
    raw = (env.get(name) or "").strip()
    return raw or default


def _url(env: Mapping[str, str], name: str, default: str) -> str:
    raw = _str(env, name, default)
    if not raw.startswith(("http://", "https://")):
        raise SettingsError(f"{name} debe ser una URL http:// o https:// (valor recibido: {raw!r})")
    return raw.rstrip("/")


def _int(env: Mapping[str, str], name: str, default: int, *, minimo: int = 1) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un entero mayor o igual que {minimo} (valor recibido: {raw!r})") from None
    if value < minimo:
        raise SettingsError(f"{name} debe ser un entero mayor o igual que {minimo} (valor recibido: {raw!r})")
    return value


@dataclass(frozen=True)
class NotificationsSettings:
    database_url: str = "postgresql+psycopg://notifications:notifications@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    # Canal email (en el compose, Mailpit)
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_timeout_segundos: int = 5
    remitente: str = "tiketeAR <no-responder@tiketear.local>"
    # identity: contacto de los destinatarios y enlaces de la interfaz
    identity_url: str = "http://identity:8001"
    identity_ui_url: str = "http://localhost:3001"
    identity_timeout_segundos: int = 2
    # Entrega y consumo
    intervalo_entrega_segundos: int = 10
    backoff_segundos: int = 30
    max_intentos: int = 6
    reclamo_segundos: int = 60
    lote_entrega: int = 20


def load_settings(env: Mapping[str, str] | None = None) -> NotificationsSettings:
    env = os.environ if env is None else env
    d = NotificationsSettings()
    return NotificationsSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        smtp_host=_str(env, "NOTIFICATIONS_SMTP_HOST", d.smtp_host),
        smtp_port=_int(env, "NOTIFICATIONS_SMTP_PORT", d.smtp_port),
        smtp_timeout_segundos=_int(env, "NOTIFICATIONS_SMTP_TIMEOUT_SEGUNDOS", d.smtp_timeout_segundos),
        remitente=_str(env, "NOTIFICATIONS_REMITENTE", d.remitente),
        identity_url=_url(env, "NOTIFICATIONS_IDENTITY_URL", d.identity_url),
        identity_ui_url=_url(env, "AUTH_IDENTITY_UI_URL", d.identity_ui_url),
        identity_timeout_segundos=_int(env, "NOTIFICATIONS_IDENTITY_TIMEOUT_SEGUNDOS", d.identity_timeout_segundos),
        intervalo_entrega_segundos=_int(env, "NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS", d.intervalo_entrega_segundos),
        backoff_segundos=_int(env, "NOTIFICATIONS_BACKOFF_SEGUNDOS", d.backoff_segundos),
        max_intentos=_int(env, "NOTIFICATIONS_MAX_INTENTOS", d.max_intentos),
        reclamo_segundos=_int(env, "NOTIFICATIONS_RECLAMO_SEGUNDOS", d.reclamo_segundos),
        lote_entrega=_int(env, "NOTIFICATIONS_LOTE_ENTREGA", d.lote_entrega),
    )
