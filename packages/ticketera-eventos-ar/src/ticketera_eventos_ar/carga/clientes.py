"""Clientes HTTP de identity y catalog para el cargador: limitador de logins, sesiones y reintentos."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable

import httpx

TIMEOUT = 10.0
LOGINS_POR_VENTANA = 25
VENTANA = 60.0
ESPERA_429 = 60.0
REINTENTOS_429 = 5

Dormir = Callable[[float], Awaitable[None]]
Reloj = Callable[[], float]


class ErrorServicio(Exception):
    """Una respuesta inesperada o un error de conexión; `motivo` es lo que se guarda en el registro."""

    def __init__(self, motivo: str, status: int | None = None):
        super().__init__(motivo)
        self.motivo = motivo
        self.status = status


class CredencialesInvalidas(ErrorServicio):
    pass


def motivo_de(respuesta: httpx.Response) -> str:
    try:
        detalle = respuesta.json().get("detail")
    except (ValueError, AttributeError):
        detalle = None
    if isinstance(detalle, list):  # 422 de FastAPI
        detalle = "; ".join(
            f"{'.'.join(map(str, d.get('loc', [])))}: {d.get('msg')}" for d in detalle if isinstance(d, dict)
        )
    elif isinstance(detalle, dict):
        detalle = detalle.get("mensaje") or detalle.get("message") or str(detalle)
    return f"{respuesta.status_code}: {detalle or respuesta.reason_phrase or 'sin detalle'}"


class Limitador:
    """Ventana deslizante: como mucho `maximo` llamadas en `ventana` segundos."""

    def __init__(
        self,
        maximo: int = LOGINS_POR_VENTANA,
        ventana: float = VENTANA,
        *,
        reloj: Reloj = time.monotonic,
        dormir: Dormir = asyncio.sleep,
    ):
        self.maximo = maximo
        self.ventana = ventana
        self.reloj = reloj
        self.dormir = dormir
        self.momentos: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def esperar(self) -> None:
        async with self._lock:
            while True:
                ahora = self.reloj()
                while self.momentos and ahora - self.momentos[0] >= self.ventana:
                    self.momentos.popleft()
                if len(self.momentos) < self.maximo:
                    self.momentos.append(ahora)
                    return
                await self.dormir(self.momentos[0] + self.ventana - ahora)


async def pedir(
    cliente: httpx.AsyncClient, metodo: str, url: str, *, dormir: Dormir = asyncio.sleep, **kwargs
) -> httpx.Response:
    """Hace la llamada; ante un 429 espera `Retry-After` (o 60 s) y reintenta. Los errores de red son `ErrorServicio`."""
    for _ in range(REINTENTOS_429):
        try:
            respuesta = await cliente.request(metodo, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise ErrorServicio(f"timeout: {metodo} {url}") from exc
        except httpx.TransportError as exc:
            raise ErrorServicio(f"error de conexión: {exc.__class__.__name__} en {metodo} {url}") from exc
        if respuesta.status_code != 429:
            return respuesta
        try:
            espera = float(respuesta.headers.get("retry-after", ESPERA_429))
        except ValueError:
            espera = ESPERA_429
        await dormir(espera)
    raise ErrorServicio(f"429: demasiados intentos en {metodo} {url}", 429)


class Sesion:
    """Una cuenta de identity con su cliente propio, que guarda la cookie de refresh."""

    def __init__(
        self,
        url: str,
        email: str,
        password: str,
        limitador: Limitador,
        *,
        transporte: httpx.AsyncBaseTransport | None = None,
        dormir: Dormir = asyncio.sleep,
    ):
        self.email = email
        self.password = password
        self.limitador = limitador
        self.dormir = dormir
        self.cliente = httpx.AsyncClient(base_url=url, timeout=TIMEOUT, transport=transporte)
        self.token: str | None = None

    async def cerrar(self) -> None:
        await self.cliente.aclose()

    @property
    def cabeceras(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def login(self) -> None:
        await self.limitador.esperar()
        r = await pedir(
            self.cliente,
            "POST",
            "/api/v1/auth/login",
            json={"email": self.email, "password": self.password},
            dormir=self.dormir,
        )
        if r.status_code == 401:
            raise CredencialesInvalidas(f"credenciales inválidas para {self.email}", 401)
        if r.status_code != 200:
            raise ErrorServicio(f"login de {self.email}: {motivo_de(r)}", r.status_code)
        self.token = r.json()["access_token"]

    async def renovar(self) -> None:
        """Renueva con la cookie de refresh; si no se puede, vuelve a iniciar sesión."""
        r = await pedir(self.cliente, "POST", "/api/v1/auth/refresh", dormir=self.dormir)
        if r.status_code == 200:
            self.token = r.json()["access_token"]
        else:
            await self.login()

    async def con_token(self, cliente: httpx.AsyncClient, metodo: str, url: str, **kwargs) -> httpx.Response:
        """Llama con el token; ante un 401 renueva la sesión y reintenta una vez."""
        r = await pedir(cliente, metodo, url, headers=self.cabeceras, dormir=self.dormir, **kwargs)
        if r.status_code == 401:
            await self.renovar()
            r = await pedir(cliente, metodo, url, headers=self.cabeceras, dormir=self.dormir, **kwargs)
        return r


class Identity:
    """Operaciones de admin: registrar cuentas y asignarles `event_owner`."""

    def __init__(self, admin: Sesion):
        self.admin = admin

    async def registrar(self, email: str, nombre: str, password: str) -> str:
        r = await pedir(
            self.admin.cliente,
            "POST",
            "/api/v1/auth/register",
            json={"email": email, "nombre": nombre, "password": password},
            dormir=self.admin.dormir,
        )
        if r.status_code != 201:
            raise ErrorServicio(f"registro de {email}: {motivo_de(r)}", r.status_code)
        return r.json()["id"]

    async def hacer_owner(self, user_id: str) -> None:
        r = await self.admin.con_token(self.admin.cliente, "PUT", f"/api/v1/users/{user_id}/roles/event_owner")
        if r.status_code != 200:
            raise ErrorServicio(f"rol event_owner para {user_id}: {motivo_de(r)}", r.status_code)


class Catalog:
    def __init__(self, url: str, *, transporte: httpx.AsyncBaseTransport | None = None):
        self.cliente = httpx.AsyncClient(base_url=url, timeout=TIMEOUT, transport=transporte)

    async def cerrar(self) -> None:
        await self.cliente.aclose()

    async def crear(self, owner: Sesion, cuerpo: dict) -> str:
        r = await owner.con_token(self.cliente, "POST", "/api/v1/owner/events", json=cuerpo)
        if r.status_code != 201:
            raise ErrorServicio(f"crear: {motivo_de(r)}", r.status_code)
        return r.json()["id"]

    async def publicar(self, owner: Sesion, evento_id: str) -> None:
        r = await owner.con_token(self.cliente, "POST", f"/api/v1/owner/events/{evento_id}/publish")
        if r.status_code != 200:
            raise ErrorServicio(f"publicar: {motivo_de(r)}", r.status_code)
