"""Repositorio SQL de reservas contra PostgreSQL real: locks, apartado, vencimiento, outbox e intentos."""

import itertools
import threading
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fabricas import config, sector_general, sector_numerado
from sqlalchemy import create_engine, text
from structlog.contextvars import bind_contextvars, unbind_contextvars

from sales.application.reservas import VencerReservas
from sales.domain.errores import AsientosNoDisponibles, CupoInsuficiente, ReservaOcupada
from sales.domain.invitados import Dueño, emitir_token
from sales.domain.puertos import IntentoDeReserva
from sales.domain.reservas import (
    ClaveIdempotencia,
    ItemSolicitado,
    Reserva,
    SolicitudDeReserva,
    ValidadorDeSolicitud,
    reserva_creada,
)
from sales.domain.valores import EstadoReserva, ResultadoIntento, VentanaDeVentas
from sales.infrastructure.reservas_sql import RegistroDeIntentosSql, UnidadDeTrabajoReservasSql
from sales.infrastructure.sql import UnidadDeTrabajoSql

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(80_000))  # ids de catalog: texto
USUARIO = uuid.UUID("66666666-6666-4666-8666-666666666666")


class Reloj:
    def __init__(self, ahora):
        self.valor = ahora

    def ahora(self):
        return self.valor


@pytest.fixture
def evento(engine):
    """Evento a la venta (ventana de ayer a dentro de 30 días) con "Platea" de 10 asientos y "Campo" de 5."""
    eid = next(_ids)
    ahora = datetime.now(UTC)
    cfg = config(eid, sectores=(sector_numerado(int(eid) * 10 + 1), sector_general(int(eid) * 10 + 2, capacidad=5)))
    cfg = replace(cfg, ventas=VentanaDeVentas(ahora - timedelta(days=1), cfg.ventas.hasta))
    with UnidadDeTrabajoSql(engine)() as repo:
        repo.crear(cfg, ahora)
    platea, campo = cfg.sectores
    yield {
        "id": eid,
        "platea": platea.sector_evento_id,
        "campo": campo.sector_evento_id,
        "asientos": [a.asiento_evento_id for a in platea.asientos],
    }
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM intento_reserva WHERE evento_id = :e"), {"e": eid})
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": eid})


def reservar(engine, evento, items, *, usuario=USUARIO, clave=None, ahora=None, ttl=timedelta(minutes=10), uow=None):
    """Lo que hace la transacción de ReservarEntradas, paso a paso con el repositorio."""
    ahora = ahora or datetime.now(UTC)
    clave = clave or ClaveIdempotencia(uuid.uuid4())
    solicitud = SolicitudDeReserva.desde_items(evento["id"], items)
    dueño = usuario if isinstance(usuario, Dueño) else Dueño.de_usuario(usuario)
    with (uow or UnidadDeTrabajoReservasSql(engine))() as repo:
        repo.bloquear_clave(dueño, clave.valor)
        inventario = repo.inventario_para_reservar(evento["id"])
        plan = ValidadorDeSolicitud(10).planificar(inventario, solicitud, ahora)
        repo.apartar(plan)
        reserva = repo.guardar_nueva(Reserva.nueva(plan, dueño, clave, solicitud.hash, ahora, ttl))
        repo.registrar_evento(reserva_creada(reserva, ahora))
    return reserva


def estado(engine, evento):
    with engine.connect() as conn:
        asientos = dict(
            conn.execute(
                text(
                    "SELECT a.asiento_evento_id, a.estado FROM inventario_asiento a JOIN inventario_sector s"
                    " ON s.id = a.inventario_sector_id WHERE s.evento_id = :e"
                ),
                {"e": evento["id"]},
            ).all()
        )
        sectores = dict(
            conn.execute(
                text("SELECT sector_evento_id, cantidad_reservada FROM inventario_sector WHERE evento_id = :e"),
                {"e": evento["id"]},
            ).all()
        )
        reservas = conn.execute(text("SELECT count(*) FROM reserva WHERE evento_id = :e"), {"e": evento["id"]}).scalar()
    return asientos, sectores, reservas


