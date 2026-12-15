"""Configuración de recommendations por variables de entorno (valores por defecto para el compose local).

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


def _float(env: Mapping[str, str], name: str, default: float, *, minimo: float = 0.0) -> float:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un número mayor o igual que {minimo} (valor recibido: {raw!r})") from None
    if value < minimo:
        raise SettingsError(f"{name} debe ser un número mayor o igual que {minimo} (valor recibido: {raw!r})")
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
class RecommendationsSettings:
    database_url: str = "postgresql+psycopg://recommendations:recommendations@db:5432/ticketera"
    # Retención de visualizaciones: las de más de 30 días se purgan (ver README).
    retencion_vistas_dias: int = 30
    # identidad y servicios que el motor de recomendación consumirá en incrementos siguientes.
    identity_url: str = "http://identity:8001"
    catalog_url: str = "http://catalog:8002"
    sales_url: str = "http://sales:8003"
    timeout_segundos: int = 3
    # Motor: tope de candidatos por pedido y ventana hacia atrás para resolver compras/vistas.
    maximo_candidatos: int = 500
    ventana_perfil_dias: int = 90
    ventana_perfil_max_dias: int = 365
    # Caché (ADR-0003): Redis compartido del compose, TTL inicial 60 s.
    redis_url: str = "redis://redis:6379/0"
    cache_habilitada: bool = True
    cache_ttl_segundos: int = 60
    cache_timeout_segundos: float = 0.5
    # Fallback de últimos candidatos ante caída de catalog: antigüedad máxima explícita.
    fallback_candidatos_max_segundos: int = 300


def load_settings(env: Mapping[str, str] | None = None) -> RecommendationsSettings:
    env = os.environ if env is None else env
    d = RecommendationsSettings()
    return RecommendationsSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        retencion_vistas_dias=_int(env, "RECOMMENDATIONS_RETENCION_VISTAS_DIAS", d.retencion_vistas_dias),
        identity_url=_url(env, "RECOMMENDATIONS_IDENTITY_URL", d.identity_url),
        catalog_url=_url(env, "RECOMMENDATIONS_CATALOG_URL", d.catalog_url),
        sales_url=_url(env, "RECOMMENDATIONS_SALES_URL", d.sales_url),
        timeout_segundos=_int(env, "RECOMMENDATIONS_TIMEOUT_SEGUNDOS", d.timeout_segundos),
        maximo_candidatos=_int(env, "RECOMMENDATIONS_MAXIMO_CANDIDATOS", d.maximo_candidatos),
        ventana_perfil_dias=_int(env, "RECOMMENDATIONS_VENTANA_PERFIL_DIAS", d.ventana_perfil_dias),
        ventana_perfil_max_dias=_int(env, "RECOMMENDATIONS_VENTANA_PERFIL_MAX_DIAS", d.ventana_perfil_max_dias),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        cache_habilitada=_bool(env, "RECOMMENDATIONS_CACHE_HABILITADA", d.cache_habilitada),
        cache_ttl_segundos=_int(env, "RECOMMENDATIONS_CACHE_TTL_SEGUNDOS", d.cache_ttl_segundos),
        cache_timeout_segundos=_float(env, "RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS", d.cache_timeout_segundos),
        fallback_candidatos_max_segundos=_int(
            env, "RECOMMENDATIONS_FALLBACK_CANDIDATOS_MAX_SEGUNDOS", d.fallback_candidatos_max_segundos
        ),
    )
