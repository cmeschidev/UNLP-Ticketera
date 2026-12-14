"""Configuración de notifications por variables de entorno (valores por defecto para el compose local).

Un valor inválido hace fallar el arranque con un `SettingsError` que nombra la variable.
"""

import base64
import binascii
import os
from collections.abc import Mapping
from dataclasses import dataclass

# Clave Fernet SOLO para desarrollo (la usa el compose local): en otro entorno, definir
# NOTIFICATIONS_CLAVE_CIFRADO con claves propias (`Fernet.generate_key()`).
CLAVE_CIFRADO_DESARROLLO = "PWlAKk5zHZHWHrvkPnWpH7FT_O4nCO2y6sico1nu6t8="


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


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "si", "sí", "yes"):
        return True
    if raw in ("0", "false", "no"):
        return False
    raise SettingsError(f"{name} debe ser true o false (valor recibido: {raw!r})")


def _claves_fernet(env: Mapping[str, str], name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Una o varias claves Fernet separadas por coma: la primera cifra, todas descifran (rotación)."""
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    claves = tuple(c.strip() for c in raw.split(",") if c.strip())
    if not claves:
        raise SettingsError(f"{name} no tiene ninguna clave")
    for clave in claves:
        try:
            ok = len(base64.urlsafe_b64decode(clave.encode())) == 32
        except (binascii.Error, ValueError):
            ok = False
        if not ok:
            raise SettingsError(
                f"{name} debe tener claves Fernet válidas (base64 url-safe de 32 bytes), separadas por coma"
            )
    return claves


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
    # catalog: link a la cartelera (`/events`) en la bienvenida
    catalog_ui_url: str = "http://localhost:3002"
    # Entrega y consumo
    intervalo_entrega_segundos: int = 10
    backoff_segundos: int = 30
    max_intentos: int = 6
    reclamo_segundos: int = 60
    # Leer también los streams de la Etapa III (`sales.cortesia`), para probar las cortesías a mano
    consumir_etapa_iii: bool = False
    lote_entrega: int = 20
    # Secretos de los envíos pendientes (MultiFernet)
    claves_cifrado: tuple[str, ...] = (CLAVE_CIFRADO_DESARROLLO,)
    # Canal SMS (en el compose, el gateway simulado del propio servicio)
    sms_url: str = "http://localhost:8005/fake-sms/api"
    sms_timeout_segundos: int = 3
    sms_simulador: bool = True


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
        catalog_ui_url=_url(env, "TICKETERA_CATALOG_UI_URL", d.catalog_ui_url),
        intervalo_entrega_segundos=_int(env, "NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS", d.intervalo_entrega_segundos),
        backoff_segundos=_int(env, "NOTIFICATIONS_BACKOFF_SEGUNDOS", d.backoff_segundos),
        max_intentos=_int(env, "NOTIFICATIONS_MAX_INTENTOS", d.max_intentos),
        reclamo_segundos=_int(env, "NOTIFICATIONS_RECLAMO_SEGUNDOS", d.reclamo_segundos),
        consumir_etapa_iii=_bool(env, "NOTIFICATIONS_CONSUMIR_ETAPA_III", d.consumir_etapa_iii),
        lote_entrega=_int(env, "NOTIFICATIONS_LOTE_ENTREGA", d.lote_entrega),
        claves_cifrado=_claves_fernet(env, "NOTIFICATIONS_CLAVE_CIFRADO", d.claves_cifrado),
        sms_url=_url(env, "NOTIFICATIONS_SMS_URL", d.sms_url),
        sms_timeout_segundos=_int(env, "NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS", d.sms_timeout_segundos),
        sms_simulador=_bool(env, "NOTIFICATIONS_SMS_SIMULADOR", d.sms_simulador),
    )
