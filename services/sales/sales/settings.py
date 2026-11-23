"""Configuración de sales por variables de entorno (valores por defecto para el compose local).

Un valor inválido hace fallar el arranque con un `SettingsError` que nombra la variable. Las
credenciales del cliente de servicio (`SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET`,
`AUTH_TOKEN_URL`) las lee `ticketera_auth.load_service_client_config`.
"""

import os
import uuid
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


def _positivo(env: Mapping[str, str], name: str, default: float) -> float:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un número mayor que 0 (valor recibido: {raw!r})") from None
    if not value > 0 or value == float("inf"):
        raise SettingsError(f"{name} debe ser un número mayor que 0 (valor recibido: {raw!r})")
    return value


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "si", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise SettingsError(f"{name} debe ser true o false (valor recibido: {raw!r})")


def _uuid(env: Mapping[str, str], name: str, default: uuid.UUID) -> uuid.UUID:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un UUID (valor recibido: {raw!r})") from None


def _entero_positivo(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un entero mayor que 0 (valor recibido: {raw!r})") from None
    if value <= 0:
        raise SettingsError(f"{name} debe ser un entero mayor que 0 (valor recibido: {raw!r})")
    return value


DEMO_OWNER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")


@dataclass(frozen=True)
class SalesSettings:
    database_url: str = "postgresql+psycopg://sales:sales@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    catalog_api_url: str = "http://catalog:8002"
    catalog_timeout_seconds: float = 5.0
    demo_seed: bool = True
    demo_owner_id: uuid.UUID = DEMO_OWNER_ID
    # Reservas (design D3, D5, D6 y D11).
    reserva_ttl_minutos: int = 10
    reserva_job_intervalo_segundos: int = 60
    reserva_max_entradas: int = 10
    reserva_lock_espera_ms: int = 1000
    # Checkout y pagos (design D4, D9 y D16 de etapa1-sales-checkout).
    payments_api_url: str = "http://payments:8004"
    payments_timeout_seconds: float = 5.0
    sales_ui_url: str = "http://localhost:3003"
    pagos_consulta_intervalo_segundos: int = 15


def load_settings(env: Mapping[str, str] | None = None) -> SalesSettings:
    env = os.environ if env is None else env
    d = SalesSettings()
    return SalesSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        catalog_api_url=_url(env, "CATALOG_API_URL", d.catalog_api_url),
        catalog_timeout_seconds=_positivo(env, "CATALOG_TIMEOUT_SECONDS", d.catalog_timeout_seconds),
        demo_seed=_bool(env, "SALES_DEMO_SEED", d.demo_seed),
        demo_owner_id=_uuid(env, "SALES_DEMO_OWNER_ID", d.demo_owner_id),
        reserva_ttl_minutos=_entero_positivo(env, "RESERVA_TTL_MINUTOS", d.reserva_ttl_minutos),
        reserva_job_intervalo_segundos=_entero_positivo(
            env, "RESERVA_JOB_INTERVALO_SEGUNDOS", d.reserva_job_intervalo_segundos
        ),
        reserva_max_entradas=_entero_positivo(env, "RESERVA_MAX_ENTRADAS", d.reserva_max_entradas),
        reserva_lock_espera_ms=_entero_positivo(env, "RESERVA_LOCK_ESPERA_MS", d.reserva_lock_espera_ms),
        payments_api_url=_url(env, "PAYMENTS_API_URL", d.payments_api_url),
        payments_timeout_seconds=_positivo(env, "PAYMENTS_TIMEOUT_SECONDS", d.payments_timeout_seconds),
        sales_ui_url=_url(env, "SALES_UI_URL", d.sales_ui_url),
        pagos_consulta_intervalo_segundos=_entero_positivo(
            env, "PAGOS_CONSULTA_INTERVALO_SEGUNDOS", d.pagos_consulta_intervalo_segundos
        ),
    )
