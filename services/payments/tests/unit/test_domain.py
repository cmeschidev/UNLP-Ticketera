"""Grupo 2 de etapa1-payments-core: dinero, comisión, intento, ledger, retención y liquidación."""

import ast
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

import payments.domain
from payments.domain import eventos
from payments.domain.comision import PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.domain.errores import DatoInvalido, TransaccionDesbalanceada, TransicionInvalida
from payments.domain.ledger import (
    COMISIONES,
    Asiento,
    Transaccion,
    cuenta_caja,
    cuenta_disponible,
    cuenta_retenido,
    transaccion_liberacion,
    transaccion_liquidacion,
    transaccion_pago,
)
from payments.domain.liquidacion import LineaLiquidacion, Liquidacion
from payments.domain.pago import EstadoCobro, EstadoExterno, EstadoIntento, IntentoDePago, Resultado
from payments.domain.retencion import EstadoRetencion, RetencionDeEvento

AHORA = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
D = Decimal
DIEZ = PoliticaDeComision(D("10"), Dinero.cero())


def intento(monto="15000.00", politica=DIEZ, **kw) -> IntentoDePago:
    datos = dict(
        orden_id="orden-123",
        cliente_id="c-42",
        owner_id="o-42",
        evento_id="7",
        evento_nombre="Recital X",
        fin_evento=datetime(2026, 12, 1, 23, tzinfo=UTC),
        descripcion="2 entradas",
        monto=Dinero.de(monto),
        return_url="http://localhost:3003/compra/orden-123",
        politica=politica,
        ahora=AHORA,
        vence_en=None,
        vencimiento=timedelta(minutes=15),
    )
    return IntentoDePago.crear(**(datos | kw))


# --- 2.1: dinero y comisión --------------------------------------------------------------------------


def test_dinero_exacto():
    assert Dinero.de("100.5").monto == D("100.50")
    assert Dinero.de("1.10") + Dinero.de("2.20") == Dinero.de("3.30")
    assert str(Dinero.de(15000)) == "15000.00"


@pytest.mark.parametrize("raw", ["1.005", "abc", "NaN", "Infinity"])
def test_dinero_invalido(raw):
    with pytest.raises(DatoInvalido):
        Dinero.de(raw)


def test_moneda_no_soportada():
    with pytest.raises(DatoInvalido) as exc:
        Dinero.de("10", "USD")
    assert exc.value.campo == "moneda"


def test_comision_del_10_por_ciento():
    c = DIEZ.aplicar(Dinero.de("15000.00"))

    assert c.comision == Dinero.de("1500.00") and c.neto == Dinero.de("13500.00")


def test_redondeo_hacia_arriba_desde_la_mitad():
    c = DIEZ.aplicar(Dinero.de("100.05"))

    assert c.comision == Dinero.de("10.01") and c.neto == Dinero.de("90.04")


def test_comision_con_fijo():
    c = PoliticaDeComision(D("10"), Dinero.de("50")).aplicar(Dinero.de("1000"))

    assert c.comision == Dinero.de("150.00") and c.neto == Dinero.de("850.00")


def test_comision_mayor_que_el_monto():
    with pytest.raises(DatoInvalido):
        PoliticaDeComision(D("0"), Dinero.de("500")).aplicar(Dinero.de("300"))


# --- 2.2: intento de pago ----------------------------------------------------------------------------


def test_intento_creado():
    i = intento()

    assert i.estado is EstadoIntento.PENDIENTE
    assert i.vence_en == AHORA + timedelta(minutes=15)
    assert i.comision.comision == Dinero.de("1500.00")


@pytest.mark.parametrize("monto", ["0", "-5"])
def test_monto_no_positivo(monto):
    with pytest.raises(DatoInvalido):
        intento(monto=monto)


def test_vence_en_en_el_pasado():
    with pytest.raises(DatoInvalido):
        intento(vence_en=AHORA - timedelta(minutes=1))


def test_intento_de_un_comprador_invitado():
    assert intento(cliente_id="invitado:orden-123").es_de_invitado
    assert not intento().es_de_invitado
    assert not intento(cliente_id="42").es_de_invitado


