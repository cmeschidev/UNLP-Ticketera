"""Repositorio SQL de órdenes y tickets contra PostgreSQL real (tareas 3.3–3.5)."""

import itertools
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fabricas import config, sector_general, sector_numerado
from sqlalchemy import text
from test_repositorio_reservas import USUARIO, campo, nuevo_invitado, reservar, seat

from sales.domain.comprador import CodigosDeVerificacion, DatosDeComprador, VerificacionComprador
from sales.domain.compras import EmisorDeTickets, EstadoOrden, Orden, SolicitudDeCheckout
from sales.domain.configuracion import DatosDescriptivos
from sales.domain.errores import ClaveIdempotenciaReutilizada
from sales.domain.invitados import Dueño
from sales.domain.reservas import ClaveIdempotencia
from sales.domain.valores import EstadoReserva, EstadoVenta, VentanaDeVentas
from sales.infrastructure.compras_sql import LecturaDeComprasSql, UnidadDeTrabajoComprasSql
from sales.infrastructure.sql import LecturaSql, UnidadDeTrabajoSql

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(85_000))  # ids de catalog: texto


@pytest.fixture
def evento(engine):
    """Evento a la venta (ventana de ayer a dentro de 30 días) con "Platea" de 10 asientos y "Campo" de 5."""
    eid = next(_ids)
    ahora = datetime.now(UTC)
    cfg = config(eid, sectores=(sector_numerado(int(eid) * 10 + 1), sector_general(int(eid) * 10 + 2, capacidad=5)))
    cfg = replace(
        cfg,
        ventas=VentanaDeVentas(ahora - timedelta(days=1), cfg.ventas.hasta),
        descriptivos=DatosDescriptivos("Teatro Argentino", None, "eventos/recital-tile.webp"),
    )
    with UnidadDeTrabajoSql(engine)() as repo:
        repo.crear(cfg, ahora)
    platea, general = cfg.sectores
    yield {
        "id": eid,
        "platea": platea.sector_evento_id,
        "campo": general.sector_evento_id,
        "asientos": [a.asiento_evento_id for a in platea.asientos],
    }
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM intento_reserva WHERE evento_id = :e"), {"e": eid})
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": eid})


def crear_orden(engine, reserva, *, clave=None, ahora=None, comprador=None):
    """Lo que hace la transacción A del checkout, paso a paso."""
    ahora = ahora or datetime.now(UTC)
    clave = clave or ClaveIdempotencia(uuid.uuid4())
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        r = repo.bloquear_reserva(reserva.id)
        orden = repo.guardar_orden_nueva(Orden.para(r, SolicitudDeCheckout(r.id, clave), ahora, comprador))
        repo.guardar_estado(r.iniciar_pago(ahora), ahora)
    return orden


def confirmar(engine, reserva_id, orden_id, ahora=None):
    ahora = ahora or datetime.now(UTC)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        r = repo.bloquear_reserva(reserva_id)
        o = repo.bloquear_orden(orden_id)
        repo.confirmar_inventario(r, ahora)
        repo.guardar_estado(r.confirmar(ahora), ahora)
        pagada = o.pagar(ahora)
        repo.guardar_estado_orden(pagada, ahora)
        tickets = EmisorDeTickets().emitir(r, pagada, ahora)
        repo.guardar_tickets(tickets)
    return tickets


def sectores(engine, evento):
    with engine.connect() as conn:
        return {
            s: (reservada, vendida)
            for s, reservada, vendida in conn.execute(
                text(
                    "SELECT sector_evento_id, cantidad_reservada, cantidad_vendida FROM inventario_sector WHERE evento_id = :e"
                ),
                {"e": evento["id"]},
            ).all()
        }


# --- 3.3 órdenes -------------------------------------------------------------------------------


def test_crear_y_buscar_una_orden(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), campo(evento, 3)])
    clave = ClaveIdempotencia(uuid.uuid4())
    o = crear_orden(engine, r, clave=clave)
    assert o.id is not None and o.estado is EstadoOrden.PENDIENTE
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        por_clave = repo.orden_por_clave(Dueño.de_usuario(USUARIO), clave.valor)
        por_reserva = repo.orden_de_reserva(r.id)
        assert repo.bloquear_reserva(r.id).estado is EstadoReserva.PROCESANDO_PAGO
        assert repo.orden_por_clave(Dueño.de_usuario(uuid.uuid4()), clave.valor) is None
        assert repo.orden_por_clave(Dueño.de_invitado(USUARIO), clave.valor) is None
    assert por_clave == por_reserva
    assert (por_clave.evento_id, str(por_clave.monto_total), por_clave.moneda) == (evento["id"], "39000.00", "ARS")


