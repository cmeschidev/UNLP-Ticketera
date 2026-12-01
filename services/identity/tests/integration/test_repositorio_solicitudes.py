"""Repositorio de solicitudes, bloqueo del usuario y stream del outbox sobre PostgreSQL."""

import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from identity.domain import events
from identity.domain.repositories import FiltroSolicitudes
from identity.domain.solicitud_rol import EstadoSolicitud, SolicitudRol
from identity.domain.usuario import Usuario
from identity.domain.values import Email, Rol
from identity.infrastructure.models import OutboxRow
from identity.infrastructure.sql import STREAM_SOLICITUD_ROL, STREAM_USUARIO, SqlUnitOfWork

pytestmark = pytest.mark.integration

AHORA = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
LINK = "http://localhost:3002/x"


def usuario(db, nombre="ana") -> str:
    u, _ = Usuario.registrar(email=Email.crear(f"{nombre}@x.com"), nombre=nombre, password_hash="h", ahora=AHORA)
    with SqlUnitOfWork(db) as uow:
        uow.usuarios.agregar(u)
        uow.commit()
    return u.id


def solicitud(usuario_id, *, rol="event_owner", servicio="catalog", minutos=0, referencia="r-1") -> SolicitudRol:
    s, _ = SolicitudRol.crear(
        usuario_id=usuario_id,
        rol=Rol.crear(rol),
        servicio=servicio,
        resumen="Datos validados",
        link=LINK,
        referencia=referencia,
        origenes={"http://localhost:3002"},
        ahora=AHORA + timedelta(minutes=minutos),
    )
    return s


def guardar(db, s: SolicitudRol) -> bool:
    with SqlUnitOfWork(db) as uow:
        insertada = uow.solicitudes.agregar(s)
        uow.commit()
    return insertada


def test_agregar_y_leer(db):
    s = solicitud(usuario(db))

    assert guardar(db, s) is True

    with SqlUnitOfWork(db) as uow:
        assert uow.solicitudes.por_id(s.id) == s
        assert uow.solicitudes.usuario_de(s.id) == s.usuario_id
        assert uow.solicitudes.pendiente(s.usuario_id, "event_owner") == s
        assert uow.solicitudes.pendientes_de(s.usuario_id) == [s]
        assert uow.solicitudes.contar_pendientes() == 1
        assert uow.solicitudes.por_id("no-existe") is None and uow.solicitudes.usuario_de("no-existe") is None
        assert uow.solicitudes.pendiente(s.usuario_id, "payments:operador") is None


def test_una_sola_pendiente_por_usuario_y_rol(db):
    uid = usuario(db)
    assert guardar(db, solicitud(uid)) is True

    assert guardar(db, solicitud(uid)) is False
    assert guardar(db, solicitud(uid, servicio="otro")) is False
    assert guardar(db, solicitud(uid, rol="payments:operador")) is True
    assert guardar(db, solicitud(usuario(db, "beto"))) is True


def test_la_base_rechaza_una_segunda_pendiente(db):
    uid = usuario(db)
    guardar(db, solicitud(uid))

    with pytest.raises(IntegrityError, match="uq_solicitud_rol_pendiente"), db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO solicitud_rol (id, usuario_id, rol, servicio, resumen, link, estado, creada_en,"
                " actualizada_en) VALUES ('x', :u, 'event_owner', 's', 'r', 'l', 'pendiente', now(), now())"
            ),
            {"u": uid},
        )


def test_la_base_rechaza_un_estado_desconocido(db):
    s = solicitud(usuario(db))
    guardar(db, s)

    with pytest.raises(IntegrityError, match="ck_solicitud_rol_estado"), db.begin() as conn:
        conn.execute(text("UPDATE solicitud_rol SET estado = 'otro' WHERE id = :i"), {"i": s.id})


def test_despues_de_un_estado_final_se_puede_agregar_otra(db):
    uid = usuario(db)
    primera = solicitud(uid)
    guardar(db, primera)
    primera.rechazar(por="admin-1", ahora=AHORA + timedelta(hours=1))
    with SqlUnitOfWork(db) as uow:
        uow.solicitudes.guardar(primera)
        uow.commit()

    assert guardar(db, solicitud(uid, minutos=90)) is True

    with SqlUnitOfWork(db) as uow:
        leida = uow.solicitudes.por_id(primera.id)
        assert leida == primera and leida.decidida_por == "admin-1"
        assert uow.solicitudes.listar(FiltroSolicitudes(usuario_id=uid))[1] == 2