@pytest.mark.parametrize("cliente_id", ["invitado:", "invitado:   "])
def test_invitado_sin_orden(cliente_id):
    with pytest.raises(DatoInvalido) as exc:
        intento(cliente_id=cliente_id)
    assert exc.value.campo == "cliente_id"


def test_iniciar_cobro_y_doble_clic():
    i = intento()

    cobro, nuevo = i.iniciar_cobro("mercadopago", ahora=AHORA)
    mismo, nuevo2 = i.iniciar_cobro("mercadopago", ahora=AHORA)

    assert nuevo and not nuevo2 and mismo is cobro
    assert i.estado is EstadoIntento.EN_GATEWAY and len(i.cobros) == 1


def test_otro_gateway_reemplaza_el_cobro_abierto():
    i = intento()
    mp, _ = i.iniciar_cobro("mercadopago", ahora=AHORA)

    modo, nuevo = i.iniciar_cobro("modo", ahora=AHORA)

    assert nuevo and mp.estado is EstadoCobro.REEMPLAZADO and i.cobro_activo is modo


def test_aprobacion_publica_el_evento():
    i = intento()
    cobro, _ = i.iniciar_cobro("mercadopago", ahora=AHORA)

    resultado, evento = i.aplicar_estado_externo(cobro.id, EstadoExterno.APROBADO, ahora=AHORA)

    assert resultado is Resultado.APROBADO and i.estado is EstadoIntento.APROBADO
    assert i.gateway_aprobado == "mercadopago" and i.aprobado_en == AHORA
    assert evento.event_type == eventos.PAGO_APROBADO
    assert evento.data == {
        "intento_id": i.id,
        "orden_id": "orden-123",
        "monto": "15000.00",
        "moneda": "ARS",
        "gateway": "mercadopago",
        "aprobado_en": AHORA.isoformat(),
    }


def test_aprobacion_repetida_no_publica_otra_vez():
    i = intento()
    cobro, _ = i.iniciar_cobro("mercadopago", ahora=AHORA)
    i.aplicar_estado_externo(cobro.id, EstadoExterno.APROBADO, ahora=AHORA)

    assert i.aplicar_estado_externo(cobro.id, EstadoExterno.APROBADO, ahora=AHORA) == (Resultado.SIN_CAMBIOS, None)


@pytest.mark.parametrize(
    ("externo", "esperado"),
    [(EstadoExterno.RECHAZADO, EstadoCobro.RECHAZADO), (EstadoExterno.ABANDONADO, EstadoCobro.ABANDONADO)],
)
def test_rechazo_y_abandono_vuelven_a_pendiente(externo, esperado):
    i = intento()
    cobro, _ = i.iniciar_cobro("modo", ahora=AHORA)

    resultado, evento = i.aplicar_estado_externo(cobro.id, externo, ahora=AHORA)

    assert evento is None and cobro.estado is esperado
    assert i.estado is EstadoIntento.PENDIENTE
    assert resultado.value == esperado.value
    otro, nuevo = i.iniciar_cobro("mercadopago", ahora=AHORA)  # puede reintentar
    assert nuevo and i.estado is EstadoIntento.EN_GATEWAY


def test_pendiente_en_el_gateway():
    i = intento()
    cobro, _ = i.iniciar_cobro("modo", ahora=AHORA)

    assert i.aplicar_estado_externo(cobro.id, EstadoExterno.PENDIENTE, ahora=AHORA)[0] is Resultado.PENDIENTE
    assert cobro.estado is EstadoCobro.PENDIENTE and i.estado is EstadoIntento.EN_GATEWAY


def test_fallo_al_iniciar_vuelve_a_pendiente():
    i = intento()
    cobro, _ = i.iniciar_cobro("modo", ahora=AHORA)

    i.fallo_al_iniciar(cobro.id, ahora=AHORA)

    assert cobro.estado is EstadoCobro.FALLIDO and i.estado is EstadoIntento.PENDIENTE


