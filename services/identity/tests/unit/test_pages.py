"""6.1 a 6.3: los State de las páginas, con un contenedor falso y cookies de `ticketera_auth.testing`.

Se llaman los handlers reales (`Handler.fn`) y los computed vars (`_fget`) sobre un objeto que
imita al State, sin levantar Reflex.
"""

import copy
import dataclasses
import inspect
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import reflex as rx
from reflex.istate.data import ReflexURL

import identity.container as container_module
import identity.presentation.estado as estado_module
from identity.application import solicitudes as sol
from identity.application import use_cases as uc
from identity.application.errors import (
    Conflicto,
    DatosInvalidos,
    NoPermitido,
    SolicitudYaDecidida,
    TokenRecuperacionInvalido,
)
from identity.application.estadisticas import ConsultarEstadisticas, EstadisticasView
from identity.application.recuperacion import RestablecerContrasena
from identity.application.views import Pagina, UsuarioView
from identity.domain.permisos import Actor
from identity.presentation.pages.admin_estado import AdminEstadoState, admin_estado_page
from identity.presentation.pages.admin_solicitudes import AdminSolicitudesState, _detalle, admin_solicitudes_page
from identity.presentation.pages.admin_usuarios import GENERAL, AdminUsuariosState, _fila, admin_usuarios_page
from identity.presentation.pages.cuenta import CuentaState, cuenta_page
from identity.presentation.pages.login import LoginState, login_page
from identity.presentation.pages.recuperacion import (
    MENSAJE_ENVIADO,
    MENSAJE_LIMITE,
    RecuperarState,
    RestablecerState,
    recuperar_page,
    restablecer_page,
)
from identity.presentation.pages.registro import RegistroState, registro_page
from ticketera_auth import KeysUnavailable, StaticKeyProvider, TokenValidator, load_config
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token
from ticketera_ui import MenuConfig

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
        self.menu_config = MenuConfig.from_env({})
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
        ("?restablecida=1", "", "Contraseña actualizada. Iniciá sesión."),
    ],
)
def test_login_mensajes_segun_los_parametros(query, error, aviso):
    s = state(LoginState, url=f"{UI}/login{query}")
    assert computed(LoginState, "error", s) == error
    assert computed(LoginState, "aviso_registro", s) == aviso


def test_login_conserva_next():
    s = state(LoginState, url=f"{UI}/login?error=credenciales&next=http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos")
    assert computed(LoginState, "next_url", s) == "http://localhost:3002/mis-eventos"


EVENTO = "http://localhost:3003/eventos/e-1?sector=a&nota=ñ b"
EVENTO_CODIFICADO = "http%3A%2F%2Flocalhost%3A3003%2Feventos%2Fe-1%3Fsector%3Da%26nota%3D%C3%B1%20b"


async def abrir_login(query="", cookie_header=""):
    return await LoginState.on_load.fn(state(LoginState, url=f"{UI}/login{query}", cookie=cookie_header))


@pytest.mark.parametrize(
    ("roles", "destino"),
    [
        (["admin", "customer"], f"{UI}/admin/usuarios"),
        (["identity:admin"], f"{UI}/admin/usuarios"),
        (["customer"], "http://localhost:3003/mis-entradas"),
        (["event_owner", "customer"], "http://localhost:3002/events"),
        ([], "http://localhost:3002/events"),
    ],
)
async def test_login_con_sesion_lleva_a_la_url_de_inicio(c, roles, destino):
    assert redirect_url(await abrir_login(cookie_header=cookie(roles=roles))) == destino


async def test_login_con_sesion_y_la_pagina_del_owner_disponible(c):
    c.menu_config = MenuConfig.from_env({"TICKETERA_MENU_MIS_EVENTOS": "true"})

    evento = await abrir_login(cookie_header=cookie(roles=["event_owner"]))

    assert redirect_url(evento) == "http://localhost:3002/owner/events"


async def test_login_con_sesion_respeta_un_next_permitido(c):
    evento = await abrir_login(f"?next={EVENTO_CODIFICADO}", cookie())

    assert redirect_url(evento) == EVENTO


