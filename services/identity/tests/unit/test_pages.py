"""6.1 a 6.3: los State de las páginas, con un contenedor falso y cookies de `ticketera_auth.testing`.

Se llaman los handlers reales (`Handler.fn`) y los computed vars (`_fget`) sobre un objeto que
imita al State, sin levantar Reflex.
"""

import copy
import inspect
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import identity.container as container_module
from identity.application import use_cases as uc
from identity.application.errors import Conflicto, DatosInvalidos
from identity.application.views import Pagina, UsuarioView
from identity.presentation.pages.admin_usuarios import AdminUsuariosState
from identity.presentation.pages.cuenta import CuentaState, IndexState
from identity.presentation.pages.login import LoginState
from identity.presentation.pages.registro import RegistroState
from ticketera_auth import StaticKeyProvider, TokenValidator, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-ui")
UI = "http://localhost:3001"
REFRESH = "http://localhost:8001/api/v1/auth/refresh?next="


def vista(id="u-1", roles=("customer",), activo=True, email="ana@example.com"):
    return UsuarioView(
        id=id,
        email=email,
        nombre="Ana",
        roles=sorted(roles),
        activo=activo,
        creado_en=datetime(2026, 11, 20, tzinfo=UTC),
    )


class FakeContainer:
    def __init__(self) -> None:
        self.auth_config = load_config({})
        self.validator = TokenValidator(StaticKeyProvider(KEYPAIR.jwks), issuer="identity")
        self.llamadas: list[tuple[str, dict]] = []
        self.respuestas: dict[type, object] = {}

    def caso(self, cls):
        def ejecutar(**kwargs):
            self.llamadas.append((cls.__name__, kwargs))
            respuesta = self.respuestas.get(cls)
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta() if callable(respuesta) else respuesta

        return ejecutar


@pytest.fixture
def c(monkeypatch):
    fake = FakeContainer()
    monkeypatch.setattr(container_module, "get_container", lambda: fake)
    return fake


def state(cls, *, url=f"{UI}/cuenta", cookie="", **attrs):
    """Objeto con los vars del State, sus métodos privados y `router`."""
    metodos = {k: v for k, v in vars(cls).items() if inspect.isfunction(v)}
    obj = type(f"Fake{cls.__name__}", (), metodos)()
    for name, field in cls.get_fields().items():
        if name not in cls.base_vars:
            continue
        default = getattr(field, "default", None)
        if type(default).__name__ == "_MISSING_TYPE":
            factory = getattr(field, "default_factory", None)
            default = factory() if callable(factory) else None
        setattr(obj, name, copy.deepcopy(default))
    obj.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(url))
    for k, v in attrs.items():
        setattr(obj, k, v)
    return obj


def computed(cls, name, obj):
    return cls.computed_vars[name]._fget(obj)


def redirect_url(event) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in event.args)
    return json.loads(args["path"])


def cookie(roles=("customer",), sub="u-1", **kwargs) -> str:
    return f"theme=dark; access_token={issue_token(KEYPAIR, sub=sub, roles=roles, **kwargs)}"


# --- 6.1: login ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "error", "aviso"),
    [
        ("", "", ""),
        ("?error=credenciales", "Email o contraseña incorrectos", ""),
        ("?error=limite", "Demasiados intentos. Esperá unos minutos y volvé a intentar.", ""),
        ("?error=otra-cosa", "", ""),
        ("?registrado=1", "", "Cuenta creada. Ya podés iniciar sesión."),
    ],
)
def test_login_mensajes_segun_los_parametros(query, error, aviso):
    s = state(LoginState, url=f"{UI}/login{query}")
    assert computed(LoginState, "error", s) == error
    assert computed(LoginState, "aviso_registro", s) == aviso


def test_login_conserva_next():
    s = state(LoginState, url=f"{UI}/login?error=credenciales&next=http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos")
    assert computed(LoginState, "next_url", s) == "http://localhost:3002/mis-eventos"


# --- 6.1: registro -------------------------------------------------------------------------------


async def test_registro_exitoso_redirige_al_login(c):
    c.respuestas[uc.RegistrarCliente] = vista()
    s = state(RegistroState)

    evento = await RegistroState.registrar.fn(
        s, {"email": "ana@example.com", "nombre": "Ana", "password": "secreta123"}
    )

    assert redirect_url(evento) == "/login?registrado=1"
    assert c.llamadas == [("RegistrarCliente", {"email": "ana@example.com", "nombre": "Ana", "password": "secreta123"})]
    assert s.errores == {} and s.enviando is False


async def test_registro_errores_por_campo(c):
    c.respuestas[uc.RegistrarCliente] = DatosInvalidos({"email": "El email no es válido", "password": "Debe tener..."})
    s = state(RegistroState)

    assert await RegistroState.registrar.fn(s, {"email": "x", "nombre": "A", "password": "1"}) is None

    assert s.errores == {"email": "El email no es válido", "password": "Debe tener..."}


async def test_registro_email_existente_en_el_campo_email(c):
    c.respuestas[uc.RegistrarCliente] = Conflicto("Ya existe una cuenta con ese email")
    s = state(RegistroState)

    await RegistroState.registrar.fn(s, {"email": "ana@example.com", "nombre": "Ana", "password": "secreta123"})

    assert s.errores == {"email": "Ya existe una cuenta con ese email"}


# --- 6.2: cuenta ---------------------------------------------------------------------------------


