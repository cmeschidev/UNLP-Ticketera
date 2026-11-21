"""Salida a base de datos sin una base real: base desactivada, caída, cola llena y recursión."""

import logging
import queue
from contextlib import contextmanager

import pytest

from ticketera_logging import configure_logging, get_logger, shutdown_logging
from ticketera_logging import db as db_module
from ticketera_logging.db import BoundedQueueHandler, RateLimitedWarning

DATABASE_URL = "postgresql+psycopg://identity:identity@localhost:5432/ticketera"


class FakeEngine:
    """Engine cuya conexión siempre falla. Opcionalmente loguea durante el intento."""

    def __init__(self, log_while_writing: bool = False) -> None:
        self.attempts = 0
        self.log_while_writing = log_while_writing

    @contextmanager
    def begin(self):
        self.attempts += 1
        if self.log_while_writing:
            logging.getLogger("sqlalchemy.pool").error("conexion perdida")
        raise ConnectionRefusedError("connection refused")
        yield  # pragma: no cover

    def dispose(self) -> None:
        pass


@pytest.fixture
def fake_engine(monkeypatch):
    engine = FakeEngine()
    monkeypatch.setattr(db_module, "create_log_engine", lambda url: engine)
    return engine


@pytest.fixture
def log_to_db(monkeypatch):
    monkeypatch.setenv("LOG_TO_DB", "true")
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)


def test_sin_log_to_db_no_se_crea_conexion(monkeypatch, stdout_events):
    def _fail(url):
        raise AssertionError("no debería crear un engine")

    monkeypatch.setattr(db_module, "create_log_engine", _fail)
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    configure_logging("identity")

    get_logger("identity").info("evento")

    assert len(stdout_events()) == 1
    assert not any(isinstance(h, BoundedQueueHandler) for h in logging.getLogger().handlers)


def test_base_caida_no_lanza_y_sigue_en_stdout_y_archivo(log_to_db, fake_engine, capsys, tmp_path):
    configure_logging("identity")
    log = get_logger("identity")

    for i in range(5):
        log.info("evento", n=i)
    shutdown_logging()

    captured = capsys.readouterr()
    assert len(captured.out.splitlines()) == 5
    assert len((tmp_path / "logs" / "identity.log").read_text(encoding="utf-8").splitlines()) == 5
    assert fake_engine.attempts == 5
    assert captured.err.count("ticketera-logging:") == 1
    assert "ConnectionRefusedError" in captured.err


def test_logs_durante_la_escritura_no_se_reencolan(log_to_db, monkeypatch, capsys):
    engine = FakeEngine(log_while_writing=True)
    monkeypatch.setattr(db_module, "create_log_engine", lambda url: engine)
    configure_logging("identity")

    get_logger("identity").info("evento")
    shutdown_logging()

    assert engine.attempts == 1


def test_shutdown_vacia_la_cola(log_to_db, monkeypatch):
    written = []

    class RecordingEngine(FakeEngine):
        @contextmanager
        def begin(self):
            class Conn:
                def execute(self, stmt, values):
                    written.append(values["event"])

            yield Conn()

    monkeypatch.setattr(db_module, "create_log_engine", lambda url: RecordingEngine())
    configure_logging("identity")

    for i in range(50):
        get_logger("identity").info(f"evento_{i}")
    shutdown_logging()

    assert written == [f"evento_{i}" for i in range(50)]


def test_shutdown_es_idempotente_y_stdout_sigue(log_to_db, fake_engine, stdout_events, file_handler):
    configure_logging("identity")
    shutdown_logging()
    shutdown_logging()

    get_logger("identity").info("despues")

    assert [e["event"] for e in stdout_events()] == ["despues"]
    file_handler()  # el archivo sigue configurado


def test_cola_llena_descarta_con_aviso(capsys):
    handler = BoundedQueueHandler(queue.Queue(maxsize=1), RateLimitedWarning())
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "msg", None, None)

    handler.emit(record)
    handler.emit(record)
    handler.emit(record)

    assert handler.queue.qsize() == 1
    assert capsys.readouterr().err.count("cola de logs") == 1


def test_aviso_como_maximo_una_vez_por_intervalo(capsys):
    now = [1000.0]
    warning = RateLimitedWarning(interval=60, clock=lambda: now[0])

    assert warning.warn("a") is True
    now[0] += 59
    assert warning.warn("b") is False
    now[0] += 1
    assert warning.warn("c") is True

    err = capsys.readouterr().err
    assert "a" in err and "c" in err and "ticketera-logging: b" not in err
