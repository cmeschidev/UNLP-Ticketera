"""Configuración de payments por variables de entorno (valores por defecto para el compose local)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


def _str(env: Mapping[str, str], name: str, default: str) -> str:
    raw = (env.get(name) or "").strip()
    return raw or default


@dataclass(frozen=True)
class PaymentsSettings:
    database_url: str = "postgresql+psycopg://payments:payments@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"


def load_settings(env: Mapping[str, str] | None = None) -> PaymentsSettings:
    env = os.environ if env is None else env
    d = PaymentsSettings()
    return PaymentsSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
    )