def test_pendiente_vencido():
    i = intento()

    assert i.vencer(ahora=AHORA + timedelta(minutes=14), gracia=timedelta(minutes=30)) is None
    evento = i.vencer(ahora=AHORA + timedelta(minutes=16), gracia=timedelta(minutes=30))

    assert i.estado is EstadoIntento.VENCIDO
    assert evento.event_type == eventos.PAGO_VENCIDO and evento.data == {"intento_id": i.id, "orden_id": "orden-123"}


def test_en_gateway_pendiente_espera_la_gracia():
    i = intento()
    i.iniciar_cobro("modo", ahora=AHORA)
    gracia = timedelta(minutes=30)

    assert i.vencer(ahora=AHORA + timedelta(minutes=20), gracia=gracia) is None
    assert i.vencer(ahora=AHORA + timedelta(minutes=46), gracia=gracia) is not None
    assert i.estado is EstadoIntento.VENCIDO and i.cobros[0].estado is EstadoCobro.ABANDONADO


def test_aprobado_y_vencido_son_excluyentes():
    aprobado = intento()
    cobro, _ = aprobado.iniciar_cobro("mercadopago", ahora=AHORA)
    aprobado.aplicar_estado_externo(cobro.id, EstadoExterno.APROBADO, ahora=AHORA)
    assert aprobado.vencer(ahora=AHORA + timedelta(days=1), gracia=timedelta(0)) is None

    vencido = intento()
    cobro, _ = vencido.iniciar_cobro("mercadopago", ahora=AHORA)
    vencido.vencer(ahora=AHORA + timedelta(hours=1), gracia=timedelta(0))
    resultado, evento = vencido.aplicar_estado_externo(
        cobro.id, EstadoExterno.APROBADO, ahora=AHORA + timedelta(hours=2)
    )
    assert resultado is Resultado.APROBADO_FUERA_DE_TERMINO and evento is None
    assert vencido.estado is EstadoIntento.VENCIDO


def test_no_se_puede_pagar_un_intento_final():
    i = intento()
    i.vencer(ahora=AHORA + timedelta(hours=1), gracia=timedelta(0))

    with pytest.raises(TransicionInvalida):
        i.iniciar_cobro("modo", ahora=AHORA)


# --- 2.3: ledger -------------------------------------------------------------------------------------


def test_asientos_del_pago_de_15000():
    t = transaccion_pago(
        intento_id="i-1",
        gateway="mercadopago",
        owner_id="o-42",
        evento_id="7",
        monto=D("15000.00"),
        comision=D("1500.00"),
        neto=D("13500.00"),
        en_disponible=False,
        ahora=AHORA,
    )

    assert (t.origen_tipo, t.origen_id) == ("pago", "i-1")
    assert {(a.cuenta, a.debe, a.haber) for a in t.asientos} == {
        (cuenta_caja("mercadopago"), D("15000.00"), D("0.00")),
        (cuenta_retenido("o-42"), D("0.00"), D("13500.00")),
        (COMISIONES, D("0.00"), D("1500.00")),
    }
    assert all(a.evento_id == "7" for a in t.asientos)


def test_pago_en_disponible_si_ya_se_libero():
    t = transaccion_pago(
        intento_id="i-1",
        gateway="modo",
        owner_id="o-42",
        evento_id="7",
        monto=D("100.00"),
        comision=D("10.00"),
        neto=D("90.00"),
        en_disponible=True,
        ahora=AHORA,
    )

    assert cuenta_disponible("o-42") in {a.cuenta for a in t.asientos}


def test_transaccion_desbalanceada():
    with pytest.raises(TransaccionDesbalanceada):
        Transaccion("x", "1", "mal", (Asiento("a", debe=D("10.00")), Asiento("b", haber=D("9.99"))), AHORA)


@pytest.mark.parametrize(
    "asiento",
    [
        lambda: Asiento("a", debe=D("1.00"), haber=D("1.00")),
        lambda: Asiento("a"),
        lambda: Asiento("a", debe=D("-1.00")),
        lambda: Asiento("a", debe=D("1.001")),
    ],
)
def test_asiento_invalido(asiento):
    with pytest.raises(TransaccionDesbalanceada):
        asiento()


