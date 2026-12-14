"""Configuración de catalog por variables de entorno (valores por defecto para el compose local)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


def _str(env: Mapping[str, str], name: str, default: str) -> str:
    raw = (env.get(name) or "").strip()
    return raw or default


@dataclass(frozen=True)
class CatalogSettings:
    database_url: str = "postgresql+psycopg://catalog:catalog@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    sales_ui_url: str = "http://localhost:3003"
    sales_api_url: str = "http://sales:8003"
    # API del motor de recomendaciones (server-side, desde el backend de Reflex).
    recommendations_api_url: str = "http://recommendations:8006"


def load_settings(env: Mapping[str, str] | None = None) -> CatalogSettings:
    env = os.environ if env is None else env
    d = CatalogSettings()
    return CatalogSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        sales_ui_url=_str(env, "SALES_UI_URL", d.sales_ui_url).rstrip("/"),
        sales_api_url=_str(env, "SALES_API_URL", d.sales_api_url).rstrip("/"),
        recommendations_api_url=_str(env, "RECOMMENDATIONS_API_URL", d.recommendations_api_url).rstrip("/"),
    )
