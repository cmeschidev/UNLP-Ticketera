"""Dominio de compras: transiciones de la reserva, orden, intento, tickets y eventos."""

import uuid
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fabricas import AHORA, OWNER

from sales.domain.compras import (
    DatosDeEvento,
    EmisorDeTickets,
    EstadoIntento,
    EstadoOrden,
    EstadoTicket,
    Orden,
    PedidoDeIntento,
    SolicitudDeCheckout,
    compra_confirmada,
    descripcion_de_items,
    orden_creada,
)
from sales.domain.errores import (
    OrdenNoEncontrada,
    PagosNoDisponible,
    PagosRechazo,
    ReservaNoPagable,
    TicketNoEncontrado,
    TokenRechazado,
    TransicionInvalida,
)
from sales.domain.reservas import ClaveIdempotencia, ItemReserva, Reserva
from sales.domain.valores import EstadoReserva, EstadoVenta, Precio, TipoSector

USUARIO = uuid.UUID("22222222-2222-4222-8222-222222222222")
K2 = ClaveIdempotencia(uuid.UUID("44444444-4444-4444-8444-444444444444"))


def reserva(
    estado=EstadoReserva.PENDIENTE, *, reserva_id=500, generales=3, asientos=((11000, "A", 1),), precio_campo="8000.00"
) -> Reserva:
    items = [
        ItemReserva(11, "Platea", TipoSector.NUMERADO, 1, Precio.de("15000.00"), a, f, n, id=i + 1)
        for i, (a, f, n) in enumerate(asientos)
    ]
    if generales:
        items.append(
            ItemReserva(12, "Campo", TipoSector.GENERAL, generales, Precio.de(precio_campo), id=len(items) + 1)
        )
    return Reserva(
        reserva_id, 101, USUARIO, estado, AHORA, AHORA + timedelta(minutes=10), uuid.uuid4(), "h" * 64, tuple(items)
    )


def orden(r: Reserva | None = None, orden_id=900) -> Orden:
    r = r or reserva()
    return replace(Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA), id=orden_id)


# --- 2.1 value objects y errores -------------------------------------------------------------


def test_hash_de_checkout_depende_solo_de_la_reserva():
    otra = ClaveIdempotencia(uuid.uuid4())
    assert SolicitudDeCheckout(500, K2).hash == SolicitudDeCheckout(500, otra).hash
    assert SolicitudDeCheckout(500, K2).hash != SolicitudDeCheckout(501, K2).hash
    assert len(SolicitudDeCheckout(500, K2).hash) == 64


def test_estados_del_intento():
    assert EstadoIntento("aprobado").final and EstadoIntento("vencido").final
    assert not EstadoIntento("pendiente").final and not EstadoIntento("en_gateway").final
    assert [e.value for e in EstadoOrden] == ["PENDIENTE", "PAGADA", "VENCIDA", "CANCELADA"]
    assert [e.value for e in EstadoTicket] == ["VALIDO", "CANCELADO", "DEVUELTO"]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ReservaNoPagable, "RESERVATION_NOT_PAYABLE"),
        (OrdenNoEncontrada, "ORDER_NOT_FOUND"),
        (PagosNoDisponible, "PAYMENTS_UNAVAILABLE"),
        (PagosRechazo, "PAYMENTS_REJECTED"),
        (TokenRechazado, "PAYMENTS_REJECTED"),
        (TicketNoEncontrado, "TICKET_NOT_FOUND"),
    ],
)
def test_codigos_de_error(error, code):
    assert error.code == code


# --- 2.2 transiciones de la reserva ---------------------------------------------------------


def test_iniciar_pago_de_una_reserva_vigente():
    r = reserva().iniciar_pago(AHORA + timedelta(minutes=9))
    assert r.estado is EstadoReserva.PROCESANDO_PAGO


@pytest.mark.parametrize("estado", [EstadoReserva.PROCESANDO_PAGO, EstadoReserva.CONFIRMADA, EstadoReserva.VENCIDA])
def test_iniciar_pago_solo_desde_pendiente(estado):
    with pytest.raises(ReservaNoPagable):
        reserva(estado).iniciar_pago(AHORA)


def test_iniciar_pago_en_vence_en_exacto():
    with pytest.raises(ReservaNoPagable):
        reserva().iniciar_pago(AHORA + timedelta(minutes=10))


def test_confirmar_y_vencer_pago():
    en_pago = reserva().iniciar_pago(AHORA)
    confirmada = en_pago.confirmar(AHORA + timedelta(minutes=1))
    assert confirmada.estado is EstadoReserva.CONFIRMADA
    assert confirmada.confirmada_en == AHORA + timedelta(minutes=1)
    assert en_pago.vencer_pago().estado is EstadoReserva.VENCIDA
    with pytest.raises(TransicionInvalida):
        reserva().confirmar(AHORA)
    with pytest.raises(TransicionInvalida):
        reserva().vencer_pago()
    with pytest.raises(TransicionInvalida):
        confirmada.vencer_pago()


