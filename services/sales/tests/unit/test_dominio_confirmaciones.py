"""Confirmación de la compra y código en la orden (etapa2-sales-compra-confirmada, design D1–D4)."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fabricas import AHORA
from test_dominio_compras import K2, USUARIO, comprador, reserva, reserva_de_invitado

from sales.domain.codigo_compra import CodigosDeCompra, formatear
from sales.domain.comprador import DatosDeComprador, DatosDeCuenta
from sales.domain.compras import Orden, SolicitudDeCheckout
from sales.domain.confirmaciones import (
    ESPERA_MAXIMA,
    MAX_INTENTOS,
    Canal,
    EnvioDeConfirmacion,
    EstadoEnvio,
    envios_para,
    espera,
    formatear_inicio,
    pedido_de_confirmacion,
)
from sales.domain.errores import TransicionInvalida
from sales.domain.puertos import TicketVista

CODIGOS = CodigosDeCompra("clave-de-prueba")
UI = "http://localhost:3003"
CUENTA = DatosDeCuenta.crear("Juan Pérez", "juan@example.com")


def orden_invitado(datos: DatosDeComprador | None = None, orden_id=55) -> Orden:
    r = reserva_de_invitado()
    o = Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, datos or comprador())
    return replace(o, id=orden_id).pagar(AHORA)


def orden_usuario(cuenta: DatosDeCuenta | None = CUENTA, orden_id=56) -> Orden:
    r = reserva()
    return replace(Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, cuenta=cuenta), id=orden_id).pagar(AHORA)


def ticket(sector="Platea", fila: str | None = "A", numero: int | None = 1, orden_id=55) -> TicketVista:
    return TicketVista(
        codigo=uuid.uuid4(),
        estado="VALIDO",
        orden_id=orden_id,
        evento_id="e-1",
        evento_nombre="Concierto de primavera",
        evento_inicia_en=datetime(2026, 12, 21, 23, 0, tzinfo=UTC),  # 20:00 en Buenos Aires
        sector_evento_id="s-1",
        sector_nombre=sector,
        asiento_evento_id=f"a-{fila}{numero}" if fila else None,
        fila=fila,
        numero=numero,
        precio_pagado="15000.00",
        creado_en=AHORA,
    )


# --- orden: cuenta y código de compra ---------------------------------------------------------


def test_orden_de_usuario_guarda_los_datos_de_su_cuenta():
    o = orden_usuario()
    assert (o.cuenta, o.comprador, o.email_comprador, o.nombre_comprador) == (
        CUENTA,
        None,
        "juan@example.com",
        "Juan Pérez",
    )
    assert o.telefono_comprador is None


def test_orden_de_invitado_ignora_la_cuenta():
    r = reserva_de_invitado()
    o = Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, comprador(), cuenta=CUENTA)
    assert o.cuenta is None and o.email_comprador == "ana@example.com" and o.telefono_comprador == "+5492215550101"


def test_codigo_de_compra_solo_en_la_orden_pagada_de_un_invitado():
    o = orden_invitado().con_codigo_compra(CODIGOS.hash_de_orden(55))
    assert o.codigo_compra_hash == CODIGOS.hash_de_orden(55)
    with pytest.raises(TransicionInvalida):
        orden_usuario().con_codigo_compra("h" * 64)
    r = reserva_de_invitado()
    pendiente = replace(Orden.para(r, SolicitudDeCheckout(r.id, K2), AHORA, comprador()), id=55)
    with pytest.raises(TransicionInvalida):
        pendiente.con_codigo_compra("h" * 64)


def test_una_orden_de_usuario_no_acepta_codigo_ni_comprador():
    with pytest.raises(TransicionInvalida):
        replace(orden_usuario(), codigo_compra_hash="h" * 64)
    with pytest.raises(TransicionInvalida):
        replace(orden_invitado(), cuenta=CUENTA)


def test_cuenta_con_email_invalido():
    with pytest.raises(ValueError):
        DatosDeCuenta.crear("Juan", "sin-arroba")


# --- envíos ---------------------------------------------------------------------------------------


def test_envios_de_un_invitado_con_telefono():
    envios = envios_para(orden_invitado(), AHORA)
    assert [(e.canal, e.estado, e.intentos, e.proximo_intento_en) for e in envios] == [
        (Canal.EMAIL, EstadoEnvio.PENDIENTE, 0, AHORA),
        (Canal.SMS, EstadoEnvio.PENDIENTE, 0, AHORA),
    ]
    assert [e.clave for e in envios] == ["55-email", "55-sms"]


def test_envios_de_un_invitado_sin_telefono():
    sin_tel = DatosDeComprador.crear("Ana", "Pérez", "ana@example.com")
    assert [e.canal for e in envios_para(orden_invitado(sin_tel), AHORA)] == [Canal.EMAIL]


def test_envios_de_un_usuario_y_sin_email():
    assert [e.canal for e in envios_para(orden_usuario(), AHORA)] == [Canal.EMAIL]
    assert envios_para(orden_usuario(cuenta=None), AHORA) == ()


def test_espera_creciente_con_tope():
    assert [espera(n).total_seconds() for n in (1, 2, 3, 4)] == [10, 20, 40, 80]
    assert espera(10) == espera(19) == ESPERA_MAXIMA == timedelta(minutes=10)


def test_fallo_suma_un_intento_y_reprograma():
    e = EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA).fallo("NotificacionesNoDisponibles", AHORA)
    assert (e.estado, e.intentos, e.proximo_intento_en, e.ultimo_error) == (
        EstadoEnvio.PENDIENTE,
        1,
        AHORA + timedelta(seconds=10),
        "NotificacionesNoDisponibles",
    )


def test_agotamiento_al_vigesimo_fallo():
    e = EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA)
    for _ in range(MAX_INTENTOS - 1):
        e = e.fallo("x", AHORA)
    assert e.estado is EstadoEnvio.PENDIENTE
    e = e.fallo("x", AHORA)
    assert (e.estado, e.intentos) == (EstadoEnvio.FALLIDO, MAX_INTENTOS)
    with pytest.raises(TransicionInvalida):
        e.fallo("x", AHORA)


def test_enviado():
    e = EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA).enviado(AHORA)
    assert (e.estado, e.enviado_en) == (EstadoEnvio.ENVIADO, AHORA)
    with pytest.raises(TransicionInvalida):
        e.enviado(AHORA)


# --- parámetros de compra-confirmada ------------------------------------------------------------


def test_fecha_en_hora_de_buenos_aires():
    assert formatear_inicio(datetime(2026, 12, 21, 23, 0, tzinfo=UTC)) == "lunes 21 de diciembre, 20:00"


def test_mail_de_un_invitado_con_asientos():
    o = orden_invitado()
    envio = EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA)
    codigo = CODIGOS.codigo(55)
    p = pedido_de_confirmacion(envio, o, [ticket(numero=1), ticket(numero=2)], codigo, UI + "/")
    assert p.destinatario == {"email": "ana@example.com"}
    assert p.clave == "55-email" and p.canal is Canal.EMAIL
    assert p.parametros == {
        "evento_nombre": "Concierto de primavera",
        "inicio_evento": "lunes 21 de diciembre, 20:00",
        "cantidad_entradas": 2,
        "entradas": [{"sector": "Platea", "asiento": "A1"}, {"sector": "Platea", "asiento": "A2"}],
        "nombre": "Ana",
        "codigo_compra": formatear(codigo),
        "link": f"{UI}/mi-compra?orden=55&codigo={formatear(codigo)}",
    }
    assert codigo not in repr(p) and "ana@example.com" not in repr(p)


def test_sector_general_sin_asiento():
    o = orden_invitado()
    p = pedido_de_confirmacion(
        EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA),
        o,
        [ticket("Campo", None, None)] * 3,
        CODIGOS.codigo(55),
        UI,
    )
    assert p.parametros["cantidad_entradas"] == 3
    assert p.parametros["entradas"] == [{"sector": "Campo"}] * 3


def test_mail_de_un_cliente_con_cuenta():
    p = pedido_de_confirmacion(
        EnvioDeConfirmacion.nuevo(56, Canal.EMAIL, AHORA), orden_usuario(), [ticket(orden_id=56)], None, UI
    )
    assert p.parametros["link"] == f"{UI}/compra/56"
    assert "codigo_compra" not in p.parametros and p.parametros["nombre"] == "Juan Pérez"
    assert p.destinatario == {"email": "juan@example.com"}


def test_sms_con_el_mismo_codigo_que_el_mail():
    o = orden_invitado()
    codigo = CODIGOS.codigo(55)
    mail = pedido_de_confirmacion(EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA), o, [ticket()], codigo, UI)
    sms = pedido_de_confirmacion(EnvioDeConfirmacion.nuevo(55, Canal.SMS, AHORA), o, [ticket()], CODIGOS.codigo(55), UI)
    assert sms.destinatario == {"telefono": "+5492215550101"} and sms.clave == "55-sms"
    assert sms.parametros["codigo_compra"] == mail.parametros["codigo_compra"]


def test_orden_de_invitado_sin_codigo_o_sin_tickets():
    o = orden_invitado()
    envio = EnvioDeConfirmacion.nuevo(55, Canal.EMAIL, AHORA)
    with pytest.raises(TransicionInvalida):
        pedido_de_confirmacion(envio, o, [ticket()], None, UI)
    with pytest.raises(TransicionInvalida):
        pedido_de_confirmacion(envio, o, [], CODIGOS.codigo(55), UI)


def test_usuario_de_la_reserva_por_defecto():
    assert orden_usuario().usuario_id == USUARIO
