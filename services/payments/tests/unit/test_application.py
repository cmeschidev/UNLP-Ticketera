"""Grupo 5 de etapa1-payments-core: casos de uso sobre los fakes en memoria."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fakes import crear_entorno

from payments.application.casos import (
    AdministrarRetencion,
    ConciliarCobros,
    ConsultarIntento,
    ConsultarSaldoOwner,
    CrearIntentoDePago,
    DatosIntento,
    GenerarLiquidaciones,
    IniciarCobro,
    LiberarFondos,
    ProcesarNotificacionGateway,
    VencerIntentos,
    VerCheckout,
)
from payments.application.errores import (
    Conflicto,
    DatosInvalidos,
    MedioNoDisponible,
    NoEncontrado,
    NotificacionRechazada,
    SinPermiso,
)
from payments.domain import eventos
from payments.domain.ledger import COMISIONES, cuenta_caja, cuenta_disponible, cuenta_retenido
from payments.domain.pago import EstadoCobro, EstadoExterno, EstadoIntento
from payments.domain.retencion import EstadoRetencion

D = Decimal
FIN = datetime(2026, 12, 1, 23, tzinfo=UTC)
DATOS = DatosIntento(
    orden_id="orden-123",
    cliente_id="c-42",
    monto="15000.00",
    moneda="ARS",
    evento_id="7",
    owner_id="o-42",
    evento_nombre="Recital X",
    fin_evento=FIN,
    descripcion="2 entradas",
    return_url="http://localhost:3003/compra/orden-123",
)


def crear(env, datos=DATOS, clave="k1"):
    return CrearIntentoDePago(env.deps)(datos, clave)


def intento(env, intento_id):
    return env.store.intentos[intento_id]


def pagar(env, gateway="mercadopago", estado=EstadoExterno.APROBADO, datos=DATOS, clave="k1"):
    """Crea el intento, inicia el cobro, fija el estado en el gateway y procesa el webhook."""
    _, r = crear(env, datos, clave)
    IniciarCobro(env.deps)(r["intento_id"], gateway, datos.cliente_id)
    gw = env.deps.gateways.obtener(gateway)
    ref = intento(env, r["intento_id"]).cobro_activo.referencia
    gw.estados[ref] = estado
    ProcesarNotificacionGateway(env.deps)(gateway, {"firma": "ok"}, ref.encode())
    return r["intento_id"], ref


# --- 5.1: crear y consultar ---------------------------------------------------------------------------


def test_intento_creado():
    env = crear_entorno()

    codigo, r = crear(env)

    assert codigo == 201
    assert r["estado"] == "pendiente" and r["monto"] == "15000.00" and r["moneda"] == "ARS"
    assert r["checkout_url"] == f"http://localhost:3004/checkout/{r['intento_id']}"
    assert r["vence_en"] == (env.reloj.now + timedelta(minutes=15)).isoformat()
    assert intento(env, r["intento_id"]).comision.comision.monto == D("1500.00")
    assert env.store.bitacora[0][1] == "intento_creado"


@pytest.mark.parametrize(
    ("cambio", "campo"),
    [
        ({"monto": "0"}, "monto"),
        ({"monto": "-1"}, "monto"),
        ({"monto": "1.005"}, "monto"),
        ({"moneda": "USD"}, "moneda"),
    ],
)
def test_datos_invalidos(cambio, campo):
    env = crear_entorno()

    with pytest.raises(DatosInvalidos) as exc:
        crear(env, replace(DATOS, **cambio))
    assert campo in exc.value.errores and not env.store.intentos


def test_return_url_ajena():
    env = crear_entorno()

    with pytest.raises(DatosInvalidos) as exc:
        crear(env, replace(DATOS, return_url="https://evil.example/ok"))
    assert "return_url" in exc.value.errores


def test_comision_mayor_que_el_monto():
    env = crear_entorno(porcentaje="0", fija="500")

    with pytest.raises(DatosInvalidos):
        crear(env, replace(DATOS, monto="300.00"))


def test_misma_clave_mismo_cuerpo_devuelve_lo_mismo():
    env = crear_entorno()

    primero, segundo = crear(env), crear(env)

    assert primero == segundo and len(env.store.intentos) == 1


def test_misma_clave_otro_cuerpo():
    env = crear_entorno()
    crear(env)

    with pytest.raises(Conflicto):
        crear(env, replace(DATOS, monto="9000.00"))


def test_otra_clave_para_la_misma_orden():
    env = crear_entorno()
    crear(env)

    with pytest.raises(Conflicto):
        crear(env, clave="k2")


def test_consultar():
    env = crear_entorno()
    _, r = crear(env)

    assert ConsultarIntento(env.deps)(r["intento_id"]) == r
    with pytest.raises(NoEncontrado):
        ConsultarIntento(env.deps)("no-existe")


# --- 5.2: iniciar cobro --------------------------------------------------------------------------------


def test_iniciar_cobro():
    env = crear_entorno()
    _, r = crear(env)

    url = IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-42")

    i = intento(env, r["intento_id"])
    assert url == "http://gw/mercadopago-1" and i.estado is EstadoIntento.EN_GATEWAY
    assert i.cobro_activo.referencia == "mercadopago-1"
    assert env.mp.cobros == {i.cobros[0].id: "mercadopago-1"}  # la clave de idempotencia es el id del cobro


def test_doble_clic_mismo_cobro():
    env = crear_entorno()
    _, r = crear(env)

    urls = {IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-42") for _ in range(2)}

    assert len(urls) == 1 and len(intento(env, r["intento_id"]).cobros) == 1


def test_gateway_caido_deja_el_intento_pendiente():
    env = crear_entorno()
    env.mp.caido = True
    _, r = crear(env)

    with pytest.raises(MedioNoDisponible, match="probá otro"):
        IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-42")

    i = intento(env, r["intento_id"])
    assert i.estado is EstadoIntento.PENDIENTE and i.cobros[0].estado is EstadoCobro.FALLIDO
    IniciarCobro(env.deps)(r["intento_id"], "modo", "c-42")  # puede elegir otro


def test_circuito_abierto_no_intenta():
    env = crear_entorno()
    env.mp.abierto = True
    _, r = crear(env)

    with pytest.raises(MedioNoDisponible):
        IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-42")
    assert intento(env, r["intento_id"]).cobros == []


def test_otro_cliente_no_puede_pagar():
    env = crear_entorno()
    _, r = crear(env)

    with pytest.raises(SinPermiso):
        IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-77")
    with pytest.raises(SinPermiso):
        VerCheckout(env.deps)(r["intento_id"], "c-77")


def test_medio_desconocido():
    env = crear_entorno()
    _, r = crear(env)

    with pytest.raises(DatosInvalidos):
        IniciarCobro(env.deps)(r["intento_id"], "otro", "c-42")


# --- 5.3: transición de pago --------------------------------------------------------------------------


def test_aprobacion_asienta_retiene_y_publica():
    env = crear_entorno()

    intento_id, _ = pagar(env)

    i = intento(env, intento_id)
    assert i.estado is EstadoIntento.APROBADO and i.gateway_aprobado == "mercadopago"
    [t] = env.store.transacciones
    assert {(a.cuenta, a.debe, a.haber) for a in t.asientos} == {
        (cuenta_caja("mercadopago"), D("15000.00"), D("0.00")),
        (cuenta_retenido("o-42"), D("0.00"), D("13500.00")),
        (COMISIONES, D("0.00"), D("1500.00")),
    }
    r = env.store.retenciones["7"]
    assert r.estado is EstadoRetencion.RETENIDA and r.libera_en == FIN + timedelta(days=7)
    [evento] = env.store.outbox
    assert evento.event_type == eventos.PAGO_APROBADO and evento.data["orden_id"] == "orden-123"


def test_aprobacion_duplicada_no_asienta_otra_vez():
    env = crear_entorno()
    intento_id, ref = pagar(env)

    ProcesarNotificacionGateway(env.deps)("mercadopago", {"firma": "ok"}, ref.encode())

    assert len(env.store.transacciones) == 1 and len(env.store.outbox) == 1


def test_fecha_distinta_conserva_la_retencion():
    env = crear_entorno()
    pagar(env)

    pagar(env, datos=replace(DATOS, orden_id="orden-2", fin_evento=FIN + timedelta(days=4)), clave="k2")

    assert env.store.retenciones["7"].fin_evento == FIN
    assert any(tipo == "fin_evento_distinto" for _, tipo, _ in env.store.bitacora)
    assert env.store.intentos and len(env.store.transacciones) == 2


def test_pago_con_retencion_ya_liberada_va_a_disponible():
    env = crear_entorno()
    pagar(env)
    AdministrarRetencion(env.deps).forzar_liberacion("7")
    LiberarFondos(env.deps)()

    pagar(env, datos=replace(DATOS, orden_id="orden-2"), clave="k2")

    assert env.store.transacciones[-1].asientos[1].cuenta == cuenta_disponible("o-42")


# --- 5.4: webhooks -------------------------------------------------------------------------------------


def test_webhook_con_firma_invalida():
    env = crear_entorno()

    with pytest.raises(NotificacionRechazada):
        ProcesarNotificacionGateway(env.deps)("mercadopago", {"firma": "mal"}, b"x")
    assert env.store.notificaciones[0]["firma_valida"] is False


def test_webhook_que_contradice_al_gateway():
    env = crear_entorno()
    intento_id, ref = pagar(env, estado=EstadoExterno.RECHAZADO)

    assert intento(env, intento_id).estado is EstadoIntento.PENDIENTE and not env.store.outbox


def test_webhook_de_cobro_desconocido():
    env = crear_entorno()

    assert ProcesarNotificacionGateway(env.deps)("modo", {"firma": "ok"}, b"no-existe") == "desconocido"
    assert env.store.notificaciones[0]["intento_id"] is None


def test_webhook_con_gateway_sin_respuesta():
    env = crear_entorno()
    _, r = crear(env)
    IniciarCobro(env.deps)(r["intento_id"], "modo", "c-42")
    env.modo.caido = True

    with pytest.raises(MedioNoDisponible):
        ProcesarNotificacionGateway(env.deps)("modo", {"firma": "ok"}, b"modo-1")


def test_gateway_desconocido():
    env = crear_entorno()

    with pytest.raises(NoEncontrado):
        ProcesarNotificacionGateway(env.deps)("otro", {}, b"")


# --- 5.5: conciliación y vencimiento ----------------------------------------------------------------------


def test_conciliacion_resuelve_un_webhook_perdido():
    env = crear_entorno()
    _, r = crear(env)
    IniciarCobro(env.deps)(r["intento_id"], "modo", "c-42")
    env.modo.estados["modo-1"] = EstadoExterno.APROBADO
    env.reloj.avanzar(minutes=1)
    assert ConciliarCobros(env.deps)() == 0  # todavía no pasaron 2 minutos

    env.reloj.avanzar(minutes=2)
    assert ConciliarCobros(env.deps)() == 1

    assert intento(env, r["intento_id"]).estado is EstadoIntento.APROBADO
    assert [e.event_type for e in env.store.outbox] == [eventos.PAGO_APROBADO]
    assert any(tipo == "consulta_conciliacion" for _, tipo, _ in env.store.bitacora)


def test_intento_sin_pagar_vence():
    env = crear_entorno()
    _, r = crear(env)
    env.reloj.avanzar(minutes=16)

    assert VencerIntentos(env.deps)() == 1

    assert intento(env, r["intento_id"]).estado is EstadoIntento.VENCIDO
    assert [e.event_type for e in env.store.outbox] == [eventos.PAGO_VENCIDO]


def test_aprobado_justo_a_tiempo_no_vence():
    env = crear_entorno()
    _, r = crear(env)
    IniciarCobro(env.deps)(r["intento_id"], "modo", "c-42")
    env.modo.estados["modo-1"] = EstadoExterno.APROBADO
    env.reloj.avanzar(minutes=16)

    assert VencerIntentos(env.deps)() == 0

    assert intento(env, r["intento_id"]).estado is EstadoIntento.APROBADO
    assert [e.event_type for e in env.store.outbox] == [eventos.PAGO_APROBADO]


def test_pendiente_en_el_gateway_espera_30_minutos():
    env = crear_entorno()
    _, r = crear(env)
    IniciarCobro(env.deps)(r["intento_id"], "modo", "c-42")
    env.modo.estados["modo-1"] = EstadoExterno.PENDIENTE
    env.reloj.avanzar(minutes=20)
    assert VencerIntentos(env.deps)() == 0

    env.reloj.avanzar(minutes=30)
    assert VencerIntentos(env.deps)() == 1
    assert intento(env, r["intento_id"]).estado is EstadoIntento.VENCIDO


def test_rechazado_en_el_gateway_vence():
    env = crear_entorno()
    _, r = crear(env)
    IniciarCobro(env.deps)(r["intento_id"], "modo", "c-42")
    env.modo.estados["modo-1"] = EstadoExterno.RECHAZADO
    env.reloj.avanzar(minutes=16)

    assert VencerIntentos(env.deps)() == 1


# --- 5.6: liberación, retenciones, liquidaciones y saldo -----------------------------------------------------


def test_liberacion_de_una_retencion_vencida():
    env = crear_entorno()
    pagar(env)
    pagar(env, datos=replace(DATOS, orden_id="orden-2"), clave="k2")
    assert LiberarFondos(env.deps)() == 0

    env.reloj.now = FIN + timedelta(days=7, hours=1)
    assert LiberarFondos(env.deps)() == 1
    assert LiberarFondos(env.deps)() == 0  # una sola vez

    assert env.store.retenciones["7"].estado is EstadoRetencion.LIBERADA
    saldo = ConsultarSaldoOwner(env.deps)("o-42")
    assert saldo["retenido"] == "0.00" and saldo["disponible"] == "27000.00"


def test_bloqueada_no_se_libera():
    env = crear_entorno()
    pagar(env)
    vista = AdministrarRetencion(env.deps).bloquear("7")
    env.reloj.now = FIN + timedelta(days=30)

    assert vista["estado"] == "bloqueada" and vista["monto_retenido"] == "13500.00"
    assert LiberarFondos(env.deps)() == 0


def test_cambio_de_fecha_y_retencion_liberada():
    env = crear_entorno()
    pagar(env)

    vista = AdministrarRetencion(env.deps).cambiar_fin("7", datetime(2026, 12, 15, 23, tzinfo=UTC))
    assert vista["libera_en"] == datetime(2026, 12, 22, 23, tzinfo=UTC).isoformat()

    AdministrarRetencion(env.deps).forzar_liberacion("7")
    LiberarFondos(env.deps)()
    with pytest.raises(Conflicto):
        AdministrarRetencion(env.deps).bloquear("7")
    with pytest.raises(NoEncontrado):
        AdministrarRetencion(env.deps).bloquear("99")


def test_liquidaciones():
    env = crear_entorno()
    assert GenerarLiquidaciones(env.deps)("l0") == (200, [])
    pagar(env)
    pagar(env, datos=replace(DATOS, orden_id="orden-2"), clave="k2")
    AdministrarRetencion(env.deps).forzar_liberacion("7")
    LiberarFondos(env.deps)()

    codigo, [liq] = GenerarLiquidaciones(env.deps)("l1")

    assert codigo == 200 and liq["owner_id"] == "o-42" and liq["monto"] == "27000.00" and liq["estado"] == "pagada"
    assert GenerarLiquidaciones(env.deps)("l1") == (200, [liq])  # misma clave, misma respuesta
    assert GenerarLiquidaciones(env.deps)("l2") == (200, [])  # el saldo ya se liquidó
    saldo = ConsultarSaldoOwner(env.deps)("o-42")
    assert (saldo["disponible"], saldo["liquidado"]) == ("0.00", "27000.00")
    assert len(saldo["liquidaciones"]) == 1


def test_saldo_del_owner_con_detalle_por_evento():
    env = crear_entorno()
    pagar(env)

    saldo = ConsultarSaldoOwner(env.deps)("o-42")

    assert saldo["retenido"] == "13500.00" and saldo["disponible"] == "0.00" and saldo["liquidado"] == "0.00"
    [evento] = saldo["eventos"]
    assert evento["evento_id"] == "7" and evento["monto_retenido"] == "13500.00"
    assert evento["libera_en"] == (FIN + timedelta(days=7)).isoformat()
    assert ConsultarSaldoOwner(env.deps)("otro")["eventos"] == []


# --- etapa2-payments-checkout-invitado: comprador invitado ---------------------------------------------

INVITADO = replace(DATOS, cliente_id="invitado:orden-123")


def test_intento_de_invitado_lleva_el_token_y_el_de_usuario_no():
    env = crear_entorno()
    _, r = crear(env, INVITADO)
    _, r_usuario = crear(crear_entorno())

    assert r["checkout_url"] == f"http://localhost:3004/checkout/{r['intento_id']}?token=tok-{r['intento_id']}"
    assert "token" not in r_usuario["checkout_url"]


def test_la_respuesta_guardada_no_lleva_el_token():
    env = crear_entorno()
    _, r = crear(env, INVITADO)

    [registro] = env.store.idempotencia.values()
    assert "token" not in str(registro.respuesta) and "tok-" not in str(registro.respuesta)
    assert registro.respuesta["checkout_url"] == f"http://localhost:3004/checkout/{r['intento_id']}"


def test_reintento_y_consulta_del_invitado_dan_la_misma_url():
    env = crear_entorno()
    _, r = crear(env, INVITADO)
    codigo, repetido = crear(env, INVITADO)

    assert codigo == 201 and repetido == r
    assert ConsultarIntento(env.deps)(r["intento_id"])["checkout_url"] == r["checkout_url"]


def test_invitado_sin_orden():
    with pytest.raises(DatosInvalidos) as exc:
        crear(crear_entorno(), replace(DATOS, cliente_id="invitado:"))
    assert "cliente_id" in exc.value.errores


def test_sin_firma_no_se_crea_un_intento_de_invitado():
    env = crear_entorno()
    env.deps.firma = None
    with pytest.raises(RuntimeError):
        crear(env, INVITADO)
    assert not env.store.intentos


def test_invitado_ve_y_paga_con_su_token_sin_sesion():
    env = crear_entorno()
    _, r = crear(env, INVITADO)
    token = f"tok-{r['intento_id']}"

    visto, _ = VerCheckout(env.deps)(r["intento_id"], None, token=token)
    url = IniciarCobro(env.deps)(r["intento_id"], "mercadopago", None, token=token)

    assert visto.id == r["intento_id"] and url == "http://gw/mercadopago-1"
    [pedido] = env.mp.pedidos
    assert pedido.return_url == f"http://localhost:3004/checkout/{r['intento_id']}/resultado?token={token}"


def test_link_del_invitado_abierto_con_sesion():
    env = crear_entorno()
    _, r = crear(env, INVITADO)

    VerCheckout(env.deps)(r["intento_id"], "c-77", token=f"tok-{r['intento_id']}")
    IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-77", token=f"tok-{r['intento_id']}")


@pytest.mark.parametrize("token", [None, "", "tok-otro", "x"])
def test_invitado_sin_token_valido_es_no_encontrado(token):
    env = crear_entorno()
    _, r = crear(env, INVITADO)

    with pytest.raises(NoEncontrado):
        VerCheckout(env.deps)(r["intento_id"], "c-42", token=token)
    with pytest.raises(NoEncontrado):
        IniciarCobro(env.deps)(r["intento_id"], "mercadopago", "c-42", token=token)
    i = intento(env, r["intento_id"])
    assert i.cobros == [] and i.estado is EstadoIntento.PENDIENTE and env.mp.pedidos == []


def test_token_de_otro_intento():
    env = crear_entorno()
    _, a = crear(env, INVITADO, clave="ka")
    _, b = crear(env, replace(INVITADO, orden_id="orden-456", cliente_id="invitado:orden-456"), clave="kb")

    with pytest.raises(NoEncontrado):
        VerCheckout(env.deps)(a["intento_id"], None, token=f"tok-{b['intento_id']}")


def test_el_token_no_sirve_para_un_intento_de_usuario():
    env = crear_entorno()
    _, r = crear(env)

    with pytest.raises(SinPermiso):
        VerCheckout(env.deps)(r["intento_id"], None, token=f"tok-{r['intento_id']}")


def test_doble_clic_del_invitado():
    env = crear_entorno()
    _, r = crear(env, INVITADO)
    token = f"tok-{r['intento_id']}"

    urls = {IniciarCobro(env.deps)(r["intento_id"], "mercadopago", None, token=token) for _ in range(2)}

    assert len(urls) == 1 and len(intento(env, r["intento_id"]).cobros) == 1