def test_misma_clave_en_otra_reserva(engine, evento):
    clave = ClaveIdempotencia(uuid.uuid4())
    crear_orden(engine, reservar(engine, evento, [seat(evento, 0)]), clave=clave)
    otra = reservar(engine, evento, [seat(evento, 1)])
    with pytest.raises(ClaveIdempotenciaReutilizada):
        crear_orden(engine, otra, clave=clave)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        assert repo.orden_de_reserva(otra.id) is None
        assert repo.bloquear_reserva(otra.id).estado is EstadoReserva.PENDIENTE


def test_vincular_intento_solo_una_vez_y_en_pendiente(engine, evento):
    o = crear_orden(engine, reservar(engine, evento, [seat(evento, 0)]))
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        assert repo.vincular_intento(o.id, "int-a", "http://localhost:3004/checkout/int-a")
        assert not repo.vincular_intento(o.id, "int-b", "http://localhost:3004/checkout/int-b")
        assert repo.bloquear_orden(o.id).intento_pago_id == "int-a"
    o2 = crear_orden(engine, reservar(engine, evento, [seat(evento, 1)]))
    ahora = datetime.now(UTC)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        repo.guardar_estado_orden(o2.vencer(), ahora)
        assert not repo.vincular_intento(o2.id, "int-c", "http://localhost:3004/checkout/int-c")


def test_ordenes_en_curso(engine, evento):
    antes = crear_orden(engine, reservar(engine, evento, [seat(evento, 0)]))
    despues = crear_orden(engine, reservar(engine, evento, [seat(evento, 1)]))
    pagada = crear_orden(engine, reservar(engine, evento, [seat(evento, 2)]))
    confirmar(engine, pagada.reserva_id, pagada.id)
    reservar(engine, evento, [seat(evento, 3)])  # sin orden
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        en_curso = repo.ordenes_en_curso(1000)
    propias = [i for i in en_curso if i in {antes.id, despues.id, pagada.id}]
    assert propias == [antes.id, despues.id]


def test_datos_del_evento(engine, evento):
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        datos = repo.datos_evento(evento["id"])
        assert repo.datos_evento("999999999") is None
    assert datos.estado is EstadoVenta.HABILITADO and datos.nombre == "Recital X"
    assert datos.finaliza_en > datos.inicia_en
    assert (datos.lugar, datos.imagen_hero) == ("Teatro Argentino", None)


# --- 3.4 confirmación ------------------------------------------------------------------------


def test_confirmar_vende_el_inventario_y_emite_tickets(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), seat(evento, 1), campo(evento, 3)])
    antes = sectores(engine, evento)
    o = crear_orden(engine, r)
    tickets = confirmar(engine, r.id, o.id)
    assert len(tickets) == 5
    despues = sectores(engine, evento)
    assert despues[evento["platea"]] == (antes[evento["platea"]][0] - 2, antes[evento["platea"]][1] + 2)
    assert despues[evento["campo"]] == (antes[evento["campo"]][0] - 3, antes[evento["campo"]][1] + 3)
    with engine.connect() as conn:
        filas = conn.execute(
            text(
                "SELECT estado, reserva_id, retencion_vence_en FROM inventario_asiento WHERE asiento_evento_id IN (:a, :b)"
            ),
            {"a": evento["asientos"][0], "b": evento["asientos"][1]},
        ).all()
        reserva = conn.execute(text("SELECT estado, confirmada_en FROM reserva WHERE id = :r"), {"r": r.id}).one()
        orden = conn.execute(text("SELECT estado, pagada_en FROM orden WHERE id = :o"), {"o": o.id}).one()
    assert all(f == ("VENDIDO", None, None) for f in filas)
    assert reserva.estado == "CONFIRMADA" and reserva.confirmada_en is not None
    assert orden.estado == "PAGADA" and orden.pagada_en is not None


def test_disponibilidad_despues_de_la_compra(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), campo(evento, 2)])
    with LecturaSql(engine)() as repo:
        disponibles = {s.sector_evento_id: s.disponibles for s in repo.obtener(evento["id"]).sectores}
    o = crear_orden(engine, r)
    confirmar(engine, r.id, o.id)
    with LecturaSql(engine)() as repo:
        inventario = repo.obtener(evento["id"])
    assert {s.sector_evento_id: s.disponibles for s in inventario.sectores} == disponibles
    platea = next(s for s in inventario.sectores if s.sector_evento_id == evento["platea"])
    assert next(a for a in platea.asientos if a.asiento_evento_id == evento["asientos"][0]).estado.value == "VENDIDO"


