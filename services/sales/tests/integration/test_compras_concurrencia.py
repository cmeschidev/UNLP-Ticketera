"""Checkout y resultado del pago concurrentes contra PostgreSQL real (hilos), y su outbox (5.5 y 5.6)."""

import itertools
import threading
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from conftest import borrar_evento, sembrar_evento
from sqlalchemy import text
from test_reservas_concurrencia import en_paralelo

from sales.application.compras import AplicarResultadoDePago
from sales.application.reservas import VencerReservas
from sales.domain.compras import EstadoIntento, ResultadoDePago
from sales.domain.errores import ClaveIdempotenciaReutilizada, ReservaNoPagable
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(98_000))  # ids de catalog: texto
U1 = uuid.UUID("12121212-1212-4121-8121-121212121212")


class PagosFalsos:
    """Payments en memoria, idempotente por clave y seguro entre hilos (un intento por clave)."""

    def __init__(self, demora: float = 0.0):
        self.lock = threading.Lock()
        self.intentos: dict[uuid.UUID, ResultadoDePago] = {}
        self.llamadas: list[uuid.UUID] = []
        self.demora = demora

    def crear_intento(self, pedido, clave):
        time.sleep(self.demora)
        with self.lock:
            self.llamadas.append(clave)
            if clave not in self.intentos:
                iid = f"int-{uuid.uuid4().hex[:8]}"
                self.intentos[clave] = ResultadoDePago(
                    iid,
                    pedido.orden_id,
                    EstadoIntento.PENDIENTE,
                    Decimal(pedido.monto),
                    "ARS",
                    f"http://localhost:3004/checkout/{iid}",
                    pedido.vence_en,
                )
            return self.intentos[clave]

    def aprobar(self, intento_id):
        with self.lock:
            for k, i in self.intentos.items():
                if i.intento_id == intento_id:
                    self.intentos[k] = replace(i, estado=EstadoIntento.APROBADO, aprobado_en=datetime.now(UTC))

    def consultar_intento(self, intento_id):
        with self.lock:
            return next(i for i in self.intentos.values() if i.intento_id == intento_id)


@pytest.fixture
def evento(engine):
    ev = sembrar_evento(engine, next(_ids), campo=50)
    yield ev
    borrar_evento(engine, ev["id"])


def reservar(container, ev, *, asiento=0, campo=3, usuario=U1):
    items = [ItemSolicitado(ev["platea"], asiento_evento_id=ev["asientos"][asiento])]
    if campo:
        items.append(ItemSolicitado(ev["campo"], cantidad=campo))
    return container.reservar().ejecutar(usuario, ClaveIdempotencia(uuid.uuid4()), ev["id"], items).reserva


def contar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def outbox(engine, tipo, campo, valor):
    return contar(
        engine, f"SELECT count(*) FROM outbox WHERE tipo = :t AND (datos->>'{campo}')::bigint = :v", t=tipo, v=valor
    )


# --- 5.5 concurrencia ------------------------------------------------------------------------


def test_cinco_checkouts_simultaneos_de_la_misma_reserva(container, engine, evento):
    r = reservar(container, evento)
    pagos = PagosFalsos(demora=0.05)
    resultados = en_paralelo(
        5, lambda i: container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), pagos)
    )
    assert all(not isinstance(x, Exception) for x in resultados), resultados
    assert sum(x.nueva for x in resultados) == 1
    assert len({x.orden.id for x in resultados}) == 1
    assert len(pagos.intentos) == 1  # todas las llamadas usaron la clave de la orden
    assert {x.orden.checkout_url for x in resultados} == {next(iter(pagos.intentos.values())).checkout_url}
    assert contar(engine, "SELECT count(*) FROM orden WHERE reserva_id = :r", r=r.id) == 1


class RelojFijo:
    def __init__(self, valor):
        self.valor = valor

    def ahora(self):
        return self.valor


def test_checkout_y_vencimiento_simultaneos(container, engine, evento):
    """El checkout ve la reserva vigente y la tarea la ve vencida: los dos quieren actuar y el lock de
    la reserva decide. Termina con orden (ganó el checkout) o vencida sin orden, nunca las dos."""
    from sales.application.compras import IniciarCheckout

    for intento in range(4):
        r = reservar(container, evento, asiento=intento, campo=2)
        checkout = IniciarCheckout(
            container.uow_compras,
            sales_ui_url="http://localhost:3003",
            reloj=RelojFijo(r.vence_en - timedelta(seconds=1)),
        )
        vencer = VencerReservas(container.uow_reservas, RelojFijo(r.vence_en + timedelta(seconds=1)))

        def correr(i, checkout=checkout, r=r, vencer=vencer):
            if i == 0:
                return checkout.ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), PagosFalsos())
            return vencer.ejecutar()

        resultados = en_paralelo(2, correr)
        estado = contar(engine, "SELECT estado FROM reserva WHERE id = :r", r=r.id)
        ordenes = contar(engine, "SELECT count(*) FROM orden WHERE reserva_id = :r", r=r.id)
        assert (estado, ordenes) in {("PROCESANDO_PAGO", 1), ("VENCIDA", 0)}, resultados
        if estado == "VENCIDA":
            assert isinstance(resultados[0], ReservaNoPagable)
            assert outbox(engine, "ReservaVencida", "reserva_id", r.id) == 1
        else:
            assert outbox(engine, "ReservaVencida", "reserva_id", r.id) == 0


