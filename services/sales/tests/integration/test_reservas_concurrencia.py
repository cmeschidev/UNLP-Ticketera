"""Reservas concurrentes contra PostgreSQL y Redis reales (hilos): sin sobreventa ni duplicados."""

import itertools
import threading
import time
import uuid
from dataclasses import replace

import pytest
from conftest import borrar_evento, sembrar_evento
from sqlalchemy import text

from sales.application.inventario import SincronizarInventario
from sales.application.reservas import VencerReservas
from sales.container import Container
from sales.domain.errores import AsientosNoDisponibles, CupoInsuficiente, ErrorDeSales, EventoNoALaVenta
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado
from sales.domain.valores import EstadoVenta
from sales.infrastructure.locks_redis import LocksRedis
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.infrastructure.reservas_sql import UnidadDeTrabajoReservasSql
from sales.infrastructure.sql import UnidadDeTrabajoSql

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(90_000))  # ids de catalog: texto


@pytest.fixture
def nuevo_evento(engine):
    creados = []

    def crear(**kw):
        ev = sembrar_evento(engine, next(_ids), **kw)
        creados.append(ev["id"])
        return ev

    yield crear
    for eid in creados:
        borrar_evento(engine, eid)


def en_paralelo(n, funcion):
    """Corre `funcion(i)` en n hilos que arrancan juntos; devuelve el resultado o la excepción de cada uno."""
    barrera, resultados = threading.Barrier(n), [None] * n

    def correr(i):
        barrera.wait()
        try:
            resultados[i] = funcion(i)
        except Exception as exc:  # noqa: BLE001
            resultados[i] = exc

    hilos = [threading.Thread(target=correr, args=(i,)) for i in range(n)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=60)
    return resultados


def contar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def seat(ev, i):
    return ItemSolicitado(ev["platea"], asiento_evento_id=ev["asientos"][i])


def campo(ev, n):
    return ItemSolicitado(ev["campo"], cantidad=n)


def disponibles(engine, ev):
    return contar(
        engine,
        "SELECT capacidad - cantidad_reservada - cantidad_vendida FROM inventario_sector WHERE sector_evento_id = :s",
        s=ev["campo"],
    )


def nuevas(resultados):
    return [r for r in resultados if not isinstance(r, Exception) and r.nueva]


def test_mismo_asiento_en_simultaneo(container, engine, nuevo_evento):
    ev = nuevo_evento()
    resultados = en_paralelo(
        10,
        lambda i: container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 0)]),
    )
    assert len(nuevas(resultados)) == 1
    errores = [r for r in resultados if isinstance(r, Exception)]
    assert len(errores) == 9 and all(isinstance(e, AsientosNoDisponibles) for e in errores), errores
    ganadora = nuevas(resultados)[0].reserva
    assert (
        contar(engine, "SELECT reserva_id FROM inventario_asiento WHERE asiento_evento_id = :a", a=ev["asientos"][0])
        == ganadora.id
    )
    assert contar(engine, "SELECT count(*) FROM reserva WHERE evento_id = :e", e=ev["id"]) == 1


def test_ultimos_cupos_generales_en_simultaneo(container, engine, nuevo_evento):
    ev = nuevo_evento(campo=5)
    resultados = en_paralelo(
        10,
        lambda i: container.reservar().ejecutar(
            uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [campo(ev, 1)]
        ),
    )
    assert len(nuevas(resultados)) == 5
    errores = [r for r in resultados if isinstance(r, Exception)]
    assert len(errores) == 5 and all(isinstance(e, CupoInsuficiente) for e in errores), (
        errores
    )  # ningún 409 por la disputa
    assert disponibles(engine, ev) == 0


def test_cupo_suficiente_en_disputa(container, engine, nuevo_evento):
    ev = nuevo_evento(campo=100)
    resultados = en_paralelo(
        10,
        lambda i: container.reservar().ejecutar(
            uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [campo(ev, 2)]
        ),
    )
    assert len(nuevas(resultados)) == 10, [r for r in resultados if isinstance(r, Exception)]
    assert disponibles(engine, ev) == 80


