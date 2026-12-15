"""Casos de uso de plantillas: alta, modificación con versión, baja lógica, protección y vistas previas."""

from dataclasses import replace

import pytest
from fakes import AvisoFake, CifradorFake, DatosEnMemoria, DirectorioFake, RelojFijo, canales_fake

from notifications.application import casos as uc
from notifications.application import plantillas as up
from notifications.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from notifications.domain.canales import Canal
from notifications.domain.eventos import ContextoReglas
from notifications.domain.plantillas import CORTESIA_EMITIDA, PLANTILLAS_SISTEMA, Variable, VarianteEmail, VarianteSms
from notifications.domain.puertos import FiltroPlantillas


@pytest.fixture
def entorno():
    datos = DatosEnMemoria()
    deps = uc.Dependencias(
        uow=datos.uow,
        canales=canales_fake(),
        directorio=DirectorioFake(),
        reloj=RelojFijo(),
        contexto_reglas=ContextoReglas("http://localhost:3001"),
        cifrador=CifradorFake(),
        aviso=AvisoFake(),
    )
    return datos, deps


BORRADOR = up.BorradorPlantilla(
    descripcion="Recordatorio del evento",
    variables=(Variable("evento"), Variable("hora", requerida=False)),
    email=VarianteEmail(
        asunto="Mañana es {{ evento }}",
        html="<p>Te esperamos en <strong>{{ evento }}</strong>{% if hora %} a las {{ hora }}{% endif %}.</p>",
        texto="Te esperamos en {{ evento }}.",
    ),
    sms=VarianteSms("Mañana es {{ evento }}"),
)


def borrador_de(p) -> up.BorradorPlantilla:
    return up.BorradorPlantilla(p.descripcion, p.variables, p.email, p.sms, p.activa)


# --- alta y consulta ---


def test_crear_y_consultar(entorno):
    datos, deps = entorno
    p = up.CrearPlantilla(deps)("recordatorio", BORRADOR, "admin-1")
    assert (p.version, p.sistema, p.activa, p.actualizada_por) == (1, False, True, "admin-1")
    assert up.VerPlantilla(deps)("recordatorio") == p
    nombres = [x.nombre for x in up.ListarPlantillas(deps)()]
    assert nombres == sorted([*(x.nombre for x in PLANTILLAS_SISTEMA), "recordatorio"])
    solo_sms = [x.nombre for x in up.ListarPlantillas(deps)(FiltroPlantillas(canal=Canal.SMS))]
    assert solo_sms == ["completar-registro", "compra-confirmada", "recordatorio"]
    with pytest.raises(NoEncontrado):
        up.VerPlantilla(deps)("no-existe")


def test_nombre_repetido_es_conflicto(entorno):
    _, deps = entorno
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)
    with pytest.raises(Conflicto, match="Ya existe"):
        up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)


@pytest.mark.parametrize(
    ("nombre", "borrador", "campo"),
    [
        ("Con Espacios", BORRADOR, "nombre"),
        ("sin-variantes", replace(BORRADOR, email=None, sms=None), "variantes"),
        ("rota", replace(BORRADOR, sms=VarianteSms("{{ evento ")), "variantes.sms.texto"),
        ("no-declarada", replace(BORRADOR, sms=VarianteSms("{{ lugar }}")), "variantes.sms.texto"),
        (
            "interna",
            replace(BORRADOR, email=replace(BORRADOR.email, html="{{ evento.__class__ }}")),
            "variantes.email.html",
        ),
        ("repetida", replace(BORRADOR, variables=(Variable("evento"), Variable("evento"))), "variables[1].nombre"),
    ],
)
def test_plantilla_invalida_informa_el_campo(entorno, nombre, borrador, campo):
    datos, deps = entorno
    with pytest.raises(DatosInvalidos) as exc:
        up.CrearPlantilla(deps)(nombre, borrador, None)
    assert campo in [e.campo for e in exc.value.errores]
    assert nombre not in datos.plantillas


# --- modificación ---