def test_correccion_por_transaccion_inversa():
    t = transaccion_liberacion(evento_id="7", owner_id="o-42", monto=D("100.00"), ahora=AHORA)

    inversa = t.inversa(motivo="error", ahora=AHORA)

    assert (inversa.origen_tipo, inversa.origen_id) == ("correccion", t.id)
    assert {(a.cuenta, a.debe, a.haber) for a in inversa.asientos} == {(a.cuenta, a.haber, a.debe) for a in t.asientos}


def test_liquidacion_por_evento():
    t = transaccion_liquidacion(
        liquidacion_id="l-1", owner_id="o-42", lineas=[("7", D("100.00")), ("8", D("50.00"))], ahora=AHORA
    )

    assert t.total == D("150.00") and len(t.asientos) == 4


# --- 2.4: retención y liquidación --------------------------------------------------------------------


def retencion() -> RetencionDeEvento:
    return RetencionDeEvento.crear(
        evento_id="7",
        owner_id="o-42",
        evento_nombre="Recital X",
        fin_evento=datetime(2026, 12, 1, 23, tzinfo=UTC),
        dias=7,
        ahora=AHORA,
    )


def test_libera_en_es_fin_mas_n_dias():
    assert retencion().libera_en == datetime(2026, 12, 8, 23, tzinfo=UTC)


def test_liberacion_unica():
    r = retencion()
    despues = datetime(2026, 12, 9, tzinfo=UTC)

    assert not r.liberable(AHORA) and r.liberable(despues)
    r.liberar(ahora=despues)
    assert r.estado is EstadoRetencion.LIBERADA
    with pytest.raises(TransicionInvalida):
        r.liberar(ahora=despues)


def test_bloqueada_no_se_libera():
    r = retencion()
    r.bloquear(ahora=AHORA)

    assert not r.liberable(datetime(2027, 1, 1, tzinfo=UTC))
    assert r.desbloquear(ahora=AHORA) and r.estado is EstadoRetencion.RETENIDA


def test_reprogramacion_recalcula_libera_en():
    r = retencion()

    r.cambiar_fin(datetime(2026, 12, 15, 23, tzinfo=UTC), dias=7, ahora=AHORA)

    assert r.libera_en == datetime(2026, 12, 22, 23, tzinfo=UTC) and r.version == 1


@pytest.mark.parametrize("operacion", ["bloquear", "desbloquear", "cambiar_fin", "forzar_liberacion"])
def test_retencion_liberada_no_se_modifica(operacion):
    r = retencion()
    r.liberar(ahora=datetime(2027, 1, 1, tzinfo=UTC))
    llamadas = {
        "bloquear": lambda: r.bloquear(ahora=AHORA),
        "desbloquear": lambda: r.desbloquear(ahora=AHORA),
        "cambiar_fin": lambda: r.cambiar_fin(AHORA, dias=7, ahora=AHORA),
        "forzar_liberacion": lambda: r.forzar_liberacion(ahora=AHORA),
    }

    with pytest.raises(TransicionInvalida):
        llamadas[operacion]()


def test_forzar_liberacion():
    r = retencion()
    r.forzar_liberacion(ahora=AHORA)

    assert r.liberable(AHORA)


def test_liquidacion():
    liq = Liquidacion("o-42", (LineaLiquidacion("7", D("100.00")), LineaLiquidacion("8", D("50.00"))), AHORA)

    assert liq.monto == D("150.00") and liq.estado == "pagada"
    with pytest.raises(DatoInvalido):
        Liquidacion("o-42", (), AHORA)


# --- 2.5: el dominio es Python puro ------------------------------------------------------------------

FORBIDDEN = {
    "reflex",
    "sqlmodel",
    "sqlalchemy",
    "fastapi",
    "starlette",
    "redis",
    "psycopg",
    "httpx",
    "pybreaker",
    "tenacity",
}


def test_el_dominio_no_importa_infraestructura():
    files = sorted(Path(payments.domain.__file__).parent.rglob("*.py"))
    assert len(files) >= 9
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {
            n.module.split(".")[0]
            for n in ast.walk(tree)
            if isinstance(n, ast.ImportFrom) and n.module and n.level == 0
        }
        assert not imported & FORBIDDEN, f.name