def seat(evento, i):
    return ItemSolicitado(evento["platea"], asiento_evento_id=evento["asientos"][i])


def campo(evento, n):
    return ItemSolicitado(evento["campo"], cantidad=n)


# --- 3.3 creación ------------------------------------------------------------------------------


def test_apartar_y_guardar(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), seat(evento, 1), campo(evento, 3)])
    asientos, sectores, reservas = estado(engine, evento)
    assert r.id is not None and reservas == 1
    assert asientos[evento["asientos"][0]] == asientos[evento["asientos"][1]] == "RESERVADO"
    assert asientos[evento["asientos"][2]] == "DISPONIBLE"
    assert sectores == {evento["platea"]: 2, evento["campo"]: 3}
    with engine.connect() as conn:
        fila = conn.execute(
            text("SELECT reserva_id, retencion_vence_en FROM inventario_asiento WHERE asiento_evento_id = :a"),
            {"a": evento["asientos"][0]},
        ).one()
    assert fila.reserva_id == r.id and fila.retencion_vence_en == r.vence_en


def test_buscar_por_clave_y_obtener(engine, evento):
    clave = ClaveIdempotencia(uuid.uuid4())
    r = reservar(engine, evento, [campo(evento, 2), seat(evento, 3)], clave=clave)
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        por_clave = repo.buscar_por_clave(Dueño.de_usuario(USUARIO), clave.valor)
        por_id = repo.obtener(r.id)
        assert repo.buscar_por_clave(Dueño.de_usuario(uuid.uuid4()), clave.valor) is None
        assert repo.obtener(999_999_999) is None
    assert por_clave == por_id
    assert por_id.estado is EstadoReserva.PENDIENTE
    assert [(i.asiento_evento_id, i.fila, i.numero, i.cantidad) for i in por_id.items] == [
        (evento["asientos"][3], "A", 4, 1),
        (None, None, None, 2),
    ]
    assert str(por_id.total) == "31000.00"


def test_asiento_ocupado_no_deja_cambios(engine, evento):
    reservar(engine, evento, [seat(evento, 1)])
    antes = estado(engine, evento)
    with pytest.raises(AsientosNoDisponibles) as e:
        reservar(engine, evento, [seat(evento, 0), seat(evento, 1), campo(evento, 3)], usuario=uuid.uuid4())
    assert e.value.asientos == [evento["asientos"][1]]
    assert estado(engine, evento) == antes


def test_cupo_insuficiente_no_deja_cambios(engine, evento):
    reservar(engine, evento, [campo(evento, 4)])
    antes = estado(engine, evento)
    with pytest.raises(CupoInsuficiente) as e:
        reservar(engine, evento, [seat(evento, 0), campo(evento, 2)], usuario=uuid.uuid4())
    assert e.value.sectores == [evento["campo"]]
    assert estado(engine, evento) == antes


def test_evento_inexistente(engine):
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        assert repo.inventario_para_reservar("999999999") is None


def test_lock_timeout_es_reserva_ocupada(engine, evento):
    """Otra transacción retiene el asiento: con `lock_timeout` corto, la espera termina en ReservaOcupada."""
    with engine.connect() as otra:
        otra.begin()
        otra.execute(
            text("SELECT 1 FROM inventario_asiento WHERE asiento_evento_id = :a FOR UPDATE"),
            {"a": evento["asientos"][0]},
        )
        with pytest.raises(ReservaOcupada):
            reservar(engine, evento, [seat(evento, 0)], uow=UnidadDeTrabajoReservasSql(engine, lock_timeout_ms=200))
        otra.rollback()
    assert estado(engine, evento)[2] == 0


def test_for_share_del_evento_frena_una_cancelacion(engine, evento):
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        repo.inventario_para_reservar(evento["id"])
        with engine.connect() as otra:
            otra.execute(text("SET lock_timeout = 200"))
            with pytest.raises(Exception, match="lock"):
                otra.execute(
                    text("UPDATE estado_venta_evento SET estado = 'CANCELADO' WHERE evento_id = :e"),
                    {"e": evento["id"]},
                )