async def test_cuenta_con_token_valido_muestra_los_datos(c):
    c.respuestas[uc.ConsultarCuenta] = vista(roles=("customer", "admin"))
    s = state(CuentaState, cookie=cookie(roles=["customer", "admin"]))

    assert await CuentaState.on_load.fn(s) is None

    assert s.cargada and s.nombre == "Ana" and s.email == "ana@example.com"
    assert s.roles == ["admin", "customer"] and s.alta == "20/11/2026"
    assert computed(CuentaState, "es_admin", s) is True
    assert c.llamadas == [("ConsultarCuenta", {"usuario_id": "u-1"})]


async def test_cuenta_con_token_vencido_redirige_al_refresh(c):
    s = state(CuentaState, cookie=cookie(ttl_seconds=-120))

    evento = await CuentaState.on_load.fn(s)

    assert redirect_url(evento) == f"{REFRESH}http%3A%2F%2Flocalhost%3A3001%2Fcuenta"
    assert c.llamadas == [] and not s.cargada


async def test_cuenta_sin_token_tras_renovar_redirige_al_login(c):
    s = state(CuentaState, url=f"{UI}/cuenta?auth_refreshed=1")

    evento = await CuentaState.on_load.fn(s)

    assert redirect_url(evento) == f"{UI}/login?next=http%3A%2F%2Flocalhost%3A3001%2Fcuenta"


def test_index_redirige_a_cuenta():
    assert redirect_url(IndexState.on_load.fn(state(IndexState, url=f"{UI}/"))) == "/cuenta"


# --- 6.3: admin ----------------------------------------------------------------------------------


async def test_cliente_ve_el_aviso_de_no_autorizado(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["customer"]))

    assert await AdminUsuariosState.on_load.fn(s) is None

    assert s.no_autorizado is True and s.usuarios == []
    assert c.llamadas == []


async def test_admin_ve_el_listado(c):
    c.respuestas[uc.ListarUsuarios] = Pagina(
        items=[
            vista("u-admin", ("admin", "customer"), email="admin@x.com"),
            vista("u-2", ("customer",), email="b@x.com"),
        ],
        page=1,
        size=20,
        total=2,
    )
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin", "customer"], sub="u-admin"))

    await AdminUsuariosState.on_load.fn(s)

    assert s.cargado and not s.no_autorizado and s.total == 2
    assert [u["email"] for u in s.usuarios] == ["admin@x.com", "b@x.com"]
    assert s.usuarios[0]["propio"] is True and s.usuarios[1]["tiene_event_owner"] is False
    assert c.llamadas == [("ListarUsuarios", {"email": None, "rol": None, "page": 1, "size": 20})]
    assert computed(AdminUsuariosState, "hay_siguiente", s) is False


async def test_admin_sin_sesion_redirige_al_refresh(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios")
    evento = await AdminUsuariosState.on_load.fn(s)
    assert redirect_url(evento).startswith(REFRESH)


async def test_handler_con_token_sin_admin_no_ejecuta_el_caso_de_uso(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["customer"]))

    for handler, args in (
        (AdminUsuariosState.asignar, ("u-2", "event_owner")),
        (AdminUsuariosState.revocar, ("u-2", "admin")),
        (AdminUsuariosState.desactivar, ("u-2",)),
        (AdminUsuariosState.activar, ("u-2",)),
    ):
        await handler.fn(s, *args)

    assert c.llamadas == []
    assert s.no_autorizado is True


async def test_handler_con_token_vencido_redirige_sin_ejecutar(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin"], ttl_seconds=-120))

    evento = await AdminUsuariosState.asignar.fn(s, "u-2", "event_owner")

    assert redirect_url(evento).startswith(REFRESH) and c.llamadas == []


async def test_admin_asigna_un_rol(c):
    c.respuestas[uc.ListarUsuarios] = Pagina(items=[], page=1, size=20, total=0)
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin"], sub="u-admin"))

    await AdminUsuariosState.asignar.fn(s, "u-2", "event_owner")

    assert c.llamadas[0] == ("AsignarRol", {"actor_id": "u-admin", "usuario_id": "u-2", "rol": "event_owner"})
    assert c.llamadas[1][0] == "ListarUsuarios"


async def test_admin_ve_el_error_de_una_regla(c):
    c.respuestas[uc.RevocarRol] = Conflicto("Un admin no puede quitarse a sí mismo el rol admin")
    c.respuestas[uc.ListarUsuarios] = Pagina(items=[], page=1, size=20, total=0)
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin"], sub="u-admin"))

    await AdminUsuariosState.revocar.fn(s, "u-admin", "admin")

    assert s.mensaje == "Un admin no puede quitarse a sí mismo el rol admin"


async def test_filtros_y_paginacion(c):
    c.respuestas[uc.ListarUsuarios] = Pagina(items=[], page=1, size=20, total=45)
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin"], sub="u-admin"))

    await AdminUsuariosState.filtrar.fn(s, {"email": " owner ", "rol": "event_owner"})
    await AdminUsuariosState.cambiar_pagina.fn(s, 1)

    assert c.llamadas[-1] == ("ListarUsuarios", {"email": "owner", "rol": "event_owner", "page": 2, "size": 20})
    assert computed(AdminUsuariosState, "hay_anterior", s) and computed(AdminUsuariosState, "hay_siguiente", s)

    await AdminUsuariosState.filtrar.fn(s, {"email": "", "rol": "todos"})
    assert c.llamadas[-1] == ("ListarUsuarios", {"email": None, "rol": None, "page": 1, "size": 20})