@pytest.mark.parametrize("destino", ["https%3A%2F%2Fevil.example", "javascript%3Aalert(1)", "%2F%2Fevil.example", ""])
async def test_login_con_sesion_y_next_no_permitido(c, destino):
    evento = await abrir_login(f"?next={destino}", cookie())

    assert redirect_url(evento) == "http://localhost:3003/mis-entradas"


@pytest.mark.parametrize("query", ["sesion=requerida", "error=credenciales", "error=limite", "registrado=1"])
async def test_login_con_sesion_muestra_el_formulario(c, query):
    for url in (f"?{query}", f"?next={EVENTO_CODIFICADO}&{query}"):
        assert await abrir_login(url, cookie()) is None


async def test_login_con_otro_valor_de_sesion_redirige(c):
    assert await abrir_login("?sesion=otra", cookie()) is not None


@pytest.mark.parametrize("caso", ["sin_cookie", "vencida", "servicio", "basura", "otra_clave"])
async def test_login_sin_sesion_vigente_muestra_el_formulario(c, caso):
    cookies = {
        "sin_cookie": "theme=dark",
        "vencida": cookie(ttl_seconds=-120),
        "servicio": f"access_token={issue_service_token(KEYPAIR)}",
        "basura": "access_token=no-es-un-jwt",
        "otra_clave": f"access_token={issue_token(generate_keypair('otra'))}",
    }
    assert await abrir_login(f"?next={EVENTO_CODIFICADO}", cookies[caso]) is None


@pytest.mark.parametrize(
    ("query", "href"),
    [("", "/registro"), (f"?error=credenciales&next={EVENTO_CODIFICADO}", f"/registro?next={EVENTO_CODIFICADO}")],
)
def test_login_lleva_al_registro_con_next(query, href):
    s = state(LoginState, url=f"{UI}/login{query}")

    assert computed(LoginState, "registro_href", s) == href
    assert "login_state.registro_href" in str(login_page())


# --- 6.1: registro -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "href", "destino"),
    [
        ("", "/login", "/login?registrado=1"),
        (
            f"?next={EVENTO_CODIFICADO}",
            f"/login?next={EVENTO_CODIFICADO}",
            f"/login?registrado=1&next={EVENTO_CODIFICADO}",
        ),
    ],
)
async def test_registro_conserva_next(c, query, href, destino):
    c.respuestas[uc.RegistrarCliente] = vista()
    s = state(RegistroState, url=f"{UI}/registro{query}")

    evento = await RegistroState.registrar.fn(s, {"email": "a@x.com", "nombre": "Ana", "password": "secreta123"})

    assert computed(RegistroState, "login_href", s) == href
    assert redirect_url(evento) == destino
    assert "registro_state.login_href" in str(registro_page())


async def test_registro_no_usa_next_como_destino(c):
    c.respuestas[uc.RegistrarCliente] = vista()
    s = state(RegistroState, url=f"{UI}/registro?next=https%3A%2F%2Fevil.example")

    evento = await RegistroState.registrar.fn(s, {"email": "a@x.com", "nombre": "Ana", "password": "secreta123"})

    assert redirect_url(evento) == "/login?registrado=1&next=https%3A%2F%2Fevil.example"  # lo valida el login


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
    assert computed(CuentaState, "es_administrador", s) is True
    assert c.llamadas == [("ConsultarCuenta", {"usuario_id": "u-1"})]


async def test_cuenta_con_token_vencido_redirige_al_refresh(c):
    s = state(CuentaState, cookie=cookie(ttl_seconds=-120))

    evento = await CuentaState.on_load.fn(s)

    assert redirect_url(evento) == f"{REFRESH}http%3A%2F%2Flocalhost%3A3001%2Fcuenta"
    assert c.llamadas == [] and not s.cargada


async def test_cuenta_sin_token_tras_renovar_redirige_al_login(c):
    s = state(CuentaState, url=f"{UI}/cuenta?auth_refreshed=1")

    evento = await CuentaState.on_load.fn(s)

    assert redirect_url(evento) == f"{UI}/login?next=http%3A%2F%2Flocalhost%3A3001%2Fcuenta&sesion=requerida"


