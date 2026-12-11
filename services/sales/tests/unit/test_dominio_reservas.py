"""Dominio de reservas: clave, solicitud y hash, validador, agregado y eventos."""

import uuid
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from fabricas import AHORA, config, sector_general, sector_numerado

from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaInvalida,
    ClaveIdempotenciaRequerida,
    CupoInsuficiente,
    DemasiadasEntradas,
    EventoNoALaVenta,
    SolicitudInvalida,
    TransicionInvalida,
)
from sales.domain.inventario import InventarioDeEvento
from sales.domain.invitados import Dueño
from sales.domain.reservas import (
    ClaveIdempotencia,
    ItemSolicitado,
    Reserva,
    SolicitudDeReserva,
    ValidadorDeSolicitud,
    reserva_creada,
    reserva_vencida,
)
from sales.domain.valores import EstadoAsiento, EstadoReserva, EstadoVenta, TipoSector

PLATEA, CAMPO = "11", "12"  # sector_numerado(11): asientos 11000..11009 (A1..A5, B1..B5)
A1, A2, A3 = "11000", "11001", "11002"
USUARIO = uuid.UUID("22222222-2222-4222-8222-222222222222")
K1 = ClaveIdempotencia(uuid.UUID("33333333-3333-4333-8333-333333333333"))
TTL = timedelta(minutes=10)


def inventario(**kw) -> InventarioDeEvento:
    return InventarioDeEvento.desde_configuracion(
        config(101, sectores=(sector_numerado(PLATEA), sector_general(CAMPO)), **kw)
    )


def solicitud(*items: ItemSolicitado, evento_id: str = "101") -> SolicitudDeReserva:
    return SolicitudDeReserva.desde_items(evento_id, items)


def asiento(a: str, s: str = PLATEA) -> ItemSolicitado:
    return ItemSolicitado(s, asiento_evento_id=a)


def general(n: int, s: str = CAMPO) -> ItemSolicitado:
    return ItemSolicitado(s, cantidad=n)


# --- 2.1 clave, solicitud y hash ---------------------------------------------------------------


def test_clave_desde_header():
    assert ClaveIdempotencia.desde_header(" 33333333-3333-4333-8333-333333333333 ") == K1


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_clave_requerida(raw):
    with pytest.raises(ClaveIdempotenciaRequerida):
        ClaveIdempotencia.desde_header(raw)


@pytest.mark.parametrize("raw", ["abc", "1234", "33333333-3333-4333-8333"])
def test_clave_que_no_es_uuid(raw):
    with pytest.raises(ClaveIdempotenciaInvalida):
        ClaveIdempotencia.desde_header(raw)


def test_hash_igual_con_items_en_otro_orden():
    a = solicitud(asiento(A1), asiento(A2), general(3))
    b = solicitud(general(3), asiento(A2), asiento(A1))
    assert a == b
    assert a.hash == b.hash
    assert len(a.hash) == 64


@pytest.mark.parametrize(
    "otra",
    [
        lambda: solicitud(asiento(A1), asiento(A3), general(3)),
        lambda: solicitud(asiento(A1), asiento(A2), general(2)),
        lambda: solicitud(asiento(A1), asiento(A2), general(3), evento_id=102),
    ],
    ids=["otro_asiento", "otra_cantidad", "otro_evento"],
)
def test_hash_distinto_con_otro_contenido(otra):
    assert otra().hash != solicitud(asiento(A1), asiento(A2), general(3)).hash


def test_asiento_con_cantidad_1_es_lo_mismo_que_sin_cantidad():
    assert solicitud(ItemSolicitado(PLATEA, A1, 1)).hash == solicitud(asiento(A1)).hash


def test_total_de_entradas():
    assert solicitud(asiento(A1), asiento(A2), general(3)).total_entradas == 5


@pytest.mark.parametrize(
    "items",
    [
        (),
        (asiento(A1), asiento(A1)),
        (general(2), general(1)),
        (ItemSolicitado(PLATEA),),
        (ItemSolicitado(PLATEA, A1, 2),),
        (general(0),),
        (general(-1),),
        (ItemSolicitado(0, cantidad=1),),
        (ItemSolicitado(PLATEA, asiento_evento_id=""),),
    ],
    ids=[
        "vacia",
        "asiento_repetido",
        "sector_repetido",
        "sin_asiento_ni_cantidad",
        "asiento_con_cantidad_2",
        "cantidad_0",
        "cantidad_negativa",
        "sector_0",
        "asiento_0",
    ],
)
def test_solicitud_mal_formada(items):
    with pytest.raises(SolicitudInvalida):
        SolicitudDeReserva.desde_items("101", items)


