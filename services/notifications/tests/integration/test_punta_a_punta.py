"""De punta a punta en el borde del servicio: la app con su `lifespan` real (consumidor y worker de
entrega) recibe eventos y pedidos directos, y los entrega por los canales (simulados o el gateway SMS
simulado del propio servicio)."""

import json
import time
from datetime import UTC, datetime

import pytest
import redis
from conftest import KEYPAIR
from fakes import CanalFake, DirectorioFake, canales_fake
from fastapi.testclient import TestClient

from notifications.container import Container
from notifications.domain.canales import Canal
from notifications.domain.notificacion import Notificacion
from notifications.infrastructure.cola import STREAM_COLA
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.infrastructure.resiliencia import crear_breaker
from notifications.infrastructure.sms_http import CanalSmsHttp
from notifications.infrastructure.sql import SqlUnitOfWork
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token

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


def contenedor(db, database_url, redis_url, canales, directorio=None, intervalo=1) -> Container:
    settings = NotificationsSettings(
        database_url=database_url,
        redis_url=redis_url,
        intervalo_entrega_segundos=intervalo,
        backoff_segundos=1,
        max_intentos=3,
        consumir_etapa_iii=True,
    )
    return Container(
        settings,
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        canales=canales,
        directorio=directorio or DirectorioFake({"u-1": "invitado@x.com"}),
    )


def app(db, database_url, redis_url, canal, directorio):
    return create_app(contenedor(db, database_url, redis_url, {Canal.EMAIL: canal}, directorio))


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
        assert enviado.destino == "invitado@x.com"
        assert "Recital X" in enviado.mensaje.asunto and "01/12/2026 21:00" in enviado.mensaje.texto
        assert "http://localhost:3001/completar-registro" in enviado.mensaje.html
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
        esperar(lambda: [m.destino for m in canal.enviados] == ["invitado@x.com"], 10)
        esperar(lambda: envios(cliente, estado="fallida"), 30)
        [fallida] = envios(cliente, estado="fallida")
        assert fallida["event_id"] == "e-caido" and fallida["intentos"] == 3
        assert "identity" in fallida["ultimo_error"]
        [enviada] = envios(cliente, estado="enviada")
        assert enviada["event_id"] == "e-ok"


SERVICIO = {"Authorization": f"Bearer {issue_service_token(KEYPAIR, 'identity', ['notifications:send'])}"}
PEDIDO = {
    "plantilla": "completar-registro",
    "canal": "email",
    "destinatario": {"email": "persona@x.com"},
    "parametros": {"link": "http://localhost:3001/completar-registro/t-1"},
}


def pedir(cliente: TestClient, clave: str, cuerpo: dict = PEDIDO) -> dict:
    r = cliente.post("/api/v1/envios", json=cuerpo, headers={**SERVICIO, "Idempotency-Key": clave})
    assert r.status_code == 202, r.text
    return r.json()


def test_con_aviso_se_entrega_en_menos_de_2_segundos(db, database_url, redis_url, redis_client):
    canales = canales_fake()
    c = contenedor(db, database_url, redis_url, canales, intervalo=30)  # el sondeo no llegaría a tiempo
    with TestClient(create_app(c)) as cliente:
        time.sleep(1)  # el worker vació la cola y espera avisos
        inicio = time.monotonic()
        pedir(cliente, "k-rapido")
        esperar(lambda: canales[Canal.EMAIL].enviados, 5)
        assert time.monotonic() - inicio < 2


def test_sin_redis_el_sondeo_entrega_igual(db, database_url, redis_url, redis_client):
    canales = canales_fake()
    c = contenedor(db, database_url, redis_url, canales, intervalo=1)
    c.__dict__["redis_espera"] = crear_cliente_redis("redis://127.0.0.1:1/0")  # la espera no tiene Redis
    with TestClient(create_app(c)) as cliente:
        redis_client.delete(STREAM_COLA)
        pedir(cliente, "k-sondeo")
        esperar(lambda: canales[Canal.EMAIL].enviados, 10)


def test_pendientes_de_antes_se_retoman_al_arrancar(db, database_url, redis_url, redis_client):
    n = Notificacion.directa(
        plantilla="completar-registro",
        parametros={"link": "http://l/t"},
        cliente="identity",
        canal=Canal.EMAIL,
        destino="vieja@x.com",
        ahora=datetime.now(UTC),
    )
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(n)
    canales = canales_fake()
    with TestClient(create_app(contenedor(db, database_url, redis_url, canales, intervalo=30))):
        esperar(lambda: canales[Canal.EMAIL].enviados, 5)
    assert canales[Canal.EMAIL].enviados[0].destino == "vieja@x.com"


def test_sms_por_el_gateway_simulado(db, database_url, redis_url, redis_client):
    c = contenedor(db, database_url, redis_url, {Canal.EMAIL: CanalFake()})
    aplicacion = create_app(c)
    with TestClient(aplicacion) as cliente:
        # el canal SMS real llama por HTTP al simulador montado en la misma app, con su propio cliente
        # (el transporte de un TestClient no se comparte entre hilos)
        gateway = TestClient(aplicacion)
        c.canales[Canal.SMS] = CanalSmsHttp(
            "http://testserver/fake-sms/api", crear_breaker("sms-e2e", None), transport=gateway._transport
        )
        envio = pedir(cliente, "k-sms", {**PEDIDO, "canal": "sms", "destinatario": {"telefono": "+5492215550101"}})
        esperar(lambda: cliente.get("/fake-sms/api/mensajes").json(), 10)
        [sms] = cliente.get("/fake-sms/api/mensajes").json()
        assert sms["para"] == "+5492215550101" and sms["texto"].startswith("tiketeAR: ")
        assert "/completar-registro/t-1" in sms["texto"]
        esperar(lambda: cliente.get(f"/api/v1/envios/{envio['envio_id']}", headers=ADMIN).json()["estado"] == "enviada")
        # un número inexistente queda fallido sin reintentos
        mala = pedir(cliente, "k-mala", {**PEDIDO, "canal": "sms", "destinatario": {"telefono": "+5492215550000"}})
        esperar(lambda: cliente.get(f"/api/v1/envios/{mala['envio_id']}", headers=ADMIN).json()["estado"] == "fallida")
        detalle = cliente.get(f"/api/v1/envios/{mala['envio_id']}", headers=ADMIN).json()
        assert detalle["ultimo_error"] == "destinatario_rechazado" and detalle["intentos"] == 1