async def test_la_cuenta_no_ofrece_mis_entradas(c):
    """Con roles excluyentes, "Mis entradas" está solo en el menú, para quien tiene `customer`."""
    c.respuestas[uc.ConsultarCuenta] = vista(roles=("event_owner",))
    s = state(CuentaState, cookie=cookie(roles=("event_owner",)))

    await CuentaState.on_load.fn(s)

    assert "muestra_mis_entradas" not in CuentaState.computed_vars
    assert "Mis entradas" not in str(cuenta_page())


def test_la_cuenta_cierra_sesion_hacia_la_entrada():
    render = str(cuenta_page())

    assert "menu_usuario_state.logout_action" in render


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
    assert s.usuarios[0]["propio"] is True and s.soy_admin
    assert c.llamadas == [
        ("ListarUsuarios", {"email": None, "rol": None, "page": 1, "size": 20}),
        ("ContarSolicitudesPendientes", {}),
    ]
    assert computed(AdminUsuariosState, "hay_siguiente", s) is False


async def test_admin_sin_sesion_redirige_al_refresh(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios")
    evento = await AdminUsuariosState.on_load.fn(s)
    assert redirect_url(evento).startswith(REFRESH)


async def test_handler_con_token_sin_admin_no_ejecuta_el_caso_de_uso(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["customer"]))

    for handler, args in (
        (AdminUsuariosState.asignar, ({"rol": "event_owner"},)),
        (AdminUsuariosState.revocar, ("u-2", "admin")),
        (AdminUsuariosState.desactivar, ("u-2",)),
        (AdminUsuariosState.activar, ("u-2",)),
    ):
        await handler.fn(s, *args)

    assert c.llamadas == []
    assert s.no_autorizado is True


async def test_handler_con_token_vencido_redirige_sin_ejecutar(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin"], ttl_seconds=-120))

    evento = await AdminUsuariosState.asignar.fn(s, {"rol": "event_owner"})

    assert redirect_url(evento).startswith(REFRESH) and c.llamadas == []


@pytest.mark.parametrize(
    ("servicio", "nombre", "rol"),
    [("catalog", " moderator ", "catalog:moderator"), (None, "event_owner", "event_owner")],
)
async def test_admin_asigna_un_rol(c, servicio, nombre, rol):
    s, _ = await usuarios_que_ve(c, ["admin"])
    c.llamadas.clear()

    AdminUsuariosState.abrir_asignar.fn(s, "u-comun")
    assert computed(AdminUsuariosState, "asignando", s) and s.asignar_email == s.usuarios[1]["email"]
    if servicio:
        AdminUsuariosState.elegir_servicio.fn(s, servicio)
    await AdminUsuariosState.asignar.fn(s, {"rol": nombre})

    actor = Actor.de("u-yo", {"admin"})
    assert c.llamadas[0] == ("AsignarRol", {"actor": actor, "usuario_id": "u-comun", "rol": rol})
    assert c.llamadas[1][0] == "ListarUsuarios" and not computed(AdminUsuariosState, "asignando", s)


async def test_popup_de_asignar_roles_generales_y_estado(c):
    s, _ = await usuarios_que_ve(c, ["admin"])

    AdminUsuariosState.abrir_asignar.fn(s, "u-comun")
    assert s.asignar_generales == ["event_owner", "admin"] and s.asignar_servicio == GENERAL
    AdminUsuariosState.elegir_servicio.fn(s, "sales")
    AdminUsuariosState.elegir_servicio.fn(s, "inventado")
    assert s.asignar_servicio == "sales"
    AdminUsuariosState.cambiar_popup.fn(s, False)
    assert s.asignar_id == ""
    AdminUsuariosState.abrir_asignar.fn(s, "u-admin")  # vuelve a empezar
    assert s.asignar_generales == ["event_owner"] and s.asignar_servicio == GENERAL

    AdminUsuariosState.cambiar_popup.fn(s, False)
    for ajena in ("u-yo", "u-inexistente"):
        AdminUsuariosState.abrir_asignar.fn(s, ajena)
        assert s.asignar_id == ""


async def test_popup_de_asignar_de_un_identity_admin(c):
    s, _ = await usuarios_que_ve(c, ["identity:admin"])

    AdminUsuariosState.abrir_asignar.fn(s, "u-admin")
    assert s.asignar_id == ""
    AdminUsuariosState.abrir_asignar.fn(s, "u-comun")
    assert s.asignar_generales == ["event_owner"]


async def test_asignar_sin_indicar_el_rol(c):
    s, _ = await usuarios_que_ve(c, ["admin"])
    c.llamadas.clear()
    AdminUsuariosState.abrir_asignar.fn(s, "u-comun")

    await AdminUsuariosState.asignar.fn(s, {"rol": "  "})

    assert s.asignar_error and s.asignar_id == "u-comun" and c.llamadas == []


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

    assert c.llamadas[-2] == ("ListarUsuarios", {"email": "owner", "rol": "event_owner", "page": 2, "size": 20})
    assert computed(AdminUsuariosState, "hay_anterior", s) and computed(AdminUsuariosState, "hay_siguiente", s)

    await AdminUsuariosState.filtrar.fn(s, {"email": "", "rol": "todos"})
    assert c.llamadas[-2] == ("ListarUsuarios", {"email": None, "rol": None, "page": 1, "size": 20})


# --- Roles según el actor ------------------------------------------------------------------------


async def usuarios_que_ve(c, roles, sub="u-yo"):
    c.respuestas[sol.ContarSolicitudesPendientes] = 2
    c.respuestas[uc.ListarUsuarios] = Pagina(
        items=[
            vista("u-yo", (*roles, "customer")),
            vista("u-comun", ("customer", "payments:admin")),
            vista("u-admin", ("admin", "customer")),
            vista("u-ia", ("customer", "identity:admin")),
        ],
        page=1,
        size=20,
        total=4,
    )
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=roles, sub=sub))
    await AdminUsuariosState.on_load.fn(s)
    return s, {u["id"]: u for u in s.usuarios}