def test_advisory_lock_por_clave(engine, evento):
    clave = uuid.uuid4()
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        repo.bloquear_clave(Dueño.de_usuario(USUARIO), clave)
        # Misma clave del mismo usuario: espera (y con lock_timeout corto, se rinde).
        with pytest.raises(ReservaOcupada), UnidadDeTrabajoReservasSql(engine, lock_timeout_ms=200)() as otro:
            otro.bloquear_clave(Dueño.de_usuario(USUARIO), clave)
        # Otra clave, otro usuario o un invitado con el mismo id y la misma clave: no esperan.
        with UnidadDeTrabajoReservasSql(engine, lock_timeout_ms=200)() as otro:
            otro.bloquear_clave(Dueño.de_usuario(USUARIO), uuid.uuid4())
            otro.bloquear_clave(Dueño.de_usuario(uuid.uuid4()), clave)
            otro.bloquear_clave(Dueño.de_invitado(USUARIO), clave)


# --- 3.4 vencimiento ---------------------------------------------------------------------------


def test_liberar_inventario(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), seat(evento, 1), campo(evento, 3)])
    asientos_antes, _, _ = estado(engine, evento)
    reloj = Reloj(r.vence_en)
    assert VencerReservas(UnidadDeTrabajoReservasSql(engine), reloj).ejecutar() == 1
    asientos, sectores, _ = estado(engine, evento)
    assert set(asientos.values()) == {"DISPONIBLE"} and asientos_antes != asientos
    assert sectores == {evento["platea"]: 0, evento["campo"]: 0}
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        assert repo.obtener(r.id).estado is EstadoReserva.VENCIDA
    with engine.connect() as conn:
        fila = conn.execute(
            text("SELECT reserva_id, retencion_vence_en FROM inventario_asiento WHERE asiento_evento_id = :a"),
            {"a": evento["asientos"][0]},
        ).one()
    assert tuple(fila) == (None, None)


def test_no_vence_una_reserva_vigente(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0)])
    vencer = VencerReservas(UnidadDeTrabajoReservasSql(engine), Reloj(r.vence_en - timedelta(seconds=1)))
    assert vencer.ejecutar() == 0
    assert vencer.vencer(r.id) == 0  # recheck bajo lock: sigue vigente
    assert estado(engine, evento)[0][evento["asientos"][0]] == "RESERVADO"


def test_ids_vencidas_salta_las_bloqueadas(engine, evento):
    r1 = reservar(engine, evento, [seat(evento, 0)])
    r2 = reservar(engine, evento, [seat(evento, 1)])
    ahora = r2.vence_en
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        repo.bloquear_reserva(r1.id)
        with UnidadDeTrabajoReservasSql(engine)() as otro:
            ids = otro.ids_vencidas(ahora, 100)
    assert r2.id in ids and r1.id not in ids


