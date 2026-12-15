"""Casos de uso de cuentas y roles con repositorios en memoria."""

import pytest
from fakes import crear_entorno

from identity.application.errors import Conflicto, CredencialesInvalidas, DatosInvalidos, NoEncontrado, SesionInvalida
from identity.application.use_cases import (
    AsignarRol,
    ConsultarCuenta,
    DesactivarUsuario,
    IniciarSesion,
    ListarUsuarios,
    ReactivarUsuario,
    RegistrarCliente,
    RenovarSesion,
    RevocarRol,
)
from identity.domain import events
from identity.domain.permisos import Actor

ADMIN = "admin-id"


@pytest.fixture
def env():
    return crear_entorno()


def registrar(env, email="ana@example.com", nombre="Ana", password="secreta123"):
    return RegistrarCliente(env.deps)(email=email, nombre=nombre, password=password)


# --- Registro ----------------------------------------------------------------------------------


def test_registro_exitoso(env):
    usuario = registrar(env)

    assert usuario.email == "ana@example.com" and usuario.nombre == "Ana"
    assert usuario.roles == ["customer"] and usuario.activo
    assert not hasattr(usuario, "password_hash")
    [evento] = env.eventos()
    assert evento.event_type == events.USUARIO_REGISTRADO
    assert evento.data == {"user_id": usuario.id, "nombre": "Ana", "roles": ["customer"], "origen": "registro"}


def test_password_guardada_como_hash(env):
    usuario = registrar(env, password="secreta123")

    guardado = env.store.usuarios[usuario.id].password_hash
    assert "secreta123" not in guardado


def test_email_repetido_con_otras_mayusculas_da_409(env):
    registrar(env, email="ana@example.com")

    with pytest.raises(Conflicto):
        registrar(env, email="  Ana@Example.COM ")
    assert len(env.store.usuarios) == 1
    assert len(env.eventos()) == 1


def test_registro_repetido_da_409_y_no_cambia_la_cuenta(env):
    original = registrar(env, email="carla@example.com", nombre="Carla")

    with pytest.raises(Conflicto):
        registrar(env, email="carla@example.com", nombre="Otra")
    assert env.store.usuarios[original.id].nombre == "Carla"


def test_datos_invalidos_por_campo(env):
    with pytest.raises(DatosInvalidos) as exc:
        registrar(env, email="mal", nombre="  ", password="corta")

    assert set(exc.value.errores) == {"email", "nombre", "password"}
    assert env.store.usuarios == {}


@pytest.mark.parametrize(("password", "ok"), [("x" * 7, False), ("x" * 8, True), ("x" * 128, True), ("x" * 129, False)])
def test_politica_de_contrasenia(env, password, ok):
    if ok:
        registrar(env, password=password)
    else:
        with pytest.raises(DatosInvalidos):
            registrar(env, password=password)


# --- Consulta ----------------------------------------------------------------------------------


def test_consultar_cuenta(env):
    usuario = registrar(env)
    assert ConsultarCuenta(env.deps)(usuario.id) == usuario


def test_consultar_inexistente(env):
    with pytest.raises(NoEncontrado):
        ConsultarCuenta(env.deps)("no-existe")


def test_listar_filtra_por_rol_y_email_y_pagina(env):
    ana = registrar(env, email="ana@example.com")
    for i in range(3):
        env.clock.avanzar(seconds=1)
        registrar(env, email=f"cli{i}@otro.com")
    AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=ana.id, rol="event_owner")
    listar = ListarUsuarios(env.deps)

    por_rol = listar(rol="event_owner")
    assert [u.id for u in por_rol.items] == [ana.id] and por_rol.total == 1

    por_email = listar(email="OTRO.com", page=2, size=2)
    assert por_email.total == 3 and len(por_email.items) == 1 and por_email.page == 2
    assert [u.email for u in listar(size=500).items][0] == "ana@example.com"  # orden por alta
    assert listar(size=500).size == 100


# --- Roles -------------------------------------------------------------------------------------


def test_promover_a_event_owner(env):
    usuario = registrar(env)

    actualizado = AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner")

    assert actualizado.roles == ["event_owner"]
    [evento] = env.eventos(events.ROL_ASIGNADO)
    assert evento.data == {"user_id": usuario.id, "rol": "event_owner", "asignado_por": ADMIN}
    [quitado] = env.eventos(events.ROL_REVOCADO)
    assert quitado.data == {"user_id": usuario.id, "rol": "customer", "revocado_por": ADMIN}
    assert env.store.usuarios[usuario.id].roles == {"event_owner"}


@pytest.mark.parametrize("rol", ["admin", "event_owner"])
def test_asignar_customer_a_una_cuenta_con_rol_excluyente_da_409(env, rol):
    usuario = registrar(env)
    AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol=rol)

    with pytest.raises(Conflicto, match="no puede tener customer"):
        AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="customer")
    assert env.store.usuarios[usuario.id].roles == {rol}


def test_rol_de_servicio_no_quita_customer(env):
    usuario = registrar(env)

    actualizado = AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="catalog:admin")

    assert actualizado.roles == ["catalog:admin", "customer"]
    assert env.eventos(events.ROL_REVOCADO) == []


