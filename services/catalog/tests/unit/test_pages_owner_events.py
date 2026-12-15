"""Páginas de gestión del owner: estados, roles, formularios y publicación (tarea 5.1).

Los handlers reales (`Handler.fn`) se ejecutan sobre objetos que imitan al State, sin Reflex ni
servicios externos. Los casos de uso se ejercitan con el repositorio en memoria del proyecto.
"""

import asyncio
import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace

import pytest
import reflex as rx
from fakes import NotificadorSalesFalso, RepositorioEventosEnMemoria
from reflex.istate.data import ReflexURL

import catalog.catalog as app_module
import catalog.container as container_module
from catalog.application.errors import CatalogoNoDisponible, SinPermiso
from catalog.container import Container
from catalog.domain.errors import DatoInvalido
from catalog.domain.evento import MENSAJE_FIN_INCOMPLETO, MENSAJE_FIN_POSTERIOR, MENSAJE_VENTA_ANTERIOR, Evento
from catalog.domain.repositories import ResultadoPublicacion
from catalog.domain.sector import Sector
from catalog.presentation.api.schemas import EventoGestionOut
from catalog.presentation.pages.owner_events import (
    AVISO_INMUTABLE,
    BOTON_DESCARTAR_CAMBIOS,
    BOTON_SEGUIR_EDITANDO,
    MENSAJE_DESCARTE,
    TITULO_DESCARTE,
    TITULO_DETALLE,
    TITULO_ERROR_PUBLICACION,
    TITULO_MIS_EVENTOS,
    TITULO_NUEVO,
    TITULO_PUBLICACION,
    FormularioEventoState,
    MisEventosState,
    _aviso,
    _campo,
    _detalle_solo_lectura,
    _evento_id_de_url,
    _fila,
    _form_a_datos,
    _validar_formulario,
    _vista_evento,
    detalle_evento_page,
    encabezado,
    mis_eventos_page,
    nuevo_evento_page,
)
from catalog.settings import CatalogSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token
from ticketera_ui import ETIQUETA_ICONO

KEYPAIR = generate_keypair("k-ui-owner")
UI = "http://localhost:3002"
NOMBRE_HOSTIL = "<script>alert(1)</script>"
FORMULARIO = {
    "nombre": "Concierto de primavera",
    "descripcion": "Una noche de jazz",
    "lugar": "Teatro Argentino",
    "direccion": "Av. Colón 1234",
    "ciudad": "La Plata",
    "provincia": "Buenos Aires",
    "fecha_inicio": "2027-12-15",
    "hora_inicio": "20:00",
    "fecha_fin": "2027-12-15",
    "hora_fin": "23:00",
    "inicio_venta": "2027-11-01T12:30",
    "tipo": "concierto",
}
AVISO_RECUPERACION = "Recuperamos los datos de tu formulario. Revisalos y volvé a guardar."


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


@pytest.fixture
def usar_container(monkeypatch):
    def _usar(repositorio=None, key_provider=None, notificador_sales=None):
        c = Container(
            CatalogSettings(cache_habilitada=False),
            load_config({}),
            key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks),
        )
        if repositorio is not None:
            c.__dict__["repositorio_eventos"] = repositorio
        c.__dict__["notificador_sales"] = notificador_sales or NotificadorSalesFalso()
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return c

    return _usar


def cookie(sub="u-1", roles=("event_owner",)):
    return f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}"


def router(url=f"{UI}/owner/events", cookie_header=""):
    return SimpleNamespace(headers=SimpleNamespace(cookie=cookie_header), url=ReflexURL(url))


def estado_listado(cookie_header="", page=1):
    s = SimpleNamespace(
        estado="cargando",
        eventos=[],
        total=0,
        page=page,
        roles=[],
        ultima_pagina=False,
        mensaje="",
        notificacion="",
    )
    s.router = router(cookie_header=cookie_header)
    return s


def estado_formulario(url=f"{UI}/owner/events/nuevo", cookie_header="", listado=None):
    s = SimpleNamespace(
        modo="detalle",
        estado="cargando",
        evento_id="",
        nombre="",
        descripcion="",
        lugar="",
        direccion="",
        ciudad="",
        provincia="",
        fecha_inicio="",
        hora_inicio="",
        fecha_fin="",
        hora_fin="",
        inicio_venta="",
        tipo="",
        sectores=[],
        owner_id="",
        publicado=False,
        errores={},
        mensaje="",
        aviso_borrador="",
        guardando=False,
        publicando=False,
        confirmando=False,
        confirmando_descarte=False,
        hay_cambios=False,
        alerta_publicacion="",
        roles=[],
        _borrador={},
        _original={},
        _usuario_autorizado="",
        _operacion_autorizada="",
    )
    s.router = router(url=url, cookie_header=cookie_header)
    destino = listado if listado is not None else estado_listado()

    async def get_state(cls):
        assert cls is MisEventosState
        return destino

    s.get_state = get_state
    s.notificaciones = destino

    async def notificar(mensaje):
        await s.get_state(MisEventosState)
        destino.notificacion = mensaje
        destino.mensaje = ""

    s._notificar = notificar
    return s


def expirar_sesion(s, url=None):
    """Deja la página con la cookie ya vencida, como en el submit que dispara la renovación."""
    s.router = router(url=url or str(s.router.url), cookie_header="")


def renovar_sesion(s, url, cookie_header):
    """Vuelve a la página con una sesión válida, después del refresh de identity."""
    s.router = router(url=url, cookie_header=cookie_header)


@pytest.fixture
def reloj(monkeypatch):
    """Reloj controlable para el TTL del borrador."""
    estado = {"ahora": 1000.0}
    monkeypatch.setattr(
        "catalog.presentation.pages.owner_events._ahora_epoch",
        lambda: estado["ahora"],
        raising=False,
    )
    return estado


def redirect_url(event) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in event.args)
    return json.loads(args["path"])


def evento(evento_id="e-1", owner_id="u-1", publicado=False, nombre="Concierto de primavera"):
    return Evento(
        id=evento_id,
        nombre=nombre,
        descripcion="Una noche de jazz",
        fecha_inicio=date(2027, 12, 15),
        hora_inicio=time(20, 0),
        fecha_fin=date(2027, 12, 15),
        hora_fin=time(23, 0),
        lugar="Teatro Argentino",
        direccion="Av. Colón 1234",
        inicio_venta=datetime(2027, 11, 1, tzinfo=UTC),
        owner_id=owner_id,
        publicado=publicado,
        sectores=[
            Sector(
                id="s-1",
                nombre="Platea",
                es_numerado=True,
                capacidad=100,
                precio=Decimal("1500.00"),
                asientos_por_fila=10,
            )
        ],
        tipo="concierto",
    )


def componentes(componente):
    yield componente
    for hijo in getattr(componente, "children", ()) or ():
        if hasattr(hijo, "children"):
            yield from componentes(hijo)


