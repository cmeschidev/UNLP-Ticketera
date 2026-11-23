"""Página `/envios`: el State real (`Handler.fn`) sobre un objeto que imita al State, sin Reflex."""

import types
from types import SimpleNamespace

import pytest
from fakes import CanalFake, DatosEnMemoria, DirectorioFake, RelojFijo
from reflex.istate.data import ReflexURL

import notifications.container as container_module
from notifications.application import casos as uc
from notifications.container import Container
from notifications.domain.eventos import ContextoReglas
from notifications.domain.notificacion import Notificacion
from notifications.presentation.pages.envios import EnviosState
from notifications.settings import NotificationsSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-envios")
UI = "http://localhost:3005"


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


@pytest.fixture
def datos(monkeypatch):
    datos = DatosEnMemoria()
    reloj = RelojFijo()
    with datos.uow() as uow:
        for i, (estado, error) in enumerate([("enviada", None), ("fallida", "destinatario_inexistente")]):
            n = Notificacion.por_evento(
                user_id=f"u-{i}",
                plantilla="cortesia-emitida",
                parametros={},
                stream="sales.cortesia",
                event_id=f"e-{i}",
                event_type="sales.cortesia.emitida",
                ahora=reloj.ahora(),
            )
            if estado == "enviada":
                n.marcar_enviada(reloj.ahora())
            else:
                n.registrar_falla_definitiva(error)
            uow.notificaciones.agregar(n)
            reloj.avanzar(1)

    def usar(key_provider=None):
        c = Container(
            NotificationsSettings(), load_config({}), key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks)
        )
        c.__dict__["deps"] = uc.Dependencias(
            uow=datos.uow,
            canal=CanalFake(),
            directorio=DirectorioFake(),
            reloj=reloj,
            contexto_reglas=ContextoReglas("http://localhost:3001"),
        )
        monkeypatch.setattr(container_module, "get_container", lambda: c)

    return usar


def state(roles=("admin",), con_token=True):
    s = SimpleNamespace(estado="cargando", filtro="todos", filas=[])
    cookie = f"access_token={issue_token(KEYPAIR, sub='u-admin', roles=list(roles))}" if con_token else ""
    s.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(f"{UI}/envios"))
    s._cargar = types.MethodType(EnviosState._cargar, s)
    return s


async def test_admin_ve_los_envios_y_filtra(datos):
    datos()
    s = state()
    assert await EnviosState.on_load.fn(s) is None
    assert s.estado == "ok"
    assert [(f["user_id"], f["estado"]) for f in s.filas] == [("u-1", "fallida"), ("u-0", "enviada")]
    await EnviosState.cambiar_filtro.fn(s, "fallida")
    assert [f["ultimo_error"] for f in s.filas] == ["destinatario_inexistente"]
    await EnviosState.cambiar_filtro.fn(s, "inventado")
    assert s.filtro == "fallida"


async def test_sin_rol_admin_no_lista(datos):
    datos()
    s = state(roles=("customer",))
    await EnviosState.on_load.fn(s)
    assert s.estado == "sin_permiso" and s.filas == []
    await EnviosState.cambiar_filtro.fn(s, "fallida")
    assert s.filas == []


async def test_sin_sesion_redirige(datos):
    datos()
    evento = await EnviosState.on_load.fn(state(con_token=False))
    assert evento is not None and state().estado == "cargando"


async def test_identity_no_disponible(datos):
    datos(SinClaves())
    s = state()
    await EnviosState.on_load.fn(s)
    assert s.estado == "no_disponible" and s.filas == []
