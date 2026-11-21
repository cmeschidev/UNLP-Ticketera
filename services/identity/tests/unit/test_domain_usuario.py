from datetime import UTC, datetime

import pytest

from identity.domain import events
from identity.domain.errors import DatoInvalido, OperacionNoPermitida
from identity.domain.usuario import Usuario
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
    assert evento.data == {"user_id": usuario.id, "nombre": "Ana", "roles": ["customer"]}


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101])
def test_registrar_con_nombre_invalido(nombre):
    with pytest.raises(DatoInvalido) as exc:
        Usuario.registrar(email=Email.crear("a@b.com"), nombre=nombre, password_hash="h", ahora=AHORA)
    assert exc.value.campo == "nombre"


def test_asignar_rol_devuelve_evento(usuario):
    evento = usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {"customer", "event_owner"}
    assert evento.event_type == events.ROL_ASIGNADO
    assert evento.data == {"user_id": usuario.id, "rol": "event_owner", "asignado_por": ADMIN_ID}


def test_asignar_dos_veces_devuelve_un_solo_evento(usuario):
    rol = Rol.crear("event_owner")
    eventos = [usuario.asignar_rol(rol, por=ADMIN_ID, ahora=AHORA) for _ in range(2)]

    assert [e is not None for e in eventos] == [True, False]
    assert usuario.roles == {"customer", "event_owner"}


def test_revocar_rol(usuario):
    usuario.asignar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    evento = usuario.revocar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA)

    assert usuario.roles == {"customer"}
    assert evento.data == {"user_id": usuario.id, "rol": "event_owner", "revocado_por": ADMIN_ID}


def test_revocar_rol_que_no_tiene_no_genera_evento(usuario):
    assert usuario.revocar_rol(Rol.crear("event_owner"), por=ADMIN_ID, ahora=AHORA) is None


def test_admin_no_puede_quitarse_su_propio_admin(usuario):
    usuario.asignar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA)

    with pytest.raises(OperacionNoPermitida):
        usuario.revocar_rol(Rol.crear("admin"), por=usuario.id, ahora=AHORA)
    assert "admin" in usuario.roles
    # sí puede quitarse otro rol propio
    assert usuario.revocar_rol(Rol.crear("customer"), por=usuario.id, ahora=AHORA) is not None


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
        usuario.asignar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA),
        usuario.revocar_rol(Rol.crear("admin"), por=ADMIN_ID, ahora=AHORA),
        usuario.desactivar(por=ADMIN_ID, ahora=AHORA),
        usuario.reactivar(por=ADMIN_ID, ahora=AHORA),
    ]

    for evento in eventos:
        assert "secreto" not in repr(evento.data)
        assert "email" not in evento.data and "password" not in repr(evento.data)
    assert len({e.event_id for e in eventos}) == 5