def todos_los_nodos(componente):
    """Recorre también las ramas de `rx.cond`, donde vive el formulario de la página."""
    vistos = set()

    def recorrer(nodo):
        if id(nodo) in vistos:
            return
        vistos.add(id(nodo))
        if isinstance(nodo, rx.Var):
            return
        yield nodo
        for atributo in ("children", "true_value", "false_value", "cond"):
            valor = getattr(nodo, atributo, None)
            if valor is None:
                continue
            if not isinstance(valor, (list, tuple)):
                valor = (valor,)
            for hijo in valor:
                if hasattr(hijo, "__class__"):
                    yield from recorrer(hijo)

    yield from recorrer(componente)


def event_handlers_submit(componente):
    """Devuelve los `EventHandler` conectados a `on_submit` en el árbol renderizado."""
    manejadores = []
    for nodo in todos_los_nodos(componente):
        disparadores = getattr(nodo, "event_triggers", None) or {}
        if "on_submit" not in disparadores:
            continue
        for evento in disparadores["on_submit"].events:
            manejadores.append(evento.handler)
    return manejadores


def handlers_submit(componente):
    """Devuelve los handlers conectados a `on_submit` en el árbol renderizado."""
    return [evento.fn for evento in event_handlers_submit(componente)]


def valor_literal(var):
    original = getattr(var, "_original", var)
    objeto = getattr(original, "_object", None)
    clave = getattr(original, "_key", None)
    valores = getattr(objeto, "_var_value", None)
    nombre = getattr(clave, "_var_value", None)
    return valores.get(nombre) if isinstance(valores, dict) and isinstance(nombre, str) else None


def jsx(texto: str) -> str:
    return json.dumps(texto, ensure_ascii=True)[1:-1]


# --- Carga y roles del listado ---------------------------------------------------------------


async def test_owner_ve_borradores_y_publicados_con_estado(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(), evento("e-2", publicado=True)])
    usar_container(repositorio)
    s = estado_listado(cookie_header=cookie())

    assert await MisEventosState.on_load.fn(s) is None

    assert s.estado == "ok" and s.total == 2
    assert repositorio.llamadas_owner == [("u-1", 1, 20)]
    assert [(e["id"], e["estado"]) for e in s.eventos] == [("e-1", "Borrador"), ("e-2", "Publicado")]
    assert s.roles == ["event_owner"]


async def test_listado_vacio_muestra_estado_vacio(usar_container):
    usar_container(RepositorioEventosEnMemoria())
    s = estado_listado(cookie_header=cookie())

    assert await MisEventosState.on_load.fn(s) is None

    assert s.estado == "vacio" and s.eventos == []


@pytest.mark.parametrize(
    "roles",
    [("admin",), ("customer",), ("admin", "customer")],
    ids=["admin", "customer", "admin_customer"],
)
async def test_sin_event_owner_no_carga_eventos(usar_container, roles):
    s = estado_listado(cookie_header=cookie(roles=roles))
    s.roles = ["event_owner"]
    s.estado = "ok"
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_listado(cookie_header=cookie(roles=roles))

    assert await MisEventosState.on_load.fn(s) is None

    assert s.estado == "sin_permiso"
    assert repositorio.llamadas_owner == []

    assert "event_owner" not in s.roles
    assert MisEventosState.computed_vars["puede_crear_evento"]._fget(s) is False


async def test_sin_sesion_redirige_a_renovar(usar_container):
    usar_container()
    s = estado_listado()

    evento_redirect = await MisEventosState.on_load.fn(s)

    url = redirect_url(evento_redirect)
    assert url.startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert "owner%2Fevents" in url


async def test_despues_de_renovar_redirige_al_login(usar_container):
    usar_container()
    s = estado_listado()
    s.router = router(url=f"{UI}/owner/events?auth_refreshed=1")

    url = redirect_url(await MisEventosState.on_load.fn(s))

    assert url.startswith("http://localhost:3001/login?next=")


async def test_identity_no_disponible_no_redirige(usar_container):
    usar_container(key_provider=SinClaves())
    s = estado_listado(cookie_header=cookie())

    assert await MisEventosState.on_load.fn(s) is None

    assert s.estado == "no_disponible"


async def test_catalogo_no_disponible_muestra_aviso_generico(usar_container):
    repositorio = RepositorioEventosEnMemoria(error=CatalogoNoDisponible())
    usar_container(repositorio)
    s = estado_listado(cookie_header=cookie())

    assert await MisEventosState.on_load.fn(s) is None

    assert s.estado == "no_disponible"


async def test_paginacion_recarga_y_evita_acciones_duplicadas(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento("e-1"), evento("e-2")])
    usar_container(repositorio)
    s = estado_listado(cookie_header=cookie())
    await MisEventosState.on_load.fn(s)

    s.ultima_pagina = False
    assert await MisEventosState.pagina_siguiente.fn(s) is None
    assert s.page == 2
    assert repositorio.llamadas_owner[-1] == ("u-1", 2, 20)

    s.ultima_pagina = True
    assert await MisEventosState.pagina_siguiente.fn(s) is None
    assert s.page == 2

    s.ultima_pagina = False
    assert await MisEventosState.pagina_anterior.fn(s) is None
    assert s.page == 1

    s.estado = "cargando"
    assert await MisEventosState.pagina_siguiente.fn(s) is None
    assert s.page == 1


def test_rutas_registradas_sin_panel_admin():
    rutas = set(app_module.app._page_routes)

    assert {"owner/events", "owner/events/nuevo", "owner/events/[evento_id]"} <= rutas
    assert not any(ruta.startswith("admin") for ruta in rutas)


@pytest.mark.parametrize(
    "url",
    ["", "/owner/events/nuevo", "/owner/events/nuevo?x=1", "/owner/events/e-1/extra"],
)
def test_la_ruta_nueva_no_se_toma_como_id(url):
    assert _evento_id_de_url(url) is None
    assert _evento_id_de_url("/owner/events/9f1c1d0e") == "9f1c1d0e"


# --- Encabezado y navegación ----------------------------------------------------------------


def test_encabezado_con_logo_a_la_entrada_y_el_menu(usar_container):
    usar_container()
    render = str(encabezado())

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert "menu_usuario_state.entrada_url" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("tk-menu-usuario-raiz")


def test_encabezado_sin_links_que_ofrecen_el_logo_o_el_menu(usar_container):
    c = usar_container()
    render = str(encabezado())

    for quitado in (
        "Inicio",
        "Mis eventos",
        "/mis-reservas",
        "/mis-entradas",
        jsx("Configuración"),
        f"{c.auth_config.identity_ui_url}/admin/usuarios",
    ):
        assert quitado not in render, quitado


def test_estado_calcula_los_roles(usar_container):
    usar_container()
    s = estado_listado(cookie_header=cookie(roles=("admin", "customer")))
    s.roles = ["admin", "customer"]
    assert MisEventosState.computed_vars["es_owner"]._fget(s) is False
    assert MisEventosState.computed_vars["es_admin"]._fget(s) is True
    assert MisEventosState.computed_vars["es_customer"]._fget(s) is True

    s.roles = ["event_owner"]
    assert MisEventosState.computed_vars["es_owner"]._fget(s) is True


