"""3.2 y 3.3 de etapa1-payments-core: repositorios SQL y relay del outbox."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import redis
from sqlalchemy import func, select

from payments.domain import eventos
from payments.domain.comision import PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.domain.ledger import cuenta_disponible, cuenta_retenido, transaccion_liberacion, transaccion_pago
from payments.domain.liquidacion import LineaLiquidacion, Liquidacion
from payments.domain.pago import EstadoExterno, EstadoIntento, IntentoDePago
from payments.domain.puertos import ClaveDuplicada, OrdenDuplicada, RegistroIdempotencia
from payments.domain.retencion import EstadoRetencion, RetencionDeEvento
from payments.infrastructure.models import OutboxRow, RetencionEventoRow, TransaccionRow
from payments.infrastructure.outbox import OutboxRelay
from payments.infrastructure.sql import SqlUnitOfWork

pytestmark = pytest.mark.integration

AHORA = datetime(2026, 11, 22, 12, tzinfo=UTC)
D = Decimal


def nuevo_intento(orden_id="orden-1", evento_id="7", monto="15000.00") -> IntentoDePago:
    return IntentoDePago.crear(
        orden_id=orden_id,
        cliente_id="c-1",
        owner_id="o-1",
        evento_id=evento_id,
        evento_nombre="Recital X",
        fin_evento=datetime(2026, 12, 1, 23, tzinfo=UTC),
        descripcion="2 entradas",
        monto=Dinero.de(monto),
        return_url="http://localhost:3003/ok",
        politica=PoliticaDeComision(D("10"), Dinero.cero()),
        ahora=AHORA,
        vence_en=None,
        vencimiento=timedelta(minutes=15),
    )


def count(engine, model) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(model)).scalar_one()


# --- Intentos ------------------------------------------------------------------------------------


def test_intento_con_cobros_se_guarda_y_se_lee(db):
    intento = nuevo_intento()
    cobro, _ = intento.iniciar_cobro("mercadopago", ahora=AHORA)
    intento.registrar_referencia(
        cobro.id, "fmp_1", "http://localhost:3004/fake-gw/mercadopago/pagar/fmp_1", ahora=AHORA
    )
    with SqlUnitOfWork(db) as uow:
        uow.intentos.agregar(intento)
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        leido = uow.intentos.por_id(intento.id, bloquear=True)
        assert uow.intentos.por_orden("orden-1").id == intento.id
        assert uow.intentos.por_cobro("mercadopago", "fmp_1").id == intento.id
    assert leido == intento
    assert leido.comision.comision == Dinero.de("1500.00") and leido.estado is EstadoIntento.EN_GATEWAY


def test_orden_duplicada(db):
    with SqlUnitOfWork(db) as uow:
        uow.intentos.agregar(nuevo_intento())
        with pytest.raises(OrdenDuplicada):
            uow.intentos.agregar(nuevo_intento())
        uow.commit()  # la transacción sigue usable después del error
    with SqlUnitOfWork(db) as uow:
        assert uow.intentos.por_orden("orden-1") is not None


def test_guardar_transicion_y_consultas_de_tareas(db):
    intento = nuevo_intento()
    cobro, _ = intento.iniciar_cobro("modo", ahora=AHORA)
    intento.registrar_referencia(cobro.id, "fmo_1", "u", ahora=AHORA)
    with SqlUnitOfWork(db) as uow:
        uow.intentos.agregar(intento)
        uow.intentos.agregar(nuevo_intento("orden-2"))
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert set(uow.intentos.ids_para_vencer(AHORA + timedelta(minutes=16), 10)) == {
            intento.id,
            uow.intentos.por_orden("orden-2").id,
        }
        [pendiente] = uow.intentos.cobros_sin_novedades(AHORA + timedelta(minutes=3), 10)
        assert (pendiente.cobro_id, pendiente.referencia) == (cobro.id, "fmo_1")

        i = uow.intentos.por_id(intento.id, bloquear=True)
        i.aplicar_estado_externo(cobro.id, EstadoExterno.APROBADO, ahora=AHORA)
        uow.intentos.guardar(i)
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        i = uow.intentos.por_id(intento.id)
        assert i.estado is EstadoIntento.APROBADO and i.gateway_aprobado == "modo"
        assert uow.intentos.cobros_sin_novedades(AHORA + timedelta(minutes=3), 10) == []


# --- Idempotencia --------------------------------------------------------------------------------


def test_idempotencia(db):
    registro = RegistroIdempotencia("h1", 201, {"intento_id": "i-1"})
    with SqlUnitOfWork(db) as uow:
        uow.idempotencia.guardar("k1", "crear_intento", registro)
        with pytest.raises(ClaveDuplicada):
            uow.idempotencia.guardar("k1", "crear_intento", registro)
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert uow.idempotencia.obtener("k1", "crear_intento") == registro
        assert uow.idempotencia.obtener("k1", "otra") is None


# --- Ledger --------------------------------------------------------------------------------------


def pago(intento_id="i-1", evento_id="7", en_disponible=False):
    return transaccion_pago(
        intento_id=intento_id,
        gateway="mercadopago",
        owner_id="o-1",
        evento_id=evento_id,
        monto=D("15000.00"),
        comision=D("1500.00"),
        neto=D("13500.00"),
        en_disponible=en_disponible,
        ahora=AHORA,
    )


def test_ledger_saldos_y_origen_unico(db):
    with SqlUnitOfWork(db) as uow:
        assert uow.ledger.registrar(pago()) is True
        assert uow.ledger.registrar(pago()) is False  # mismo origen: no se asienta dos veces
        assert uow.ledger.registrar(pago("i-2", evento_id="8"))
        uow.ledger.registrar(transaccion_liberacion(evento_id="8", owner_id="o-1", monto=D("13500.00"), ahora=AHORA))
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert uow.ledger.saldo(cuenta_retenido("o-1")) == D("13500.00")
        assert uow.ledger.saldo(cuenta_retenido("o-1"), evento_id="7") == D("13500.00")
        assert uow.ledger.saldo(cuenta_disponible("o-1")) == D("13500.00")
        assert uow.ledger.saldos_por_evento(cuenta_disponible("o-1")) == {"8": D("13500.00")}
        assert uow.ledger.saldos()["tiketear:comisiones"] == D("3000.00")
        assert uow.ledger.saldos()["caja:gateway:mercadopago"] == D("-30000.00")
        assert uow.ledger.owners_con_disponible() == ["o-1"]
    assert count(db, TransaccionRow) == 3


def test_dos_asientos_simultaneos_del_mismo_pago(db):
    barrera = threading.Barrier(4)

    def registrar(_):
        barrera.wait()
        with SqlUnitOfWork(db) as uow:
            ok = uow.ledger.registrar(pago())
            uow.commit()
            return ok

    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(registrar, range(4))) == [False, False, False, True]


# --- Retenciones y liquidaciones -----------------------------------------------------------------


def retencion(evento_id="7"):
    return RetencionDeEvento.crear(
        evento_id=evento_id,
        owner_id="o-1",
        evento_nombre="Recital X",
        fin_evento=datetime(2026, 12, 1, 23, tzinfo=UTC),
        dias=7,
        ahora=AHORA,
    )


def test_retencion_asegurar_es_unica_con_concurrencia(db):
    barrera = threading.Barrier(5)

    def asegurar(_):
        barrera.wait()
        with SqlUnitOfWork(db) as uow:
            _, creada = uow.retenciones.asegurar(retencion())
            uow.commit()
            return creada

    with ThreadPoolExecutor(5) as pool:
        assert sorted(pool.map(asegurar, range(5))) == [False] * 4 + [True]
    assert count(db, RetencionEventoRow) == 1


def test_retencion_guardar_listar_y_liberables(db):
    with SqlUnitOfWork(db) as uow:
        r, _ = uow.retenciones.asegurar(retencion())
        uow.retenciones.asegurar(retencion("8"))
        r.bloquear(ahora=AHORA)
        uow.retenciones.guardar(r)
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert uow.retenciones.por_evento("7").estado is EstadoRetencion.BLOQUEADA
        assert uow.retenciones.ids_liberables(datetime(2027, 1, 1, tzinfo=UTC), 10) == ["8"]
        assert [r.evento_id for r in uow.retenciones.listar(EstadoRetencion.RETENIDA)] == ["8"]


def test_liquidaciones(db):
    liq = Liquidacion("o-1", (LineaLiquidacion("7", D("100.00")), LineaLiquidacion("8", D("50.00"))), AHORA)
    with SqlUnitOfWork(db) as uow:
        uow.liquidaciones.bloquear_owner("o-1")
        uow.liquidaciones.agregar(liq)
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert uow.liquidaciones.listar("o-1") == [liq]
        assert uow.liquidaciones.listar("otro") == []
        assert uow.liquidaciones.total_liquidado("o-1") == D("150.00")


# --- 3.3: outbox -----------------------------------------------------------------------------------


def registrar_evento(db, intento_id="i-1"):
    evento = eventos.pago_vencido(intento_id=intento_id, orden_id="orden-1", ahora=AHORA)
    with SqlUnitOfWork(db) as uow:
        uow.outbox.registrar(evento)
        uow.commit()
    return evento


def test_relay_publica_en_el_stream(db, redis_client):
    evento = registrar_evento(db)

    assert OutboxRelay(db, redis_client).publicar_pendientes() == 1
    assert OutboxRelay(db, redis_client).publicar_pendientes() == 0

    [(_, campos)] = redis_client.xrange(eventos.STREAM_PAGO)
    assert campos["event_id"] == evento.event_id and campos["event_type"] == eventos.PAGO_VENCIDO
    assert campos["version"] == "1"
    assert json.loads(campos["data"]) == {"intento_id": "i-1", "orden_id": "orden-1"}


def test_relay_publica_con_tope(db, redis_client):
    from payments.infrastructure.outbox import MAXLEN_STREAM

    llamadas = []

    class Espia:
        def xadd(self, stream, campos, **kwargs):
            llamadas.append(kwargs)
            return redis_client.xadd(stream, campos, **kwargs)

    registrar_evento(db)
    assert OutboxRelay(db, Espia()).publicar_pendientes() == 1

    assert MAXLEN_STREAM == 10_000
    assert llamadas == [{"maxlen": MAXLEN_STREAM, "approximate": True}]


def test_redis_caido_publica_cuando_vuelve(db, redis_client):
    from payments.infrastructure.redis_client import crear_cliente_redis

    registrar_evento(db)
    with pytest.raises(redis.RedisError):
        OutboxRelay(db, crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2)).publicar_pendientes()
    with db.connect() as conn:
        assert (
            conn.execute(select(func.count()).select_from(OutboxRow).where(OutboxRow.published_at.is_(None))).scalar()
            == 1
        )

    assert OutboxRelay(db, redis_client).publicar_pendientes() == 1
    assert redis_client.xlen(eventos.STREAM_PAGO) == 1


def test_reenvio_conserva_el_event_id(db, redis_client):
    from sqlalchemy import update

    evento = registrar_evento(db)
    OutboxRelay(db, redis_client).publicar_pendientes()
    with db.begin() as conn:  # simula que el relay murió antes de marcarlo
        conn.execute(update(OutboxRow).values(published_at=None))
    OutboxRelay(db, redis_client).publicar_pendientes()

    ids = [campos["event_id"] for _, campos in redis_client.xrange(eventos.STREAM_PAGO)]
    assert ids == [evento.event_id, evento.event_id]