def quitables(u):
    return [r["rol"] for r in u["roles"] if r["quitable"]]


async def test_acciones_de_un_admin(c):
    s, u = await usuarios_que_ve(c, ["admin"])

    assert s.pendientes == 2 and s.soy_admin
    assert not u["u-yo"]["puede_asignar"] and not u["u-yo"]["puede_activar"] and quitables(u["u-yo"]) == []
    for otro in ("u-comun", "u-admin", "u-ia"):
        assert u[otro]["puede_asignar"] and u[otro]["puede_activar"]
    assert quitables(u["u-comun"]) == ["payments:admin"] and "admin" in quitables(u["u-admin"])


async def test_acciones_de_un_identity_admin(c):
    s, u = await usuarios_que_ve(c, ["identity:admin"])

    assert not s.no_autorizado and not s.soy_admin
    assert u["u-comun"]["puede_asignar"] and quitables(u["u-comun"]) == []
    assert u["u-yo"]["puede_asignar"] and quitables(u["u-yo"]) == []
    for administrador in ("u-admin", "u-ia"):
        assert not u[administrador]["puede_asignar"] and quitables(u[administrador]) == []
    assert not any(x["puede_activar"] for x in u.values())


async def test_identity_admin_no_activa_ni_desactiva(c):
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["identity:admin"]))

    await AdminUsuariosState.desactivar.fn(s, "u-2")
    await AdminUsuariosState.activar.fn(s, "u-2")

    assert c.llamadas == []


async def test_admin_desactiva(c):
    c.respuestas[uc.ListarUsuarios] = Pagina(items=[], page=1, size=20, total=0)
    s = state(AdminUsuariosState, url=f"{UI}/admin/usuarios", cookie=cookie(roles=["admin"], sub="u-admin"))

    await AdminUsuariosState.desactivar.fn(s, "u-2")

    assert c.llamadas[0] == ("DesactivarUsuario", {"actor_id": "u-admin", "usuario_id": "u-2"})


@pytest.mark.parametrize("error", [DatosInvalidos({"rol": "El rol no es válido"}), NoPermitido("No podés")])
async def test_rol_invalido_o_no_permitido_se_muestra(c, error):
    s, _ = await usuarios_que_ve(c, ["admin"])
    c.respuestas[uc.AsignarRol] = error
    AdminUsuariosState.abrir_asignar.fn(s, "u-comun")

    await AdminUsuariosState.asignar.fn(s, {"rol": "superuser"})

    assert s.asignar_error == str(error) and s.mensaje == "" and s.asignar_id == "u-comun"


