"""Repositorio SQL del inventario contra PostgreSQL: escritura, lectura y serialización por evento."""

import itertools
import threading
import time
from dataclasses import replace

import pytest
from fabricas import AHORA, config, reprogramar, sector_general, sector_numerado
from sqlalchemy import text

from sales.domain.configuracion import DatosDescriptivos
from sales.domain.errores import CatalogoNoDisponible, ConfiguracionInvalida
from sales.domain.valores import EstadoVenta
from sales.infrastructure.sql import LecturaSql, UnidadDeTrabajoSql

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(60_000))  # ids de catalog: texto


@pytest.fixture
def evento_id(engine):
    eid = next(_ids)
    yield eid
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": eid})


def cfg(eid: int | str, **kw):
    # Ids de sectores y asientos derivados del evento, para que no choquen entre tests.
    return config(eid, sectores=(sector_numerado(int(eid) * 10 + 1), sector_general(int(eid) * 10 + 2)), **kw)


def test_crear_y_obtener(engine, evento_id):
    uow = UnidadDeTrabajoSql(engine)
    c = cfg(evento_id)
    with uow() as repo:
        assert repo.crear(c, AHORA) is True
    with LecturaSql(engine)() as repo:
        inv = repo.obtener(evento_id)
    assert inv.nombre == "Recital X" and inv.estado is EstadoVenta.HABILITADO
    assert inv.inicia_en == c.inicia_en and inv.ventas == c.ventas
    platea, campo = inv.sectores
    assert platea.nombre == "Platea" and platea.disponibles == 10 and str(platea.precio) == "15000.00"
    assert [(a.fila, a.numero) for a in platea.asientos] == [(f, n) for f in "AB" for n in range(1, 6)]
    assert all(a.estado == "DISPONIBLE" for a in platea.asientos)
    assert campo.disponibles == 200 and campo.asientos == ()


def test_obtener_un_evento_inexistente(engine):
    with LecturaSql(engine)() as repo:
        assert repo.obtener(999_999_999) is None


def test_crear_dos_veces_no_duplica(engine, evento_id):
    uow = UnidadDeTrabajoSql(engine)
    with uow() as repo:
        repo.crear(cfg(evento_id), AHORA)
    with uow() as repo:
        assert repo.crear(cfg(evento_id), AHORA) is False
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM inventario_sector WHERE evento_id = :e"), {"e": evento_id}).scalar()
            == 2
        )


def test_actualizar_estado_fechas_y_nombres(engine, evento_id):
    uow = UnidadDeTrabajoSql(engine)
    c = cfg(evento_id)
    with uow() as repo:
        repo.crear(c, AHORA)
    platea, campo = c.sectores
    nuevo = replace(
        reprogramar(c, 5), estado=EstadoVenta.CANCELADO, sectores=(platea, replace(campo, nombre="Campo VIP"))
    )
    with uow() as repo:
        repo.actualizar(nuevo, AHORA)
    with LecturaSql(engine)() as repo:
        inv = repo.obtener(evento_id)
    assert inv.estado is EstadoVenta.CANCELADO and inv.inicia_en == nuevo.inicia_en
    assert [s.nombre for s in inv.sectores] == ["Platea", "Campo VIP"]
    assert len(inv.sectores[0].asientos) == 10


def test_descriptivos_se_guardan_actualizan_y_conservan(engine, evento_id):
    uow = UnidadDeTrabajoSql(engine)
    with uow() as repo:
        repo.crear(cfg(evento_id), AHORA)  # sin descriptivos informados: nulos
    with LecturaSql(engine)() as repo:
        assert repo.obtener(evento_id).descriptivos == DatosDescriptivos()

    informados = DatosDescriptivos("Teatro Argentino", "eventos/h.jpg", "eventos/t.webp")
    with uow() as repo:
        repo.actualizar(replace(cfg(evento_id), descriptivos=informados), AHORA)
    with LecturaSql(engine)() as repo:
        assert repo.obtener(evento_id).descriptivos == informados

    with uow() as repo:  # un catalog anterior no los informa: quedan los guardados
        repo.actualizar(cfg(evento_id, nombre="Otro"), AHORA)
    with LecturaSql(engine)() as repo:
        inv = repo.obtener(evento_id)
    assert (inv.nombre, inv.descriptivos) == ("Otro", informados)