def test_listar_filtra_ordena_y_pagina(db):
    uids = [usuario(db, f"u{i}") for i in range(4)]
    items = [
        solicitud(uids[0], minutos=0),
        solicitud(uids[1], minutos=1, servicio="otro"),
        solicitud(uids[2], minutos=2),
        solicitud(uids[3], minutos=3, rol="payments:operador"),
    ]
    for s in items:
        guardar(db, s)
    items[2].aprobar(por="admin-1", ahora=AHORA)

    with SqlUnitOfWork(db) as uow:
        uow.solicitudes.guardar(items[2])
        uow.commit()

        def ids(**kw):
            filas, total = uow.solicitudes.listar(FiltroSolicitudes(**kw))
            return [items.index(next(i for i in items if i.id == f.id)) for f in filas], total

        assert ids(estado=EstadoSolicitud.PENDIENTE) == ([0, 1, 3], 3)  # de la más antigua a la más nueva
        assert ids() == ([3, 2, 1, 0], 4)  # el historial, de la más nueva a la más antigua
        assert ids(servicio="catalog") == ([3, 2, 0], 3)
        assert ids(rol="payments:operador") == ([3], 1)
        assert ids(usuario_id=uids[1]) == ([1], 1)
        assert ids(estado=EstadoSolicitud.APROBADA, rol="event_owner") == ([2], 1)
        assert ids(page=2, size=3) == ([0], 4)
        assert uow.solicitudes.contar_pendientes() == 3


def test_borrar_el_usuario_borra_sus_solicitudes(db):
    s = solicitud(usuario(db))
    guardar(db, s)

    with db.begin() as conn:
        conn.execute(text("DELETE FROM usuario WHERE id = :i"), {"i": s.usuario_id})

    with SqlUnitOfWork(db) as uow:
        assert uow.solicitudes.por_id(s.id) is None


def test_por_ids(db):
    ana, beto = usuario(db, "ana"), usuario(db, "beto")
    with SqlUnitOfWork(db) as uow:
        assert {u.nombre for u in uow.usuarios.por_ids([ana, beto, "no-existe"])} == {"ana", "beto"}
        assert uow.usuarios.por_ids([]) == []


def test_el_bloqueo_serializa_y_relee_lo_confirmado(db):
    uid = usuario(db)
    s = solicitud(uid)
    guardar(db, s)
    tomado, leida = threading.Event(), []

    def segunda():
        with SqlUnitOfWork(db) as uow:
            uow.solicitudes.por_id(s.id)  # la carga antes del bloqueo
            tomado.set()
            uow.usuarios.por_id_bloqueado(uid)
            leida.append(uow.solicitudes.por_id(s.id).estado)

    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.por_id_bloqueado(uid).id == uid
        hilo = threading.Thread(target=segunda)
        hilo.start()
        assert tomado.wait(10)
        hilo.join(0.3)
        assert hilo.is_alive()  # espera el bloqueo
        s.cancelar(ahora=AHORA)
        uow.solicitudes.guardar(s)
        uow.commit()
    hilo.join(10)

    assert leida == [EstadoSolicitud.CANCELADA]


def test_el_bloqueo_no_frena_un_login(db):
    uid = usuario(db)
    with SqlUnitOfWork(db) as uow:
        uow.usuarios.por_id_bloqueado(uid)
        with db.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '500ms'"))
            try:
                conn.execute(
                    text("INSERT INTO sesion_refresh (id, usuario_id, creada_en) VALUES ('s-1', :u, now())"), {"u": uid}
                )
            except OperationalError:  # pragma: no cover
                pytest.fail("crear una sesión no debe esperar el bloqueo de roles")


def test_bloquear_a_un_inexistente(db):
    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.por_id_bloqueado("no-existe") is None


def test_cada_agregado_va_a_su_stream(db):
    s, creada = SolicitudRol.crear(
        usuario_id=usuario(db),
        rol=Rol.crear("event_owner"),
        servicio="catalog",
        resumen="r",
        link=LINK,
        referencia=None,
        origenes={"http://localhost:3002"},
        ahora=AHORA,
    )
    with SqlUnitOfWork(db) as uow:
        uow.outbox.registrar(creada)
        uow.outbox.registrar(s.aprobar(por="admin-1", ahora=AHORA))
        uow.outbox.registrar(events.rol_asignado(s.usuario_id, "event_owner", "admin-1", AHORA))
        uow.commit()

    with db.connect() as conn:
        filas = conn.execute(select(OutboxRow.event_type, OutboxRow.stream).order_by(OutboxRow.id)).all()
    assert [tuple(f) for f in filas] == [
        ("SolicitudRolCreada", STREAM_SOLICITUD_ROL),
        ("SolicitudRolAprobada", STREAM_SOLICITUD_ROL),
        ("RolAsignado", STREAM_USUARIO),
    ]
