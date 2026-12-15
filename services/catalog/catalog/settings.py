"""Configuración de catalog por variables de entorno (valores por defecto para el compose local)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


class SettingsError(ValueError):
    """Una variable de entorno tiene un valor que no se puede usar."""


def _str(env: Mapping[str, str], name: str, default: str) -> str:
    raw = (env.get(name) or "").strip()
    return raw or default


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "si", "sí"):
        return True
    if raw in ("0", "false", "no"):
        return False
    raise SettingsError(f"{name} debe ser true o false (valor recibido: {raw!r})")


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


@dataclass(frozen=True)
class CatalogSettings:
    database_url: str = "postgresql+psycopg://catalog:catalog@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    sales_ui_url: str = "http://localhost:3003"
    sales_api_url: str = "http://sales:8003"
    # API del motor de recomendaciones (server-side, desde el backend de Reflex).
    recommendations_api_url: str = "http://recommendations:8006"
    # Caché del listado público (ADR-0003): interruptor y plazo total de cada operación con Redis.
    cache_habilitada: bool = True
    cache_timeout_segundos: float = 0.5


def load_settings(env: Mapping[str, str] | None = None) -> CatalogSettings:
    env = os.environ if env is None else env
    d = CatalogSettings()
    return CatalogSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        sales_ui_url=_str(env, "SALES_UI_URL", d.sales_ui_url).rstrip("/"),
        sales_api_url=_str(env, "SALES_API_URL", d.sales_api_url).rstrip("/"),
        recommendations_api_url=_str(env, "RECOMMENDATIONS_API_URL", d.recommendations_api_url).rstrip("/"),
        cache_habilitada=_bool(env, "CATALOG_CACHE_HABILITADA", d.cache_habilitada),
        cache_timeout_segundos=_positivo(env, "CACHE_TIMEOUT_SEGUNDOS", d.cache_timeout_segundos),
    )
