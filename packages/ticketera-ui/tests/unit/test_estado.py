"""Estado del menú: sesión desde la cookie, sin redirigir y sin exponer el token."""

from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import ticketera_ui.estado as estado
from ticketera_auth import KeysUnavailable, StaticKeyProvider, TokenValidator
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token
from ticketera_ui import MenuConfig, MenuUsuarioState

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
    def _usar(validador=None):
        validador = validador or TokenValidator(StaticKeyProvider(KEYPAIR.jwks), issuer="identity")
        monkeypatch.setattr(estado, "obtener_validador", lambda: validador)
        monkeypatch.setattr(estado, "obtener_config", lambda: MenuConfig.from_env({}))

    return _usar


def state(cookie=""):
    s = SimpleNamespace(
        con_sesion=True,
        email="",
        roles=[],
        pagina_actual="",
        login_action="",
        registro_url="",
        logout_action="",
        items=[],
    )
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
    token = issue_token(KEYPAIR, roles=["customer"], email="cliente@ticketera.local")

    s = await cargar(f"access_token={token}; otra=1")

    assert s.con_sesion and s.email == "cliente@ticketera.local" and s.roles == ["customer"]
    assert etiquetas(s) == ["Sesión iniciada como cliente@ticketera.local", "Mis entradas", "Perfil", "Cerrar sesión"]
    assert s.pagina_actual == PAGINA
    assert s.login_action == "http://localhost:8001/api/v1/auth/login/form"
    assert s.registro_url == "http://localhost:3001/registro"
    assert s.logout_action.startswith("http://localhost:8001/api/v1/auth/logout?next=")


async def test_items_con_separadores_y_titulo(usar):
    usar()
    s = await cargar(f"access_token={issue_token(KEYPAIR, roles=['admin'], email='a@t.l')}")

    assert [i["tipo"] for i in s.items] == [
        "texto", "separador", "titulo", "link", "link", "link", "link", "link", "separador", "link", "logout",
    ]  # fmt: skip


async def test_sin_cookie(usar):
    usar()
    s = await cargar()

    assert not s.con_sesion and s.items == [] and s.roles == []
    assert s.pagina_actual == PAGINA and s.login_action  # el login vuelve a esta página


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
    token = issue_token(KEYPAIR, roles=["customer"], email="cliente@ticketera.local")
    s = await cargar(f"access_token={token}")
    publico = {k: v for k, v in vars(s).items() if k != "router"}

    assert token not in repr(publico)
    assert "cliente@ticketera.local" in repr(publico) and "customer" in repr(publico)
    assert set(MenuUsuarioState.base_vars) == {
        "con_sesion", "email", "roles", "pagina_actual", "login_action", "registro_url", "logout_action", "items",
    }  # fmt: skip
