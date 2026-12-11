"""Fakes HTTP de identity y catalog sobre `httpx.MockTransport`, con un reloj simulado."""

from __future__ import annotations

import itertools
import json

import httpx

IDENTITY = "http://identity.test"
CATALOG = "http://catalog.test"
ADMIN = ("admin@ticketera.local", "admin-demo")


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.t += max(segundos, 0)


class Fakes:
    def __init__(self, reloj: Reloj | None = None):
        self.reloj = reloj or Reloj()
        self.ids = itertools.count(1)
        self.usuarios: dict[str, dict] = {"u-admin": {"email": ADMIN[0], "password": ADMIN[1], "roles": ["admin"]}}
        self.tokens: dict[str, str] = {}  # token vigente → user_id
        self.refresh: dict[str, str] = {}
        self.logins: list[float] = []
        self.respuestas_429 = 0
        self.emails_tomados: set[str] = set()
        self.limite_logins: int | None = 30  # por 60 s, como identity
        self.eventos: dict[str, dict] = {}
        self.crear_falla: dict[str, int] = {}  # nombre del evento → status
        self.publicar_falla: dict[str, int] = {}
        self.catalog_caido = False
        self.vencer_al_crear: set[str] = set()  # nombres de eventos cuyo primer intento ve el token vencido
        self.llamadas: list[tuple[str, str]] = []
        self.transporte = httpx.MockTransport(self.atender)

    # utilidades

    def _id(self, prefijo: str) -> str:
        return f"{prefijo}-{next(self.ids)}"

    def usuario_por_email(self, email: str) -> dict | None:
        return next((dict(u, id=i) for i, u in self.usuarios.items() if u["email"] == email), None)

    def _usuario(self, request: httpx.Request) -> str | None:
        auth = request.headers.get("authorization", "")
        return self.tokens.get(auth.removeprefix("Bearer "))

    def vencer_tokens_de(self, user_id: str) -> None:
        for token in [t for t, u in self.tokens.items() if u == user_id]:
            del self.tokens[token]

    # despacho

    def atender(self, request: httpx.Request) -> httpx.Response:
        self.llamadas.append((request.method, f"{request.url.host}{request.url.path}"))
        if request.url.host == "identity.test":
            return self._identity(request)
        if self.catalog_caido:
            raise httpx.ConnectError("conexión rechazada", request=request)
        return self._catalog(request)

    def _identity(self, request: httpx.Request) -> httpx.Response:
        ruta = request.url.path
        cuerpo = json.loads(request.content) if request.content else {}
        if ruta == "/api/v1/auth/login":
            ahora = self.reloj()
            recientes = [t for t in self.logins if ahora - t < 60]
            if self.limite_logins is not None and len(recientes) >= self.limite_logins:
                self.respuestas_429 += 1
                return httpx.Response(429, headers={"Retry-After": "60"}, json={"detail": "Demasiados intentos"})
            self.logins.append(ahora)
            u = self.usuario_por_email(cuerpo["email"])
            if u is None or u["password"] != cuerpo["password"]:
                return httpx.Response(401, json={"detail": "Credenciales inválidas"})
            token, refresh = self._id("tok"), self._id("ref")
            self.tokens[token] = u["id"]
            self.refresh[refresh] = u["id"]
            return httpx.Response(
                200,
                json={"access_token": token, "token_type": "Bearer", "expires_in": 900},
                headers={"set-cookie": f"refresh_token={refresh}; Path=/api/v1/auth; HttpOnly"},
            )
        if ruta == "/api/v1/auth/refresh":
            ref = request.headers.get("cookie", "").removeprefix("refresh_token=")
            user_id = self.refresh.get(ref)
            if user_id is None:
                return httpx.Response(401, json={"detail": "Sesión vencida"})
            token = self._id("tok")
            self.tokens[token] = user_id
            return httpx.Response(200, json={"access_token": token, "token_type": "Bearer", "expires_in": 900})
        if ruta == "/api/v1/auth/register":
            if cuerpo["email"] in self.emails_tomados or self.usuario_por_email(cuerpo["email"]):
                return httpx.Response(409, json={"detail": "El email ya está registrado"})
            assert 8 <= len(cuerpo["password"]) <= 128
            user_id = self._id("u")
            self.usuarios[user_id] = {
                "email": cuerpo["email"],
                "password": cuerpo["password"],
                "roles": ["customer"],
                "nombre": cuerpo["nombre"],
            }
            return httpx.Response(
                201,
                json={
                    "id": user_id,
                    "email": cuerpo["email"],
                    "nombre": cuerpo["nombre"],
                    "roles": ["customer"],
                    "activo": True,
                    "creado_en": "2026-12-09T00:00:00Z",
                },
            )
        if ruta.startswith("/api/v1/users/") and ruta.endswith("/roles/event_owner") and request.method == "PUT":
            actor = self._usuario(request)
            if actor is None:
                return httpx.Response(401, json={"detail": "No autenticado"})
            if "admin" not in self.usuarios[actor]["roles"]:
                return httpx.Response(403, json={"detail": "Prohibido"})
            user_id = ruta.split("/")[4]
            self.usuarios[user_id]["roles"] = ["event_owner"]
            return httpx.Response(200, json={"id": user_id})
        return httpx.Response(404, json={"detail": "No existe"})

    def _catalog(self, request: httpx.Request) -> httpx.Response:
        ruta = request.url.path
        user_id = self._usuario(request)
        if ruta == "/api/v1/owner/events" and request.method == "POST":
            cuerpo = json.loads(request.content)
            nombre = cuerpo["nombre"]
            if nombre in self.vencer_al_crear:
                self.vencer_al_crear.discard(nombre)
                if user_id:
                    self.vencer_tokens_de(user_id)
                return httpx.Response(401, json={"detail": "Token vencido"})
            if user_id is None:
                return httpx.Response(401, json={"detail": "No autenticado"})
            if "event_owner" not in self.usuarios[user_id]["roles"]:
                return httpx.Response(403, json={"detail": "Prohibido"})
            if nombre in self.crear_falla:
                return httpx.Response(self.crear_falla[nombre], json={"detail": "Error interno"})
            evento_id = self._id("ev")
            self.eventos[evento_id] = {"owner": user_id, "cuerpo": cuerpo, "publicado": False}
            return httpx.Response(201, json={"id": evento_id, "nombre": nombre})
        if ruta.startswith("/api/v1/owner/events/") and ruta.endswith("/publish"):
            if user_id is None:
                return httpx.Response(401, json={"detail": "No autenticado"})
            evento_id = ruta.split("/")[5]
            ev = self.eventos[evento_id]
            if ev["owner"] != user_id:
                return httpx.Response(404, json={"detail": "No existe"})
            if ev["cuerpo"]["nombre"] in self.publicar_falla:
                return httpx.Response(
                    self.publicar_falla[ev["cuerpo"]["nombre"]], json={"detail": "El evento no es válido para publicar"}
                )
            ev["publicado"] = True
            return httpx.Response(200, json={"id": evento_id})
        return httpx.Response(404, json={"detail": "No existe"})

    # consultas para los tests

    def publicados(self) -> list[dict]:
        return [e for e in self.eventos.values() if e["publicado"]]

    def creaciones(self) -> int:
        return sum(1 for m, r in self.llamadas if m == "POST" and r == "catalog.test/api/v1/owner/events")