# --- 3.5 lectura -----------------------------------------------------------------------------


def test_lectura_de_orden_y_tickets(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), campo(evento, 2)])
    o = crear_orden(engine, r)
    lectura = LecturaDeComprasSql(engine)
    with lectura() as repo:
        assert repo.obtener_orden(o.id).estado is EstadoOrden.PENDIENTE
        assert repo.tickets_de_orden(o.id) == []
        assert repo.obtener_orden(999_999_999) is None
    emitidos = confirmar(engine, r.id, o.id)
    with lectura() as repo:
        tickets = repo.tickets_de_orden(o.id)
    assert {t.codigo for t in tickets} == {t.codigo for t in emitidos}
    numerado = next(t for t in tickets if t.asiento_evento_id is not None)
    assert (numerado.fila, numerado.numero, numerado.sector_nombre, numerado.precio_pagado) == (
        "A",
        1,
        "Platea",
        "15000.00",
    )
    generales = [t for t in tickets if t.asiento_evento_id is None]
    assert len(generales) == 2 and {t.sector_nombre for t in generales} == {"Campo"}
    assert {t.evento_nombre for t in tickets} == {"Recital X"}


def test_tickets_de_un_usuario_solo_los_suyos_y_en_orden(engine, evento):
    otro = uuid.uuid4()
    r1 = reservar(engine, evento, [campo(evento, 2)])
    o1 = crear_orden(engine, r1)
    confirmar(engine, r1.id, o1.id, datetime.now(UTC) - timedelta(minutes=5))
    r2 = reservar(engine, evento, [seat(evento, 0)])
    o2 = crear_orden(engine, r2)
    confirmar(engine, r2.id, o2.id)
    r3 = reservar(engine, evento, [seat(evento, 1)], usuario=otro)
    o3 = crear_orden(engine, r3)
    confirmar(engine, r3.id, o3.id)
    with LecturaDeComprasSql(engine)() as repo:
        mios = [t for t in repo.tickets_de_usuario(USUARIO, 200) if t.evento_id == evento["id"]]
        del_otro = repo.tickets_de_usuario(otro, 200)
    assert [t.orden_id for t in mios] == [o2.id, o1.id, o1.id]
    assert {(t.evento_lugar, t.evento_imagen_hero, t.evento_imagen_tile) for t in mios} == {
        ("Teatro Argentino", None, "eventos/recital-tile.webp")
    }
    assert {t.orden_id for t in del_otro} == {o3.id}
    with LecturaDeComprasSql(engine)() as repo:
        assert len(repo.tickets_de_usuario(USUARIO, 1)) == 1


def test_orden_vencida_no_cambia_el_monto(engine, evento):
    o = crear_orden(engine, reservar(engine, evento, [seat(evento, 0)]))
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        repo.guardar_estado_orden(replace(o, estado=EstadoOrden.VENCIDA), datetime.now(UTC))
    with LecturaDeComprasSql(engine)() as repo:
        leida = repo.obtener_orden(o.id)
    assert leida.estado is EstadoOrden.VENCIDA and str(leida.monto_total) == "15000.00"


# --- etapa1-sales-tickets: ticket por código --------------------------------------------------


def test_ticket_por_codigo(engine, evento):
    r = reservar(engine, evento, [seat(evento, 0), campo(evento, 2)])
    o = crear_orden(engine, r)
    emitidos = confirmar(engine, r.id, o.id)
    numerado = next(t for t in emitidos if t.asiento_evento_id is not None)
    general = next(t for t in emitidos if t.asiento_evento_id is None)
    with LecturaDeComprasSql(engine)() as repo:
        n = repo.ticket_por_codigo(numerado.codigo)
        g = repo.ticket_por_codigo(general.codigo)
        assert repo.ticket_por_codigo(uuid.uuid4()) is None
        lista_orden = repo.tickets_de_orden(o.id)
        lista_usuario = [t for t in repo.tickets_de_usuario(USUARIO, 200) if t.orden_id == o.id]
    assert (n.fila, n.numero, n.sector_nombre, n.precio_pagado, n.orden_id) == ("A", 1, "Platea", "15000.00", o.id)
    assert n.evento_nombre == "Recital X" and n.evento_finaliza_en > n.evento_inicia_en
    assert n.usuario_id == USUARIO
    assert (g.asiento_evento_id, g.fila, g.numero, g.sector_nombre) == (None, None, None, "Campo")
    assert {t.codigo for t in lista_orden} == {t.codigo for t in lista_usuario} == {t.codigo for t in emitidos}
    assert all(t.usuario_id == USUARIO and t.evento_finaliza_en for t in lista_orden)


