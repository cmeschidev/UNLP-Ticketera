"""7.1 de etapa1-payments-core: dos ejecuciones simultáneas de la liberación y del vencimiento
procesan cada fila una sola vez."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from payments.application import casos as uc
from payments.domain.comision import PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.domain.ledger import transaccion_pago
from payments.domain.retencion import RetencionDeEvento
from payments.infrastructure.models import OutboxRow, TransaccionRow
from payments.infrastructure.sql import SqlUnitOfWork

pytestmark = pytest.mark.integration


class Reloj:
    def __init__(self, ahora):
        self.now = ahora

    def ahora(self):
        return self.now


def deps(db, ahora) -> uc.Dependencias:
    return uc.Dependencias(
        uow=lambda: SqlUnitOfWork(db),
        gateways=None,
        reloj=Reloj(ahora),
        politica=PoliticaDeComision(Decimal("10"), Dinero.cero()),
        return_url_origins=frozenset({"http://localhost:3003"}),
    )


def en_paralelo(fn, n=4):
    barrera = threading.Barrier(n)

    def correr(_):
        barrera.wait()
        return fn()

    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(correr, range(n)))


def count(db, model, *where):
    with db.connect() as conn:
        return conn.execute(select(func.count()).select_from(model).where(*where)).scalar_one()


def test_liberacion_simultanea_libera_una_vez(db):
    ahora = datetime(2026, 11, 22, 12, tzinfo=UTC)
    with SqlUnitOfWork(db) as uow:
        for evento_id in ("7", "8"):
            uow.retenciones.asegurar(
                RetencionDeEvento.crear(
                    evento_id=evento_id,
                    owner_id="o-1",
                    evento_nombre="E",
                    fin_evento=ahora - timedelta(days=10),
                    dias=7,
                    ahora=ahora,
                )
            )
            uow.ledger.registrar(
                transaccion_pago(
                    intento_id=f"i-{evento_id}",
                    gateway="modo",
                    owner_id="o-1",
                    evento_id=evento_id,
                    monto=Decimal("100.00"),
                    comision=Decimal("10.00"),
                    neto=Decimal("90.00"),
                    en_disponible=False,
                    ahora=ahora,
                )
            )
        uow.commit()

    resultados = en_paralelo(uc.LiberarFondos(deps(db, ahora)))

    assert sum(resultados) == 2
    assert count(db, TransaccionRow, TransaccionRow.origen_tipo == "liberacion") == 2


def test_vencimiento_simultaneo_vence_una_vez(db):
    ahora = datetime(2026, 11, 22, 12, tzinfo=UTC)
    d = deps(db, ahora)
    for i in range(3):
        uc.CrearIntentoDePago(d)(
            uc.DatosIntento(
                orden_id=f"orden-{i}",
                cliente_id="c",
                monto="100.00",
                moneda="ARS",
                evento_id="7",
                owner_id="o",
                evento_nombre="E",
                fin_evento=ahora + timedelta(days=5),
                descripcion="x",
                return_url="http://localhost:3003/x",
            ),
            f"k{i}",
        )
    d.reloj.now = ahora + timedelta(minutes=20)

    resultados = en_paralelo(uc.VencerIntentos(d))

    assert sum(resultados) == 3
    assert count(db, OutboxRow, OutboxRow.event_type == "payments.pago.vencido") == 3
