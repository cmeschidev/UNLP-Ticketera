"""Recuperación de contraseña por la API, con PostgreSQL y Redis reales y notificaciones falso."""

import asyncio
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select, text

from identity.application.ports import NotificacionesNoDisponibles
from identity.infrastructure.models import OutboxRow

pytestmark = pytest.mark.integration

MENSAJE = "Si el email corresponde a una cuenta, te mandamos un link para restablecer la contraseña."


class Notificador:
    def __init__(self) -> None:
        self.pedidos: list[dict] = []
        self.caido = False

    def enviar_recuperacion(self, *, email, nombre, link, clave):
        if self.caido:
            raise NotificacionesNoDisponibles("notifications no respondió")
        self.pedidos.append({"email": email, "link": link, "clave": clave})


@pytest.fixture
def notificador():
    return Notificador()


@pytest.fixture
def container(make_container, notificador):
    c = make_container()
    c.__dict__["notificador"] = notificador  # antes de armar las dependencias
    c.bootstrap()
    return c


async def registrar(client, email="ana@example.com"):
    r = await client.post("/api/v1/auth/register", json={"email": email, "nombre": "Ana", "password": "secreta123"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def pedir(client, email="ana@example.com"):
    return await client.post("/api/v1/auth/password-reset", json={"email": email})


def token_de(pedido) -> str:
    return parse_qs(urlsplit(pedido["link"]).query)["token"][0]


async def confirmar(client, token, password="nueva-clave-1"):
    return await client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "password": password})


async def login(client, password):
    return await client.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": password})


async def test_respuesta_identica_exista_o_no_la_cuenta(client, notificador):
    await registrar(client)

    existente = await pedir(client)
    inexistente = await pedir(client, "nadie@example.com")
    invalido = await pedir(client, "no-es-email")

    for r in (existente, inexistente, invalido):
        assert r.status_code == 202 and r.json() == {"detail": MENSAJE}
    [pedido] = notificador.pedidos
    assert pedido["email"] == "ana@example.com"
    assert pedido["link"].startswith("http://localhost:3001/restablecer?token=")


async def test_restablecer_cierra_las_sesiones_y_publica_el_evento(client, notificador, db):
    ana = await registrar(client)
    assert (await login(client, "secreta123")).status_code == 200
    refresh_viejo = client.cookies.get("refresh_token")
    assert refresh_viejo
    client.cookies.clear()
    await pedir(client)

    r = await confirmar(client, token_de(notificador.pedidos[0]))

    assert r.status_code == 204
    assert (await login(client, "secreta123")).status_code == 401
    assert (await login(client, "nueva-clave-1")).status_code == 200
    client.cookies.clear()
    client.cookies.set("refresh_token", refresh_viejo)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    with db.connect() as conn:
        payloads = conn.execute(
            select(OutboxRow.payload).where(OutboxRow.event_type == "ContrasenaRestablecida")
        ).scalars()
        assert [p["data"] for p in payloads] == [{"user_id": ana}]


async def test_token_usado_vencido_o_inexistente(client, notificador, db):
    await registrar(client)
    await pedir(client)
    token = token_de(notificador.pedidos[0])
    assert (await confirmar(client, token)).status_code == 204

    usado = await confirmar(client, token, "otra-clave-2")
    inexistente = await confirmar(client, "no-existe")

    assert usado.status_code == inexistente.status_code == 400
    assert usado.json() == inexistente.json() == {"detail": "El link no es válido o venció. Pedí uno nuevo."}


async def test_password_invalida_no_consume_el_token(client, notificador):
    await registrar(client)
    await pedir(client)
    token = token_de(notificador.pedidos[0])

    r = await confirmar(client, token, "corta")

    assert r.status_code == 422
    assert (await confirmar(client, token)).status_code == 204


async def test_confirmaciones_concurrentes(client, notificador, db):
    await registrar(client)
    await pedir(client)
    token = token_de(notificador.pedidos[0])

    respuestas = await asyncio.gather(confirmar(client, token), confirmar(client, token, "otra-clave-2"))

    assert sorted(r.status_code for r in respuestas) == [204, 400]
    with db.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM outbox WHERE event_type = 'ContrasenaRestablecida'")).scalar() == 1
        )


async def test_limite_por_ip(client, notificador):
    for i in range(10):
        assert (await pedir(client, f"x{i}@example.com")).status_code == 202

    r = await pedir(client)

    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


async def test_dos_pedidos_seguidos_del_mismo_email(client, notificador):
    await registrar(client)

    await pedir(client)
    r = await pedir(client)

    assert r.status_code == 202 and r.json() == {"detail": MENSAJE}
    assert len(notificador.pedidos) == 1


async def test_notificaciones_caido_no_deja_token_y_permite_reintentar(client, notificador, db):
    await registrar(client)
    notificador.caido = True

    r = await pedir(client)

    assert r.status_code == 202 and r.json() == {"detail": MENSAJE}
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM token_recuperacion")).scalar() == 0
    notificador.caido = False
    assert (await pedir(client)).status_code == 202
    assert len(notificador.pedidos) == 1


async def test_formulario_redirige_a_la_pagina(client, notificador):
    await registrar(client)
    headers = {"Origin": "http://localhost:3001"}

    r = await client.post("/api/v1/auth/password-reset/form", data={"email": "ana@example.com"}, headers=headers)

    assert r.status_code == 303 and r.headers["location"] == "http://localhost:3001/recuperar?enviado=1"
    assert len(notificador.pedidos) == 1


async def test_formulario_con_limite(client, notificador):
    headers = {"Origin": "http://localhost:3001"}
    for i in range(10):
        await pedir(client, f"x{i}@example.com")

    r = await client.post("/api/v1/auth/password-reset/form", data={"email": "ana@example.com"}, headers=headers)

    assert r.status_code == 303 and r.headers["location"].endswith("/recuperar?error=limite")


async def test_formulario_de_otro_origen(client):
    r = await client.post(
        "/api/v1/auth/password-reset/form", data={"email": "a@b.com"}, headers={"Origin": "http://evil.example"}
    )
    assert r.status_code == 403