def test_la_pagina_de_usuarios_tiene_el_popup_y_el_link():
    render = str(admin_usuarios_page())
    popup = render.split("RadixThemesDialog.Content", 1)[1].split("RadixThemesTable.Root", 1)[0]

    assert 'name:"rol"' in popup and "Nombre del rol" in popup and "asignar_servicio" in popup
    for alcance in ("Toda la plataforma", "identity", "catalog", "sales", "payments", "notifications"):
        assert f'"{alcance}"' in popup
    assert render.count("/admin/solicitudes") == 1 and "pendientes" in render


def test_el_estado_es_un_boton_y_filtrar_tiene_el_link_al_lado():
    fila = str(_fila(rx.Var("u").to(dict)))
    estado, acciones = fila.split("RadixThemesTable.Cell")[4:6]
    filtros = str(admin_usuarios_page()).split("Filtrar", 1)[1].split("RadixThemesTable.Root", 1)[0]

    assert "Desactivar" in estado and '"Activar"' in estado and "puede_activar" in estado
    assert '"Activo"' in estado and '"Inactivo"' in estado  # quien no puede, solo ve el estado
    assert "Desactivar" not in acciones and "Asignar rol" in acciones and "TextField" not in acciones
    assert "/admin/solicitudes" in filtros


@pytest.mark.parametrize(
    ("roles", "esperado"),
    [(["admin"], True), (["identity:admin"], True), (["customer"], False), (["payments:admin"], False)],
)
def test_link_de_administracion_en_la_cuenta(roles, esperado):
    s = state(CuentaState)
    s.roles = roles
    assert computed(CuentaState, "es_administrador", s) is esperado


# --- Solicitudes ---------------------------------------------------------------------------------

URL_SOL = f"{UI}/admin/solicitudes"
CREADA = datetime(2026, 11, 24, 15, 30, tzinfo=UTC)


def solicitud(id="s-1", **cambios):
    datos = {
        "id": id,
        "user_id": "u-2",
        "rol": "event_owner",
        "servicio": "catalog",
        "resumen": "<script>alert(1)</script>",
        "link": "http://localhost:3002/admin/owners/7",
        "referencia": None,
        "estado": "pendiente",
        "creada_en": CREADA,
        "actualizada_en": CREADA,
        "decidida_en": None,
        "email": "ana@example.com",
        "nombre": "Ana",
        "decidida_por": None,
        "puede_decidir": True,
    }
    return sol.SolicitudAdminView(**{**datos, **cambios})


def pagina_de(*items, total=None):
    return sol.PaginaSolicitudes(items, 1, 20, len(items) if total is None else total)


def estado_solicitudes(roles=("admin",), **attrs):
    return state(AdminSolicitudesState, url=URL_SOL, cookie=cookie(roles=list(roles), sub="u-admin"), **attrs)


LISTADO = {"estado": "pendiente", "rol": None, "page": 1, "size": 20}


async def test_solicitudes_muestra_las_pendientes(c):
    decidida = solicitud(
        "s-2",
        estado="rechazada",
        decidida_por="u-9",
        decidida_por_email="jefa@example.com",
        decidida_en=CREADA,
        puede_decidir=False,
    )
    c.respuestas[sol.ListarSolicitudes] = pagina_de(solicitud(), decidida)
    s = estado_solicitudes()

    await AdminSolicitudesState.on_load.fn(s)

    assert s.cargado and s.total == 2
    assert c.llamadas == [("ListarSolicitudes", {"actor": Actor.de("u-admin", {"admin"}), **LISTADO})]
    una, otra = s.solicitudes
    assert una["email"] == "ana@example.com" and una["creada"] == "24/11/2026 15:30" and una["puede_decidir"]
    assert una["resumen"] == "<script>alert(1)</script>" and una["referencia"] == "" and una["decidida_por"] == ""
    assert (
        otra["decidida_por"] == "jefa@example.com"
        and otra["decidida"] == "24/11/2026 15:30"
        and not otra["puede_decidir"]
    )