def test_ids_de_otro_evento_es_configuracion_invalida(engine, evento_id):
    uow = UnidadDeTrabajoSql(engine)
    with uow() as repo:
        repo.crear(cfg(evento_id), AHORA)
    otro = next(_ids)
    try:
        robado = config(otro, sectores=(sector_general(int(evento_id) * 10 + 2),))
        with pytest.raises(ConfiguracionInvalida), uow() as repo:
            repo.crear(robado, AHORA)
        with LecturaSql(engine)() as repo:
            assert repo.obtener(otro) is None  # ROLLBACK completo, sin el evento a medias
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": otro})


def _retener_lock(engine, eid: int, tomado: threading.Event, soltar: threading.Event) -> None:
    with UnidadDeTrabajoSql(engine)() as repo:
        repo.bloquear_evento(eid)
        tomado.set()
        soltar.wait(10)


def test_mismo_evento_se_serializa_y_eventos_distintos_no(engine, evento_id):
    tomado, soltar = threading.Event(), threading.Event()
    hilo = threading.Thread(target=_retener_lock, args=(engine, evento_id, tomado, soltar))
    hilo.start()
    assert tomado.wait(10)
    try:
        # Otro evento: no espera.
        inicio = time.monotonic()
        with UnidadDeTrabajoSql(engine)() as repo:
            repo.bloquear_evento(evento_id + "-otro")
        assert time.monotonic() - inicio < 1

        # El mismo evento: espera hasta que el primero termina.
        resultado = {}

        def segundo():
            inicio = time.monotonic()
            with UnidadDeTrabajoSql(engine)() as repo:
                repo.bloquear_evento(evento_id)
            resultado["espera"] = time.monotonic() - inicio

        t2 = threading.Thread(target=segundo)
        t2.start()
        time.sleep(0.6)
        assert t2.is_alive()  # sigue esperando el lock
        soltar.set()
        t2.join(10)
        assert resultado["espera"] >= 0.5
    finally:
        soltar.set()
        hilo.join(10)


def test_lock_timeout_es_catalogo_no_disponible(engine, evento_id):
    tomado, soltar = threading.Event(), threading.Event()
    hilo = threading.Thread(target=_retener_lock, args=(engine, evento_id, tomado, soltar))
    hilo.start()
    assert tomado.wait(10)
    try:
        with pytest.raises(CatalogoNoDisponible), UnidadDeTrabajoSql(engine, lock_timeout_ms=200)() as repo:
            repo.bloquear_evento(evento_id)
    finally:
        soltar.set()
        hilo.join(10)


def test_suspender_solo_un_evento_habilitado(engine, evento_id):
    """etapa1-sales-eventos-catalog 3.2: HABILITADO → SUSPENDIDO; otro estado no cambia."""
    from sales.domain.valores import EstadoVenta

    uow = UnidadDeTrabajoSql(engine)
    with uow() as repo:
        repo.crear(cfg(evento_id), AHORA)
    with uow() as repo:
        assert evento_id in repo.eventos_habilitados()
        assert repo.suspender(evento_id, AHORA) is True
    with uow() as repo:
        assert evento_id not in repo.eventos_habilitados()
        assert repo.suspender(evento_id, AHORA) is False  # ya estaba SUSPENDIDO
        assert repo.obtener(evento_id).estado is EstadoVenta.SUSPENDIDO
        assert len(repo.obtener(evento_id).sectores) == 2  # no se borra nada


def test_suspension_espera_a_una_reserva_en_curso(engine, evento_id):
    """Una reserva toma el evento `FOR SHARE`: la suspensión espera a que termine."""
    uow = UnidadDeTrabajoSql(engine)
    with uow() as repo:
        repo.crear(cfg(evento_id), AHORA)
    with engine.connect() as reserva:
        reserva.begin()
        reserva.execute(text("SELECT 1 FROM estado_venta_evento WHERE evento_id = :e FOR SHARE"), {"e": evento_id})
        resultado = {}

        def suspender():
            with uow() as repo:
                resultado["ok"] = repo.suspender(evento_id, AHORA)
                resultado["fin"] = time.monotonic()

        hilo = threading.Thread(target=suspender)
        hilo.start()
        time.sleep(0.5)
        assert "ok" not in resultado  # bloqueada por la reserva
        liberada = time.monotonic()
        reserva.rollback()
    hilo.join(10)
    assert resultado["ok"] is True and resultado["fin"] >= liberada


def test_la_lectura_es_de_solo_lectura(engine, evento_id):
    from sqlalchemy.exc import InternalError, OperationalError, ProgrammingError

    with pytest.raises((InternalError, OperationalError, ProgrammingError)), LecturaSql(engine)() as repo:
        repo.crear(cfg(evento_id), AHORA)