def test_espera_del_lock_de_sector_agotada(container, engine, nuevo_evento, redis_url):
    """El lock del sector lo retiene otra solicitud más que la espera máxima: se sigue y decide la base."""
    ev = nuevo_evento(campo=100)
    r = crear_cliente_redis(redis_url)
    r.set(f"sales:lock:sector:{ev['campo']}", "otro", px=5000)
    c = Container(
        replace(container.settings, reserva_lock_espera_ms=100),
        container.auth_config,
        engine=engine,
        redis_client=container.redis,
        key_provider=container.key_provider,
    )
    try:
        res = c.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [campo(ev, 3)])
    finally:
        r.delete(f"sales:lock:sector:{ev['campo']}")
    assert res.nueva and disponibles(engine, ev) == 97


def test_mismo_asiento_con_redis_caido(container, engine, nuevo_evento):
    ev = nuevo_evento()
    caido = LocksRedis(crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2))
    c = Container(
        container.settings,
        container.auth_config,
        engine=engine,
        redis_client=container.redis,
        key_provider=container.key_provider,
        locks=caido,
    )
    resultados = en_paralelo(
        10, lambda i: c.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 0)])
    )
    assert len(nuevas(resultados)) == 1
    errores = [r for r in resultados if isinstance(r, Exception)]
    assert len(errores) == 9 and all(isinstance(e, AsientosNoDisponibles) for e in errores), errores


def test_reintentos_simultaneos_con_la_misma_clave(container, engine, nuevo_evento):
    ev = nuevo_evento()
    usuario, clave = uuid.uuid4(), ClaveIdempotencia(uuid.uuid4())
    resultados = en_paralelo(
        5, lambda i: container.reservar().ejecutar(usuario, clave, ev["id"], [seat(ev, 0), seat(ev, 1), campo(ev, 2)])
    )
    assert not [r for r in resultados if isinstance(r, Exception)], resultados
    assert sorted(r.nueva for r in resultados) == [False, False, False, False, True]
    assert len({r.reserva.id for r in resultados}) == 1
    assert contar(engine, "SELECT count(*) FROM reserva WHERE evento_id = :e", e=ev["id"]) == 1
    assert (
        contar(engine, "SELECT cantidad_reservada FROM inventario_sector WHERE sector_evento_id = :s", s=ev["platea"])
        == 2
    )
    assert disponibles(engine, ev) == 198


class CatalogoLento:
    def __init__(self, respuesta, demora):
        self.respuesta, self.demora = respuesta, demora

    def obtener_configuracion(self, evento_id):
        time.sleep(self.demora)
        return self.respuesta


def test_reserva_concurrente_con_una_cancelacion(container, engine, nuevo_evento):
    ev = nuevo_evento()
    cancelado = replace(ev["config"], estado=EstadoVenta.CANCELADO)

    def tarea(i):
        if i == 0:
            return SincronizarInventario(UnidadDeTrabajoSql(engine)).ejecutar(ev["id"], CatalogoLento(cancelado, 0.05))
        time.sleep(0.05)
        return container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, i)])

    resultados = en_paralelo(6, tarea)
    assert contar(engine, "SELECT estado FROM estado_venta_evento WHERE evento_id = :e", e=ev["id"]) == "CANCELADO"
    for r in resultados[1:]:
        assert isinstance(r, EventoNoALaVenta) or (not isinstance(r, Exception) and r.nueva), r
    # Después de la cancelación ninguna reserva nueva entra.
    with pytest.raises(EventoNoALaVenta):
        container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 9)])


# --- 5.4 inventario retenido hasta que corre la tarea -------------------------------------------