async def test_solicitudes_filtros_y_paginado(c):
    c.respuestas[sol.ListarSolicitudes] = pagina_de(total=45)
    s = estado_solicitudes()

    await AdminSolicitudesState.filtrar.fn(s, {"estado": "rechazada", "rol": " event_owner "})
    await AdminSolicitudesState.cambiar_pagina.fn(s, 1)

    assert c.llamadas[-1][1] | {"actor": None} == {
        "actor": None, "estado": "rechazada", "rol": "event_owner", "page": 2, "size": 20,
    }  # fmt: skip
    assert computed(AdminSolicitudesState, "hay_anterior", s) and computed(AdminSolicitudesState, "hay_siguiente", s)

    await AdminSolicitudesState.filtrar.fn(s, {"estado": "todos", "rol": ""})
    assert c.llamadas[-1][1]["estado"] is None and c.llamadas[-1][1]["rol"] is None and s.page == 1
    await AdminSolicitudesState.on_load.fn(s)
    assert s.filtro_estado == "pendiente"


@pytest.mark.parametrize(
    ("handler", "caso"),
    [
        (AdminSolicitudesState.aprobar, sol.AprobarSolicitud),
        (AdminSolicitudesState.rechazar, sol.RechazarSolicitud),
    ],
)
async def test_solicitudes_decidir(c, handler, caso):
    c.respuestas[sol.ListarSolicitudes] = pagina_de()
    s = estado_solicitudes(["identity:admin"])

    await handler.fn(s, "s-1")

    assert c.llamadas[0] == (caso.__name__, {"actor": Actor.de("u-admin", {"identity:admin"}), "solicitud_id": "s-1"})
    assert c.llamadas[1][0] == "ListarSolicitudes" and s.mensaje == ""


@pytest.mark.parametrize("error", [SolicitudYaDecidida("rechazada"), NoPermitido("No podés decidir esta solicitud")])
async def test_solicitudes_avisa_y_recarga(c, error):
    c.respuestas[sol.AprobarSolicitud] = error
    c.respuestas[sol.ListarSolicitudes] = pagina_de()
    s = estado_solicitudes()

    await AdminSolicitudesState.aprobar.fn(s, "s-1")

    assert s.mensaje == str(error) and c.llamadas[-1][0] == "ListarSolicitudes"


async def test_solicitudes_vuelve_a_la_pagina_anterior_si_queda_vacia(c):
    c.respuestas[sol.ListarSolicitudes] = pagina_de(total=20)
    s = estado_solicitudes(page=2)

    await AdminSolicitudesState.aprobar.fn(s, "s-1")

    assert s.page == 1


@pytest.mark.parametrize("roles", [["customer"], ["event_owner"], ["payments:admin"], ["identity:role_manager"]])
async def test_solicitudes_sin_permiso(c, roles):
    s = estado_solicitudes(roles)

    await AdminSolicitudesState.on_load.fn(s)
    await AdminSolicitudesState.aprobar.fn(s, "s-1")
    await AdminSolicitudesState.rechazar.fn(s, "s-1")
    await AdminSolicitudesState.filtrar.fn(s, {})

    assert s.no_autorizado and s.solicitudes == [] and c.llamadas == []


async def test_solicitudes_sin_sesion_o_vencida_redirige(c):
    sin_sesion = state(AdminSolicitudesState, url=URL_SOL)
    vencida = state(AdminSolicitudesState, url=URL_SOL, cookie=cookie(roles=["admin"], ttl_seconds=-120))

    for s in (sin_sesion, vencida):
        assert redirect_url(await AdminSolicitudesState.on_load.fn(s)).startswith(REFRESH)
        assert redirect_url(await AdminSolicitudesState.aprobar.fn(s, "s-1")).startswith(REFRESH)
    assert c.llamadas == []


async def test_solicitudes_identity_no_disponible(c):
    class SinClaves:
        async def get_key(self, kid):
            raise KeysUnavailable("sin claves")

    c.validator = TokenValidator(SinClaves(), issuer="identity")
    s = estado_solicitudes()

    await AdminSolicitudesState.on_load.fn(s)

    assert s.no_disponible and c.llamadas == []


def test_solicitudes_render_seguro():
    render = str(admin_solicitudes_page())

    assert 'target:"_blank"' in render and 'rel:"noopener noreferrer"' in render
    assert "RadixThemesText" in render and "dangerouslySetInnerHTML" not in render
    assert "Aprobar" in render and "Rechazar" in render and "tk-menu-usuario-raiz" in render


