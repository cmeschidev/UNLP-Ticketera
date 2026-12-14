"""Plantillas de los avisos de identity: invariantes, variables y renderizado."""

import pytest

from notifications.domain.canales import Canal
from notifications.domain.errores import PlantillaInvalida
from notifications.domain.plantillas import (
    BIENVENIDA,
    COMPLETAR_REGISTRO,
    COMPRA_CONFIRMADA,
    CONTRASENA_RESTABLECIDA,
    CORTESIA_EMITIDA,
    CUENTA_ESTADO,
    PLANTILLAS_DE_ENVIO_DIRECTO,
    PLANTILLAS_IDENTITY,
    PLANTILLAS_SISTEMA,
    RECUPERAR_CONTRASENA,
    ROL_ACTUALIZADO,
    SOLICITUD_ROL_APROBADA,
    SOLICITUD_ROL_NUEVA,
    SOLICITUD_ROL_RECHAZADA,
    VERIFICACION_EMAIL,
    Plantilla,
    se_puede_desactivar,
)
from notifications.domain.renderizado import renderizar

LOGIN = "http://localhost:3001/login"


def _variables(p):
    return {v.nombre: (v.requerida, v.secreta) for v in p.variables}


def _email(p, **parametros):
    return renderizar(p, Canal.EMAIL, parametros)


@pytest.mark.parametrize("p", PLANTILLAS_IDENTITY, ids=lambda p: p.nombre)
def test_cumplen_las_invariantes_y_son_solo_email(p):
    p.validar()
    assert p.sistema and p.activa
    assert p.email is not None and p.sms is None


def test_son_doce_plantillas_del_sistema_sin_nombres_repetidos():
    nombres = [p.nombre for p in PLANTILLAS_SISTEMA]
    assert len(nombres) == 12 and len(set(nombres)) == 12


def test_variables_declaradas():
    r, rs = (True, False), (True, True)
    assert _variables(BIENVENIDA) == {"nombre": r, "link_eventos": r}
    assert _variables(RECUPERAR_CONTRASENA) == {"link": rs, "vigencia_minutos": r, "nombre": (False, False)}
    assert _variables(CONTRASENA_RESTABLECIDA) == {"link_login": r}
    assert _variables(SOLICITUD_ROL_NUEVA) == {
        "solicitante_nombre": r,
        "solicitante_email": rs,
        "rol": r,
        "servicio": r,
        "link_solicitudes": r,
    }
    assert _variables(SOLICITUD_ROL_APROBADA) == {"rol": r, "link_login": r}
    assert _variables(SOLICITUD_ROL_RECHAZADA) == {"rol": r}
    assert _variables(ROL_ACTUALIZADO) == {"accion": r, "rol": r}
    assert _variables(CUENTA_ESTADO) == {"estado": r, "link_login": r}


def test_bienvenida():
    m = _email(BIENVENIDA, nombre="Ana", link_eventos="http://localhost:3002/events")
    assert "bienvenida" in m.asunto
    for cuerpo in (m.html, m.texto):
        assert "Ana" in cuerpo and "http://localhost:3002/events" in cuerpo


@pytest.mark.parametrize("nombre", ["Ana", None])
def test_recuperar_contrasena(nombre):
    parametros = {"link": "http://localhost:3001/restablecer?token=t0k3n", "vigencia_minutos": 30}
    if nombre:
        parametros["nombre"] = nombre
    m = _email(RECUPERAR_CONTRASENA, **parametros)
    assert "t0k3n" not in m.asunto
    for cuerpo in (m.html, m.texto):
        assert "token=t0k3n" in cuerpo and "30 minutos" in cuerpo and "Si no lo pediste" in cuerpo
        assert ("Ana" in cuerpo) is bool(nombre)


def test_recuperar_contrasena_sin_link():
    with pytest.raises(PlantillaInvalida, match="link"):
        RECUPERAR_CONTRASENA.validar_parametros({"vigencia_minutos": 30})


def test_contrasena_restablecida():
    m = _email(CONTRASENA_RESTABLECIDA, link_login=LOGIN)
    for cuerpo in (m.html, m.texto):
        assert "se cerraron todas tus sesiones" in cuerpo and "administrador" in cuerpo and LOGIN in cuerpo


