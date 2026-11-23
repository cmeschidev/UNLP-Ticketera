"""De punta a punta en el borde del servicio: la app con su `lifespan` real (consumidor y entrega
periódica) recibe un `sales.cortesia.emitida` en Redis y entrega el mail por el canal simulado."""

import json
import time

import pytest
import redis
from conftest import KEYPAIR
from fakes import CanalFake, DirectorioFake
from fastapi.testclient import TestClient

from notifications.container import Container
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_token

pytestmark = pytest.mark.integration


def publicar(url: str, event_id: str, user_id: str) -> None:
    data = {
        "entrada_id": "en-1",
        "evento_id": "ev-1",
        "evento_nombre": "Recital X",
        "inicio_evento": "2026-12-01T21:00:00-03:00",
        "user_id": user_id,
        "owner_id": "u-owner",
    }
    redis.Redis.from_url(url, decode_responses=True).xadd(
        "sales.cortesia",
        {
            "event_id": event_id,
            "event_type": "sales.cortesia.emitida",
            "version": "1",
            "occurred_at": "2026-11-22T12:00:00+00:00",
            "request_id": "",
            "data": json.dumps(data),
        },
    )


def esperar(condicion, segundos: float = 20) -> None:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return
        time.sleep(0.2)
    raise AssertionError("no se cumplió a tiempo")


def app(db, database_url, redis_url, canal, directorio):
    settings = NotificationsSettings(
        database_url=database_url,
        redis_url=redis_url,
        intervalo_entrega_segundos=1,
        backoff_segundos=1,
        max_intentos=3,
    )
    c = Container(
        settings,
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        canal=canal,
        directorio=directorio,
    )
    return create_app(c)


ADMIN = {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-admin', roles=['admin'])}"}


def envios(cliente: TestClient, **filtros) -> list[dict]:
    return cliente.get("/api/v1/envios", params=filtros, headers=ADMIN).json()["items"]


def test_cortesia_de_punta_a_punta(db, database_url, redis_url, redis_client):
    canal = CanalFake()
    with TestClient(app(db, database_url, redis_url, canal, DirectorioFake({"u-1": "invitado@x.com"}))) as cliente:
        time.sleep(0.5)  # el consumidor crea el grupo
        publicar(redis_url, "e-1", "u-1")
        publicar(redis_url, "e-1", "u-1")  # reentrega del mismo evento
        esperar(lambda: canal.enviados)
        time.sleep(1.5)
        [enviado] = canal.enviados
        assert enviado.destinatario == "invitado@x.com"
        assert "Recital X" in enviado.mail.asunto and "01/12/2026 21:00" in enviado.mail.texto
        assert "http://localhost:3001/completar-registro" in enviado.mail.html
        [registro] = envios(cliente)
        assert registro["estado"] == "enviada" and registro["event_id"] == "e-1" and registro["intentos"] == 1


def test_identity_caido_reintenta_y_termina_fallida_sin_trabar_otra(db, database_url, redis_url, redis_client):
    canal = CanalFake()

    class DirectorioMitadCaido(DirectorioFake):
        def contacto(self, user_id):
            if user_id == "u-caido":
                self.caido = True
            try:
                return super().contacto(user_id)
            finally:
                self.caido = False

    directorio = DirectorioMitadCaido({"u-1": "invitado@x.com"})
    with TestClient(app(db, database_url, redis_url, canal, directorio)) as cliente:
        time.sleep(0.5)
        publicar(redis_url, "e-caido", "u-caido")
        publicar(redis_url, "e-ok", "u-1")
        esperar(lambda: [e["destinatario"] for e in [vars(m) for m in canal.enviados]] == ["invitado@x.com"], 10)
        esperar(lambda: envios(cliente, estado="fallida"), 30)
        [fallida] = envios(cliente, estado="fallida")
        assert fallida["event_id"] == "e-caido" and fallida["intentos"] == 3
        assert "identity" in fallida["ultimo_error"]
        [enviada] = envios(cliente, estado="enviada")
        assert enviada["event_id"] == "e-ok"
