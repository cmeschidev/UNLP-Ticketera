"""Escenarios de la spec platform/shared-assets."""

import logging
import os
import threading
from pathlib import Path

import pytest

from ticketera_assets import ENV_VAR, find_shared_assets, sync_shared_assets


@pytest.fixture(autouse=True)
def sin_override(monkeypatch):
    monkeypatch.delenv(ENV_VAR, raising=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Monorepo mínimo: uv.lock, assets/ compartidos y un servicio con su propio assets/."""
    (tmp_path / "uv.lock").write_text("")
    assets = tmp_path / "assets"
    (assets / "brand").mkdir(parents=True)
    (assets / "styles").mkdir()
    (assets / "brand" / "logo.svg").write_text("<svg>logo</svg>")
    (assets / "brand" / "favicon.svg").write_text("<svg>fav</svg>")
    (assets / "styles" / "ticketera.css").write_text(":root { --tk: 1; }")
    svc = tmp_path / "services" / "catalog"
    (svc / "assets").mkdir(parents=True)
    (svc / "assets" / "propio.png").write_bytes(b"png")
    return tmp_path


def service(repo: Path) -> Path:
    return repo / "services" / "catalog"


def contenido(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def mtimes(root: Path) -> dict[str, int]:
    return {p.relative_to(root).as_posix(): p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}


def test_busca_la_raiz_y_no_el_assets_del_servicio(repo):
    assert find_shared_assets(service(repo)) == (repo / "assets").resolve()


def test_primera_sincronizacion(repo):
    destino = sync_shared_assets(service(repo))

    assert destino == service(repo) / "assets" / "shared"
    assert contenido(destino) == contenido(repo / "assets")
    assert (service(repo) / "assets" / "propio.png").read_bytes() == b"png"


def test_directorio_indicado_por_variable(repo, tmp_path_factory, monkeypatch):
    otro = tmp_path_factory.mktemp("otros")
    (otro / "solo.css").write_text("x")
    monkeypatch.setenv(ENV_VAR, str(otro))

    destino = sync_shared_assets(service(repo))

    assert contenido(destino) == {"solo.css": b"x"}


def test_sin_cambios_no_reescribe(repo):
    destino = sync_shared_assets(service(repo))
    antes = mtimes(destino)
    os.utime(repo / "assets" / "brand" / "logo.svg")  # tocar el origen sin cambiar el contenido

    sync_shared_assets(service(repo))

    assert mtimes(destino) == antes


def test_archivo_modificado(repo):
    destino = sync_shared_assets(service(repo))
    antes = mtimes(destino)
    (repo / "assets" / "styles" / "ticketera.css").write_text(":root { --tk: 2; }")

    sync_shared_assets(service(repo))

    despues = mtimes(destino)
    assert (destino / "styles" / "ticketera.css").read_text() == ":root { --tk: 2; }"
    assert {k for k in antes if antes[k] != despues[k]} == {"styles/ticketera.css"}


def test_archivo_borrado(repo):
    destino = sync_shared_assets(service(repo))
    (repo / "assets" / "brand" / "favicon.svg").unlink()
    (repo / "assets" / "styles" / "ticketera.css").unlink()

    sync_shared_assets(service(repo))

    assert set(contenido(destino)) == {"brand/logo.svg"}
    assert not (destino / "styles").exists()


def test_sincronizaciones_simultaneas(repo):
    (repo / "assets" / "grande.bin").write_bytes(os.urandom(256 * 1024))
    errores: list[BaseException] = []
    barrera = threading.Barrier(8)

    def correr():
        try:
            barrera.wait()
            sync_shared_assets(service(repo))
        except BaseException as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=correr) for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert errores == []
    destino = service(repo) / "assets" / "shared"
    assert contenido(destino) == contenido(repo / "assets")


def test_origen_inexistente(tmp_path, caplog):
    suelto = tmp_path / "servicio"
    (suelto / "assets" / "shared").mkdir(parents=True)
    (suelto / "assets" / "shared" / "viejo.css").write_text("v")

    with caplog.at_level(logging.WARNING, logger="ticketera_assets"):
        assert sync_shared_assets(suelto) is None

    assert "assets_compartidos_no_encontrados" in caplog.text
    assert (suelto / "assets" / "shared" / "viejo.css").read_text() == "v"


def test_variable_con_directorio_inexistente(repo, monkeypatch, tmp_path):
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "no-existe"))
    assert sync_shared_assets(service(repo)) is None