@pytest.mark.parametrize(
    "roles, estado, esperado",
    [
        (["event_owner"], "ok", True),
        (["event_owner"], "vacio", True),
        (["event_owner"], "cargando", False),
        (["event_owner"], "sin_permiso", False),
        (["event_owner"], "no_disponible", False),
        (["admin"], "ok", False),
        (["customer"], "ok", False),
        ([], "ok", False),
    ],
)
def test_puede_crear_evento_segun_rol_y_estado(usar_container, roles, estado, esperado):
    usar_container()
    s = estado_listado()
    s.roles = roles
    s.estado = estado

    assert MisEventosState.computed_vars["puede_crear_evento"]._fget(s) is esperado


# --- Alta de eventos -----------------------------------------------------------------------


async def test_formulario_nuevo_solo_para_owner(usar_container):
    usar_container()
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.on_load_nuevo.fn(s) is None

    assert s.estado == "ok" and s.modo == "nuevo"
    assert s.nombre == "" and s.owner_id == "" and s.publicado is False


async def test_formulario_nuevo_rechaza_admin_sin_event_owner(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie(roles=("admin",)))

    assert await FormularioEventoState.on_load_nuevo.fn(s) is None

    assert s.estado == "sin_permiso"
    assert repositorio.llamadas_owner == [] and repositorio.agregados == []


async def test_alta_crea_borrador_del_owner_y_vuelve_a_mis_eventos(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)

    evento_redirect = await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    assert len(repositorio.agregados) == 1
    guardado = repositorio.agregados[0]
    assert guardado.owner_id == "u-1" and guardado.publicado is False
    assert guardado.sectores == []
    assert redirect_url(evento_redirect) == "/owner/events"
    assert s.mensaje == ""
    assert s.notificaciones.notificacion == "Evento guardado correctamente"


@pytest.mark.parametrize(
    ("campo", "valor"),
    [("nombre", "   "), ("lugar", "   "), ("fecha_inicio", "no-es-fecha"), ("inicio_venta", "no-es-fecha")],
)
async def test_alta_valida_por_campo_y_no_guarda(usar_container, campo, valor):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO, **{campo: valor})) is None

    assert campo in s.errores
    assert repositorio.agregados == []


async def test_alta_interpreta_inicio_venta_en_la_zona_de_referencia(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    inicio_venta = repositorio.agregados[0].inicio_venta
    assert inicio_venta.tzinfo is not None and inicio_venta.utcoffset() is not None
    assert inicio_venta.isoformat().endswith("-03:00")


async def test_alta_sin_permiso_no_guarda(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie(roles=("customer",)))

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO)) is None

    assert s.estado == "sin_permiso" and repositorio.agregados == []


async def test_alta_sin_permiso_descarta_el_borrador_capturado(usar_container):
    """Una sesión cambiada sin recargar no deja datos bajo el usuario anterior."""
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie(roles=("customer",)))
    s._usuario_autorizado = "u-1"
    s._operacion_autorizada = "nuevo"

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO)) is None

    assert s.estado == "sin_permiso"
    assert s._borrador == {}
    assert repositorio.agregados == []


async def test_edicion_sin_permiso_descarta_el_borrador_capturado(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie(roles=("customer",)))
    s.evento_id = "e-1"
    s._usuario_autorizado = "u-1"
    s._operacion_autorizada = "detalle:e-1"

    assert await FormularioEventoState.guardar.fn(s, dict(FORMULARIO)) is None

    assert s.estado == "sin_permiso"
    assert s._borrador == {}
    assert repositorio.escrituras == []


async def test_alta_no_se_duplica_mientras_guarda(usar_container, monkeypatch):
    usar_container()
    s = estado_formulario(cookie_header=cookie())
    s.guardando = True

    def fallar(*args, **kwargs):
        raise AssertionError("no debe llamarse")

    monkeypatch.setattr("catalog.presentation.pages.owner_events.asyncio.to_thread", fallar)

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO)) is None


async def test_doble_submit_concurrente_no_lo_impide_el_flag_guardando(usar_container, monkeypatch):
    """Dos envíos simultáneos pasan el chequeo antes de que el flag se active.

    `guardando` evita el reenvío **secuencial** (ver el test anterior), pero no es una
    garantía de idempotencia: dos submits concurrentes pueden ejecutar el caso de uso dos
    veces. Este test documenta la limitación en lugar de afirmar una idempotencia inexistente.
    """
    usar_container(RepositorioEventosEnMemoria())
    s = estado_formulario(cookie_header=cookie())
    principal = SimpleNamespace(user_id="u-1", roles=frozenset({"event_owner"}))
    listos = 0
    ambos = asyncio.Event()

    async def resolver(state, roles):
        nonlocal listos
        listos += 1
        if listos == 2:
            ambos.set()
        await ambos.wait()
        return principal, None

    llamadas = []

    async def registrar(*args, **kwargs):
        llamadas.append(args[0])

    monkeypatch.setattr("catalog.presentation.pages.owner_events._principal_o_respuesta", resolver)
    monkeypatch.setattr("catalog.presentation.pages.owner_events.asyncio.to_thread", registrar)

    resultados = await asyncio.gather(
        FormularioEventoState.crear.fn(s, dict(FORMULARIO)),
        FormularioEventoState.crear.fn(s, dict(FORMULARIO)),
    )

    assert listos == 2
    assert len(llamadas) == 2
    assert all(resultado is not None for resultado in resultados)


def test_form_a_datos_rechaza_texto_demasiado_largo():
    with pytest.raises(DatoInvalido) as exc:
        _form_a_datos(dict(FORMULARIO, nombre="x" * 201))
    assert exc.value.campo == "nombre"


# --- Detalle, edición y publicación ---------------------------------------------------------


async def test_owner_carga_su_evento(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    url = f"{UI}/owner/events/e-1"
    s = estado_formulario(url=url, cookie_header=cookie())

    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.estado == "ok" and s.modo == "detalle"
    assert s.evento_id == "e-1" and s.owner_id == "u-1"
    assert s.nombre == "Concierto de primavera" and s.publicado is False


async def test_admin_ve_evento_ajeno_y_conserva_el_owner(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento(owner_id="o-2")]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie("admin-1", ("admin",)))

    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.estado == "ok" and s.owner_id == "o-2"


async def test_owner_no_ve_evento_ajeno(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento(owner_id="o-2")]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())

    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.estado == "no_encontrado"


async def test_detalle_rechaza_sin_permiso_del_caso_de_uso(usar_container):
    usar_container(RepositorioEventosEnMemoria(error=SinPermiso()))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())

    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.estado == "sin_permiso"


async def test_detalle_sin_sesion_redirige(usar_container):
    usar_container()
    s = estado_formulario(url=f"{UI}/owner/events/e-1")

    url = redirect_url(await FormularioEventoState.on_load_detalle.fn(s))

    assert "/api/v1/auth/refresh?next=" in url


async def test_detalle_con_customer_muestra_sin_permiso(usar_container):
    usar_container()
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie(roles=("customer",)))

    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.estado == "sin_permiso"


async def test_guardar_edita_borrador_sin_cambiar_owner(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie("admin-1", ("admin",)))
    s.evento_id = "e-1"
    s.owner_id = "o-2"

    assert await FormularioEventoState.guardar.fn(s, dict(FORMULARIO, nombre="Nuevo nombre")) is None

    assert repositorio.escrituras == [("e-1", None)]
    assert repositorio.datos_edicion[0][2].nombre == "Nuevo nombre"
    assert s.owner_id == "o-2" and s.mensaje == "Cambios guardados correctamente"


