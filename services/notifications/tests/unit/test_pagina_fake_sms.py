"""Página `/fake-sms`: bandeja y fallas con un Redis falso en memoria."""

from types import SimpleNamespace

import pytest
import redis

import notifications.container as container_module
from notifications.container import Container
from notifications.fake_sms.bandeja import BandejaSms, FallasSms, SmsRecibido
from notifications.presentation.pages.fake_sms import FakeSmsState
from notifications.settings import NotificationsSettings
from ticketera_auth import load_config


class BandejaFake:
    def __init__(self):
        self.mensajes = [SmsRecibido("m-1", "+5492215550101", "tiketeAR: hola", "2026-12-09T18:00:00.123+00:00")]
        self.f = FallasSms()
        self.caida = False

    def _chequear(self):
        if self.caida:
            raise redis.ConnectionError("sin redis")

    def listar(self):
        self._chequear()
        return list(self.mensajes)

    def vaciar(self):
        self._chequear()
        self.mensajes = []

    def fallas(self):
        self._chequear()
        return self.f

    def guardar_fallas(self, f):
        self._chequear()
        self.f = f


@pytest.fixture
def bandeja(monkeypatch):
    b = BandejaFake()
    c = Container(NotificationsSettings(), load_config({}))
    c.__dict__["bandeja_sms"] = b
    monkeypatch.setattr(container_module, "get_container", lambda: c)
    return b


def state():
    return SimpleNamespace(estado="cargando", mensajes=[], caido=False, latencia_ms="0", tasa_error="0", mensaje="")


async def test_muestra_la_bandeja(bandeja):
    s = state()
    await FakeSmsState.on_load.fn(s)
    assert s.estado == "ok" and s.mensajes == [
        {"para": "+5492215550101", "texto": "tiketeAR: hola", "recibido_en": "2026-12-09 18:00:00"}
    ]
    await FakeSmsState.vaciar.fn(s)
    assert s.mensajes == [] and bandeja.mensajes == []


async def test_fallas(bandeja):
    s = state()
    await FakeSmsState.on_load.fn(s)
    FakeSmsState.set_falla.fn(s, "caido", True)
    FakeSmsState.set_falla.fn(s, "latencia_ms", "250")
    await FakeSmsState.guardar_fallas.fn(s)
    assert bandeja.f == FallasSms(caido=True, latencia_ms=250, tasa_error=0.0)
    s.tasa_error = "3"
    await FakeSmsState.guardar_fallas.fn(s)
    assert "de 0 a 1" in s.mensaje and bandeja.f.tasa_error == 0.0


async def test_sin_redis(bandeja):
    bandeja.caida = True
    s = state()
    await FakeSmsState.on_load.fn(s)
    assert s.estado == "no_disponible" and s.mensajes == []


def test_la_bandeja_real_es_la_del_contenedor():
    c = Container(NotificationsSettings(redis_url="redis://127.0.0.1:1/0"), load_config({}))
    assert isinstance(c.bandeja_sms, BandejaSms)
