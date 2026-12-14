"""Página del panel: los handlers reales (`Handler.fn`) sobre un objeto que imita al State, sin Reflex."""

from types import SimpleNamespace

import pytest
from fakes import Servicios, TokensFalsos, estado
from reflex.istate.data import ReflexURL

import dashboard.container as container_module
import dashboard.presentation.pages.panel as pag
from dashboard.container import Container
from dashboard.settings import load_settings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-panel")
UI = "http://localhost:3007"


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


@pytest.fixture
def servicios(monkeypatch):
    sv = Servicios()
    sv.estadisticas["sales"] = (
        200,
        estado(
            "sales",
            indicadores=[
                {"tipo": "numero", "clave": "nuevo", "etiqueta": "Algo nuevo", "valor": 12.5, "unidad": "%"},
                {
                    "tipo": "numero",
                    "clave": "vacio",
                    "etiqueta": "Vendidas",
                    "valor": None,
                    "nota": "sin datos todavía",
                },
                {
                    "tipo": "tabla",
                    "clave": "t",
                    "etiqueta": "Tabla nueva",
                    "columnas": ["owner", "retenido"],
                    "filas": [["Ana", 1500000]],
                },
            ],
        ),
    )

    def usar(key_provider=None):
        c = Container(
            load_settings({"DASHBOARD_SERVICIOS": "identity=http://identity:8001,sales=http://sales:8003"}),
            load_config({}),
            key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks),
            service_tokens=TokensFalsos(),
            transport=sv.transporte(),
        )
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return sv

    return usar


def estado_pagina(roles=("admin",), con_token=True):
    cookie = f"access_token={issue_token(KEYPAIR, sub='u-1', roles=list(roles))}" if con_token else ""
    router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(f"{UI}/"))
    return SimpleNamespace(
        estado="cargando",
        refrescando=False,
        generado="",
        mail_estado="",
        mail_motivo="",
        servicios=[],
        _vigilancia=0,
        router=router,
        _aplicar=lambda panel, s=None: None,
    )


def con_aplicar(s):
    s._aplicar = lambda panel: pag.PanelState._aplicar(s, panel)
    return s


async def test_admin_ve_el_panel(servicios):
    servicios()
    s = con_aplicar(estado_pagina())
    siguiente = await pag.PanelState.on_load.fn(s)
    assert s.estado == "ok" and siguiente == pag.PanelState.vigilar and s._vigilancia == 1
    assert [v.nombre for v in s.servicios] == ["identity", "sales"] and s.mail_estado == "ok"
    identity, sales = s.servicios
    assert identity.indicadores_motivo == "todavía no publica estadísticas"
    assert [(d.nombre, d.estado) for d in identity.dependencias] == [("postgres", "ok"), ("redis", "ok")]


async def test_indicadores_nuevos_se_muestran_sin_cambios(servicios):
    servicios()
    s = con_aplicar(estado_pagina())
    await pag.PanelState.on_load.fn(s)
    sales = s.servicios[1]
    assert [(n.etiqueta, n.valor, n.unidad, n.nota) for n in sales.numeros] == [
        ("Algo nuevo", "12,50", "%", ""),
        ("Vendidas", "—", "", "sin datos todavía"),
    ]
    (tabla,) = sales.tablas
    assert (tabla.etiqueta, tabla.columnas, tabla.filas) == (
        "Tabla nueva",
        ["owner", "retenido"],
        [["Ana", "1.500.000"]],
    )


@pytest.mark.parametrize("roles", [("event_owner",), ("sales:admin",)])
async def test_otro_rol_ve_sin_permiso(servicios, roles):
    sv = servicios()
    s = estado_pagina(roles)
    assert await pag.PanelState.on_load.fn(s) is None
    assert s.estado == "sin_permiso" and s.servicios == [] and sum(sv.consultas.values()) == 0


async def test_sin_sesion_redirige_a_identity(servicios):
    servicios()
    respuesta = await pag.PanelState.on_load.fn(estado_pagina(con_token=False))
    destino = dict((str(k), str(v)) for k, v in respuesta.args)["path"]
    assert "/api/v1/auth/refresh" in destino and "localhost%3A3007" in destino


async def test_identity_sin_claves(servicios):
    servicios(key_provider=SinClaves())
    s = estado_pagina()
    await pag.PanelState.on_load.fn(s)
    assert s.estado == "no_disponible"


async def test_refrescar_consulta_de_nuevo(servicios):
    sv = servicios()
    s = con_aplicar(estado_pagina())
    await pag.PanelState.on_load.fn(s)
    assert sv.consultas[("sales", "/health/ready")] == 1
    pasos = [paso async for paso in pag.PanelState.refrescar.fn(s)]
    assert pasos == [None] and not s.refrescando
    assert sv.consultas[("sales", "/health/ready")] == 2


async def test_refrescar_sin_permiso_no_hace_nada(servicios):
    sv = servicios()
    s = estado_pagina(("event_owner",))
    await pag.PanelState.on_load.fn(s)
    [paso async for paso in pag.PanelState.refrescar.fn(s)]
    assert sum(sv.consultas.values()) == 0