async def test_guardar_rechaza_evento_publicado(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(publicado=True)])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"
    s.publicado = True

    assert await FormularioEventoState.guardar.fn(s, dict(FORMULARIO)) is None

    assert repositorio.escrituras == []
    assert s.publicado is True


async def test_guardar_muestra_error_de_campo(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"

    assert await FormularioEventoState.guardar.fn(s, dict(FORMULARIO, lugar=" ")) is None

    assert "lugar" in s.errores
    assert not any(palabra in str(s.errores).lower() for palabra in ("select", "secret", "hunter2"))


async def test_publicar_confirma_y_actualiza_el_estado(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    notificador = NotificadorSalesFalso()
    usar_container(repositorio, notificador_sales=notificador)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"
    s.confirmando = True

    redirect = await FormularioEventoState.publicar.fn(s)

    assert repositorio.publicaciones_atomicas == [("e-1", "u-1")]
    assert s.publicado is True and s.confirmando is False
    assert redirect_url(redirect) == "/owner/events"
    assert s.mensaje == ""
    assert s.notificaciones.notificacion == "Evento publicado"
    assert notificador.eventos == ["e-1"]


async def test_publicar_rechaza_fecha_pasada_y_muestra_error_por_campo(usar_container):
    vencido = Evento(
        id="e-1",
        nombre="Concierto",
        descripcion=None,
        fecha_inicio=date(2020, 1, 1),
        hora_inicio=time(20, 0),
        lugar="Teatro",
        direccion=None,
        inicio_venta=datetime(2019, 1, 1, tzinfo=UTC),
        owner_id="u-1",
        publicado=False,
        sectores=[
            Sector(
                id="s-1",
                nombre="Platea",
                es_numerado=True,
                capacidad=100,
                precio=Decimal("1500.00"),
                asientos_por_fila=10,
            )
        ],
        tipo="concierto",
    )
    usar_container(RepositorioEventosEnMemoria([vencido]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"

    assert await FormularioEventoState.publicar.fn(s) is None

    assert s.publicado is False
    assert "fecha_inicio" in s.errores
    assert s.alerta_publicacion == s.errores["fecha_inicio"]
    assert s.confirmando is False
    assert s.mensaje == "" and s.notificaciones.notificacion == ""


async def test_publicar_conflicto_concurrente_muestra_aviso(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    repositorio.resultados_publicacion["e-1"] = ResultadoPublicacion.YA_PUBLICADO
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"

    assert await FormularioEventoState.publicar.fn(s) is None

    assert s.mensaje == "El evento ya está publicado."
    assert s.notificaciones.notificacion == ""


async def test_publicar_evento_ajeno_no_encontrado(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento(owner_id="o-2")]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"

    assert await FormularioEventoState.publicar.fn(s) is None

    assert s.estado == "no_encontrado" and s.mensaje == "Evento no encontrado"


async def test_publicar_no_se_duplica_mientras_publica(usar_container, monkeypatch):
    usar_container()
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"
    s.publicando = True

    def fallar(*args, **kwargs):
        raise AssertionError("no debe llamarse")

    monkeypatch.setattr("catalog.presentation.pages.owner_events.asyncio.to_thread", fallar)

    assert await FormularioEventoState.publicar.fn(s) is None


def test_confirmacion_no_se_abre_para_publicado():
    s = estado_formulario()
    s.publicado = True

    assert FormularioEventoState.abrir_confirmacion.fn(s) is None

    assert s.confirmando is False
    s.publicado = False
    assert FormularioEventoState.abrir_confirmacion.fn(s) is None
    assert s.confirmando is True
    assert FormularioEventoState.cambiar_confirmacion.fn(s, True) is None
    assert s.confirmando is True
    assert FormularioEventoState.cambiar_confirmacion.fn(s, False) is None
    assert s.confirmando is False
    assert FormularioEventoState.cerrar_confirmacion.fn(s) is None
    assert s.confirmando is False


# --- Render seguro y decoración --------------------------------------------------------------


def test_datos_hostiles_se_vinculan_como_texto(usar_container):
    usar_container()
    s = estado_listado()
    s.estado = "ok"
    s.eventos = [
        {
            **{clave: valor for clave, valor in _vista_evento(evento(nombre=NOMBRE_HOSTIL)).items()},
        }
    ]

    fila = _fila(rx.Var.create(s.eventos[0]))
    consumidores = [
        nodo
        for nodo in componentes(fila)
        if getattr(nodo, "tag", None) in {"Link", "Text"}
        and any(
            valor_literal(getattr(hijo, "contents", None)) == NOMBRE_HOSTIL
            for hijo in getattr(nodo, "children", ()) or ()
        )
    ]
    assert consumidores

    for pagina in (mis_eventos_page(), nuevo_evento_page(), detalle_evento_page()):
        inseguros = [
            nodo
            for nodo in componentes(pagina)
            if type(nodo).__name__ == "Html" or "dangerouslySetInnerHTML" in str(nodo)
        ]
        assert not inseguros


def test_paginas_muestran_titulos_y_avisos(usar_container):
    usar_container()
    render_listado = str(mis_eventos_page())
    render_nuevo = str(nuevo_evento_page())
    render_detalle = str(detalle_evento_page())

    assert jsx(TITULO_MIS_EVENTOS) in render_listado
    assert jsx(TITULO_NUEVO) in render_nuevo
    assert jsx(TITULO_DETALLE) in render_detalle
    assert "Publicar" in render_nuevo + render_detalle
    assert "Estado:" in render_detalle
    assert "Total:" in render_listado


def test_listado_resalta_estado_borrador(usar_container):
    usar_container()
    render = str(mis_eventos_page())

    assert jsx("Borrador") in render
    assert "Badge" in render
    assert "amber" in render
    assert "bold" in render


def test_campo_de_formulario_muestra_error_y_estado_solo_lectura(usar_container):
    usar_container()
    render = str(_campo("Nombre", "nombre", valor=rx.Var.create("x")))

    assert 'name:"nombre"' in render
    assert "#ff6b6b" in render and "#ff9b9b" in render and "aria-invalid" in render
    assert jsx("Nombre *") in render
    assert "evento-nombre" in render and "ayuda-nombre" in render and "error-nombre" in render


def test_formulario_expone_campos_y_confirmacion(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    for campo in (
        "nombre",
        "descripcion",
        "lugar",
        "direccion",
        "fecha_inicio",
        "hora_inicio",
        "fecha_fin",
        "hora_fin",
        "inicio_venta",
    ):
        assert f'"{campo}"' in render
    assert jsx("Publicar evento") in render
    assert jsx("Sin permiso") in render
    assert jsx("Evento no encontrado") in render


def test_formulario_nuevo_conecta_on_submit_con_crear(usar_container):
    """Regresión: el alta debía llamar a `crear`, no a `guardar` con `evento_id=""`."""
    usar_container()

    manejadores = handlers_submit(nuevo_evento_page())

    assert FormularioEventoState.crear.fn in manejadores
    assert FormularioEventoState.guardar.fn not in manejadores


def test_formulario_detalle_conecta_on_submit_con_guardar(usar_container):
    usar_container()

    manejadores = handlers_submit(detalle_evento_page())

    assert FormularioEventoState.guardar.fn in manejadores
    assert FormularioEventoState.crear.fn not in manejadores


async def test_on_submit_renderizado_crea_borrador_del_owner(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    manejador = event_handlers_submit(nuevo_evento_page())[0]

    redirect = await manejador.fn(s, dict(FORMULARIO))

    assert len(repositorio.agregados) == 1
    assert repositorio.agregados[0].owner_id == "u-1"
    assert redirect_url(redirect) == "/owner/events"


async def test_on_submit_renderizado_guarda_edicion_sin_cambiar_owner(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie("admin-1", ("admin",)))
    s.evento_id = "e-1"
    s.owner_id = "o-2"
    manejador = event_handlers_submit(detalle_evento_page())[0]

    assert await manejador.fn(s, dict(FORMULARIO, nombre="Nombre editado")) is None

    assert repositorio.escrituras == [("e-1", None)]
    assert repositorio.datos_edicion[0][2].nombre == "Nombre editado"
    assert s.owner_id == "o-2" and s.mensaje == "Cambios guardados correctamente"


async def test_formulario_muestra_todos_los_errores_y_conserva_valores(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    datos = dict(FORMULARIO, nombre="", lugar="", direccion="", inicio_venta="2027-12-15T20:30")

    assert await FormularioEventoState.crear.fn(s, datos) is None

    assert {"nombre", "lugar", "direccion", "inicio_venta"} <= set(s.errores)
    assert s.errores["inicio_venta"] == MENSAJE_VENTA_ANTERIOR
    assert s.mensaje == "" and repositorio.agregados == []
    assert s.nombre == "" and s.lugar == "" and s.direccion == ""
    assert s.inicio_venta == "2027-12-15T20:30" and s.hora_inicio == FORMULARIO["hora_inicio"]


@pytest.mark.parametrize("inicio_venta", ["2027-12-15T20:30", "2027-12-15T20:00", "2027-12-15T20:01"])
async def test_formulario_rechaza_venta_igual_o_posterior_al_inicio(usar_container, inicio_venta):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO, inicio_venta=inicio_venta)) is None

    assert s.errores["inicio_venta"] == MENSAJE_VENTA_ANTERIOR
    assert repositorio.agregados == []


async def test_formulario_acepta_venta_un_segundo_antes_del_inicio(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO, inicio_venta="2027-12-15T19:59:59")) is not None

    assert s.errores == {} and len(repositorio.agregados) == 1


@pytest.mark.parametrize(
    "cambios,campo",
    [
        ({"fecha_fin": "", "hora_fin": ""}, "fecha_fin"),
        ({"fecha_fin": ""}, "fecha_fin"),
        ({"hora_fin": ""}, "hora_fin"),
    ],
)
async def test_formulario_exige_un_fin_completo(usar_container, cambios, campo):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO, **cambios)) is None

    assert campo in s.errores
    assert repositorio.agregados == []


async def test_formulario_rechaza_un_fin_no_posterior_al_inicio(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    datos = dict(FORMULARIO, hora_fin=FORMULARIO["hora_inicio"])
    assert await FormularioEventoState.crear.fn(s, datos) is None

    assert s.errores["hora_fin"] == MENSAJE_FIN_POSTERIOR
    assert repositorio.agregados == []


def test_validar_formulario_compone_el_fin_valido():
    datos, errores = _validar_formulario(dict(FORMULARIO, fecha_fin="2027-12-16", hora_fin="01:00"))

    assert errores == {}
    assert datos.fecha_fin == date(2027, 12, 16) and datos.hora_fin == time(1, 0)


def test_validar_formulario_marca_el_fin_incompleto():
    _, errores = _validar_formulario(dict(FORMULARIO, fecha_fin="", hora_fin=""))

    assert errores["fecha_fin"] == MENSAJE_FIN_INCOMPLETO
    assert errores["hora_fin"] == MENSAJE_FIN_INCOMPLETO


def test_revalidacion_del_fin_depende_del_inicio(usar_container):
    usar_container()
    s = estado_formulario(cookie_header=cookie())
    for campo, valor in FORMULARIO.items():
        setattr(s, campo, valor)

    FormularioEventoState.revalidar_campo.fn(s, "hora_fin", "20:00")
    assert s.errores["hora_fin"] == MENSAJE_FIN_POSTERIOR

    FormularioEventoState.revalidar_campo.fn(s, "hora_inicio", "21:00")
    assert s.errores["hora_fin"] == MENSAJE_FIN_POSTERIOR

    FormularioEventoState.revalidar_campo.fn(s, "hora_fin", "23:00")
    assert "hora_fin" not in s.errores


async def test_el_indicador_de_la_url_no_genera_confirmacion(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    con_indicador = estado_formulario(url=f"{UI}/owner/events/e-1?guardado=borrador", cookie_header=cookie())
    sin_indicador = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())

    assert await FormularioEventoState.on_load_detalle.fn(con_indicador) is None
    assert await FormularioEventoState.on_load_detalle.fn(sin_indicador) is None

    assert con_indicador.mensaje == "" and sin_indicador.mensaje == ""


async def test_fallo_del_caso_de_uso_nunca_muestra_confirmacion(usar_container):
    repositorio = RepositorioEventosEnMemoria(error=CatalogoNoDisponible())
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO)) is None

    assert "correctamente" not in s.mensaje
    assert s.mensaje == "El catálogo no está disponible en este momento. Probá de nuevo en unos minutos."
    assert s.notificaciones.notificacion == ""
    assert repositorio.agregados == []


def test_formulario_es_blanco_y_explica_la_regla_sin_alertas(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    assert "#ffffff" in render and "#111827" in render
    assert jsx(MENSAJE_VENTA_ANTERIOR) in render
    assert jsx("Ej.: Concierto de primavera") not in render
    assert jsx("Nombre del evento tal como aparecerá en el catálogo.") in render
    assert jsx("Los campos marcados con * son obligatorios.") in render
    assert "window.alert" not in render and "alert(" not in render
    assert "required" in render


def test_contrato_http_de_gestion_no_se_modifica():
    esquema = EventoGestionOut.model_fields
    assert {"owner_id", "estado", "sectores", "precio_desde"} <= set(esquema)
    assert EventoGestionOut.de(evento(publicado=True)).estado == "publicado"
    assert EventoGestionOut.de(evento()).estado == "borrador"


# --- Correcciones de usabilidad, contenido y recorridos (tarea 8.3) ---------------------


def test_formulario_tiene_no_validate_y_accesibilidad(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    assert "noValidate:true" in render
    assert "aria-describedby" in render and "aria-invalid" in render
    assert "htmlFor" in render
    assert jsx("Los campos marcados con * son obligatorios.") in render
    assert "revalidar_campo" in render
    assert "#161b24" in render and "#ffffff" in render
    assert "colorScheme" in render


def test_descripcion_es_area_de_texto(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    assert "textarea" in render.lower() or "TextArea" in render


async def test_revalidacion_al_cambiar_campo_y_venta_dependiente(usar_container):
    usar_container()
    s = estado_formulario(cookie_header=cookie())
    datos = dict(FORMULARIO, nombre="", lugar="", inicio_venta="2027-12-15T20:30")

    assert await FormularioEventoState.crear.fn(s, datos) is None
    assert {"nombre", "lugar", "inicio_venta"} <= set(s.errores)

    FormularioEventoState.revalidar_campo.fn(s, "nombre", "Concierto nuevo")
    assert "nombre" not in s.errores and "lugar" in s.errores

    FormularioEventoState.revalidar_campo.fn(s, "inicio_venta", "2027-12-15T19:59")
    assert "inicio_venta" not in s.errores

    FormularioEventoState.revalidar_campo.fn(s, "hora_inicio", "19:00")
    assert s.errores["inicio_venta"] == MENSAJE_VENTA_ANTERIOR
    FormularioEventoState.revalidar_campo.fn(s, "hora_inicio", "20:00")
    assert "inicio_venta" not in s.errores


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("nombre", "a\x00b"),
        ("descripcion", "###"),
        ("direccion", "\x01"),
        ("lugar", "---"),
        ("descripcion", "x" * 1001),
        ("direccion", "x" * 301),
    ],
)
def test_validar_formulario_rechaza_contenido_invalido(campo, valor):
    _, errores = _validar_formulario(dict(FORMULARIO, **{campo: valor}))

    assert campo in errores


def test_validar_formulario_acepta_unicode_y_saltos_en_descripcion():
    descripcion = "Una noche,\ncon acentos y apóstrofo's"

    datos, errores = _validar_formulario(dict(FORMULARIO, descripcion=descripcion))

    assert errores == {}
    assert datos.descripcion == descripcion


async def test_alta_vuelve_a_mis_eventos_con_notificacion_one_shot(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    listado = estado_listado(cookie_header=cookie())
    s = estado_formulario(cookie_header=cookie(), listado=listado)

    redirect = await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    assert len(repositorio.agregados) == 1
    assert redirect_url(redirect) == "/owner/events"
    assert s.mensaje == ""
    assert listado.notificacion == "Evento guardado correctamente"

    assert await MisEventosState.on_load.fn(listado) is None
    assert listado.mensaje == "Evento guardado correctamente"
    assert listado.notificacion == ""

    assert await MisEventosState.on_load.fn(listado) is None
    assert listado.mensaje == ""


async def test_edicion_vuelve_a_mis_eventos_con_su_mensaje(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    listado = estado_listado(cookie_header=cookie())
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie(), listado=listado)
    s.evento_id = "e-1"

    redirect = await FormularioEventoState.guardar.fn(s, dict(FORMULARIO))

    assert redirect_url(redirect) == "/owner/events"
    assert listado.notificacion == "Cambios guardados correctamente"
    assert await MisEventosState.on_load.fn(listado) is None
    assert listado.mensaje == "Cambios guardados correctamente"


async def test_publicacion_vuelve_a_mis_eventos_con_su_mensaje(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    listado = estado_listado(cookie_header=cookie())
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie(), listado=listado)
    s.evento_id = "e-1"

    redirect = await FormularioEventoState.publicar.fn(s)

    assert redirect_url(redirect) == "/owner/events"
    assert listado.notificacion == "Evento publicado"
    assert await MisEventosState.on_load.fn(listado) is None
    assert listado.mensaje == "Evento publicado"


async def test_url_no_genera_confirmacion(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1?guardado=borrador", cookie_header=cookie())

    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.estado == "ok" and s.mensaje == ""


async def test_admin_sin_event_owner_no_redirige_y_ve_la_confirmacion(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])
    usar_container(repositorio)
    listado = estado_listado()
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie("admin-1", ("admin",)), listado=listado)
    s.evento_id = "e-1"
    s.owner_id = "o-2"

    assert await FormularioEventoState.guardar.fn(s, dict(FORMULARIO)) is None

    assert s.mensaje == "Cambios guardados correctamente"
    assert s.owner_id == "o-2" and listado.notificacion == ""
    assert repositorio.escrituras == [("e-1", None)]


async def test_admin_publica_y_ve_detalle_de_solo_lectura(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])
    usar_container(repositorio)
    listado = estado_listado()
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie("admin-1", ("admin",)), listado=listado)
    s.evento_id = "e-1"

    assert await FormularioEventoState.publicar.fn(s) is None

    assert s.publicado is True and s.mensaje == "Evento publicado"
    assert s.owner_id == "o-2" and listado.notificacion == ""
    assert repositorio.publicaciones_atomicas == [("e-1", None)]


def test_modal_usa_el_texto_aprobado(usar_container):
    usar_container()
    render = str(detalle_evento_page())

    assert jsx("¿Estás seguro de publicar el evento?") in render
    assert jsx(" se publicará en el catálogo público.") in render
    assert jsx("Una vez publicado, no vas a poder modificar los sectores, las capacidades ni los precios.") in render
    assert jsx("Publicar evento") in render
    assert jsx("Cancelar") in render
    assert "Confirmar publicación" not in render


async def test_cancelar_no_modifica_el_evento(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"
    s.confirmando = True

    assert FormularioEventoState.cerrar_confirmacion.fn(s) is None

    assert s.confirmando is False and s.publicado is False
    assert repositorio.escrituras == [] and repositorio.publicaciones_atomicas == []


def test_detalle_publicado_es_solo_lectura_y_no_muestra_el_owner(usar_container):
    usar_container()
    render = str(_detalle_solo_lectura())

    assert jsx("Volver a Mis eventos") in render
    assert "etiqueta_estado" in render
    assert FormularioEventoState.computed_vars["etiqueta_estado"]._fget(SimpleNamespace(publicado=True)) == "Publicado"
    assert "owner_id" not in render and '"u-1"' not in render
    assert "DebounceInput" not in render and "RadixThemesTextArea" not in render


# --- Cancelar, descarte de cambios y avisos (correcciones UX) -------------------------------


async def test_cancelar_sin_cambios_vuelve_a_mis_eventos_sin_escribir(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)

    assert s.hay_cambios is False
    redirect = FormularioEventoState.cancelar.fn(s)

    assert redirect_url(redirect) == "/owner/events"
    assert s.confirmando_descarte is False
    assert repositorio.agregados == [] and repositorio.escrituras == []


async def test_cancelar_edicion_sin_cambios_vuelve_sin_tocar_el_evento(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)

    assert s.hay_cambios is False
    assert redirect_url(FormularioEventoState.cancelar.fn(s)) == "/owner/events"
    assert repositorio.escrituras == [] and repositorio.publicaciones_atomicas == []


async def test_cancelar_con_cambios_pide_confirmacion_y_permite_seguir_editando(usar_container):
    usar_container(RepositorioEventosEnMemoria())
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    FormularioEventoState.revalidar_campo.fn(s, "nombre", "Otro nombre")

    assert s.hay_cambios is True
    assert FormularioEventoState.cancelar.fn(s) is None

    assert s.confirmando_descarte is True
    assert FormularioEventoState.cambiar_confirmacion_descarte.fn(s, True) is None
    assert s.confirmando_descarte is True
    assert FormularioEventoState.cambiar_confirmacion_descarte.fn(s, False) is None
    assert s.confirmando_descarte is False
    assert FormularioEventoState.cerrar_confirmacion_descarte.fn(s) is None
    assert s.confirmando_descarte is False
    assert s.nombre == "Otro nombre"


async def test_descartar_cambios_restaura_los_datos_persistidos_y_no_borra_el_evento(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    FormularioEventoState.revalidar_campo.fn(s, "nombre", "Nombre editado")
    FormularioEventoState.eliminar_sector.fn(s, 0)

    assert s.hay_cambios is True
    assert FormularioEventoState.cancelar.fn(s) is None
    assert s.confirmando_descarte is True
    assert redirect_url(FormularioEventoState.descartar_cambios.fn(s)) == "/owner/events"

    assert s.nombre == "Concierto de primavera"
    assert [sector["nombre"] for sector in s.sectores] == ["Platea"]
    assert s.confirmando_descarte is False and s.hay_cambios is False
    assert repositorio.escrituras == [] and repositorio.publicaciones_atomicas == []
    assert repositorio._eventos[0].nombre == "Concierto de primavera"


async def test_cancelar_tras_recuperar_el_borrador_descarta_solo_lo_no_guardado(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))
    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)

    assert campos_de(s) == FORMULARIO and s.hay_cambios is True
    assert FormularioEventoState.cancelar.fn(s) is None
    assert s.confirmando_descarte is True

    assert redirect_url(FormularioEventoState.descartar_cambios.fn(s)) == "/owner/events"
    assert campos_de(s) == {campo: "" for campo in FORMULARIO}
    assert s._borrador == {} and s.aviso_borrador == ""
    assert repositorio.agregados == []


async def test_descartar_borrador_recuperado_restaura_el_evento_persistido(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    s.nombre = "Borrador recuperado"
    s.sectores = []
    s.aviso_borrador = AVISO_RECUPERACION
    FormularioEventoState._recalcular_cambios(s)
    assert s.hay_cambios is True

    assert FormularioEventoState.descartar_borrador.fn(s) is None

    assert s.nombre == "Concierto de primavera"
    assert [sector["nombre"] for sector in s.sectores] == ["Platea"]
    assert s.hay_cambios is False and s.aviso_borrador == ""


def test_aviso_de_exito_es_compacto_y_no_ocupa_todo_el_ancho(usar_container):
    usar_container()
    render = str(_aviso(rx.Var.create("Evento publicado")))

    assert '["width"] : "auto"' in render
    assert '["maxWidth"] : "32em"' in render
    assert '["width"] : "100%"' not in render


def test_campos_declaran_autofill_legible_en_claro_y_oscuro(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    assert "-webkit-autofill" in render
    assert "-webkit-text-fill-color" in render
    assert "caret-color" in render


async def test_publicar_sin_sectores_cierra_la_confirmacion_y_explica_el_motivo(usar_container):
    sin_sectores = evento()
    sin_sectores.sectores = []
    usar_container(RepositorioEventosEnMemoria([sin_sectores]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    s.confirmando = True

    assert await FormularioEventoState.publicar.fn(s) is None

    assert s.publicado is False and s.confirmando is False
    assert s.alerta_publicacion == "El evento debe tener al menos un sector válido para publicarse"
    assert s.errores["sectores"] == s.alerta_publicacion
    assert s.nombre == "Concierto de primavera"
    assert s.notificaciones.notificacion == ""

    assert FormularioEventoState.cerrar_alerta_publicacion.fn(s, False) is None
    assert s.alerta_publicacion == ""


def test_modal_de_descarte_y_alerta_de_publicacion_usan_el_texto_aprobado(usar_container):
    usar_container()
    render = str(detalle_evento_page())

    assert jsx(TITULO_DESCARTE) in render
    assert jsx(MENSAJE_DESCARTE) in render
    assert jsx(BOTON_SEGUIR_EDITANDO) in render
    assert jsx(BOTON_DESCARTAR_CAMBIOS) in render
    assert jsx(TITULO_PUBLICACION) in render
    assert jsx(AVISO_INMUTABLE) in render
    assert jsx(TITULO_ERROR_PUBLICACION) in render


def test_acciones_de_alta_y_edicion_estan_condicionadas_a_los_roles(usar_container):
    usar_container()
    listado = str(mis_eventos_page())
    formulario = str(detalle_evento_page())

    assert "puede_crear_evento" in listado
    assert "es_owner" in formulario and "es_admin" in formulario
    assert "Nuevo evento" in listado and "Cancelar" in formulario


def test_formulario_reduce_ancho_y_agrupa_campos_en_grillas(usar_container):
    usar_container()
    render = str(detalle_evento_page())

    assert '["maxWidth"] : "44em"' in render
    assert '"repeat(auto-fit, minmax(' in render


# --- Preservación del borrador ante el vencimiento de la sesión -----------------------------


def campos_de(s) -> dict[str, str]:
    return {campo: getattr(s, campo) for campo in FORMULARIO}


async def test_envio_con_sesion_vencida_conserva_los_ocho_campos_sin_escribir(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)

    expirar_sesion(s)
    redirect = await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    assert "/api/v1/auth/refresh?next=" in redirect_url(redirect)
    assert repositorio.agregados == []
    assert s._borrador["usuario_id"] == "u-1"
    assert s._borrador["operacion"] == "nuevo"
    assert s._borrador["guardado_en"] == 1000.0
    assert s._borrador["campos"] == FORMULARIO


async def test_recupera_el_alta_tras_renovar_y_muestra_el_aviso_ambar(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    renovar_sesion(s, f"{UI}/owner/events/nuevo/?auth_refreshed=1", cookie())
    assert await FormularioEventoState.on_load_nuevo.fn(s) is None

    assert campos_de(s) == FORMULARIO
    assert s.aviso_borrador == AVISO_RECUPERACION
    assert s._borrador == {}
    assert repositorio.agregados == []


async def test_la_recuperacion_no_depende_del_indicador_auth_refreshed(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie())
    assert await FormularioEventoState.on_load_nuevo.fn(s) is None

    assert campos_de(s) == FORMULARIO
    assert s.aviso_borrador == AVISO_RECUPERACION
    assert repositorio.agregados == []


async def test_recupera_valores_de_autofill_que_solo_llegaron_en_form_data(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    # El navegador autocompletó los campos sin disparar `on_change`: el estado sigue vacío.
    for campo in FORMULARIO:
        setattr(s, campo, "")

    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    assert s._borrador["campos"] == FORMULARIO

    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)

    assert campos_de(s) == FORMULARIO
    assert s.aviso_borrador == AVISO_RECUPERACION


async def test_borrador_de_otro_usuario_se_descarta_sin_restaurarse(usar_container, reloj):
    usar_container(RepositorioEventosEnMemoria())
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))
    assert s._borrador["usuario_id"] == "u-1"

    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie(sub="u-2"))
    assert await FormularioEventoState.on_load_nuevo.fn(s) is None

    assert s._borrador == {}
    assert s.aviso_borrador == ""
    assert campos_de(s) == {campo: "" for campo in FORMULARIO}


async def test_borrador_de_otra_operacion_se_descarta_y_no_pisa_el_evento(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria([evento("e-1", nombre="Primero"), evento("e-2", nombre="Segundo")])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.guardar.fn(s, dict(FORMULARIO, nombre="Editado en e-1"))

    assert s._borrador["operacion"] == "detalle:e-1"
    assert repositorio.escrituras == []

    renovar_sesion(s, f"{UI}/owner/events/e-2", cookie())
    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s._borrador == {}
    assert s.aviso_borrador == ""
    assert s.evento_id == "e-2" and s.nombre == "Segundo"


async def test_borrador_vencido_se_descarta(usar_container, reloj):
    usar_container(RepositorioEventosEnMemoria())
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))
    assert s._borrador["guardado_en"] == 1000.0

    reloj["ahora"] += 3601
    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie())
    assert await FormularioEventoState.on_load_nuevo.fn(s) is None

    assert s._borrador == {}
    assert s.aviso_borrador == ""
    assert campos_de(s) == {campo: "" for campo in FORMULARIO}


async def test_no_restaura_edicion_sobre_un_evento_publicado(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria([evento("e-1")])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.guardar.fn(s, dict(FORMULARIO, nombre="Cambio pendiente"))
    assert s._borrador["operacion"] == "detalle:e-1"

    repositorio._eventos[0].publicado = True
    renovar_sesion(s, f"{UI}/owner/events/e-1", cookie())
    assert await FormularioEventoState.on_load_detalle.fn(s) is None

    assert s.publicado is True
    assert s._borrador == {}
    assert s.aviso_borrador == ""
    assert s.nombre == "Concierto de primavera"


async def test_descartar_borrador_limpia_aviso_y_campos_y_no_reaparece(usar_container, reloj):
    usar_container(RepositorioEventosEnMemoria())
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))
    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    assert s.aviso_borrador == AVISO_RECUPERACION

    assert FormularioEventoState.descartar_borrador.fn(s) is None

    assert s._borrador == {}
    assert s.aviso_borrador == ""
    assert campos_de(s) == {campo: "" for campo in FORMULARIO}

    await FormularioEventoState.on_load_nuevo.fn(s)
    assert s.aviso_borrador == ""
    assert campos_de(s) == {campo: "" for campo in FORMULARIO}