def test_el_detalle_de_una_solicitud_es_un_popup():
    disparador, contenido = str(_detalle(rx.Var("s").to(dict))).split("RadixThemesDialog.Content", 1)

    assert "RadixThemesDialog.Trigger" in disparador and "Ver detalle" in disparador
    assert "Link" not in disparador  # "Ver detalle" no navega
    for campo in ("email", "nombre", "rol", "servicio", "resumen", "referencia", "creada", "estado", "decidida_por"):
        assert f'["{campo}"]' in contenido
    assert "Abrir el " in contenido and "ReactRouterLink" in contenido and "Cerrar" in contenido


# --- recuperación de contraseña ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "href"),
    [("", "/recuperar"), (f"?next={EVENTO_CODIFICADO}", f"/recuperar?next={EVENTO_CODIFICADO}")],
)
def test_login_ofrece_recuperar_la_contrasena(query, href):
    s = state(LoginState, url=f"{UI}/login{query}")

    assert computed(LoginState, "recuperar_href", s) == href
    pagina = str(login_page())
    assert "Olvidaste tu contrase" in pagina and "login_state.recuperar_href" in pagina


async def test_login_tras_restablecer_muestra_el_formulario_aunque_haya_sesion(c):
    s = state(LoginState, url=f"{UI}/login?restablecida=1", cookie=cookie())
    assert await LoginState.on_load.fn(s) is None


@pytest.mark.parametrize(
    ("query", "aviso", "error"),
    [("", "", ""), ("?enviado=1", MENSAJE_ENVIADO, ""), ("?error=limite", "", MENSAJE_LIMITE)],
)
def test_recuperar_mensajes(query, aviso, error):
    s = state(RecuperarState, url=f"{UI}/recuperar{query}")

    assert computed(RecuperarState, "aviso_enviado", s) == aviso
    assert computed(RecuperarState, "error_limite", s) == error


def test_recuperar_es_un_formulario_nativo_a_la_api():
    pagina = str(recuperar_page())
    assert "/api/v1/auth/password-reset/form" in pagina and 'method:"post"' in pagina.replace(" ", "")


async def test_restablecer_exitoso_lleva_al_login(c):
    s = state(RestablecerState, url=f"{UI}/restablecer?token=tok-1")

    evento = await RestablecerState.restablecer.fn(s, {"password": "nueva-clave-1", "confirmacion": "nueva-clave-1"})

    assert redirect_url(evento) == "/login?restablecida=1"
    assert c.llamadas == [("RestablecerContrasena", {"token": "tok-1", "password": "nueva-clave-1"})]
    assert s.enviando is False


async def test_restablecer_con_confirmacion_distinta_no_llama(c):
    s = state(RestablecerState, url=f"{UI}/restablecer?token=tok-1")

    assert await RestablecerState.restablecer.fn(s, {"password": "nueva-clave-1", "confirmacion": "otra"}) is None

    assert s.error == "Las contraseñas no coinciden" and c.llamadas == []


async def test_restablecer_con_link_invalido(c):
    c.respuestas[RestablecerContrasena] = TokenRecuperacionInvalido()
    s = state(RestablecerState, url=f"{UI}/restablecer?token=vencido")

    assert (
        await RestablecerState.restablecer.fn(s, {"password": "nueva-clave-1", "confirmacion": "nueva-clave-1"}) is None
    )

    assert s.link_invalido is True
    pagina = str(restablecer_page())
    assert "Pedir otro link" in pagina and "/recuperar" in pagina


async def test_restablecer_con_password_invalida(c):
    c.respuestas[RestablecerContrasena] = DatosInvalidos({"password": "La contraseña debe tener entre 8 y 128"})
    s = state(RestablecerState, url=f"{UI}/restablecer?token=tok-1")

    await RestablecerState.restablecer.fn(s, {"password": "corta", "confirmacion": "corta"})

    assert s.error == "La contraseña debe tener entre 8 y 128" and s.link_invalido is False


# --- /admin/estado: mini dashboard de identity -----------------------------------------------------

ESTADISTICAS = EstadisticasView(
    usuarios_activos=4,
    usuarios_inactivos=1,
    activos_por_rol=(("admin", 1), ("customer", 3)),
    solicitudes_pendientes=2,
    eventos_sin_publicar=0,
)
URL_ESTADO = f"{UI}/admin/estado"


