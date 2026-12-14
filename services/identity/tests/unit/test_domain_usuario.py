from datetime import UTC, datetime

import pytest

from identity.domain import events
from identity.domain.errors import DatoInvalido, OperacionNoPermitida
from identity.domain.usuario import CustomerObligatorio, RolIncompatible, Usuario
from identity.domain.values import Email, Rol

AHORA = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
ADMIN_ID = "admin-1"


@pytest.fixture
def usuario():
    usuario, _ = Usuario.registrar(email=Email.crear("ana@example.com"), nombre="Ana", password_hash="h", ahora=AHORA)
    return usuario


def test_registrar_crea_cliente_activo_con_evento():
    usuario, evento = Usuario.registrar(
        email=Email.crear("Ana@Example.com"), nombre="  Ana  ", password_hash="hash", ahora=AHORA
    )

    assert usuario.roles == {"customer"} and usuario.activo and usuario.creado_en == AHORA
    assert usuario.nombre == "Ana" and usuario.email.valor == "ana@example.com"
    assert evento.event_type == events.USUARIO_REGISTRADO and evento.version == 1
    assert evento.data == {
        "user_id": usuario.id,
        "nombre": "Ana",
        "roles": ["customer"],
        "origen": "registro",
    }


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101])
def test_registrar_con_nombre_invalido(nombre):
    with pytest.raises(DatoInvalido) as exc:
        Usuario.registrar(email=Email.crear("a@b.com"), nombre=nombre, password_hash="h", ahora=AHORA)
    assert exc.value.campo == "nombre"


def cambios(lista):
    return [(c.rol, c.agregado) for c in lista]


