"""Reglas de los eventos de identity: qué aviso genera cada uno, a quién y con qué parámetros, y cuáles no
generan aviso."""

import json

import pytest

from notifications.domain.canales import Canal
from notifications.domain.errores import EventoInvalido, VersionNoSoportada
from notifications.domain.eventos import (
    AvisoAAdmins,
    AvisoAGenerar,
    ContextoReglas,
    aplicar_regla,
    parsear_envoltorio,
    usos_de,
)
from notifications.domain.plantillas import PLANTILLAS_IDENTITY
from notifications.domain.roles import ROLES_LEGIBLES, rol_legible

CTX = ContextoReglas(identity_ui_url="http://localhost:3001/", catalog_ui_url="http://localhost:3002/")
LOGIN = "http://localhost:3001/login"


def evento(event_type: str, version: int = 1, **data):
    return parsear_envoltorio(
        {
            "event_id": "e-1",
            "event_type": event_type,
            "version": str(version),
            "occurred_at": "2026-12-13T12:00:00+00:00",
            "request_id": "r-1",
            "data": json.dumps(data),
        }
    )


def avisos(event_type: str, version: int = 1, **data):
    return aplicar_regla(evento(event_type, version, **data), CTX)


def unico(event_type: str, **data) -> AvisoAGenerar:
    [aviso] = avisos(event_type, **data)
    assert isinstance(aviso, AvisoAGenerar) and aviso.canal is Canal.EMAIL
    return aviso


# --- nombres legibles ---


@pytest.mark.parametrize(
    ("rol", "legible"),
    [
        ("admin", "administrador"),
        ("event_owner", "organizador de eventos"),
        ("customer", "cliente"),
        ("identity:admin", "administrador de usuarios"),
        ("catalog:reader", "catalog:reader"),
    ],
)
def test_nombres_legibles_de_los_roles(rol, legible):
    assert rol_legible(rol) == legible


def test_la_tabla_tiene_los_cuatro_roles_conocidos():
    assert set(ROLES_LEGIBLES) == {"admin", "event_owner", "customer", "identity:admin"}


# --- UsuarioRegistrado ---


def test_bienvenida_a_quien_se_registra():
    a = unico("UsuarioRegistrado", user_id="u-1", nombre="Ana", roles=["customer"], origen="registro")
    assert (a.user_id, a.plantilla) == ("u-1", "bienvenida")
    assert a.parametros == {"nombre": "Ana", "link_eventos": "http://localhost:3002/events"}


@pytest.mark.parametrize("origen", ["sistema", None, "", "otro"])
def test_sin_bienvenida_para_el_sistema_o_sin_origen(origen):
    data = {"user_id": "u-1", "nombre": "Admin", "roles": ["admin"]}
    if origen is not None:
        data["origen"] = origen
    assert avisos("UsuarioRegistrado", **data) == []


def test_registro_sin_nombre_es_invalido():
    with pytest.raises(EventoInvalido, match="nombre"):
        avisos("UsuarioRegistrado", user_id="u-1", origen="registro")


# --- ContrasenaRestablecida ---


def test_contrasena_restablecida():
    a = unico("ContrasenaRestablecida", user_id="u-1")
    assert (a.user_id, a.plantilla, a.parametros) == ("u-1", "contrasena-restablecida", {"link_login": LOGIN})


# --- solicitudes de rol ---

SOLICITUD = {"solicitud_id": "s-1", "user_id": "u-1", "rol": "event_owner", "servicio": "catalog", "referencia": None}


def test_solicitud_creada_avisa_a_los_admins():
    [a] = avisos("SolicitudRolCreada", **SOLICITUD)
    assert isinstance(a, AvisoAAdmins)
    assert (a.plantilla, a.solicitante_id, a.canal) == ("solicitud-rol-nueva", "u-1", Canal.EMAIL)
    assert a.parametros == {
        "rol": "organizador de eventos",
        "servicio": "catalog",
        "link_solicitudes": "http://localhost:3001/admin/solicitudes",
    }


def test_solicitud_aprobada():
    a = unico("SolicitudRolAprobada", **SOLICITUD, decidida_por="u-admin")
    assert (a.user_id, a.plantilla) == ("u-1", "solicitud-rol-aprobada")
    assert a.parametros == {"rol": "organizador de eventos", "link_login": LOGIN}


def test_solicitud_rechazada_sin_motivo():
    a = unico("SolicitudRolRechazada", **SOLICITUD, decidida_por="u-admin")
    assert (a.user_id, a.plantilla, a.parametros) == (
        "u-1",
        "solicitud-rol-rechazada",
        {"rol": "organizador de eventos"},
    )


def test_solicitud_cancelada_no_avisa():
    assert avisos("SolicitudRolCancelada", **SOLICITUD) == []


@pytest.mark.parametrize("tipo", ["SolicitudRolCreada", "SolicitudRolAprobada", "SolicitudRolRechazada"])
@pytest.mark.parametrize("campo", ["user_id", "rol"])
def test_solicitud_sin_datos_es_invalida(tipo, campo):
    data = {k: v for k, v in SOLICITUD.items() if k != campo}
    with pytest.raises(EventoInvalido, match=campo):
        avisos(tipo, **data)


