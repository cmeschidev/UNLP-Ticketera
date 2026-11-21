import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from structlog.contextvars import bind_contextvars

from ticketera_logging import bind_user, get_logger, shutdown_logging

pytestmark = pytest.mark.integration


def test_evento_persistido_con_sus_columnas(log_to_db, fetch_entries):
    service = log_to_db()
    bind_contextvars(request_id="7f3c0a")
    bind_user("u-123")

    get_logger("identity.usuarios").info("usuario_creado", email="ana@example.com")
    shutdown_logging()

    [row] = fetch_entries(service)
    assert row["level"] == "info"
    assert row["service"] == service
    assert row["logger"] == "identity.usuarios"
    assert row["event"] == "usuario_creado"
    assert row["request_id"] == "7f3c0a"
    assert row["user_id"] == "u-123"
    assert abs(datetime.now(UTC) - row["timestamp"]) < timedelta(minutes=1)
    assert row["payload"]["email"] == "ana@example.com"
    assert row["payload"]["event"] == "usuario_creado"
    assert row["payload"]["request_id"] == "7f3c0a"


def test_evento_sin_request_deja_columnas_nulas(log_to_db, fetch_entries):
    service = log_to_db()

    get_logger("identity").info("servicio_iniciado")
    shutdown_logging()

    [row] = fetch_entries(service)
    assert row["request_id"] is None
    assert row["user_id"] is None


def test_enmascarado_en_payload(log_to_db, fetch_entries):
    service = log_to_db()

    get_logger("identity").info("login", password="secreta", datos={"usuario": "ana", "Token": "eyJ"})
    shutdown_logging()

    [row] = fetch_entries(service)
    text = json.dumps(row["payload"])
    assert "secreta" not in text and "eyJ" not in text
    assert row["payload"]["password"] == "***"
    assert row["payload"]["datos"] == {"usuario": "ana", "Token": "***"}


def test_shutdown_escribe_los_eventos_encolados(log_to_db, fetch_entries):
    service = log_to_db()
    log = get_logger("identity")

    for i in range(200):
        log.info("evento", n=i)
    shutdown_logging()

    rows = fetch_entries(service, "event = 'evento'")
    assert [r["payload"]["n"] for r in rows] == list(range(200))


def test_logs_de_libreria_tambien_se_persisten(log_to_db, fetch_entries):
    service = log_to_db()

    logging.getLogger("uvicorn.error").warning("Puerto en uso")
    shutdown_logging()

    [row] = fetch_entries(service)
    assert row["logger"] == "uvicorn.error"
    assert row["level"] == "warning"


def test_sin_logs_recursivos(log_to_db, fetch_entries, monkeypatch, capsys):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    service = log_to_db()
    # SQLAlchemy loguea cada sentencia que ejecuta el DatabaseHandler.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)
    try:
        for i in range(3):
            get_logger("app").info("evento", n=i)
        shutdown_logging()
    finally:
        logging.getLogger("sqlalchemy.engine").setLevel(logging.NOTSET)

    assert "INSERT INTO log_entry" in capsys.readouterr().out
    assert len(fetch_entries(service, "logger = 'app'")) == 3
    assert fetch_entries(service, "logger LIKE 'sqlalchemy%'") == []