# --- comprador invitado (etapa2-sales-checkout-invitado, tareas 3.2 y 3.3) -------------------------

ANA = DatosDeComprador.crear("Ana", "Pérez", "ana@example.com", "+5492215550101")


def test_orden_y_tickets_de_un_invitado(engine, evento):
    invitado = Dueño.de_invitado(nuevo_invitado(engine).fila.id)
    clave = ClaveIdempotencia(uuid.uuid4())
    r = reservar(engine, evento, [seat(evento, 0), campo(evento, 1)], usuario=invitado)
    o = crear_orden(engine, r, clave=clave, comprador=ANA)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        por_clave = repo.orden_por_clave(invitado, clave.valor)
        assert repo.orden_por_clave(Dueño.de_usuario(invitado.invitado_id), clave.valor) is None
    assert por_clave == o
    assert (por_clave.usuario_id, por_clave.invitado_id, por_clave.comprador) == (None, invitado.invitado_id, ANA)
    emitidos = confirmar(engine, r.id, o.id)
    assert all(t.invitado_id == invitado.invitado_id and t.usuario_id is None for t in emitidos)
    with LecturaDeComprasSql(engine)() as repo:
        assert repo.obtener_orden(o.id).comprador == ANA
        tickets = repo.tickets_de_orden(o.id)
        uno = repo.ticket_por_codigo(emitidos[0].codigo)
    assert {(t.usuario_id, t.invitado_id) for t in tickets} == {(None, invitado.invitado_id)}
    assert uno.invitado_id == invitado.invitado_id


def test_misma_clave_en_dos_reservas_de_un_invitado(engine, evento):
    invitado = Dueño.de_invitado(nuevo_invitado(engine).fila.id)
    clave = ClaveIdempotencia(uuid.uuid4())
    crear_orden(engine, reservar(engine, evento, [seat(evento, 0)], usuario=invitado), clave=clave, comprador=ANA)
    otra = reservar(engine, evento, [seat(evento, 1)], usuario=invitado)
    with pytest.raises(ClaveIdempotenciaReutilizada):
        crear_orden(engine, otra, clave=clave, comprador=ANA)


def test_token_por_hash_en_la_lectura(engine):
    emitido = nuevo_invitado(engine)
    with LecturaDeComprasSql(engine)() as repo:
        assert repo.token_por_hash(emitido.fila.hash) == emitido.fila
        assert repo.token_por_hash("0" * 64) is None


def test_guardar_y_leer_la_verificacion(engine, evento):
    invitado = Dueño.de_invitado(nuevo_invitado(engine).fila.id)
    r = reservar(engine, evento, [seat(evento, 0)], usuario=invitado)
    ahora = datetime.now(UTC)
    codigos = CodigosDeVerificacion("x")
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        assert repo.bloquear_reserva(r.id) is not None
        assert repo.verificacion(r.id) is None
        v = VerificacionComprador.nueva(r.id, ANA, ahora).con_codigo(codigos.hash(r.id, "123456"), ahora, r.vence_en)
        repo.guardar_verificacion(v)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        leida = repo.verificacion(r.id)
        assert leida == v
        verificada, error = leida.verificar("123456", codigos, ahora)
        assert error is None
        repo.guardar_verificacion(verificada)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        assert repo.verificacion(r.id).verificada
    with engine.connect() as conn:
        fila = (
            conn.execute(text("SELECT * FROM verificacion_comprador WHERE reserva_id = :r"), {"r": r.id})
            .mappings()
            .one()
        )
    assert "123456" not in str(dict(fila))


# --- código de compra y envíos de confirmación (etapa2-sales-compra-confirmada, tarea 3.2) ---------


