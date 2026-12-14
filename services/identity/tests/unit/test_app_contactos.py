"""Contactos para servicios, con repositorios en memoria."""

import pytest
from fakes import crear_entorno

from identity.application.contactos import ConsultarContacto, ListarContactosAdmin
from identity.application.errors import NoEncontrado
from identity.application.use_cases import AsignarRol, DesactivarUsuario, RegistrarCliente
from identity.domain.permisos import Actor

ADMIN = Actor.de("admin-id", {"admin"})


@pytest.fixture
def env():
    return crear_entorno()


def registrar(env, email, nombre="Ana"):
    return RegistrarCliente(env.deps)(email=email, nombre=nombre, password="secreta123")


def test_contacto_de_una_cuenta_activa(env):
    ana = registrar(env, "ana@example.com")

    contacto = ConsultarContacto(env.deps)(ana.id)

    assert (contacto.user_id, contacto.email, contacto.nombre) == (ana.id, "ana@example.com", "Ana")
    assert contacto.registro_pendiente is False


def test_contacto_de_una_cuenta_desactivada(env):
    ana = registrar(env, "ana@example.com")
    DesactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=ana.id)

    assert ConsultarContacto(env.deps)(ana.id).email == "ana@example.com"


def test_contacto_de_un_usuario_inexistente(env):
    with pytest.raises(NoEncontrado):
        ConsultarContacto(env.deps)("no-existe")


def test_contactos_de_los_admins(env):
    activo = registrar(env, "b-admin@example.com", "Admin")
    inactivo = registrar(env, "c-inactivo@example.com", "Inactivo")
    identity_admin = registrar(env, "a-ia@example.com", "IA")
    los_dos = registrar(env, "d-dos@example.com", "Dos")
    registrar(env, "cliente@example.com", "Cliente")
    for usuario, rol in (
        (activo, "admin"),
        (inactivo, "admin"),
        (identity_admin, "identity:admin"),
        (los_dos, "admin"),
        (los_dos, "identity:admin"),
    ):
        AsignarRol(env.deps)(actor=ADMIN, usuario_id=usuario.id, rol=rol)
    DesactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=inactivo.id)

    contactos = ListarContactosAdmin(env.deps)()

    assert [c.email for c in contactos] == ["a-ia@example.com", "b-admin@example.com", "d-dos@example.com"]


def test_sin_admins(env):
    registrar(env, "cliente@example.com")
    assert ListarContactosAdmin(env.deps)() == []