def test_solicitud_rol_nueva():
    m = _email(
        SOLICITUD_ROL_NUEVA,
        solicitante_nombre="Ana",
        solicitante_email="ana@example.com",
        rol="organizador de eventos",
        servicio="catalog",
        link_solicitudes="http://localhost:3001/admin/solicitudes",
    )
    assert m.asunto == "Nueva solicitud de rol: organizador de eventos"
    for cuerpo in (m.html, m.texto):
        for texto in ("Ana", "ana@example.com", "organizador de eventos", "catalog", "/admin/solicitudes"):
            assert texto in cuerpo


def test_el_email_de_quien_pide_se_redacta():
    guardados, secretos = SOLICITUD_ROL_NUEVA.separar_secretos(
        {"solicitante_nombre": "Ana", "solicitante_email": "ana@example.com", "rol": "x"}
    )
    assert guardados["solicitante_email"] == "[redactado]" and secretos == {"solicitante_email": "ana@example.com"}


def test_solicitud_aprobada_y_rechazada():
    m = _email(SOLICITUD_ROL_APROBADA, rol="organizador de eventos", link_login=LOGIN)
    assert m.asunto == "Te aprobaron el rol de organizador de eventos"
    assert "volvé a iniciar sesión" in m.texto and LOGIN in m.html
    m = _email(SOLICITUD_ROL_RECHAZADA, rol="organizador de eventos")
    assert "no fue aprobada" in m.asunto and "organizador de eventos" in m.texto


@pytest.mark.parametrize(
    ("accion", "asunto", "frase"),
    [
        ("asignado", "Ahora tenés el rol de organizador de eventos", "te asignó el rol"),
        ("revocado", "Ya no tenés el rol de organizador de eventos", "te quitó el rol"),
    ],
)
def test_rol_actualizado(accion, asunto, frase):
    m = _email(ROL_ACTUALIZADO, accion=accion, rol="organizador de eventos")
    assert m.asunto == asunto
    assert frase in m.html and frase in m.texto


def test_cuenta_desactivada_sin_link():
    m = _email(CUENTA_ESTADO, estado="desactivada", link_login=LOGIN)
    assert m.asunto == "Tu cuenta de tiketeAR fue desactivada"
    for cuerpo in (m.html, m.texto):
        assert "desactivó tu cuenta" in cuerpo and LOGIN not in cuerpo


def test_cuenta_reactivada_con_link():
    m = _email(CUENTA_ESTADO, estado="reactivada", link_login=LOGIN)
    assert m.asunto == "Tu cuenta de tiketeAR está activa de nuevo"
    for cuerpo in (m.html, m.texto):
        assert "reactivó tu cuenta" in cuerpo and LOGIN in cuerpo


def test_el_html_escapa_los_datos():
    m = _email(BIENVENIDA, nombre="<script>x</script>", link_eventos="http://localhost:3002/events")
    assert "<script>" not in m.html and "&lt;script&gt;" in m.html


# --- plantillas que se pueden desactivar ---


def test_plantillas_de_envio_directo():
    assert {
        "completar-registro",
        "verificacion-email",
        "compra-confirmada",
        "recuperar-contrasena",
    } == PLANTILLAS_DE_ENVIO_DIRECTO


@pytest.mark.parametrize(
    "p", [CORTESIA_EMITIDA, *[p for p in PLANTILLAS_IDENTITY if p is not RECUPERAR_CONTRASENA]], ids=lambda p: p.nombre
)
def test_los_avisos_del_sistema_se_pueden_desactivar(p):
    assert se_puede_desactivar(p)


@pytest.mark.parametrize(
    "p", [COMPLETAR_REGISTRO, VERIFICACION_EMAIL, COMPRA_CONFIRMADA, RECUPERAR_CONTRASENA], ids=lambda p: p.nombre
)
def test_las_de_envio_directo_no(p):
    assert not se_puede_desactivar(p)


def test_una_plantilla_del_admin_con_un_nombre_de_envio_directo_se_puede_desactivar():
    assert se_puede_desactivar(Plantilla(nombre="recuperar-contrasena", sistema=False))
