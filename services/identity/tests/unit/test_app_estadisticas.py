"""Estadísticas de identity, con repositorios en memoria."""

import pytest
from fakes import crear_entorno

from identity.application.estadisticas import ConsultarEstadisticas
from identity.application.solicitudes import AprobarSolicitud, SolicitarRol
from identity.application.use_cases import AsignarRol, DesactivarUsuario, RegistrarCliente
from identity.domain.permisos import Actor

ADMIN = Actor.de("admin-id", {"admin"})
SOLICITUD = {
    "servicio": "catalog",
    "rol": "event_owner",
    "resumen": "Datos validados",
    "link": "http://localhost:3002/owners/7",
}


@pytest.fixture
def env():
    return crear_entorno()


def registrar(env, email):
    env.clock.avanzar(seconds=1)
    return RegistrarCliente(env.deps)(email=email, nombre="Ana", password="secreta123")


def test_sin_cuentas_todo_en_cero(env):
    est = ConsultarEstadisticas(env.deps)()

    assert (est.usuarios_activos, est.usuarios_inactivos, est.activos_por_rol) == (0, 0, ())
    assert (est.solicitudes_pendientes, est.eventos_sin_publicar) == (0, 0)


def test_conteos_de_cuentas_roles_solicitudes_y_eventos(env):
    admin = registrar(env, "admin@example.com")
    owner = registrar(env, "owner@example.com")
    c1 = registrar(env, "c1@example.com")
    c2 = registrar(env, "c2@example.com")
    baja = registrar(env, "baja@example.com")
    AsignarRol(env.deps)(actor=ADMIN, usuario_id=admin.id, rol="admin")
    AsignarRol(env.deps)(actor=ADMIN, usuario_id=owner.id, rol="event_owner")
    DesactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=baja.id)
    env.clock.avanzar(seconds=1)
    SolicitarRol(env.deps)(**SOLICITUD, usuario_id=c2.id, referencia="r-1")
    env.clock.avanzar(seconds=1)
    aprobada = SolicitarRol(env.deps)(**SOLICITUD, usuario_id=c1.id, referencia="r-2")
    AprobarSolicitud(env.deps)(actor=ADMIN, solicitud_id=aprobada.solicitud.id)

    est = ConsultarEstadisticas(env.deps)()

    assert (est.usuarios_activos, est.usuarios_inactivos) == (4, 1)
    # aprobar event_owner le quita customer a c1
    assert est.activos_por_rol == (("admin", 1), ("customer", 1), ("event_owner", 2))
    assert est.solicitudes_pendientes == 1
    assert est.eventos_sin_publicar == len(env.eventos())  # el fake no publica
    assert est.eventos_sin_publicar > 0
