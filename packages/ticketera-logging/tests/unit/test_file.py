import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ticketera_logging import configure_logging, get_logger


def _events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_escribe_en_logs_servicio_creando_la_carpeta(tmp_path):
    assert not (tmp_path / "logs").exists()
    configure_logging("identity")

    get_logger("identity").info("usuario_creado")

    [event] = _events(tmp_path / "logs" / "identity.log")
    assert event["event"] == "usuario_creado"
    assert event["service"] == "identity"


def test_log_file_path_con_carpetas_inexistentes(tmp_path, monkeypatch):
    path = tmp_path / "otra" / "carpeta" / "svc.log"
    monkeypatch.setenv("LOG_FILE_PATH", str(path))
    configure_logging("identity")

    get_logger("identity").info("hola")

    assert [e["event"] for e in _events(path)] == ["hola"]


def test_configuracion_de_rotacion(file_handler):
    configure_logging("identity")
    handler = file_handler()
    assert handler.when == "MIDNIGHT"
    assert handler.utc is True
    assert handler.backupCount == 30


def test_rotacion_diaria(tmp_path, file_handler):
    configure_logging("identity")
    log = get_logger("identity")
    log.info("del_dia_anterior")
    handler = file_handler()
    # Simula que pasó la medianoche UTC desde que se abrió el archivo.
    handler.rolloverAt = int(time.time()) - 1

    log.info("del_dia_nuevo")

    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    rotated = tmp_path / "logs" / f"identity.log.{yesterday}"
    assert [e["event"] for e in _events(rotated)] == ["del_dia_anterior"]
    assert [e["event"] for e in _events(tmp_path / "logs" / "identity.log")] == ["del_dia_nuevo"]


def test_do_rollover_forzado(tmp_path, file_handler):
    configure_logging("identity")
    log = get_logger("identity")
    log.info("antes")

    file_handler().doRollover()
    log.info("despues")

    files = sorted(p.name for p in (tmp_path / "logs").iterdir())
    assert len(files) == 2
    assert [e["event"] for e in _events(tmp_path / "logs" / "identity.log")] == ["despues"]


def test_enmascarado_en_el_archivo(tmp_path):
    configure_logging("identity")

    get_logger("identity").info("login", password="secreta", datos={"token": "eyJ"})

    text = (tmp_path / "logs" / "identity.log").read_text(encoding="utf-8")
    assert "secreta" not in text and "eyJ" not in text
    [event] = _events(tmp_path / "logs" / "identity.log")
    assert event["password"] == "***"
    assert event["datos"]["token"] == "***"
