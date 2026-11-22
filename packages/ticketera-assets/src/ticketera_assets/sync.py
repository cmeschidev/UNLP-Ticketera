"""Copia `assets/` de la raíz del monorepo a `<servicio>/assets/shared/`.

Se llama desde `rxconfig.py`, que Reflex importa en cada comando y proceso: por eso solo escribe
los archivos cuyo contenido cambió (si no, el watcher de desarrollo recompilaría en bucle) y lo
hace de forma atómica (archivo temporal + `os.replace`), para que dos procesos simultáneos no
dejen archivos a medio escribir.
"""

import contextlib
import logging
import os
import tempfile
import time
from pathlib import Path

ENV_VAR = "TICKETERA_SHARED_ASSETS_DIR"
SHARED_DIRNAME = "shared"
_TMP_SUFFIX = ".tktmp"
_REPLACE_ATTEMPTS = 20

log = logging.getLogger("ticketera_assets")


def find_shared_assets(start: str | os.PathLike[str]) -> Path | None:
    """Directorio de assets compartidos: `TICKETERA_SHARED_ASSETS_DIR`, o `assets/` del primer
    directorio superior a `start` (incluido) que contiene `uv.lock` y `assets/`."""
    override = (os.environ.get(ENV_VAR) or "").strip()
    if override:
        path = Path(override)
        return path if path.is_dir() else None
    start = Path(start).resolve()
    for directory in (start, *start.parents):
        if (directory / "uv.lock").is_file() and (directory / "assets").is_dir():
            return directory / "assets"
    return None


def _same_content(src: Path, dst: Path) -> bool:
    try:
        return dst.stat().st_size == src.stat().st_size and dst.read_bytes() == src.read_bytes()
    except OSError:  # no existe, o en Windows: otro proceso lo está reemplazando
        return False


def _atomic_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.", suffix=_TMP_SUFFIX)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(src.read_bytes())
        for intento in range(_REPLACE_ATTEMPTS):
            try:
                os.replace(tmp, dst)
                return
            except PermissionError:
                # Windows no permite reemplazar un archivo abierto por otro proceso (por ejemplo,
                # otro proceso que lo está comparando o escribiendo al mismo tiempo).
                if _same_content(src, dst):
                    Path(tmp).unlink(missing_ok=True)
                    return
                if intento == _REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(0.01 * (intento + 1))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _files(root: Path) -> set[Path]:
    return {p.relative_to(root) for p in root.rglob("*") if p.is_file() and not p.name.endswith(_TMP_SUFFIX)}


def _remove_stale(target: Path, wanted: set[Path]) -> int:
    removed = 0
    for rel in _files(target) - wanted:
        try:
            (target / rel).unlink()
            removed += 1
        except FileNotFoundError:
            pass  # otro proceso ya lo borró
    for directory in sorted((p for p in target.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        with contextlib.suppress(OSError):
            directory.rmdir()  # solo si quedó vacío
    return removed


def sync_shared_assets(service_dir: str | os.PathLike[str]) -> Path | None:
    """Sincroniza los assets compartidos en `<service_dir>/assets/shared/`.

    Devuelve el directorio destino, o `None` (con una advertencia) si no hay origen.
    """
    service_dir = Path(service_dir)
    source = find_shared_assets(service_dir)
    if source is None:
        log.warning("assets_compartidos_no_encontrados service_dir=%s", service_dir)
        return None
    target = service_dir / "assets" / SHARED_DIRNAME
    target.mkdir(parents=True, exist_ok=True)

    wanted = _files(source)
    written = 0
    for rel in sorted(wanted):
        src, dst = source / rel, target / rel
        if not _same_content(src, dst):
            _atomic_copy(src, dst)
            written += 1
    removed = _remove_stale(target, wanted)

    if written or removed:
        log.info("assets_compartidos_sincronizados escritos=%d borrados=%d destino=%s", written, removed, target)
    return target