async def test_alta_exitosa_descarta_el_borrador_y_el_aviso(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.crear.fn(s, dict(FORMULARIO))
    renovar_sesion(s, f"{UI}/owner/events/nuevo", cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    assert s.aviso_borrador == AVISO_RECUPERACION

    redirect = await FormularioEventoState.crear.fn(s, dict(FORMULARIO))

    assert redirect_url(redirect) == "/owner/events"
    assert len(repositorio.agregados) == 1
    assert s._borrador == {}
    assert s.aviso_borrador == ""


async def test_publicacion_exitosa_descarta_el_borrador(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria([evento()])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    expirar_sesion(s)
    await FormularioEventoState.guardar.fn(s, dict(FORMULARIO))
    renovar_sesion(s, f"{UI}/owner/events/e-1", cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    assert s.aviso_borrador == AVISO_RECUPERACION

    await FormularioEventoState.publicar.fn(s)

    assert s.publicado is True
    assert s._borrador == {}
    assert s.aviso_borrador == ""


async def test_admin_autorizado_recupera_su_edicion_y_conserva_el_owner(usar_container, reloj):
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])
    usar_container(repositorio)
    admin = cookie("admin-1", ("admin",))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=admin)
    await FormularioEventoState.on_load_detalle.fn(s)
    assert s.owner_id == "o-2"

    expirar_sesion(s)
    await FormularioEventoState.guardar.fn(s, dict(FORMULARIO, nombre="Nombre del admin"))

    assert s._borrador["usuario_id"] == "admin-1"
    assert s._borrador["operacion"] == "detalle:e-1"
    assert repositorio.escrituras == []

    renovar_sesion(s, f"{UI}/owner/events/e-1", admin)
    await FormularioEventoState.on_load_detalle.fn(s)

    assert s.nombre == "Nombre del admin"
    assert s.owner_id == "o-2"
    assert s.aviso_borrador == AVISO_RECUPERACION
    assert repositorio.escrituras == []


@pytest.mark.parametrize("nombre", ["_borrador", "_usuario_autorizado", "_operacion_autorizada"])
def test_el_borrador_y_su_vinculo_no_se_hidratan_al_cliente(nombre):
    assert FormularioEventoState.__fields__[nombre]._backend is True
    assert nombre not in FormularioEventoState.base_vars


def test_formulario_muestra_el_aviso_ambar_de_recuperacion(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    assert "aviso_borrador" in render
    assert "amber" in render
    assert jsx("Descartar") in render


# ---------------------------------------------------------------------------
# Tipo de evento (change etapa1-catalog-landing)
# ---------------------------------------------------------------------------


def test_selector_de_tipo_con_las_seis_opciones_en_espanol(usar_container):
    usar_container()
    render = str(nuevo_evento_page())

    assert "Tipo de evento *" in render and 'name:"tipo"' in render
    for etiqueta in ("Concierto", "Jazz", "Teatro", jsx("Electrónica"), "Folk", "Danza"):
        assert etiqueta in render, etiqueta
    for valor in ("concierto", "jazz", "teatro", "electronica", "folk", "danza"):
        assert f'value:"{valor}"' in render
    assert 'id:"evento-tipo"' in render and "aria-describedby" in render


@pytest.mark.parametrize(
    ("valor", "mensaje"), [("", "Elegí el tipo del evento"), ("cumbia", "El tipo de evento no es válido")]
)
async def test_alta_sin_tipo_o_con_uno_invalido_no_guarda(usar_container, valor, mensaje):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO, tipo=valor)) is None

    assert s.errores["tipo"] == mensaje
    assert repositorio.agregados == []
    assert s.nombre == FORMULARIO["nombre"]  # los demás valores se conservan