def test_modificar_sube_la_version(entorno):
    _, deps = entorno
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, "admin-1")
    deps.reloj.avanzar(60)
    nueva = up.ModificarPlantilla(deps)("recordatorio", 1, replace(BORRADOR, descripcion="Otra descripción"), "admin-2")
    assert (nueva.version, nueva.descripcion, nueva.actualizada_por) == (2, "Otra descripción", "admin-2")
    assert up.VerPlantilla(deps)("recordatorio").version == 2


def test_modificar_con_version_vieja_es_conflicto(entorno):
    _, deps = entorno
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)
    up.ModificarPlantilla(deps)("recordatorio", 1, BORRADOR, None)
    with pytest.raises(Conflicto, match="versión actual 2"):
        up.ModificarPlantilla(deps)("recordatorio", 1, BORRADOR, None)


def test_modificar_inexistente_o_invalida(entorno):
    datos, deps = entorno
    with pytest.raises(NoEncontrado):
        up.ModificarPlantilla(deps)("no-existe", 1, BORRADOR, None)
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)
    with pytest.raises(DatosInvalidos):
        up.ModificarPlantilla(deps)("recordatorio", 1, replace(BORRADOR, sms=VarianteSms("{% if %}")), None)
    assert datos.plantillas["recordatorio"].version == 1


def test_se_puede_editar_el_texto_de_una_plantilla_del_sistema(entorno):
    _, deps = entorno
    b = borrador_de(CORTESIA_EMITIDA)
    b = replace(b, email=replace(b.email, asunto="¡Entrada de regalo para {{ evento_nombre }}!"))
    p = up.ModificarPlantilla(deps)("cortesia-emitida", 1, b, "admin")
    assert p.version == 2 and p.sistema


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        (
            {"email": None, "sms": VarianteSms("{{ evento_nombre }} {{ inicio_evento }} {{ link_registro }}")},
            "variante email",
        ),
    ],
)
def test_lo_que_usan_las_reglas_esta_protegido(entorno, cambio, mensaje):
    datos, deps = entorno
    with pytest.raises(Conflicto, match=mensaje):
        up.ModificarPlantilla(deps)("cortesia-emitida", 1, replace(borrador_de(CORTESIA_EMITIDA), **cambio), None)
    assert datos.plantillas["cortesia-emitida"].version == 1


def test_no_se_puede_quitar_una_variable_que_usa_una_regla(entorno):
    _, deps = entorno
    b = borrador_de(CORTESIA_EMITIDA)
    sin_link = replace(
        b,
        variables=tuple(v for v in b.variables if v.nombre != "link_registro"),
        email=VarianteEmail(asunto="Cortesía para {{ evento_nombre }}", html="<p>{{ inicio_evento }}</p>", texto="x"),
    )
    with pytest.raises(Conflicto, match="link_registro"):
        up.ModificarPlantilla(deps)("cortesia-emitida", 1, sin_link, None)


# --- baja lógica ---


def test_desactivar(entorno):
    datos, deps = entorno
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)
    up.DesactivarPlantilla(deps)("recordatorio", "admin")
    p = datos.plantillas["recordatorio"]
    assert not p.activa and p.version == 2
    up.DesactivarPlantilla(deps)("recordatorio", "admin")  # idempotente
    assert datos.plantillas["recordatorio"].version == 2
    assert [x.nombre for x in up.ListarPlantillas(deps)(FiltroPlantillas(activa=False))] == ["recordatorio"]


def test_no_se_desactivan_las_de_envio_directo_ni_una_inexistente(entorno):
    datos, deps = entorno
    for nombre in ("completar-registro", "verificacion-email", "compra-confirmada", "recuperar-contrasena"):
        with pytest.raises(Conflicto, match="la piden otros servicios"):
            up.DesactivarPlantilla(deps)(nombre, None)
        assert datos.plantillas[nombre].activa
    with pytest.raises(NoEncontrado):
        up.DesactivarPlantilla(deps)("no-existe", None)