def test_misma_clave_en_dos_reservas_a_la_vez(container, engine, evento):
    r1, r2 = reservar(container, evento, asiento=0, campo=0), reservar(container, evento, asiento=1, campo=0)
    k = ClaveIdempotencia(uuid.uuid4())
    pagos = PagosFalsos()
    resultados = en_paralelo(2, lambda i: container.iniciar_checkout().ejecutar(U1, (r1, r2)[i].id, k, pagos))
    exitos = [x for x in resultados if not isinstance(x, Exception)]
    assert len(exitos) == 1 and exitos[0].nueva
    assert sum(isinstance(x, ClaveIdempotenciaReutilizada) for x in resultados) == 1
    perdedora = r2 if exitos[0].orden.reserva_id == r1.id else r1
    assert contar(engine, "SELECT estado FROM reserva WHERE id = :r", r=perdedora.id) == "PENDIENTE"


def test_aprobado_aplicado_desde_dos_hilos(container, engine, evento):
    r = reservar(container, evento, campo=2)
    pagos = PagosFalsos()
    orden = container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), pagos).orden
    pagos.aprobar(orden.intento_pago_id)
    resultado = pagos.consultar_intento(orden.intento_pago_id)
    aplicar = AplicarResultadoDePago(container.uow_compras)
    resultados = en_paralelo(2, lambda i: aplicar.ejecutar(orden, resultado))
    assert sorted(resultados) == ["pagada", "sin_cambios"]
    assert contar(engine, "SELECT count(*) FROM ticket WHERE orden_id = :o", o=orden.id) == 3
    assert contar(engine, "SELECT estado FROM orden WHERE id = :o", o=orden.id) == "PAGADA"
    assert outbox(engine, "CompraConfirmada", "orden_id", orden.id) == 1


# --- 5.6 outbox ------------------------------------------------------------------------------


def test_outbox_de_la_compra(container, engine, evento):
    pagos = PagosFalsos()
    r = reservar(container, evento, asiento=0)
    orden = container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), pagos).orden
    container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), pagos)
    assert outbox(engine, "OrdenCreada", "orden_id", orden.id) == 1

    pagos.aprobar(orden.intento_pago_id)
    aplicar = AplicarResultadoDePago(container.uow_compras)
    aplicar.ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id))
    aplicar.ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id))
    assert outbox(engine, "CompraConfirmada", "orden_id", orden.id) == 1
    with engine.connect() as conn:
        datos, publicado = conn.execute(
            text(
                "SELECT datos, publicado_en FROM outbox WHERE tipo = 'CompraConfirmada' AND (datos->>'orden_id')::bigint = :o"
            ),
            {"o": orden.id},
        ).one()
        codigos = {
            str(c)
            for c in conn.execute(
                text("SELECT codigo_ticket FROM ticket WHERE orden_id = :o"), {"o": orden.id}
            ).scalars()
        }
    assert publicado is None and set(datos["codigos_ticket"]) == codigos and len(codigos) == 4

    r2 = reservar(container, evento, asiento=1, campo=0)
    orden2 = container.iniciar_checkout().ejecutar(U1, r2.id, ClaveIdempotencia(uuid.uuid4()), pagos).orden
    vencido = replace(pagos.consultar_intento(orden2.intento_pago_id), estado=EstadoIntento.VENCIDO)
    aplicar.ejecutar(orden2, vencido)
    aplicar.ejecutar(orden2, vencido)
    assert outbox(engine, "ReservaVencida", "reserva_id", r2.id) == 1
    assert contar(engine, "SELECT count(*) FROM outbox WHERE publicado_en IS NOT NULL") == 0
    assert (
        contar(engine, "SELECT estado FROM inventario_asiento WHERE asiento_evento_id = :a", a=evento["asientos"][1])
        == "DISPONIBLE"
    )


def test_reserva_en_pago_no_la_vence_la_tarea(container, engine, evento):
    r = reservar(container, evento, asiento=0, campo=0)
    container.iniciar_checkout().ejecutar(U1, r.id, ClaveIdempotencia(uuid.uuid4()), PagosFalsos())
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE reserva SET vence_en = creado_en + interval '1 millisecond' WHERE id = :r"), {"r": r.id}
        )
    VencerReservas(container.uow_reservas).ejecutar()
    assert contar(engine, "SELECT estado FROM reserva WHERE id = :r", r=r.id) == "PROCESANDO_PAGO"
    assert (
        contar(engine, "SELECT estado FROM inventario_asiento WHERE asiento_evento_id = :a", a=evento["asientos"][0])
        == "RESERVADO"
    )
    assert contar(engine, "SELECT vence_en < now() FROM reserva WHERE id = :r", r=r.id) is True