def test_una_reserva_en_pago_no_vence_por_tiempo():
    en_pago = reserva().iniciar_pago(AHORA)
    despues = AHORA + timedelta(hours=1)
    assert not en_pago.vencida(despues)
    assert en_pago.estado_efectivo(despues) is EstadoReserva.PROCESANDO_PAGO
    with pytest.raises(TransicionInvalida):
        en_pago.vencer(despues)


# --- 2.3 orden y descripción -----------------------------------------------------------------


def test_orden_para_una_reserva():
    o = Orden.para(reserva(), SolicitudDeCheckout(500, K2), AHORA)
    assert o.estado is EstadoOrden.PENDIENTE
    assert str(o.monto_total) == "39000.00"
    assert (o.moneda, o.clave, o.reserva_id, o.evento_id) == ("ARS", K2.valor, 500, 101)
    assert o.intento_pago_id is None and o.checkout_url is None


def test_orden_de_una_reserva_sin_importe():
    with pytest.raises(ReservaNoPagable):
        Orden.para(reserva(generales=2, asientos=(), precio_campo="0.00"), SolicitudDeCheckout(500, K2), AHORA)


def test_orden_de_otra_reserva():
    with pytest.raises(TransicionInvalida):
        Orden.para(reserva(), SolicitudDeCheckout(501, K2), AHORA)


def test_transiciones_de_la_orden():
    o = orden()
    pagada = o.pagar(AHORA + timedelta(minutes=2))
    assert (pagada.estado, pagada.pagada_en) == (EstadoOrden.PAGADA, AHORA + timedelta(minutes=2))
    assert o.vencer().estado is EstadoOrden.VENCIDA
    for final in (pagada, o.vencer()):
        with pytest.raises(TransicionInvalida):
            final.pagar(AHORA)
        with pytest.raises(TransicionInvalida):
            final.vencer()


def test_vincular_intento_no_pisa_uno_existente():
    o = orden().vincular_intento("int-1", "http://localhost:3004/checkout/int-1")
    assert (o.intento_pago_id, o.checkout_url) == ("int-1", "http://localhost:3004/checkout/int-1")
    assert o.vincular_intento("int-1", "otra") is o
    with pytest.raises(TransicionInvalida):
        o.vincular_intento("int-2", "http://localhost:3004/checkout/int-2")


def test_descripcion_de_items():
    assert descripcion_de_items(reserva()) == "1 Platea, 3 Campo"
    dos = reserva(asientos=((11000, "A", 1), (11001, "A", 2)))
    assert descripcion_de_items(dos) == "2 Platea, 3 Campo"
    largo = replace(reserva(), items=tuple(replace(i, sector_nombre="X" * 400) for i in reserva().items))
    assert len(descripcion_de_items(largo)) == 300


def test_pedido_de_intento():
    r = reserva()
    evento = DatosDeEvento(
        101, "Recital X", OWNER, EstadoVenta.HABILITADO, AHORA + timedelta(days=30), AHORA + timedelta(days=30, hours=3)
    )
    p = PedidoDeIntento.para(orden(r), r, evento, "http://localhost:3003/")
    assert p.orden_id == "900" and p.cliente_id == str(USUARIO)
    assert (p.monto, p.moneda, p.evento_id, p.owner_id) == ("39000.00", "ARS", "101", str(OWNER))
    assert p.evento_nombre == "Recital X" and p.fin_evento == evento.finaliza_en
    assert p.descripcion == "1 Platea, 3 Campo"
    assert p.return_url == "http://localhost:3003/compra/900"
    assert p.vence_en == r.vence_en


# --- 2.4 tickets y eventos -------------------------------------------------------------------


def test_un_ticket_por_entrada():
    r = reserva(asientos=((11000, "A", 1), (11001, "A", 2)))
    tickets = EmisorDeTickets().emitir(r, orden(r), AHORA)
    assert len(tickets) == 5
    numerados = [t for t in tickets if t.asiento_evento_id is not None]
    generales = [t for t in tickets if t.asiento_evento_id is None]
    assert sorted(t.asiento_evento_id for t in numerados) == [11000, 11001]
    assert {str(t.precio_pagado) for t in numerados} == {"15000.00"}
    assert len(generales) == 3 and {str(t.precio_pagado) for t in generales} == {"8000.00"}
    assert {t.item_reserva_id for t in generales} == {3}
    assert all(t.estado is EstadoTicket.VALIDO and t.usuario_id == USUARIO and t.orden_id == 900 for t in tickets)


def test_codigos_uuid4_distintos():
    tickets = EmisorDeTickets().emitir(reserva(), orden(), AHORA)
    codigos = {t.codigo for t in tickets}
    assert len(codigos) == 4
    assert all(c.version == 4 for c in codigos)


