import logging
from pathlib import Path

import pytest

from ticketera_logging import configure_logging, load_config


def test_valores_por_defecto():
    config = load_config("identity", env={})
    assert config.level == logging.INFO
    assert config.file_path == Path("logs") / "identity.log"
    assert config.to_db is False
    assert config.database_url is None


@pytest.mark.parametrize(
    ("value", "level"), [("DEBUG", logging.DEBUG), ("warning", logging.WARNING), (" error ", logging.ERROR)]
)
def test_log_level(value, level):
    assert load_config("identity", env={"LOG_LEVEL": value}).level == level


def test_log_level_invalido_indica_los_valores_validos():
    with pytest.raises(ValueError, match="VERBOSO") as exc:
        load_config("identity", env={"LOG_LEVEL": "VERBOSO"})
    for valid in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        assert valid in str(exc.value)


def test_configure_logging_falla_con_nivel_invalido(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "VERBOSO")
    with pytest.raises(ValueError, match="valores válidos"):
        configure_logging("identity")


def test_log_file_path():
    config = load_config("identity", env={"LOG_FILE_PATH": "/var/log/ticketera/x.log"})
    assert config.file_path == Path("/var/log/ticketera/x.log")


@pytest.mark.parametrize(
    ("value", "expected"), [("true", True), ("TRUE", True), ("1", True), ("false", False), ("0", False), ("", False)]
)
def test_log_to_db(value, expected):
    env = {"LOG_TO_DB": value, "DATABASE_URL": "postgresql+psycopg://u:p@localhost/db"}
    assert load_config("identity", env=env).to_db is expected


def test_log_to_db_invalido():
    with pytest.raises(ValueError, match="LOG_TO_DB"):
        load_config("identity", env={"LOG_TO_DB": "quizas"})


def test_log_to_db_requiere_database_url():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        load_config("identity", env={"LOG_TO_DB": "true"})


def test_database_url_no_es_obligatoria_sin_log_to_db():
    assert load_config("identity", env={"LOG_TO_DB": "false"}).database_url is None