@pytest.mark.parametrize("nombre", ["bienvenida", "cortesia-emitida", "solicitud-rol-nueva"])
def test_los_avisos_del_sistema_se_desactivan_y_reactivan(entorno, nombre):
    datos, deps = entorno
    up.DesactivarPlantilla(deps)(nombre, "admin")
    p = datos.plantillas[nombre]
    assert not p.activa and p.sistema and p.version == 2
    up.ModificarPlantilla(deps)(nombre, 2, replace(borrador_de(p), activa=True), "admin")
    assert datos.plantillas[nombre].activa and datos.plantillas[nombre].version == 3


def test_desactivar_por_modificacion(entorno):
    datos, deps = entorno
    up.ModificarPlantilla(deps)(
        "bienvenida", 1, replace(borrador_de(datos.plantillas["bienvenida"]), activa=False), None
    )
    assert not datos.plantillas["bienvenida"].activa
    with pytest.raises(Conflicto, match="la piden otros servicios"):
        up.ModificarPlantilla(deps)(
            "recuperar-contrasena",
            1,
            replace(borrador_de(datos.plantillas["recuperar-contrasena"]), activa=False),
            None,
        )


def test_una_inactiva_sigue_exigiendo_las_variables_de_su_regla(entorno):
    datos, deps = entorno
    up.DesactivarPlantilla(deps)("bienvenida", None)
    b = borrador_de(datos.plantillas["bienvenida"])
    sin_link = replace(
        b,
        variables=tuple(v for v in b.variables if v.nombre != "link_eventos"),
        email=VarianteEmail(asunto="Hola", html="<p>{{ nombre }}</p>", texto="{{ nombre }}"),
    )
    with pytest.raises(Conflicto, match="link_eventos"):
        up.ModificarPlantilla(deps)("bienvenida", 2, sin_link, None)


# --- vistas previas ---


def test_vista_previa_de_la_guardada_aunque_este_inactiva(entorno):
    _, deps = entorno
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)
    up.DesactivarPlantilla(deps)("recordatorio", None)
    m = up.VistaPrevia(deps)("recordatorio", Canal.EMAIL, {"evento": "Recital X", "hora": "21:00"})
    assert m.asunto == "Mañana es Recital X" and "a las 21:00" in m.html and "cid:logo-tiketear" in m.html
    m = up.VistaPrevia(deps)("recordatorio", Canal.SMS, {"evento": "Recital X"})
    assert m.texto == "tiketeAR: Mañana es Recital X"


def test_vista_previa_con_parametros_faltantes(entorno):
    _, deps = entorno
    with pytest.raises(DatosInvalidos, match="link") as exc:
        up.VistaPrevia(deps)("completar-registro", Canal.EMAIL, {})
    assert exc.value.errores[0].campo == "parametros"


def test_vista_previa_del_borrador_sin_guardar(entorno):
    datos, deps = entorno
    m = up.PrevisualizarBorrador(deps)("", BORRADOR, Canal.EMAIL, {"evento": "Recital X"})
    assert "<strong>Recital X</strong>" in m.html
    assert "borrador" not in datos.plantillas and len(datos.plantillas) == len(PLANTILLAS_SISTEMA)


def test_vista_previa_del_borrador_con_errores(entorno):
    _, deps = entorno
    with pytest.raises(DatosInvalidos) as exc:
        up.PrevisualizarBorrador(deps)("x", replace(BORRADOR, sms=VarianteSms("{{ lugar }}")), Canal.SMS, {})
    assert [e.campo for e in exc.value.errores] == ["variantes.sms.texto"]
    with pytest.raises(DatosInvalidos, match="no tiene variante sms"):
        up.PrevisualizarBorrador(deps)("x", replace(BORRADOR, sms=None), Canal.SMS, {"evento": "X"})
    # un nombre mal escrito no impide previsualizar
    assert up.PrevisualizarBorrador(deps)("Nombre Mal", BORRADOR, Canal.SMS, {"evento": "X"}).texto


def test_reactivar_con_modificar(entorno):
    _, deps = entorno
    up.CrearPlantilla(deps)("recordatorio", BORRADOR, None)
    up.DesactivarPlantilla(deps)("recordatorio", None)
    p = up.ModificarPlantilla(deps)("recordatorio", 2, replace(BORRADOR, activa=True), "admin")
    assert p.activa and p.version == 3
