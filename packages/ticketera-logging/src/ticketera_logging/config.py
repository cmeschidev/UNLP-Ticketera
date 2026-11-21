"""Configuración del logging a partir de variables de entorno."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

VALID_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
DEFAULT_LEVEL = "INFO"
_TRUE = frozenset({"true", "1"})
_FALSE = frozenset({"false", "0", ""})


@dataclass(frozen=True)
class LoggingConfig:
    service_name: str
    level: int
    file_path: Path
    to_db: bool
    database_url: str | None


def default_file_path(service_name: str) -> Path:
    return Path("logs") / f"{service_name}.log"


def _parse_level(value: str | None) -> int:
    name = (value or DEFAULT_LEVEL).strip().upper()
    if name not in VALID_LEVELS:
        raise ValueError(f"LOG_LEVEL inválido {value!r}; valores válidos: {', '.join(VALID_LEVELS)}")
    return logging.getLevelNamesMapping()[name]


def _parse_bool(name: str, value: str | None) -> bool:
    normalized = (value or "").strip().lower()
    if normalized in _TRUE:
        return True
    if normalized in _FALSE:
        return False
    raise ValueError(f"{name} inválido {value!r}; valores válidos: true, false, 1, 0")


def load_config(service_name: str, env: Mapping[str, str] | None = None) -> LoggingConfig:
    """Lee `LOG_LEVEL`, `LOG_FILE_PATH`, `LOG_TO_DB` y `DATABASE_URL`.

    Lanza `ValueError` si algún valor es inválido o si `LOG_TO_DB` está activado sin
    `DATABASE_URL`.
    """
    env = os.environ if env is None else env
    to_db = _parse_bool("LOG_TO_DB", env.get("LOG_TO_DB"))
    database_url = env.get("DATABASE_URL") or None
    if to_db and not database_url:
        raise ValueError("LOG_TO_DB está activado pero falta DATABASE_URL")
    file_path = env.get("LOG_FILE_PATH")
    return LoggingConfig(
        service_name=service_name,
        level=_parse_level(env.get("LOG_LEVEL")),
        file_path=Path(file_path) if file_path else default_file_path(service_name),
        to_db=to_db,
        database_url=database_url,
    )