async def test_alta_guarda_el_tipo_elegido(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)

    await FormularioEventoState.crear.fn(s, dict(FORMULARIO, tipo="folk"))

    assert repositorio.agregados[0].tipo == "folk"


async def test_detalle_carga_el_tipo_y_su_etiqueta(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())

    await FormularioEventoState.on_load_detalle.fn(s)

    assert s.tipo == "concierto"
    assert FormularioEventoState.computed_vars["etiqueta_tipo"]._fget(s) == "Concierto"


async def test_revalidar_tipo_quita_el_error(usar_container):
    usar_container()
    s = estado_formulario(cookie_header=cookie())
    for campo, valor in FORMULARIO.items():
        setattr(s, campo, valor)
    s.errores = {"tipo": "Elegí el tipo del evento"}

    FormularioEventoState.revalidar_campo.fn(s, "tipo", "danza")

    assert "tipo" not in s.errores and s.tipo == "danza"


async def test_publicar_borrador_sin_tipo_muestra_el_mensaje_junto_al_tipo(usar_container):
    sin_tipo = evento()
    sin_tipo.tipo = None
    usar_container(RepositorioEventosEnMemoria([sin_tipo]))
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    s.evento_id = "e-1"

    assert await FormularioEventoState.publicar.fn(s) is None

    assert s.publicado is False
    assert s.errores["tipo"] == "Elegí el tipo del evento antes de publicarlo"
    assert s.notificaciones.notificacion == ""