def test_asignacion_repetida_no_genera_otro_evento(env):
    usuario = registrar(env)
    asignar = AsignarRol(env.deps)

    asignar(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner")
    segunda = asignar(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner")

    assert segunda.roles == ["event_owner"]
    assert len(env.eventos(events.ROL_ASIGNADO)) == 1 and len(env.eventos(events.ROL_REVOCADO)) == 1


@pytest.mark.parametrize("rol", ["superuser", "Catalog:X"])
def test_rol_invalido_da_422(env, rol):
    usuario = registrar(env)
    with pytest.raises(DatosInvalidos):
        AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol=rol)
    assert env.store.usuarios[usuario.id].roles == {"customer"}


def test_permiso_con_prefijo_de_servicio(env):
    usuario = registrar(env)
    assert (
        "catalog:moderator"
        in AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="catalog:moderator").roles
    )


@pytest.mark.parametrize("caso", [AsignarRol, RevocarRol])
def test_rol_a_usuario_inexistente_da_404(env, caso):
    with pytest.raises(NoEncontrado):
        caso(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id="no-existe", rol="event_owner")


def test_revocar_event_owner(env):
    usuario = registrar(env)
    AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner")

    actualizado = RevocarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner")

    assert actualizado.roles == ["customer"]
    revocados = env.eventos(events.ROL_REVOCADO)
    assert [e.data["rol"] for e in revocados] == ["customer", "event_owner"]
    assert revocados[-1].data["revocado_por"] == ADMIN
    # el customer que se devuelve se publica como cualquier asignación
    assert [e.data["rol"] for e in env.eventos(events.ROL_ASIGNADO)] == ["event_owner", "customer"]


def test_revocar_rol_que_no_tiene(env):
    usuario = registrar(env)
    assert RevocarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner").roles == [
        "customer"
    ]
    assert env.eventos(events.ROL_REVOCADO) == []


@pytest.mark.parametrize("permiso", [None, "catalog:moderator"])
def test_revocar_customer_da_409_sin_eventos(env, permiso):
    usuario = registrar(env)
    admin = Actor.de(ADMIN, {"admin"})
    if permiso:
        AsignarRol(env.deps)(actor=admin, usuario_id=usuario.id, rol=permiso)
    antes = len(env.eventos())

    for _ in range(2):  # repetido: siempre 409
        with pytest.raises(Conflicto, match="customer solo se quita al asignar admin o event_owner"):
            RevocarRol(env.deps)(actor=admin, usuario_id=usuario.id, rol="customer")

    assert "customer" in env.store.usuarios[usuario.id].roles
    assert len(env.eventos()) == antes


def test_admin_se_quita_su_propio_admin_da_409(env):
    usuario = registrar(env)
    AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="admin")

    with pytest.raises(Conflicto):
        RevocarRol(env.deps)(actor=Actor.de(usuario.id, {"admin"}), usuario_id=usuario.id, rol="admin")
    assert "admin" in env.store.usuarios[usuario.id].roles


# --- Desactivación y reactivación ----------------------------------------------------------


def test_desactivar_revoca_las_sesiones(env):
    usuario = registrar(env)
    sesion = IniciarSesion(env.deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1")

    actualizado = DesactivarUsuario(env.deps)(actor_id=ADMIN, usuario_id=usuario.id)

    assert actualizado.activo is False
    assert all(s.revocada for s in env.store.sesiones.values())
    assert len(env.eventos(events.USUARIO_DESACTIVADO)) == 1
    with pytest.raises(SesionInvalida):
        RenovarSesion(env.deps)(sesion.refresh)


def test_desactivar_dos_veces_un_solo_evento(env):
    usuario = registrar(env)
    DesactivarUsuario(env.deps)(actor_id=ADMIN, usuario_id=usuario.id)

    assert DesactivarUsuario(env.deps)(actor_id=ADMIN, usuario_id=usuario.id).activo is False
    assert len(env.eventos(events.USUARIO_DESACTIVADO)) == 1


def test_admin_intenta_desactivarse_da_409(env):
    usuario = registrar(env)
    with pytest.raises(Conflicto):
        DesactivarUsuario(env.deps)(actor_id=usuario.id, usuario_id=usuario.id)
    assert env.store.usuarios[usuario.id].activo


def test_reactivar_conserva_roles_y_permite_login(env):
    usuario = registrar(env)
    AsignarRol(env.deps)(actor=Actor.de(ADMIN, {"admin"}), usuario_id=usuario.id, rol="event_owner")
    DesactivarUsuario(env.deps)(actor_id=ADMIN, usuario_id=usuario.id)
    with pytest.raises(CredencialesInvalidas):
        IniciarSesion(env.deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1")

    reactivado = ReactivarUsuario(env.deps)(actor_id=ADMIN, usuario_id=usuario.id)

    assert reactivado.activo and reactivado.roles == ["event_owner"]
    assert len(env.eventos(events.USUARIO_REACTIVADO)) == 1
    assert IniciarSesion(env.deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1").refresh


def test_reactivar_activo_sin_evento(env):
    usuario = registrar(env)
    assert ReactivarUsuario(env.deps)(actor_id=ADMIN, usuario_id=usuario.id).activo
    assert env.eventos(events.USUARIO_REACTIVADO) == []


@pytest.mark.parametrize("caso", [DesactivarUsuario, ReactivarUsuario])
def test_estado_de_usuario_inexistente_da_404(env, caso):
    with pytest.raises(NoEncontrado):
        caso(env.deps)(actor_id=ADMIN, usuario_id="no-existe")
