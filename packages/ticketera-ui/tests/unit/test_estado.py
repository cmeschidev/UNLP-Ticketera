"""Estado del menú: sesión desde la cookie, sin redirigir y sin exponer el token."""

import json
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from reflex.istate.data import ReflexURL

import ticketera_ui.estado as estado
from ticketera_auth import KeysUnavailable, StaticKeyProvider, TokenValidator
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token
from ticketera_ui import MenuConfig, MenuUsuarioState, RaizState

KEYPAIR = generate_keypair("k-menu")
PAGINA = "http://localhost:3003/eventos/e-1"


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


class Explota:
    async def validate(self, token, source):
        raise RuntimeError("fallo inesperado")


@pytest.fixture
def usar(monkeypatch):
    def _usar(validador=None, env=None):
        validador = validador or TokenValidator(StaticKeyProvider(KEYPAIR.jwks), issuer="identity")
        monkeypatch.setattr(estado, "obtener_validador", lambda: validador)
        monkeypatch.setattr(estado, "obtener_config", lambda: MenuConfig.from_env(env or {}))

    return _usar


def state(cookie=""):
    s = SimpleNamespace(con_sesion=True, roles=[], entrada_url="", login_url="", logout_action="", items=[])
    s.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(PAGINA))
    return s


async def cargar(cookie=""):
    s = state(cookie)
    assert await MenuUsuarioState.cargar.fn(s) is None  # nunca redirige
    return s


def etiquetas(s):
    return [i["etiqueta"] for i in s.items if i["tipo"] not in ("separador",)]


async def test_sesion_valida(usar):
    usar()
    token = issue_token(KEYPAIR, roles=["customer"])

    s = await cargar(f"access_token={token}; otra=1")

    assert s.con_sesion and s.roles == ["customer"]
    assert etiquetas(s) == ["Mis entradas", "Perfil", "Cerrar sesión"]
    assert s.logout_action.startswith("http://localhost:8001/api/v1/auth/logout?next=")


async def test_items_con_separadores_y_titulo(usar):
    usar()
    s = await cargar(f"access_token={issue_token(KEYPAIR, roles=['admin'])}")

    assert [i["tipo"] for i in s.items] == [
        "titulo", "link", "link", "link", "link", "separador", "link", "logout",
    ]  # fmt: skip


async def test_sin_cookie(usar):
    usar()
    s = await cargar()

    assert not s.con_sesion and s.items == [] and s.roles == []
    assert s.login_url == "http://localhost:3001/login?next=" + quote(PAGINA, safe="")  # vuelve a esta página


async def test_token_vencido(usar):
    usar()
    s = await cargar(f"access_token={issue_token(KEYPAIR, ttl_seconds=-120)}")

    assert not s.con_sesion and s.items == []


async def test_token_de_servicio_en_la_cookie(usar):
    usar()
    s = await cargar(f"access_token={issue_service_token(KEYPAIR)}")

    assert not s.con_sesion


async def test_identity_sin_claves(usar):
    usar(TokenValidator(SinClaves(), issuer="identity"))
    s = await cargar(f"access_token={issue_token(KEYPAIR)}")

    assert not s.con_sesion


async def test_fallo_inesperado_del_validador(usar):
    usar(Explota())
    s = await cargar(f"access_token={issue_token(KEYPAIR)}")

    assert not s.con_sesion


async def test_el_estado_no_contiene_el_token(usar):
    usar()
    token = issue_token(KEYPAIR, roles=["customer"])
    s = await cargar(f"access_token={token}")
    publico = {k: v for k, v in vars(s).items() if k != "router"}

    assert token not in repr(publico)
    assert "customer" in repr(publico)
    assert set(MenuUsuarioState.base_vars) == {
        "con_sesion", "roles", "entrada_url", "login_url", "logout_action", "items",
    }  # fmt: skip


def test_hay_destinos_antes_de_cargar():
    campos = MenuUsuarioState.get_fields()

    assert campos["entrada_url"].default.endswith("/events")
    assert campos["login_url"].default.endswith("/login")
    assert "/api/v1/auth/logout?next=" in campos["logout_action"].default


async def test_la_entrada_sale_de_la_configuracion_en_ejecucion(usar):
    usar(env={"TICKETERA_CATALOG_UI_URL": "https://eventos.ejemplo.test"})

    s = await cargar()

    assert s.entrada_url == "https://eventos.ejemplo.test/events"


# --- `/` de cada interfaz --------------------------------------------------------------------------


def destino_de_la_raiz(cookie=""):
    s = SimpleNamespace(router=SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(PAGINA)))
    evento = RaizState.on_load.fn(s)
    return json.loads(dict((k._js_expr, v._js_expr) for k, v in evento.args)["path"])


@pytest.mark.parametrize("cookie", ["", "valida", "vencida", "access_token=basura"])
def test_la_raiz_lleva_a_la_entrada_sin_validar_la_sesion(usar, cookie):
    usar(Explota())  # si consultara la sesión, fallaría
    valores = {
        "valida": f"access_token={issue_token(KEYPAIR)}",
        "vencida": f"access_token={issue_token(KEYPAIR, ttl_seconds=-120)}",
    }

    assert destino_de_la_raiz(valores.get(cookie, cookie)) == "http://localhost:3002/events"


def test_la_raiz_no_necesita_las_claves_de_identity(monkeypatch):
    def prohibido():
        raise AssertionError("la raíz no valida la sesión")

    monkeypatch.setattr(estado, "obtener_validador", prohibido)
    monkeypatch.setattr(
        estado, "obtener_config", lambda: MenuConfig.from_env({"TICKETERA_CATALOG_UI_URL": "https://eventos.test"})
    )

    assert destino_de_la_raiz() == "https://eventos.test/events"