def test_emitir_exige_orden_de_la_reserva_e_items_guardados():
    with pytest.raises(TransicionInvalida):
        EmisorDeTickets().emitir(reserva(reserva_id=501), orden(), AHORA)
    sin_ids = replace(reserva(), items=tuple(replace(i, id=None) for i in reserva().items))
    with pytest.raises(TransicionInvalida):
        EmisorDeTickets().emitir(sin_ids, orden(), AHORA)


def test_eventos_de_la_compra():
    o = orden()
    creada = orden_creada(o, AHORA)
    assert creada.tipo == "OrdenCreada" and creada.version == 1
    assert creada.datos == {
        "orden_id": 900,
        "reserva_id": 500,
        "evento_id": 101,
        "usuario_id": str(USUARIO),
        "invitado": False,
        "monto_total": "39000.00",
        "moneda": "ARS",
    }
    tickets = EmisorDeTickets().emitir(reserva(), o, AHORA)
    confirmada = compra_confirmada(o, tickets, AHORA)
    assert confirmada.tipo == "CompraConfirmada"
    assert confirmada.datos["codigos_ticket"] == [str(t.codigo) for t in tickets]
    assert {"orden_id", "reserva_id", "usuario_id", "invitado", "evento_id", "monto_total", "codigos_ticket"} == set(
        confirmada.datos
    )
    texto = str(confirmada.datos) + str(creada.datos)
    assert str(K2.valor) not in texto and "hash" not in texto


def test_monto_del_intento_como_decimal():
    assert Decimal("39000.00") == orden().monto_total.valor


# --- 2.5 pureza ----------------------------------------------------------------------------


def test_la_pureza_cubre_el_dominio_de_compras():
    dominio = Path(__file__).resolve().parents[2] / "sales" / "domain"
    assert (dominio / "compras.py").exists()


# --- orden y tickets de un comprador invitado (etapa2-sales-checkout-invitado, design D1, D8 y D10) --

INVITADO = uuid.UUID("66666666-6666-4666-8666-666666666666")


def reserva_de_invitado(**kw) -> Reserva:
    return replace(reserva(**kw), usuario_id=None, invitado_id=INVITADO)


def comprador():
    from sales.domain.comprador import DatosDeComprador

    return DatosDeComprador.crear("Ana", "Pérez", "ana@example.com", "+5492215550101")


def test_orden_de_un_invitado_copia_el_dueno_y_el_comprador():
    r = reserva_de_invitado()
    o = Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, comprador())
    assert (o.usuario_id, o.invitado_id, o.es_de_invitado) == (None, INVITADO, True)
    assert o.comprador == comprador()
    assert o.dueño.clave == f"i:{INVITADO}"


def test_orden_de_un_invitado_exige_el_comprador():
    from sales.domain.errores import CompradorNoVerificado

    r = reserva_de_invitado()
    with pytest.raises(CompradorNoVerificado):
        Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA)


def test_orden_de_usuario_ignora_el_comprador():
    r = reserva()
    o = Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, comprador())
    assert (o.usuario_id, o.invitado_id, o.comprador) == (USUARIO, None, None)


def test_orden_con_dos_duenos_o_sin_dueno():
    o = orden()
    with pytest.raises(ValueError):
        replace(o, invitado_id=INVITADO, comprador=comprador())
    with pytest.raises(ValueError):
        replace(o, usuario_id=None)


def test_pedido_de_intento_de_un_invitado():
    r = reserva_de_invitado()
    o = replace(Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, comprador()), id=901)
    evento = DatosDeEvento(
        101, "Recital X", OWNER, EstadoVenta.HABILITADO, AHORA + timedelta(days=30), AHORA + timedelta(days=30, hours=3)
    )
    p = PedidoDeIntento.para(o, r, evento, "http://localhost:3003")
    assert p.cliente_id == "invitado:901"
    assert p.return_url == "http://localhost:3003/compra/901"


def test_tickets_y_eventos_de_un_invitado_sin_datos_personales():
    r = reserva_de_invitado()
    o = replace(Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, comprador()), id=901)
    tickets = EmisorDeTickets().emitir(r, o, AHORA)
    assert len(tickets) == 4
    assert all(t.usuario_id is None and t.invitado_id == INVITADO for t in tickets)
    for evento in (orden_creada(o, AHORA), compra_confirmada(o, tickets, AHORA)):
        assert evento.datos["usuario_id"] is None and evento.datos["invitado"] is True
        texto = repr(evento.datos)
        assert "Ana" not in texto and "ana@example.com" not in texto and str(INVITADO) not in texto


def test_eventos_de_un_usuario_dicen_que_no_es_invitado():
    o = orden()
    assert orden_creada(o, AHORA).datos["invitado"] is False
    assert orden_creada(o, AHORA).datos["usuario_id"] == str(USUARIO)
