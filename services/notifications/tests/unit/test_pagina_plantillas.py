"""Editor de plantillas: los handlers reales (`Handler.fn`) sobre un objeto que imita al State, sin Reflex."""

from types import SimpleNamespace

import pytest
from fakes import AvisoFake, CifradorFake, DatosEnMemoria, DirectorioFake, RelojFijo, canales_fake
from reflex.istate.data import ReflexURL

import notifications.container as container_module
import notifications.presentation.pages.plantillas as pag
from notifications.application import casos as uc
from notifications.container import Container
from notifications.domain.eventos import ContextoReglas
from notifications.domain.plantillas import PLANTILLAS_SISTEMA
from notifications.presentation.pages.plantillas import CAMPOS, EditorPlantillaState, PlantillasState
from notifications.settings import NotificationsSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-plantillas")
UI = "http://localhost:3005"


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


@pytest.fixture
def datos(monkeypatch):
    datos = DatosEnMemoria()

    def usar(key_provider=None):
        c = Container(
            NotificationsSettings(), load_config({}), key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks)
        )
        c.__dict__["deps"] = uc.Dependencias(
            uow=datos.uow,
            canales=canales_fake(),
            directorio=DirectorioFake(),
            reloj=RelojFijo(),
            contexto_reglas=ContextoReglas("http://localhost:3001"),
            cifrador=CifradorFake(),
            aviso=AvisoFake(),
        )
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return datos

    return usar


def router(ruta: str, roles=("admin",), con_token=True, sub="u-admin"):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if con_token else ""
    return SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(f"{UI}{ruta}"))


def lista(**kw):
    return SimpleNamespace(estado="cargando", filtro="todas", filas=[], router=router("/plantillas", **kw))


def editor(ruta="/plantillas/nueva", **kw):
    campos = {
        k: v.default if hasattr(v, "default") else v
        for k, v in {
            "estado": "cargando",
            "es_nueva": True,
            "nombre": "",
            "descripcion": "",
            "variables": [],
            "tiene_email": True,
            "asunto": "",
            "html": "",
            "texto_email": "",
            "tiene_sms": False,
            "texto_sms": "",
            "pestana": "email",
            "version": 0,
            "sistema": False,
            "activa": True,
            "parametros_json": "{}",
            "previa_asunto": "",
            "previa_html": "",
            "previa_texto": "",
            "errores": dict.fromkeys(CAMPOS, ""),
            "error_general": "",
            "mensaje": "",
            "conflicto": False,
            "version_actual": 0,
            "aviso_borrador": "",
            "guardando": False,
            "_borrador": {},
            "_usuario": "",
        }.items()
    }
    return SimpleNamespace(**campos, router=router(ruta, **kw))


def escribir_recordatorio(s):
    s.nombre = "recordatorio-evento"
    s.descripcion = "Recordatorio"
    EditorPlantillaState.agregar_variable.fn(s)
    EditorPlantillaState.cambiar_variable.fn(s, 0, "nombre", "evento")
    EditorPlantillaState.set_campo.fn(s, "tiene_email", False)
    EditorPlantillaState.set_campo.fn(s, "tiene_sms", True)
    EditorPlantillaState.set_campo.fn(s, "texto_sms", "Mañana es {{ evento }}")


# --- lista ---


async def test_lista_y_filtro(datos):
    d = datos()
    s = lista()
    assert await PlantillasState.on_load.fn(s) is None
    assert s.estado == "ok" and [f["nombre"] for f in s.filas] == sorted(p.nombre for p in PLANTILLAS_SISTEMA)
    fila = next(f for f in s.filas if f["nombre"] == "completar-registro")
    assert fila["canales"] == "email, sms" and fila["sistema"] == "sí"
    d.plantillas["completar-registro"].activa = False
    await PlantillasState.cambiar_filtro.fn(s, "inactivas")
    assert [f["nombre"] for f in s.filas] == ["completar-registro"]
    await PlantillasState.cambiar_filtro.fn(s, "otra")
    assert s.filtro == "inactivas"


async def test_lista_sin_permiso_sin_sesion_o_sin_identity(datos):
    datos()
    s = lista(roles=("customer",))
    await PlantillasState.on_load.fn(s)
    assert s.estado == "sin_permiso" and s.filas == []
    assert await PlantillasState.on_load.fn(lista(con_token=False)) is not None  # redirige al login
    datos(SinClaves())
    s = lista()
    await PlantillasState.on_load.fn(s)
    assert s.estado == "no_disponible"


# --- editor ---