@pytest.fixture
def chequeos(monkeypatch):
    """Base y Redis disponibles salvo que el test diga otra cosa."""
    resultado = {"base": True, "redis": True}

    async def chequear(_container):
        return resultado["base"], resultado["redis"]

    monkeypatch.setattr(estado_module, "chequear", chequear)
    return resultado


def numeros(s) -> dict:
    return {n.etiqueta: n.valor for n in s.servicio.numeros}


async def test_estado_identity_admin_ve_la_tarjeta(c, chequeos):
    c.respuestas[ConsultarEstadisticas] = ESTADISTICAS
    s = state(AdminEstadoState, url=URL_ESTADO, cookie=cookie(roles=["identity:admin", "customer"]))

    assert await AdminEstadoState.on_load.fn(s) is None

    assert s.cargado and not s.no_autorizado
    assert (s.servicio.nombre, s.servicio.salud, s.servicio.disponible) == ("identity", "ok", True)
    assert [(d.nombre, d.estado) for d in s.servicio.dependencias] == [("postgres", "ok"), ("redis", "ok")]
    assert numeros(s)["Usuarios activos"] == "4" and numeros(s)["Solicitudes de roles pendientes"] == "2"
    assert s.servicio.tablas[0].filas == [["admin", "1"], ["customer", "3"]]
    assert s.servicio.salud_hora != ""


@pytest.mark.parametrize("roles", [["customer"], ["event_owner"]])
async def test_estado_sin_permiso(c, chequeos, roles):
    s = state(AdminEstadoState, url=URL_ESTADO, cookie=cookie(roles=roles))

    assert await AdminEstadoState.on_load.fn(s) is None

    assert s.no_autorizado and not s.cargado and s.servicio.numeros == []
    assert c.llamadas == []


async def test_estado_sin_sesion_redirige_con_next(c, chequeos):
    s = state(AdminEstadoState, url=URL_ESTADO)

    evento = await AdminEstadoState.on_load.fn(s)

    destino = redirect_url(evento)
    assert destino.startswith(REFRESH) and "admin%2Festado" in destino


async def _refrescar(s) -> list:
    return [e async for e in AdminEstadoState.refrescar.fn(s)]


async def test_refrescar_recalcula(c, chequeos):
    c.respuestas[ConsultarEstadisticas] = ESTADISTICAS
    s = state(AdminEstadoState, url=URL_ESTADO, cookie=cookie(roles=["admin"]))
    await AdminEstadoState.on_load.fn(s)

    c.respuestas[ConsultarEstadisticas] = dataclasses.replace(ESTADISTICAS, usuarios_activos=5)
    chequeos["redis"] = False
    eventos = await _refrescar(s)

    assert [e for e in eventos if e is not None] == [] and not s.cargando
    assert numeros(s)["Usuarios activos"] == "5"
    assert s.servicio.salud == "degradado"
    assert [d.estado for d in s.servicio.dependencias] == ["ok", "caido"]
    assert [n for n, _ in c.llamadas] == ["ConsultarEstadisticas", "ConsultarEstadisticas"]


async def test_refrescar_ignora_un_pedido_en_curso(c, chequeos):
    s = state(AdminEstadoState, url=URL_ESTADO, cookie=cookie(roles=["admin"]), cargando=True)

    assert await _refrescar(s) == []
    assert c.llamadas == []


async def test_refrescar_con_la_sesion_vencida_redirige(c, chequeos):
    s = state(AdminEstadoState, url=URL_ESTADO, cookie=cookie(roles=["admin"], ttl_seconds=-120))

    eventos = [e for e in await _refrescar(s) if e is not None]

    assert len(eventos) == 1 and redirect_url(eventos[0]).startswith(REFRESH)
    assert c.llamadas == [] and not s.cargando


def test_la_pagina_de_estado_compila_con_la_tarjeta_y_refrescar():
    render = str(admin_estado_page())

    assert "Estado de identity" in render and "Refrescar" in render
    assert "admin_estado_state.servicio" in render and "/admin/usuarios" in render
    assert "permiso para ver esta p" in render


def test_usuarios_tiene_el_link_al_estado_del_servicio():
    render = str(admin_usuarios_page())

    assert "Estado del servicio" in render and render.count('"/admin/estado"') == 1