# --- 2.2 validador -----------------------------------------------------------------------------

V = ValidadorDeSolicitud(max_entradas=10)


def test_plan_con_precios_vigentes():
    plan = V.planificar(inventario(), solicitud(asiento(A1), asiento(A2), general(3)), AHORA)
    assert [
        (ln.sector.sector_evento_id, ln.cantidad, ln.asiento and ln.asiento.asiento_evento_id) for ln in plan.lineas
    ] == [(PLATEA, 1, A1), (PLATEA, 1, A2), (CAMPO, 3, None)]
    assert plan.cantidades_por_sector == {PLATEA: 2, CAMPO: 3}


@pytest.mark.parametrize(
    "items",
    [
        (asiento(99999),),  # asiento de otro evento
        (asiento(A1, s=CAMPO),),  # asiento en un sector general
        (general(2, s=PLATEA),),  # cantidad en un sector numerado
        (general(1, s=777),),  # sector de otro evento
        (asiento(12000, s=12),),  # asiento que no pertenece al sector
    ],
    ids=["asiento_ajeno", "asiento_en_general", "cantidad_en_numerado", "sector_ajeno", "asiento_de_otro_sector"],
)
def test_items_invalidos_para_el_evento(items):
    with pytest.raises(SolicitudInvalida):
        V.planificar(inventario(), solicitud(*items), AHORA)


def test_demasiadas_entradas():
    with pytest.raises(DemasiadasEntradas):
        V.planificar(inventario(), solicitud(asiento(A1), general(10)), AHORA)
    assert V.planificar(inventario(), solicitud(general(10)), AHORA)  # 10 justas: se permite


@pytest.mark.parametrize("estado", [EstadoVenta.CANCELADO, EstadoVenta.SUSPENDIDO, EstadoVenta.PENDIENTE])
def test_evento_no_habilitado(estado):
    with pytest.raises(EventoNoALaVenta):
        V.planificar(inventario(estado=estado), solicitud(general(1)), AHORA)


def test_venta_cerrada_en_el_limite_exclusivo():
    inv = inventario()
    with pytest.raises(EventoNoALaVenta):
        V.planificar(inv, solicitud(general(1)), inv.cierra_venta_en)
    V.planificar(inv, solicitud(general(1)), inv.cierra_venta_en - timedelta(microseconds=1))


def test_venta_cerrada_en_la_ultima_hora_antes_del_inicio():
    inv = inventario()
    assert inv.cierra_venta_en == inv.inicia_en - timedelta(hours=1)
    with pytest.raises(EventoNoALaVenta):
        V.planificar(inv, solicitud(general(1)), inv.inicia_en - timedelta(minutes=30))
    V.planificar(inv, solicitud(general(1)), inv.inicia_en - timedelta(hours=1, minutes=1))


def test_venta_no_iniciada():
    inv = inventario()
    with pytest.raises(EventoNoALaVenta):
        V.planificar(inv, solicitud(general(1)), inv.ventas.desde - timedelta(seconds=1))


def test_prechequeo_asiento_ocupado():
    inv = inventario()
    platea = inv.sectores[0]
    ocupado = replace(
        platea, asientos=(replace(platea.asientos[0], estado=EstadoAsiento.RESERVADO), *platea.asientos[1:])
    )
    inv = replace(inv, sectores=(ocupado, inv.sectores[1]))
    plan = V.planificar(inv, solicitud(asiento(A1), asiento(A2)), AHORA)
    with pytest.raises(AsientosNoDisponibles) as e:
        V.prechequear(plan)
    assert e.value.asientos == [A1]


def test_prechequeo_cupo_general():
    inv = inventario()
    campo = replace(inv.sectores[1], cantidad_reservada=150, cantidad_vendida=48)  # 2 disponibles
    inv = replace(inv, sectores=(inv.sectores[0], campo))
    V.prechequear(V.planificar(inv, solicitud(general(2)), AHORA))
    with pytest.raises(CupoInsuficiente) as e:
        V.prechequear(V.planificar(inv, solicitud(general(3)), AHORA))
    assert e.value.sectores == [CAMPO]


# --- 2.3 agregado y eventos --------------------------------------------------------------------


def reserva() -> Reserva:
    s = solicitud(asiento(A1), asiento(A2), general(3))
    return Reserva.nueva(V.planificar(inventario(), s, AHORA), USUARIO, K1, s.hash, AHORA, TTL)