def test_dos_vencimientos_simultaneos_vencen_una_sola_vez(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), campo(evento, 3)])
    reloj = Reloj(r.vence_en)
    resultados, barrera = [], threading.Barrier(4)

    def correr():
        barrera.wait()
        resultados.append(VencerReservas(UnidadDeTrabajoReservasSql(engine), reloj).vencer(r.id))

    hilos = [threading.Thread(target=correr) for _ in range(4)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sorted(resultados) == [0, 0, 0, 1]
    assert estado(engine, evento)[1] == {evento["platea"]: 0, evento["campo"]: 0}
    with engine.connect() as conn:
        n = conn.execute(
            text("SELECT count(*) FROM outbox WHERE tipo = 'ReservaVencida' AND (datos->>'reserva_id')::bigint = :r"),
            {"r": r.id},
        ).scalar()
    assert n == 1


def test_reservas_de_usuario_filtra_ordena_y_pagina(engine, evento):
    otro = uuid.uuid4()
    primera = reservar(engine, evento, [seat(evento, 0)], usuario=USUARIO)
    segunda = reservar(engine, evento, [seat(evento, 1)], usuario=USUARIO)
    ajena = reservar(engine, evento, [seat(evento, 2)], usuario=otro)

    with UnidadDeTrabajoReservasSql(engine)() as repo:
        propias = repo.reservas_de_usuario(USUARIO, [EstadoReserva.PENDIENTE], 100)
        assert [r.id for r in propias] == [segunda.id, primera.id]
        assert [r.id for r in repo.reservas_de_usuario(otro, [EstadoReserva.PENDIENTE], 100)] == [ajena.id]
        assert [r.id for r in repo.reservas_de_usuario(USUARIO, [EstadoReserva.PENDIENTE], 1, 1)] == [primera.id]
        assert repo.reservas_de_usuario(USUARIO, [EstadoReserva.CONFIRMADA], 100) == []
        assert all(r.vence_en and r.items for r in propias)

    with engine.connect() as conn:
        vence = conn.execute(text("SELECT vence_en FROM reserva WHERE id = :r"), {"r": primera.id}).scalar_one()
    assert vence == primera.vence_en  # la consulta de carrito no reescribe el TTL


# --- 3.5 outbox e intentos ---------------------------------------------------------------------


def test_outbox_con_request_id(engine, evento):
    bind_contextvars(request_id="req-reservas-1")
    try:
        r = reservar(engine, evento, [seat(evento, 4)])
    finally:
        unbind_contextvars("request_id")
    with engine.connect() as conn:
        fila = conn.execute(
            text(
                "SELECT tipo, version, request_id, datos, publicado_en FROM outbox"
                " WHERE (datos->>'reserva_id')::bigint = :r"
            ),
            {"r": r.id},
        ).one()
    assert (fila.tipo, fila.version, fila.request_id, fila.publicado_en) == ("ReservaCreada", 1, "req-reservas-1", None)
    assert fila.datos["items"][0]["asiento_evento_id"] == evento["asientos"][4]


def test_intento_registrado_aunque_la_reserva_se_revierta(engine, evento):
    clave = uuid.uuid4()
    reservar(engine, evento, [seat(evento, 0)])
    with pytest.raises(AsientosNoDisponibles):
        reservar(engine, evento, [seat(evento, 0)], usuario=uuid.uuid4(), clave=ClaveIdempotencia(clave))
    RegistroDeIntentosSql(engine).registrar(
        IntentoDeReserva(
            clave=clave,
            evento_id=evento["id"],
            usuario_id=USUARIO,
            resultado=ResultadoIntento.RECHAZADO,
            duracion_ms=12,
            codigo_error="SEATS_NOT_AVAILABLE",
            detalle_error={"asientos_evento_id": [evento["asientos"][0]]},
        )
    )
    with engine.connect() as conn:
        fila = conn.execute(
            text(
                "SELECT resultado, codigo_error, detalle_error, duracion_ms, reserva_id FROM intento_reserva"
                " WHERE clave_idempotencia = :k"
            ),
            {"k": clave},
        ).one()
    assert tuple(fila) == (
        "RECHAZADO",
        "SEATS_NOT_AVAILABLE",
        {"asientos_evento_id": [evento["asientos"][0]]},
        12,
        None,
    )


def test_falla_del_registro_no_lanza():
    caida = create_engine("postgresql+psycopg://x:y@127.0.0.1:1/z", connect_args={"connect_timeout": 1})
    RegistroDeIntentosSql(caida).registrar(
        IntentoDeReserva(
            clave=uuid.uuid4(), evento_id=1, usuario_id=USUARIO, resultado=ResultadoIntento.EXITO, duracion_ms=1
        )
    )


# --- comprador invitado (etapa2-sales-reserva-invitado) -------------------------------------------


def nuevo_invitado(engine, ahora=None):
    emitido = emitir_token(ahora or datetime.now(UTC), timedelta(hours=24))
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        repo.guardar_token(emitido.fila)
    return emitido


def test_token_guardado_y_buscado_por_hash(engine):
    emitido = nuevo_invitado(engine)
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        assert repo.token_por_hash(emitido.fila.hash) == emitido.fila
        assert repo.token_por_hash("0" * 64) is None
    with engine.connect() as conn:
        guardados = conn.execute(text("SELECT hash_token FROM token_invitado WHERE id = :i"), {"i": emitido.fila.id})
        assert [h for (h,) in guardados] == [emitido.fila.hash]  # el token en claro no se guarda


def test_reserva_de_un_invitado_por_clave(engine, evento):
    invitado = Dueño.de_invitado(nuevo_invitado(engine).fila.id)
    clave = ClaveIdempotencia(uuid.uuid4())
    r = reservar(engine, evento, [seat(evento, 0)], usuario=invitado, clave=clave)
    assert (r.usuario_id, r.invitado_id) == (None, invitado.invitado_id)
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        assert repo.buscar_por_clave(invitado, clave.valor) == repo.obtener(r.id)
        assert repo.obtener(r.id).dueño == invitado
        # El mismo id como usuario no encuentra la reserva del invitado.
        assert repo.buscar_por_clave(Dueño.de_usuario(invitado.invitado_id), clave.valor) is None
    # Un usuario puede usar la misma clave.
    reservar(engine, evento, [seat(evento, 1)], clave=clave)


def test_advisory_lock_por_invitado(engine):
    invitado = uuid.uuid4()
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        repo.bloquear_invitado(invitado)
        with pytest.raises(ReservaOcupada), UnidadDeTrabajoReservasSql(engine, lock_timeout_ms=200)() as otro:
            otro.bloquear_invitado(invitado)
        with UnidadDeTrabajoReservasSql(engine, lock_timeout_ms=200)() as otro:
            otro.bloquear_invitado(uuid.uuid4())


def test_reservas_activas_de_un_invitado(engine, evento):
    ahora = datetime.now(UTC)
    invitado = Dueño.de_invitado(nuevo_invitado(engine).fila.id)
    vigente = reservar(engine, evento, [seat(evento, 0)], usuario=invitado)
    vencida = reservar(engine, evento, [seat(evento, 1)], usuario=invitado, ahora=ahora - timedelta(minutes=11))
    pagando = reservar(engine, evento, [seat(evento, 2)], usuario=invitado)
    confirmada = reservar(engine, evento, [seat(evento, 3)], usuario=invitado)
    reservar(engine, evento, [seat(evento, 4)])  # de un usuario: no cuenta
    with engine.begin() as conn:
        conn.execute(text("UPDATE reserva SET estado = 'PROCESANDO_PAGO' WHERE id = :r"), {"r": pagando.id})
        conn.execute(
            text("UPDATE reserva SET estado = 'CONFIRMADA', confirmada_en = now() WHERE id = :r"), {"r": confirmada.id}
        )
    with UnidadDeTrabajoReservasSql(engine)() as repo:
        assert repo.reservas_activas_de_invitado(invitado.invitado_id, ahora) == 2  # vigente y pagando
        assert repo.reservas_activas_de_invitado(uuid.uuid4(), ahora) == 0
    assert vigente.id and vencida.id


def test_intento_de_un_invitado_y_sin_dueno(engine, evento):
    invitado = nuevo_invitado(engine).fila.id
    registro = RegistroDeIntentosSql(engine)
    claves = uuid.uuid4(), uuid.uuid4()
    for clave, invitado_id in zip(claves, (invitado, None), strict=True):
        registro.registrar(
            IntentoDeReserva(
                clave=clave,
                evento_id=evento["id"],
                usuario_id=None,
                invitado_id=invitado_id,
                resultado=ResultadoIntento.RECHAZADO,
                duracion_ms=3,
                codigo_error="TOO_MANY_REQUESTS",
            )
        )
    with engine.connect() as conn:
        filas = dict(
            conn.execute(
                text(
                    "SELECT clave_idempotencia, invitado_id FROM intento_reserva WHERE clave_idempotencia IN (:a, :b)"
                ),
                {"a": claves[0], "b": claves[1]},
            ).all()
        )
    assert filas == {claves[0]: invitado, claves[1]: None}
