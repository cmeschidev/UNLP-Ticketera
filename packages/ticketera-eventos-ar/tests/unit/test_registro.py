"""Registro atómico de la corrida y lock entre procesos."""

import json
import os
import socket
import subprocess
import sys

import pytest

from ticketera_eventos_ar.carga import registro as mod
from ticketera_eventos_ar.carga.registro import PUBLICADO, CorridaEnUso, Lock, Registro


def test_el_registro_persiste_y_se_relee(tmp_path):
    r = Registro(tmp_path, "c1")
    r.guardar_owner("sur-produce", "u-1", "productora-sur-produce+c1@ticketera.local", "secreta")
    r.marcar("e-0001", PUBLICADO, owner="sur-produce", catalog_id="ev-9")
    otra = Registro(tmp_path, "c1")
    assert otra.owners["sur-produce"]["user_id"] == "u-1"
    assert otra.evento("e-0001") == {
        "catalog_id": "ev-9",
        "owner": "sur-produce",
        "estado": "publicado",
        "motivo": None,
    }


def test_un_corte_al_escribir_deja_el_registro_anterior(tmp_path, monkeypatch):
    r = Registro(tmp_path, "c1")
    r.marcar("e-0001", "creado", owner="sur-produce", catalog_id="ev-1")
    antes = r.ruta.read_text(encoding="utf-8")

    def corte(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(mod.os, "replace", corte)
    with pytest.raises(KeyboardInterrupt):
        r.marcar("e-0002", "creado", owner="sur-produce", catalog_id="ev-2")
    assert r.ruta.read_text(encoding="utf-8") == antes
    assert json.loads(antes)["eventos"].keys() == {"e-0001"}
    assert [p.name for p in r.ruta.parent.iterdir()] == ["c1.json"]


def test_marcar_conserva_el_catalog_id(tmp_path):
    r = Registro(tmp_path, "c1")
    r.marcar("e-0001", "creado", owner="o", catalog_id="ev-1")
    r.marcar("e-0001", "fallido", owner="o", motivo="409: no se puede publicar")
    assert r.evento("e-0001")["catalog_id"] == "ev-1"


TOMAR = """
import sys
from pathlib import Path
from ticketera_eventos_ar.carga.registro import CorridaEnUso, Lock
try:
    Lock(Path(sys.argv[1]), "c1").tomar()
except CorridaEnUso as exc:
    print(exc)
    sys.exit(3)
"""


def test_un_segundo_proceso_con_la_misma_corrida_falla(tmp_path):
    with Lock(tmp_path, "c1"):
        resultado = subprocess.run(
            [sys.executable, "-c", TOMAR, str(tmp_path)], capture_output=True, text=True, timeout=60
        )
    assert resultado.returncode == 3
    assert "en uso" in resultado.stdout
    assert not (tmp_path / "corridas" / "c1.lock").exists()


def test_lock_huerfano_necesita_forzar(tmp_path):
    lock = tmp_path / "corridas" / "c1.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("999999999")
    with pytest.raises(CorridaEnUso, match="--forzar"):
        Lock(tmp_path, "c1").tomar()
    with Lock(tmp_path, "c1", forzar=True):
        assert lock.read_text() == f"{os.getpid()}@{socket.gethostname()}"
    assert not lock.exists()


def test_forzar_no_libera_el_lock_de_un_proceso_vivo(tmp_path):
    with Lock(tmp_path, "c1"), pytest.raises(CorridaEnUso, match="en uso"):
        Lock(tmp_path, "c1", forzar=True).tomar()


def test_corridas_distintas_no_chocan(tmp_path):
    with Lock(tmp_path, "c1"), Lock(tmp_path, "c2"):
        pass


def test_lock_de_otro_contenedor_necesita_forzar(tmp_path):
    lock = tmp_path / "corridas" / "c1.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text(f"{os.getpid()}@otro-contenedor")  # mismo PID, otro host: no se puede comprobar
    with pytest.raises(CorridaEnUso, match="otro-contenedor.*--forzar"):
        Lock(tmp_path, "c1").tomar()
    with Lock(tmp_path, "c1", forzar=True):
        pass


def test_lock_propio_huerfano_con_el_mismo_pid(tmp_path):
    lock = tmp_path / "corridas" / "c1.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text(f"{os.getpid()}@{socket.gethostname()}")  # un contenedor anterior con el mismo PID
    with pytest.raises(CorridaEnUso, match="--forzar"):
        Lock(tmp_path, "c1").tomar()