def test_asiento_y_cupo_de_una_reserva_vencida_siguen_apartados(container, engine, nuevo_evento):
    ev = nuevo_evento(campo=3)
    vieja = (
        container.reservar()
        .ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 0), campo(ev, 3)])
        .reserva
    )
    # La reserva vence (se fuerza con su vence_en en el pasado) y la tarea todavía no corrió.
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE reserva SET creado_en = creado_en - interval '11 minute',"
                " vence_en = vence_en - interval '11 minute' WHERE id = :r"
            ),
            {"r": vieja.id},
        )
    with pytest.raises(AsientosNoDisponibles):
        container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 0)])
    with pytest.raises(CupoInsuficiente):
        container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [campo(ev, 3)])

    assert VencerReservas(UnidadDeTrabajoReservasSql(engine)).ejecutar() >= 1
    assert container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 0)]).nueva
    assert container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [campo(ev, 3)]).nueva
    assert (
        contar(
            engine,
            "SELECT count(*) FROM outbox WHERE tipo = 'ReservaVencida' AND (datos->>'reserva_id')::bigint = :r",
            r=vieja.id,
        )
        == 1
    )


def test_intentos_registrados(container, engine, nuevo_evento):
    ev = nuevo_evento()
    usuario, clave = uuid.uuid4(), ClaveIdempotencia(uuid.uuid4())
    container.reservar().ejecutar(usuario, clave, ev["id"], [seat(ev, 0)])
    container.reservar().ejecutar(usuario, clave, ev["id"], [seat(ev, 0)])
    with pytest.raises(ErrorDeSales):
        container.reservar().ejecutar(uuid.uuid4(), ClaveIdempotencia(uuid.uuid4()), ev["id"], [seat(ev, 0)])
    with engine.connect() as conn:
        filas = (
            conn.execute(
                text("SELECT resultado FROM intento_reserva WHERE evento_id = :e ORDER BY id"), {"e": ev["id"]}
            )
            .scalars()
            .all()
        )
    assert filas == ["EXITO", "REPETIDA", "RECHAZADO"]


# --- comprador invitado (etapa2-sales-reserva-invitado) -------------------------------------------


def reservar_invitado(container, ev, items, *, token=None, clave=None):
    from sales.application.reservas import PedidoDeInvitado

    return container.reservar().ejecutar_invitado(
        PedidoDeInvitado(token, None), clave or ClaveIdempotencia(uuid.uuid4()), ev["id"], items
    )


def test_dos_invitados_por_el_mismo_asiento(container, engine, nuevo_evento):
    ev = nuevo_evento()
    resultados = en_paralelo(2, lambda i: reservar_invitado(container, ev, [seat(ev, 0)]))
    assert len(nuevas(resultados)) == 1
    (error,) = [r for r in resultados if isinstance(r, Exception)]
    assert isinstance(error, AsientosNoDisponibles), error
    assert contar(engine, "SELECT count(*) FROM reserva WHERE evento_id = :e", e=ev["id"]) == 1


def test_reintentos_simultaneos_de_un_invitado(container, engine, nuevo_evento):
    ev = nuevo_evento()
    token = reservar_invitado(container, ev, [seat(ev, 0)]).token_emitido
    clave = ClaveIdempotencia(uuid.uuid4())
    resultados = en_paralelo(5, lambda i: reservar_invitado(container, ev, [seat(ev, 1)], token=token, clave=clave))
    assert not [r for r in resultados if isinstance(r, Exception)], resultados
    assert len(nuevas(resultados)) == 1
    assert len({r.reserva.id for r in resultados}) == 1
    assert contar(engine, "SELECT count(*) FROM reserva WHERE clave_idempotencia = :k", k=clave.valor) == 1


def test_reservas_activas_simultaneas_de_un_token(container, engine, nuevo_evento):
    from sales.domain.errores import DemasiadasReservasActivas

    ev = nuevo_evento()
    primera = reservar_invitado(container, ev, [seat(ev, 0)])
    resultados = en_paralelo(
        3, lambda i: reservar_invitado(container, ev, [seat(ev, i + 1)], token=primera.token_emitido)
    )
    assert len(nuevas(resultados)) == 1
    errores = [r for r in resultados if isinstance(r, Exception)]
    assert len(errores) == 2 and all(isinstance(e, DemasiadasReservasActivas) for e in errores), errores
    assert (
        contar(
            engine,
            "SELECT count(*) FROM reserva WHERE invitado_id = :i",
            i=primera.reserva.invitado_id,
        )
        == 2
    )
