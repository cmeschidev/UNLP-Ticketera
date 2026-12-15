"""Tareas de los usuarios simulados, independientes de Locust.

Cada tarea pide a los servicios a través de un `ClienteHttp` y marca cada respuesta como éxito o falla.
El locustfile adapta el cliente de Locust a este protocolo; los tests usan uno falso. Una respuesta de
error o un timeout es una falla del request y nunca una excepción: la corrida sigue.
"""

from __future__ import annotations

import itertools
import random
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager
from typing import Any, Protocol

from simulador.busqueda import Buscador
from simulador.config import Config

TAMANO_PAGINA = 20
PAGINAS_SIGUIENTES = (2, 5)

# Nombres de las operaciones en las métricas: una fila por operación, no por URL.
PORTADA = "catalog portada"
PAGINA = "catalog página siguiente"
BUSQUEDA = "catalog búsqueda"
DETALLE = "sales detalle"
REGISTRO = "identity registro"
LOGIN = "identity login"
MIS_ENTRADAS = "sales mis entradas"
MIS_ENTRADAS_401 = "sales mis entradas [401, nuevo login]"


class Respuesta(Protocol):
    status_code: int

    def json(self) -> Any: ...

    def success(self) -> None: ...

    def failure(self, motivo: str) -> None: ...

    def renombrar(self, nombre: str) -> None: ...


class ClienteHttp(Protocol):
    def pedir(
        self,
        metodo: str,
        url: str,
        *,
        nombre: str,
        params: dict | None = None,
        json: dict | None = None,
        headers: dict | None = None,
    ) -> AbstractContextManager[Respuesta]: ...


class UsuarioDetenido(Exception):
    """El usuario simulado no puede seguir (por ejemplo, falló su registro)."""


def _json(r: Respuesta) -> Any:
    try:
        return r.json()
    except ValueError:
        return None


def _motivo(r: Respuesta) -> str:
    """Motivo de una falla. Locust ya antepone el método y el nombre de la operación."""
    return f"HTTP {r.status_code}" if r.status_code else "sin respuesta"


class Navegacion:
    """Lo que hace un visitante del catálogo: portada, páginas, búsquedas y detalle de un evento."""

    def __init__(self, cliente: ClienteHttp, config: Config, buscador: Buscador, rng: random.Random):
        self.cliente = cliente
        self.config = config
        self.buscador = buscador
        self.rng = rng

    def _listar(self, params: dict, nombre: str) -> list[str]:
        """Pide un listado de catalog y devuelve los ids. Un listado vacío es un éxito."""
        with self.cliente.pedir("GET", f"{self.config.catalog_api}/api/v1/events", nombre=nombre, params=params) as r:
            if r.status_code != 200:
                r.failure(_motivo(r))
                return []
            cuerpo = _json(r)
            items = cuerpo.get("items") if isinstance(cuerpo, dict) else None
            if not isinstance(items, list):
                r.failure("respuesta sin items")
                return []
            r.success()
            return [e["id"] for e in items if isinstance(e, dict) and e.get("id")]

    def portada(self) -> list[str]:
        return self._listar({"page": 1, "size": TAMANO_PAGINA}, PORTADA)

    def pagina_siguiente(self) -> list[str]:
        return self._listar({"page": self.rng.randint(*PAGINAS_SIGUIENTES), "size": TAMANO_PAGINA}, PAGINA)

    def buscar(self) -> list[str]:
        texto, _ = self.buscador.elegir()
        return self._listar({"q": texto, "size": TAMANO_PAGINA}, BUSQUEDA)

    def detalle(self) -> str | None:
        """Lista la portada y pide la disponibilidad en sales de un evento listado, si hay alguno."""
        ids = self.portada()
        if not ids:
            return None
        evento = self.rng.choice(ids)
        with self.cliente.pedir(
            "GET", f"{self.config.sales_api}/api/v1/events/{evento}/availability", nombre=DETALLE
        ) as r:
            if r.status_code == 200:
                r.success()
            else:
                r.failure(_motivo(r))
        return evento


_numeros: Iterator[int] = itertools.count(1)


def nuevo_email(corrida: str) -> str:
    """`sim-<corrida>-<n>-<sufijo>@example.com`: example.com es un dominio reservado, nunca llega a nadie."""
    return f"sim-{corrida}-{next(_numeros)}-{uuid.uuid4().hex[:6]}@example.com"


class ClienteNuevo:
    """Un cliente que se registra, inicia sesión y consulta sus entradas con su token."""

    def __init__(self, cliente: ClienteHttp, config: Config, email: str | None = None):
        self.cliente = cliente
        self.config = config
        self.email = email or nuevo_email(config.corrida)
        self.password = uuid.uuid4().hex
        self.token: str | None = None

    def alta(self) -> None:
        """Registro e inicio de sesión. Si alguno falla, lo marca y lanza `UsuarioDetenido`."""
        cuerpo = {"email": self.email, "nombre": f"Sim {self.config.corrida}", "password": self.password}
        with self.cliente.pedir(
            "POST", f"{self.config.identity_api}/api/v1/auth/register", nombre=REGISTRO, json=cuerpo
        ) as r:
            if r.status_code != 201:
                r.failure(_motivo(r))
                raise UsuarioDetenido(f"registro: {r.status_code}")
            r.success()
        if not self.iniciar_sesion():
            raise UsuarioDetenido("login")

    def iniciar_sesion(self) -> bool:
        cuerpo = {"email": self.email, "password": self.password}
        with self.cliente.pedir(
            "POST", f"{self.config.identity_api}/api/v1/auth/login", nombre=LOGIN, json=cuerpo
        ) as r:
            token = (_json(r) or {}).get("access_token") if r.status_code == 200 else None
            if not token:
                # 429: la tasa de arranque supera el límite de login por IP del entorno.
                r.failure(_motivo(r))
                self.token = None
                return False
            r.success()
            self.token = token
            return True

    def _pedir_entradas(self, nombre: str) -> int:
        headers = {"Authorization": f"Bearer {self.token}"}
        with self.cliente.pedir("GET", f"{self.config.sales_api}/api/v1/tickets", nombre=nombre, headers=headers) as r:
            if r.status_code == 200:
                r.success()
            elif r.status_code == 401 and nombre == MIS_ENTRADAS:
                # El primer 401 (token vencido) no es falla: se inicia sesión otra vez y se repite.
                r.renombrar(MIS_ENTRADAS_401)
                r.success()
            else:
                r.failure(_motivo(r))
            return r.status_code

    def mis_entradas(self) -> int:
        status = self._pedir_entradas(MIS_ENTRADAS)
        if status == 401 and self.iniciar_sesion():
            status = self._pedir_entradas(f"{MIS_ENTRADAS} (reintento)")
        return status