def test_asignar_rol_de_servicio_conserva_customer(usuario):
    lista = usuario.asignar_rol(Rol.crear("catalog:admin"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {"customer", "catalog:admin"}
    assert cambios(lista) == [("catalog:admin", True)]
    assert lista[0].evento.event_type == events.ROL_ASIGNADO
    assert lista[0].evento.data == {"user_id": usuario.id, "rol": "catalog:admin", "asignado_por": ADMIN_ID}


@pytest.mark.parametrize("rol", ["event_owner", "admin"])
def test_asignar_un_rol_excluyente_quita_customer(usuario, rol):
    lista = usuario.asignar_rol(Rol.crear(rol), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {rol}
    assert cambios(lista) == [(rol, True), ("customer", False)]
    assert lista[1].evento.event_type == events.ROL_REVOCADO
    assert lista[1].evento.data == {"user_id": usuario.id, "rol": "customer", "revocado_por": ADMIN_ID}


def test_asignar_dos_veces_no_genera_otro_cambio(usuario):
    rol = Rol.crear("event_owner")
    listas = [usuario.asignar_rol(rol, por=ADMIN_ID, ahora=AHORA) for _ in range(2)]

    assert [len(x) for x in listas] == [2, 0]
    assert usuario.roles == {"event_owner"}


@pytest.mark.parametrize("rol", ["event_owner", "admin"])
def test_customer_no_se_asigna_con_un_rol_excluyente(usuario, rol):
    usuario.asignar_rol(Rol.crear(rol), por=ADMIN_ID, ahora=AHORA)

    with pytest.raises(RolIncompatible):
        usuario.asignar_rol(Rol.crear("customer"), por=ADMIN_ID, ahora=AHORA)
    assert usuario.roles == {rol}


def test_revocar_el_ultimo_rol_excluyente_devuelve_customer(usuario):
    usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    lista = usuario.revocar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {"customer"}
    assert cambios(lista) == [("event_owner", False), ("customer", True)]
    assert lista[0].evento.data == {"user_id": usuario.id, "rol": "event_owner", "revocado_por": ADMIN_ID}
    assert lista[1].evento.event_type == events.ROL_ASIGNADO


def test_revocar_uno_de_dos_roles_excluyentes_no_devuelve_customer(usuario):
    usuario.asignar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA)
    usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    lista = usuario.revocar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {"admin"} and cambios(lista) == [("event_owner", False)]


def test_revocar_rol_que_no_tiene_no_genera_cambios(usuario):
    assert usuario.revocar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA) == []


@pytest.mark.parametrize("extra", [set(), {"catalog:moderator"}])
def test_no_se_quita_customer_si_es_el_unico_rol_de_negocio(usuario, extra):
    usuario.roles |= extra
    antes = set(usuario.roles)

    with pytest.raises(CustomerObligatorio, match="customer solo se quita"):
        usuario.revocar_rol(Rol.crear("customer"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == antes


def test_customer_obligatorio_es_una_operacion_no_permitida():
    assert issubclass(CustomerObligatorio, OperacionNoPermitida)


def test_revocar_customer_a_una_cuenta_sin_customer_no_genera_cambios(usuario):
    usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.revocar_rol(Rol.crear("customer"), por=ADMIN_ID, ahora=AHORA) == []
    assert usuario.roles == {"event_owner"}


def test_customer_con_datos_combinados_se_puede_quitar():
    # Una base anterior a los roles excluyentes: con otro rol de negocio, quitar customer no la deja sin roles.
    usuario, _ = Usuario.registrar(email=Email.crear("viejo@example.com"), nombre="V", password_hash="h", ahora=AHORA)
    usuario.roles |= {"event_owner"}

    lista = usuario.revocar_rol(Rol.crear("customer"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {"event_owner"} and cambios(lista) == [("customer", False)]


def test_admin_no_puede_quitarse_su_propio_admin(usuario):
    usuario.asignar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA)
    usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    with pytest.raises(OperacionNoPermitida):
        usuario.revocar_rol(Rol.crear("admin"), por=usuario.id, ahora=AHORA)
    assert "admin" in usuario.roles
    # sí puede quitarse otro rol propio
    assert usuario.revocar_rol(Rol.crear("event_owner"), por=usuario.id, ahora=AHORA) != []


@pytest.mark.parametrize("roles", [("admin", "customer"), ("customer", "event_owner")])
def test_registrar_con_roles_combinados_falla(roles):
    with pytest.raises(RolIncompatible):
        Usuario.registrar(email=Email.crear("x@y.com"), nombre="X", password_hash="h", ahora=AHORA, roles=roles)


def test_desactivar_y_reactivar(usuario):
    desactivado = usuario.desactivar(por=ADMIN_ID, ahora=AHORA)
    repetido = usuario.desactivar(por=ADMIN_ID, ahora=AHORA)

    assert not usuario.activo
    assert desactivado.data == {"user_id": usuario.id, "desactivado_por": ADMIN_ID}
    assert repetido is None

    reactivado = usuario.reactivar(por=ADMIN_ID, ahora=AHORA)
    assert usuario.activo and reactivado.data == {"user_id": usuario.id, "reactivado_por": ADMIN_ID}
    assert usuario.reactivar(por=ADMIN_ID, ahora=AHORA) is None
    assert usuario.roles == {"customer"}


def test_no_puede_desactivarse_a_si_mismo(usuario):
    with pytest.raises(OperacionNoPermitida):
        usuario.desactivar(por=usuario.id, ahora=AHORA)
    assert usuario.activo


def test_payload_de_los_eventos_sin_email(usuario):
    usuario.email = Email.crear("secreto@example.com")
    eventos = [
        Usuario.registrar(email=usuario.email, nombre="Ana", password_hash="h", ahora=AHORA)[1],
        *[c.evento for c in usuario.asignar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA)],
        *[c.evento for c in usuario.revocar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA)],
        usuario.desactivar(por=ADMIN_ID, ahora=AHORA),
        usuario.reactivar(por=ADMIN_ID, ahora=AHORA),
    ]

    for evento in eventos:
        assert "secreto" not in repr(evento.data)
        assert "email" not in evento.data and "password" not in repr(evento.data)
    assert len({e.event_id for e in eventos}) == 7


def test_registro_hecho_por_el_sistema():
    _, evento = Usuario.registrar(
        email=Email.crear("a@b.com"), nombre="A", password_hash="h", ahora=AHORA, origen=events.ORIGEN_SISTEMA
    )
    assert evento.data["origen"] == "sistema"


def test_asignar_rol_que_cierra_una_solicitud_lleva_su_id_en_los_dos_eventos(usuario):
    lista = usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA, solicitud_id="sol-1")

    assert [c.evento.data["solicitud_id"] for c in lista] == ["sol-1", "sol-1"]
    assert cambios(lista) == [("event_owner", True), ("customer", False)]


def test_cambios_de_roles_sin_solicitud_no_llevan_el_campo(usuario):
    lista = usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)
    lista += usuario.revocar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    assert all("solicitud_id" not in c.evento.data for c in lista)


def test_restablecer_password(usuario):
    evento = usuario.restablecer_password("nuevo-hash", ahora=AHORA)

    assert usuario.password_hash == "nuevo-hash"
    assert evento.event_type == events.CONTRASENA_RESTABLECIDA and evento.version == 1
    assert evento.data == {"user_id": usuario.id}


def test_no_restablece_la_password_de_una_cuenta_desactivada(usuario):
    usuario.desactivar(por=ADMIN_ID, ahora=AHORA)
    with pytest.raises(OperacionNoPermitida):
        usuario.restablecer_password("nuevo-hash", ahora=AHORA)
    assert usuario.password_hash == "h"