async def test_crear_desde_el_editor(datos):
    d = datos()
    s = editor()
    await EditorPlantillaState.on_load.fn(s)
    assert s.estado == "ok" and s.es_nueva and s.version == 0
    escribir_recordatorio(s)
    respuesta = await EditorPlantillaState.guardar.fn(s)
    assert respuesta is not None  # vuelve a la lista
    p = d.plantillas["recordatorio-evento"]
    assert p.version == 1 and p.sms.texto == "Mañana es {{ evento }}" and p.email is None
    assert p.actualizada_por == "u-admin"


async def test_error_de_validacion_junto_a_la_variante(datos):
    d = datos()
    s = editor()
    await EditorPlantillaState.on_load.fn(s)
    escribir_recordatorio(s)
    s.texto_sms = "Mañana es {{ lugar }}"
    await EditorPlantillaState.guardar.fn(s)
    assert "lugar" in s.errores["variantes.sms.texto"] and "recordatorio-evento" not in d.plantillas
    s.nombre = "Mal Nombre"
    s.texto_sms = "ok"
    await EditorPlantillaState.guardar.fn(s)
    assert s.errores["nombre"] and not s.errores["variantes.sms.texto"]


async def test_vista_previa_con_el_logo_en_data_uri(datos):
    datos()
    s = editor("/plantillas/cortesia-emitida")
    await EditorPlantillaState.on_load.fn(s)
    assert not s.es_nueva and s.sistema and s.nombre == "cortesia-emitida"
    assert "evento_nombre" in s.parametros_json  # completado con las variables
    await EditorPlantillaState.previsualizar.fn(s)
    assert s.previa_asunto.startswith("Tenés una entrada de cortesía")
    assert 'src="data:image/png;base64,' in s.previa_html and "cid:" not in s.previa_html
    s.pestana = "sms"
    await EditorPlantillaState.previsualizar.fn(s)
    assert "no tiene variante sms" in s.errores["canal"]
    s.parametros_json = "[1, 2]"
    await EditorPlantillaState.previsualizar.fn(s)
    assert "objeto JSON" in s.errores["parametros"]


async def test_vista_previa_de_sms_y_parametros_faltantes(datos):
    datos()
    s = editor("/plantillas/completar-registro")
    await EditorPlantillaState.on_load.fn(s)
    s.pestana = "sms"
    await EditorPlantillaState.previsualizar.fn(s)
    assert s.previa_texto.startswith("tiketeAR: ") and s.previa_html == ""
    s.parametros_json = "{}"
    await EditorPlantillaState.previsualizar.fn(s)
    assert "link" in s.errores["parametros"]


async def test_modificar_y_conflicto_de_version_sin_perder_lo_escrito(datos):
    d = datos()
    s = editor("/plantillas/completar-registro")
    await EditorPlantillaState.on_load.fn(s)
    otro = editor("/plantillas/completar-registro", sub="u-otro")
    await EditorPlantillaState.on_load.fn(otro)
    otro.descripcion = "la del primero"
    await EditorPlantillaState.guardar.fn(otro)
    assert otro.version == 2 and "versión 2" in otro.mensaje

    s.descripcion = "la del segundo"
    await EditorPlantillaState.guardar.fn(s)
    assert s.conflicto and s.version_actual == 2 and s.descripcion == "la del segundo"
    assert d.plantillas["completar-registro"].descripcion == "la del primero"  # no pisó
    EditorPlantillaState.mantener_lo_mio.fn(s)
    assert not s.conflicto and s.version == 2
    await EditorPlantillaState.guardar.fn(s)
    assert d.plantillas["completar-registro"].descripcion == "la del segundo" and s.version == 3


async def test_recargar_tras_el_conflicto_trae_la_version_vigente(datos):
    d = datos()
    s = editor("/plantillas/completar-registro")
    await EditorPlantillaState.on_load.fn(s)
    p = d.plantillas["completar-registro"]
    d.plantillas["completar-registro"] = p.con_cambios(
        descripcion="nueva",
        variables=p.variables,
        email=p.email,
        sms=p.sms,
        activa=True,
        ahora=p.actualizada_en,
        actor="x",
    )
    s.descripcion = "mía"
    await EditorPlantillaState.guardar.fn(s)
    assert s.conflicto
    await EditorPlantillaState.recargar.fn(s)
    assert (s.descripcion, s.version, s.conflicto) == ("nueva", 2, False)


async def test_regla_del_sistema_no_es_conflicto_de_version(datos):
    datos()
    s = editor("/plantillas/cortesia-emitida")
    await EditorPlantillaState.on_load.fn(s)
    EditorPlantillaState.set_campo.fn(s, "tiene_email", False)
    EditorPlantillaState.set_campo.fn(s, "tiene_sms", True)
    s.texto_sms = "{{ evento_nombre }} {{ inicio_evento }} {{ link_registro }}"
    await EditorPlantillaState.guardar.fn(s)
    assert not s.conflicto and "variante email" in s.error_general


