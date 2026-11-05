import logging
from datetime import datetime, timedelta

from structlog.contextvars import bind_contextvars

from ticketera_logging import bind_user, configure_logging, get_logger, outgoing_headers

REQUIRED = {"timestamp", "level", "service", "logger", "event"}


def _assert_utc_iso(value: str) -> None:
    parsed = datetime.fromisoformat(value)
    assert parsed.utcoffset() == timedelta(0)


def test_evento_con_contexto_de_request(stdout_events):
    configure_logging("identity")
    bind_contextvars(request_id="7f3c0a")

    get_logger("identity.usuarios").info("usuario_creado", email="ana@example.com")

    [event] = stdout_events()
    assert REQUIRED <= event.keys()
    assert event["service"] == "identity"
    assert event["level"] == "info"
    assert event["event"] == "usuario_creado"
    assert event["logger"] == "identity.usuarios"
    assert event["request_id"] == "7f3c0a"
    assert event["email"] == "ana@example.com"
    _assert_utc_iso(event["timestamp"])


def test_evento_fuera_de_un_request(stdout_events):
    configure_logging("identity")

    get_logger("identity").info("servicio_iniciado")

    [event] = stdout_events()
    assert REQUIRED <= event.keys()
    assert "request_id" not in event
    assert "user_id" not in event


def test_log_de_una_libreria(stdout_events):
    configure_logging("identity")
    bind_contextvars(request_id="abc")

    logging.getLogger("uvicorn.error").warning("Puerto %s en uso", 8001)

    [event] = stdout_events()
    assert REQUIRED <= event.keys()
    assert event["logger"] == "uvicorn.error"
    assert event["level"] == "warning"
    assert event["event"] == "Puerto 8001 en uso"
    assert event["request_id"] == "abc"


def test_nivel_por_defecto_es_info(stdout_events):
    configure_logging("identity")
    log = get_logger("identity")

    log.debug("detalle")
    logging.getLogger("sqlalchemy.engine").debug("SELECT 1")
    log.info("visible")

    assert [e["event"] for e in stdout_events()] == ["visible"]


def test_log_level_debug(monkeypatch, stdout_events):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    configure_logging("identity")

    get_logger("identity").debug("detalle")

    assert [e["level"] for e in stdout_events()] == ["debug"]


def test_cada_evento_es_una_linea_json_en_stdout(capsys):
    configure_logging("identity")

    get_logger("identity").info("uno", texto="con\nsalto")
    get_logger("identity").info("dos")

    assert len(capsys.readouterr().out.splitlines()) == 2


def test_excepcion_registrada(stdout_events):
    configure_logging("identity")

    try:
        raise RuntimeError("falla")
    except RuntimeError:
        get_logger("identity").exception("operacion_fallida")

    [event] = stdout_events()
    assert event["level"] == "error"
    assert "RuntimeError: falla" in event["exception"]


def test_bind_user_agrega_user_id(stdout_events):
    configure_logging("identity")
    bind_contextvars(request_id="abc")
    bind_user("u-123")

    get_logger("identity").info("compra")

    [event] = stdout_events()
    assert event["user_id"] == "u-123"


def test_outgoing_headers_propaga_request_id():
    bind_contextvars(request_id="abc")
    assert outgoing_headers() == {"X-Request-ID": "abc"}


def test_outgoing_headers_sin_request_en_curso():
    assert outgoing_headers() == {}


def test_reconfigurar_no_duplica_handlers(stdout_events):
    configure_logging("identity")
    configure_logging("identity")

    get_logger("identity").info("una_vez")

    assert len(stdout_events()) == 1