def orden_pagada_de_invitado(engine, evento, asiento=0):
    from sales.domain.codigo_compra import CodigosDeCompra

    invitado = Dueño.de_invitado(nuevo_invitado(engine).fila.id)
    r = reservar(engine, evento, [seat(evento, asiento)], usuario=invitado)
    o = crear_orden(engine, r, comprador=ANA)
    confirmar(engine, r.id, o.id)
    hash_codigo = CodigosDeCompra("clave-de-prueba").hash_de_orden(o.id)
    ahora = datetime.now(UTC)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        pagada = repo.bloquear_orden(o.id).con_codigo_compra(hash_codigo)
        repo.guardar_estado_orden(pagada, ahora)
    return pagada


def test_codigo_de_compra_guardado_y_buscado(engine, evento):
    o = orden_pagada_de_invitado(engine, evento)
    with LecturaDeComprasSql(engine)() as repo:
        assert repo.obtener_orden(o.id).codigo_compra_hash == o.codigo_compra_hash
        assert repo.orden_por_codigo_compra(o.codigo_compra_hash).id == o.id
        assert repo.orden_por_codigo_compra("0" * 64) is None


def test_datos_de_la_cuenta_en_la_orden_de_un_usuario(engine, evento):
    from sales.domain.comprador import DatosDeCuenta

    cuenta = DatosDeCuenta.crear("Juan Pérez", "juan@example.com")
    r = reservar(engine, evento, [seat(evento, 0)])
    ahora = datetime.now(UTC)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        r = repo.bloquear_reserva(r.id)
        o = repo.guardar_orden_nueva(
            Orden.para(r, SolicitudDeCheckout(r.id, ClaveIdempotencia(uuid.uuid4())), ahora, cuenta=cuenta)
        )
    with LecturaDeComprasSql(engine)() as repo:
        leida = repo.obtener_orden(o.id)
    assert (leida.cuenta, leida.comprador, leida.email_comprador) == (cuenta, None, "juan@example.com")


def mis_envios(envios, orden_id):
    return sorted((e.canal.value, e.intentos) for e in envios if e.orden_id == orden_id)


def test_registrar_reclamar_y_guardar_envios(engine, evento):
    from sales.domain.confirmaciones import envios_para

    o = orden_pagada_de_invitado(engine, evento)
    ahora = datetime.now(UTC)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        repo.registrar_envios(envios_para(o, ahora))
        repo.registrar_envios(envios_para(o, ahora))  # repetido: se ignora
    lease = ahora + timedelta(seconds=60)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        reclamados = [e for e in repo.reclamar_envios(ahora + timedelta(seconds=1), 1000, lease) if e.orden_id == o.id]
    assert mis_envios(reclamados, o.id) == [("email", 0), ("sms", 0)]
    with UnidadDeTrabajoComprasSql(engine)() as repo:  # con el lease vigente no se vuelven a tomar
        assert mis_envios(repo.reclamar_envios(ahora + timedelta(seconds=2), 1000, lease), o.id) == []
    email = next(e for e in reclamados if e.canal.value == "email")
    sms = next(e for e in reclamados if e.canal.value == "sms")
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        repo.guardar_envio(email.enviado(ahora))
        repo.guardar_envio(sms.fallo("NotificacionesNoDisponibles", ahora))
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        despues = repo.reclamar_envios(ahora + timedelta(minutes=5), 1000, lease + timedelta(minutes=5))
    assert mis_envios(despues, o.id) == [("sms", 1)]
    with engine.connect() as conn:
        filas = conn.execute(
            text("SELECT canal, estado, ultimo_error FROM envio_confirmacion WHERE orden_id = :o ORDER BY canal"),
            {"o": o.id},
        ).all()
    assert [tuple(f) for f in filas] == [
        ("email", "ENVIADO", None),
        ("sms", "PENDIENTE", "NotificacionesNoDisponibles"),
    ]


def test_dos_reclamos_concurrentes_no_toman_el_mismo_envio(engine, evento):
    from sales.domain.confirmaciones import envios_para

    o = orden_pagada_de_invitado(engine, evento)
    ahora = datetime.now(UTC)
    with UnidadDeTrabajoComprasSql(engine)() as repo:
        repo.registrar_envios(envios_para(o, ahora))
    lease = ahora + timedelta(seconds=60)
    with UnidadDeTrabajoComprasSql(engine)() as primero:
        tomados = mis_envios(primero.reclamar_envios(ahora + timedelta(seconds=1), 1000, lease), o.id)
        with UnidadDeTrabajoComprasSql(engine)() as segundo:  # mientras el primero no terminó
            otros = mis_envios(segundo.reclamar_envios(ahora + timedelta(seconds=1), 1000, lease), o.id)
    assert tomados == [("email", 0), ("sms", 0)] and otros == []