def test_reserva_nueva():
    r = reserva()
    assert r.estado is EstadoReserva.PENDIENTE
    assert r.vence_en == AHORA + TTL
    assert r.total == Decimal("54000.00")
    assert [(i.tipo_sector, i.fila, i.numero, i.cantidad, str(i.precio_unitario)) for i in r.items] == [
        (TipoSector.NUMERADO, "A", 1, 1, "15000.00"),
        (TipoSector.NUMERADO, "A", 2, 1, "15000.00"),
        (TipoSector.GENERAL, None, None, 3, "8000.00"),
    ]


def test_vigencia():
    r = reserva()
    assert r.estado_efectivo(AHORA + timedelta(minutes=9)) is EstadoReserva.PENDIENTE
    assert r.estado_efectivo(r.vence_en) is EstadoReserva.VENCIDA
    assert r.estado == EstadoReserva.PENDIENTE  # informarla vencida no la cambia


def test_vencer():
    r = reserva()
    with pytest.raises(TransicionInvalida):
        r.vencer(AHORA + timedelta(minutes=9))
    vencida = r.vencer(r.vence_en)
    assert vencida.estado is EstadoReserva.VENCIDA
    with pytest.raises(TransicionInvalida):
        vencida.vencer(r.vence_en + timedelta(hours=1))


@pytest.mark.parametrize("estado", [EstadoReserva.PROCESANDO_PAGO, EstadoReserva.CONFIRMADA, EstadoReserva.CANCELADA])
def test_solo_se_vence_una_pendiente(estado):
    r = replace(reserva(), estado=estado)
    assert r.estado_efectivo(r.vence_en + timedelta(hours=1)) is estado
    with pytest.raises(TransicionInvalida):
        r.vencer(r.vence_en + timedelta(hours=1))


def test_eventos_de_dominio():
    r = replace(reserva(), id=500)
    creada = reserva_creada(r, AHORA)
    assert creada.tipo == "ReservaCreada" and creada.version == 1
    assert creada.datos["reserva_id"] == 500
    assert creada.datos["items"][2] == {
        "sector_evento_id": CAMPO,
        "asiento_evento_id": None,
        "cantidad": 3,
        "precio_unitario": "8000.00",
    }
    vencida = reserva_vencida(r, AHORA)
    assert vencida.datos == {"reserva_id": 500, "evento_id": "101"}
    assert creada.id != vencida.id


# --- dueño de la reserva (etapa2-sales-reserva-invitado) -----------------------------------------

INVITADO = uuid.UUID("44444444-4444-4444-8444-444444444444")


@pytest.mark.parametrize(("usuario_id", "invitado_id"), [(None, None), (USUARIO, INVITADO)])
def test_un_dueno_sin_ids_o_con_los_dos_falla(usuario_id, invitado_id):
    with pytest.raises(ValueError, match="exactamente un dueño"):
        Dueño(usuario_id, invitado_id)
    with pytest.raises(ValueError, match="exactamente un dueño"):
        replace(reserva(), usuario_id=usuario_id, invitado_id=invitado_id)


def test_clave_del_dueno_separa_usuarios_e_invitados():
    assert Dueño.de_usuario(USUARIO).clave == f"u:{USUARIO}"
    assert Dueño.de_invitado(INVITADO).clave == f"i:{INVITADO}"
    assert Dueño.de_usuario(INVITADO).clave != Dueño.de_invitado(INVITADO).clave


def test_reserva_de_un_invitado():
    s = solicitud(asiento(A1))
    r = Reserva.nueva(V.planificar(inventario(), s, AHORA), Dueño.de_invitado(INVITADO), K1, s.hash, AHORA, TTL)
    assert (r.usuario_id, r.invitado_id) == (None, INVITADO)
    assert r.dueño == Dueño.de_invitado(INVITADO) and r.dueño.es_invitado
    assert reserva().dueño == Dueño.de_usuario(USUARIO)


def test_evento_de_un_invitado_sin_usuario_ni_token():
    s = solicitud(asiento(A1))
    r = Reserva.nueva(V.planificar(inventario(), s, AHORA), Dueño.de_invitado(INVITADO), K1, s.hash, AHORA, TTL)
    creada = reserva_creada(replace(r, id=7), AHORA)
    assert creada.datos["usuario_id"] is None
    assert creada.datos["invitado"] is True
    assert str(INVITADO) not in repr(creada.datos)  # el id interno del invitado no sale de sales
    de_usuario = reserva_creada(replace(reserva(), id=8), AHORA)
    assert (de_usuario.datos["usuario_id"], de_usuario.datos["invitado"]) == (str(USUARIO), False)