async def test_activar_y_desactivar(datos):
    d = datos()
    s = editor()
    await EditorPlantillaState.on_load.fn(s)
    escribir_recordatorio(s)
    await EditorPlantillaState.guardar.fn(s)
    s = editor("/plantillas/recordatorio-evento")
    await EditorPlantillaState.on_load.fn(s)
    await EditorPlantillaState.cambiar_activa.fn(s, False)
    assert not s.activa and not d.plantillas["recordatorio-evento"].activa and s.version == 2
    await EditorPlantillaState.cambiar_activa.fn(s, True)
    assert s.activa and s.version == 3


async def test_las_de_envio_directo_no_se_desactivan(datos):
    datos()
    s = editor("/plantillas/completar-registro")
    await EditorPlantillaState.on_load.fn(s)
    assert s.sistema and not s.desactivable
    await EditorPlantillaState.cambiar_activa.fn(s, False)
    assert s.activa and "del sistema" in s.error_general


async def test_un_aviso_del_sistema_se_desactiva(datos):
    d = datos()
    s = editor("/plantillas/bienvenida")
    await EditorPlantillaState.on_load.fn(s)
    assert s.sistema and s.desactivable
    await EditorPlantillaState.cambiar_activa.fn(s, False)
    assert not s.activa and not d.plantillas["bienvenida"].activa and not s.error_general


async def test_editor_sin_permiso_e_inexistente(datos):
    datos()
    s = editor(roles=("customer",))
    await EditorPlantillaState.on_load.fn(s)
    assert s.estado == "sin_permiso"
    s = editor("/plantillas/no-existe")
    await EditorPlantillaState.on_load.fn(s)
    assert s.estado == "no_encontrada"
    s = editor()
    await EditorPlantillaState.on_load.fn(s)
    s.nombre = "x"
    s = SimpleNamespace(**{**vars(s), "router": router("/plantillas/nueva", roles=("customer",))})
    await EditorPlantillaState.guardar.fn(s)
    assert s.estado == "sin_permiso"


async def test_borrador_se_restaura_tras_renovar_la_sesion(datos, monkeypatch):
    d = datos()
    s = editor()
    await EditorPlantillaState.on_load.fn(s)
    escribir_recordatorio(s)
    # el token venció: guardar captura el borrador y redirige a renovar
    s.router = router("/plantillas/nueva", con_token=False)
    assert await EditorPlantillaState.guardar.fn(s) is not None
    assert "recordatorio-evento" not in d.plantillas
    # vuelve con la sesión renovada: on_load restaura lo escrito
    s.router = router("/plantillas/nueva")
    await EditorPlantillaState.on_load.fn(s)
    assert s.nombre == "recordatorio-evento" and s.texto_sms == "Mañana es {{ evento }}"
    assert s.aviso_borrador == pag.AVISO_BORRADOR
    await EditorPlantillaState.guardar.fn(s)
    assert d.plantillas["recordatorio-evento"].version == 1


@pytest.mark.parametrize(
    ("ruta", "sub", "vencido"),
    [
        ("/plantillas/nueva", "u-otro", False),
        ("/plantillas/completar-registro", "u-admin", False),
        ("/plantillas/nueva", "u-admin", True),
    ],
    ids=["otro-usuario", "otra-plantilla", "vencido"],
)
async def test_borrador_que_no_corresponde_se_descarta(datos, monkeypatch, ruta, sub, vencido):
    datos()
    s = editor()
    await EditorPlantillaState.on_load.fn(s)
    escribir_recordatorio(s)
    pag.capturar_borrador(s)
    if vencido:
        ahora = pag._ahora()
        monkeypatch.setattr(pag, "_ahora", lambda: ahora + pag.BORRADOR_TTL_SEGUNDOS + 1)
    s.router = router(ruta, sub=sub)
    await EditorPlantillaState.on_load.fn(s)
    assert s.aviso_borrador == "" and s._borrador == {}
    assert s.texto_sms != "Mañana es {{ evento }}"


def test_largo_del_sms_y_variables():
    s = editor()
    s.texto_sms = "x" * 10
    assert EditorPlantillaState.largo_sms.fget(s).startswith(f"{10 + len('tiketeAR: ')}/480")
    EditorPlantillaState.agregar_variable.fn(s)
    EditorPlantillaState.agregar_variable.fn(s)
    EditorPlantillaState.cambiar_variable.fn(s, 1, "secreta", True)
    EditorPlantillaState.cambiar_variable.fn(s, 9, "nombre", "fuera")
    EditorPlantillaState.cambiar_variable.fn(s, 0, "inventado", "x")
    assert [v["secreta"] for v in s.variables] == ["false", "true"]
    EditorPlantillaState.quitar_variable.fn(s, 0)
    assert len(s.variables) == 1 and s.variables[0]["secreta"] == "true"
