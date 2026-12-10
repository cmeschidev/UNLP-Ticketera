"""Registro de una corrida de carga (JSON atómico) y lock de archivo para que no la usen dos procesos.

<estado>/corridas/<corrida>.json   opciones, owners y estado de cada evento
<estado>/corridas/<corrida>.lock   PID del proceso que la está usando
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
from pathlib import Path

ESTADO_POR_DEFECTO = Path.home() / ".cache" / "ticketera-eventos-ar"

CREADO = "creado"
PUBLICADO = "publicado"
BORRADOR = "borrador"
FALLIDO = "fallido"
TERMINADOS = (PUBLICADO, BORRADOR)


class CorridaEnUso(Exception):
    """Otro proceso tiene tomada la corrida, o quedó un lock huérfano sin `--forzar`."""


class Registro:
    """Estado persistente de una corrida. Cada cambio se escribe enseguida y de forma atómica."""

    def __init__(self, estado: Path, corrida: str):
        self.corrida = corrida
        self.ruta = Path(estado) / "corridas" / f"{corrida}.json"
        if self.ruta.is_file():
            self.datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        else:
            self.datos = {"corrida": corrida, "opciones": {}, "owners": {}, "eventos": {}}

    @property
    def owners(self) -> dict[str, dict]:
        return self.datos["owners"]

    @property
    def eventos(self) -> dict[str, dict]:
        return self.datos["eventos"]

    def evento(self, evento_id: str) -> dict:
        return self.eventos.get(evento_id, {})

    def guardar_opciones(self, opciones: dict) -> None:
        self.datos["opciones"] = opciones
        self.guardar()

    def guardar_owner(self, slug: str, user_id: str, email: str, password: str) -> None:
        self.owners[slug] = {"user_id": user_id, "email": email, "password": password}
        self.guardar()

    def marcar(
        self, evento_id: str, estado: str, *, owner: str, catalog_id: str | None = None, motivo: str | None = None
    ) -> None:
        previo = self.eventos.get(evento_id, {})
        self.eventos[evento_id] = {
            "catalog_id": catalog_id if catalog_id is not None else previo.get("catalog_id"),
            "owner": owner,
            "estado": estado,
            "motivo": motivo,
        }
        self.guardar()

    def guardar(self) -> None:
        """Escribe en un temporal del mismo directorio y lo reemplaza: un corte deja el archivo anterior."""
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        fd, temporal = tempfile.mkstemp(prefix=f".{self.corrida}-", suffix=".json", dir=self.ruta.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.datos, f, ensure_ascii=False, indent=2, sort_keys=True)
            os.replace(temporal, self.ruta)
        finally:
            if os.path.exists(temporal):
                os.unlink(temporal)


def pid_vivo(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        manejador = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not manejador:
            return False
        try:
            codigo = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(manejador, ctypes.byref(codigo))
            return codigo.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(manejador)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


_TOMADOS: set[Path] = set()  # locks que tiene este proceso


class Lock:
    """Lock de la corrida con `O_EXCL`. Con `forzar`, libera el lock de un proceso que ya no existe."""

    def __init__(self, estado: Path, corrida: str, *, forzar: bool = False):
        self.ruta = Path(estado) / "corridas" / f"{corrida}.lock"
        self.corrida = corrida
        self.forzar = forzar
        self.tomado = False

    def _crear(self) -> None:
        fd = os.open(self.ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w") as f:
            f.write(f"{os.getpid()}@{socket.gethostname()}")

    def _duenio(self) -> tuple[int, str]:
        try:
            pid, _, host = self.ruta.read_text().strip().partition("@")
            return int(pid or 0), host
        except (OSError, ValueError):
            return 0, ""

    def tomar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._crear()
        except FileExistsError:
            pid, host = self._duenio()
            if host and host != socket.gethostname():
                # otro equipo o contenedor (los PID se repiten entre contenedores): no se puede comprobar
                if not self.forzar:
                    raise CorridaEnUso(
                        f"la corrida {self.corrida} está en uso por el proceso {pid} de {host}; "
                        "si ese proceso ya no existe, usá --forzar"
                    ) from None
            elif self.ruta.resolve() in _TOMADOS or (pid != os.getpid() and pid_vivo(pid)):
                raise CorridaEnUso(f"la corrida {self.corrida} está en uso por el proceso {pid}") from None
            elif not self.forzar:
                raise CorridaEnUso(
                    f"la corrida {self.corrida} tiene un lock del proceso {pid}, que ya no existe; "
                    "usá --forzar para liberarlo"
                ) from None
            self.ruta.unlink(missing_ok=True)
            try:
                self._crear()
            except FileExistsError:
                raise CorridaEnUso(f"la corrida {self.corrida} está en uso") from None
        self.tomado = True
        _TOMADOS.add(self.ruta.resolve())

    def liberar(self) -> None:
        if self.tomado:
            _TOMADOS.discard(self.ruta.resolve())
            self.ruta.unlink(missing_ok=True)
            self.tomado = False

    def __enter__(self) -> Lock:
        self.tomar()
        return self

    def __exit__(self, *exc) -> None:
        self.liberar()