# --- RolAsignado y RolRevocado ---


def test_rol_asignado_directamente():
    a = unico("RolAsignado", user_id="u-1", rol="event_owner", asignado_por="u-admin")
    assert (a.user_id, a.plantilla) == ("u-1", "rol-actualizado")
    assert a.parametros == {"accion": "asignado", "rol": "organizador de eventos"}


def test_rol_revocado_directamente():
    a = unico("RolRevocado", user_id="u-1", rol="event_owner", revocado_por="u-admin")
    assert a.parametros == {"accion": "revocado", "rol": "organizador de eventos"}


@pytest.mark.parametrize("solicitud_id", [None, ""])
def test_solicitud_id_nulo_o_vacio_cuenta_como_ausente(solicitud_id):
    a = unico("RolAsignado", user_id="u-1", rol="admin", asignado_por="u-admin", solicitud_id=solicitud_id)
    assert a.parametros == {"accion": "asignado", "rol": "administrador"}


@pytest.mark.parametrize("tipo", ["RolAsignado", "RolRevocado"])
def test_cambio_de_rol_de_una_solicitud_no_avisa(tipo):
    assert avisos(tipo, user_id="u-1", rol="event_owner", solicitud_id="s-1") == []


def test_revocar_customer_no_avisa():
    assert avisos("RolRevocado", user_id="u-1", rol="customer", revocado_por="u-admin") == []


def test_asignar_customer_si_avisa():
    a = unico("RolAsignado", user_id="u-1", rol="customer", asignado_por="u-admin")
    assert a.parametros == {"accion": "asignado", "rol": "cliente"}


@pytest.mark.parametrize("tipo", ["RolAsignado", "RolRevocado"])
@pytest.mark.parametrize("campo", ["user_id", "rol"])
def test_cambio_de_rol_sin_datos_es_invalido(tipo, campo):
    data = {k: v for k, v in {"user_id": "u-1", "rol": "event_owner"}.items() if k != campo}
    with pytest.raises(EventoInvalido, match=campo):
        avisos(tipo, **data)


# --- estado de la cuenta ---


@pytest.mark.parametrize(
    ("tipo", "estado"), [("UsuarioDesactivado", "desactivada"), ("UsuarioReactivado", "reactivada")]
)
def test_estado_de_la_cuenta(tipo, estado):
    a = unico(tipo, user_id="u-1", desactivado_por="u-admin")
    assert (a.user_id, a.plantilla) == ("u-1", "cuenta-estado")
    assert a.parametros == {"estado": estado, "link_login": LOGIN}


@pytest.mark.parametrize(
    "tipo",
    [
        "UsuarioRegistrado",
        "ContrasenaRestablecida",
        "RolAsignado",
        "RolRevocado",
        "UsuarioDesactivado",
        "UsuarioReactivado",
        "SolicitudRolCancelada",
    ],
)
def test_sin_user_id_es_invalido(tipo):
    with pytest.raises(EventoInvalido, match="user_id"):
        avisos(tipo, rol="event_owner", origen="registro", nombre="Ana")


@pytest.mark.parametrize("tipo", ["UsuarioRegistrado", "SolicitudRolCreada", "ContrasenaRestablecida"])
def test_version_2_no_soportada(tipo):
    with pytest.raises(VersionNoSoportada):
        avisos(tipo, version=2, user_id="u-1")


def test_evento_de_identity_sin_regla():
    assert avisos("OtroEventoDeIdentity", user_id="u-1") is None


# --- lo que cada regla usa de su plantilla ---


def test_cada_plantilla_de_aviso_tiene_las_variables_de_su_regla():
    for p in PLANTILLAS_IDENTITY:
        for uso in usos_de(p.nombre):
            assert p.tiene_canal(uso.canal)
            assert uso.variables <= p.nombres, p.nombre


@pytest.mark.parametrize(
    ("tipo", "data"),
    [
        ("UsuarioRegistrado", {"user_id": "u-1", "nombre": "Ana", "origen": "registro"}),
        ("ContrasenaRestablecida", {"user_id": "u-1"}),
        ("SolicitudRolAprobada", SOLICITUD),
        ("SolicitudRolRechazada", SOLICITUD),
        ("RolAsignado", {"user_id": "u-1", "rol": "admin"}),
        ("UsuarioDesactivado", {"user_id": "u-1"}),
    ],
)
def test_los_parametros_de_cada_regla_son_los_que_declara(tipo, data):
    a = unico(tipo, **data)
    (uso,) = usos_de(a.plantilla)
    assert set(a.parametros) == uso.variables


def test_el_aviso_a_los_admins_declara_tambien_los_datos_de_quien_pide():
    [a] = avisos("SolicitudRolCreada", **SOLICITUD)
    (uso,) = usos_de(a.plantilla)
    assert set(a.parametros) | {"solicitante_nombre", "solicitante_email"} == uso.variables
