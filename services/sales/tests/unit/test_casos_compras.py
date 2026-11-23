"""Casos de uso de compras con dobles en memoria (sin base ni red), tareas 5.1–5.4."""

import copy
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal

import pytest
from fabricas import AHORA, OWNER

from sales.application.compras import (
    ActualizarCompra,
    AplicarResultadoDePago,
    ConsultarOrden,
    ConsultarPagosEnCurso,
    ConsultarTickets,
    IniciarCheckout,
)
from sales.application.reservas import ConsultarReserva
from sales.domain.compras import DatosDeEvento, EstadoIntento, EstadoOrden, ResultadoDePago
from sales.domain.errores import (
    ClaveIdempotenciaReutilizada,
    EventoNoALaVenta,
    OrdenNoEncontrada,
    PagosNoDisponible,
    PagosRechazo,
    ReservaNoEncontrada,
    ReservaNoPagable,
    TicketNoEncontrado,
)
from sales.domain.puertos import TicketVista
from sales.domain.reservas import ClaveIdempotencia, ItemReserva, Reserva
from sales.domain.valores import EstadoReserva, EstadoVenta, Precio, TipoSector

U1 = uuid.UUID("77777777-7777-4777-8777-777777777777")
U2 = uuid.UUID("88888888-8888-4888-8888-888888888888")
UI = "http://localhost:3003"


def clave() -> ClaveIdempotencia:
    return ClaveIdempotencia(uuid.uuid4())


class Reloj:
    def __init__(self):
        self.valor = AHORA

    def ahora(self):
        return self.valor


@dataclass
class Estado:
    reservas: dict = field(default_factory=dict)
    ordenes: dict = field(default_factory=dict)
    tickets: list = field(default_factory=list)
    outbox: list = field(default_factory=list)
    liberadas: list = field(default_factory=list)
    vendidas: list = field(default_factory=list)
    evento: DatosDeEvento | None = None


class Repo:
    def __init__(self, e: Estado):
        self.e = e

    # reservas
    def obtener(self, reserva_id):
        return self.e.reservas.get(reserva_id)

    bloquear_reserva = obtener

    def guardar_estado(self, reserva, ahora):
        self.e.reservas[reserva.id] = reserva

    def liberar_inventario(self, reserva, ahora):
        self.e.liberadas.append(reserva.id)

    def registrar_evento(self, evento):
        self.e.outbox.append(evento)

    # compras
    def datos_evento(self, evento_id):
        return self.e.evento if self.e.evento and self.e.evento.evento_id == evento_id else None

    def orden_por_clave(self, usuario_id, clave):
        return next((o for o in self.e.ordenes.values() if (o.usuario_id, o.clave) == (usuario_id, clave)), None)

    def orden_de_reserva(self, reserva_id):
        return next((o for o in self.e.ordenes.values() if o.reserva_id == reserva_id), None)

    def orden(self, orden_id):
        return self.e.ordenes.get(orden_id)

    bloquear_orden = orden

    def guardar_orden_nueva(self, orden):
        if self.orden_por_clave(orden.usuario_id, orden.clave):
            raise ClaveIdempotenciaReutilizada("clave")
        orden = replace(orden, id=900 + len(self.e.ordenes))
        self.e.ordenes[orden.id] = orden
        return orden

    def vincular_intento(self, orden_id, intento_id, checkout_url):
        o = self.e.ordenes[orden_id]
        if o.intento_pago_id is not None or o.estado is not EstadoOrden.PENDIENTE:
            return False
        self.e.ordenes[orden_id] = replace(o, intento_pago_id=intento_id, checkout_url=checkout_url)
        return True

    def guardar_estado_orden(self, orden, ahora):
        self.e.ordenes[orden.id] = orden

    def ordenes_en_curso(self, limite):
        return sorted(
            o.id
            for o in self.e.ordenes.values()
            if o.pendiente and self.e.reservas[o.reserva_id].estado is EstadoReserva.PROCESANDO_PAGO
        )[:limite]

    def confirmar_inventario(self, reserva, ahora):
        self.e.vendidas.append(reserva.id)

    def guardar_tickets(self, tickets):
        self.e.tickets.extend(tickets)


class Lectura:
    def __init__(self, e: Estado):
        self.e = e

    def obtener_orden(self, orden_id):
        return self.e.ordenes.get(orden_id)

    def tickets_de_orden(self, orden_id):
        return [_vista(t) for t in self.e.tickets if t.orden_id == orden_id]

    def tickets_de_usuario(self, usuario_id, limite):
        return [_vista(t) for t in self.e.tickets if t.usuario_id == usuario_id][:limite]

    def ticket_por_codigo(self, codigo):
        return next((_vista(t) for t in self.e.tickets if t.codigo == codigo), None)


def _vista(t) -> TicketVista:
    return TicketVista(
        t.codigo,
        t.estado.value,
        t.orden_id,
        t.evento_id,
        "Recital X",
        AHORA,
        t.sector_evento_id,
        "Campo",
        t.asiento_evento_id,
        None,
        None,
        str(t.precio_pagado),
        t.creado_en,
        usuario_id=t.usuario_id,
    )


class Mundo:
    """Estado en memoria con transacciones: un cambio se descarta si la unidad de trabajo falla."""

    def __init__(self):
        self.e = Estado(
            evento=DatosDeEvento(
                101,
                "Recital X",
                OWNER,
                EstadoVenta.HABILITADO,
                AHORA + timedelta(days=30),
                AHORA + timedelta(days=30, hours=3),
            )
        )
        self.reloj = Reloj()

    @contextmanager
    def uow(self):
        copia = copy.deepcopy(self.e)
        try:
            yield Repo(copia)
        except BaseException:
            raise
        else:
            self.e = copia

    @contextmanager
    def lectura(self):
        yield Lectura(self.e)

    def reserva(self, *, usuario=U1, creada=None, reserva_id=None, estado=EstadoReserva.PENDIENTE) -> Reserva:
        creada = creada or self.reloj.ahora()
        rid = reserva_id or 500 + len(self.e.reservas)
        items = (
            ItemReserva(
                11, "Platea", TipoSector.NUMERADO, 1, Precio.de("15000.00"), 11000 + rid, "A", 1, id=rid * 10 + 1
            ),
            ItemReserva(12, "Campo", TipoSector.GENERAL, 3, Precio.de("8000.00"), id=rid * 10 + 2),
        )
        r = Reserva(rid, 101, usuario, estado, creada, creada + timedelta(minutes=10), uuid.uuid4(), "h" * 64, items)
        self.e.reservas[rid] = r
        return r

    def checkout(self) -> IniciarCheckout:
        return IniciarCheckout(self.uow, sales_ui_url=UI, reloj=self.reloj)


class Pagos:
    """Payments falso e idempotente por clave: un intento por clave, con su estado configurable."""

    def __init__(self, *, fallar=None):
        self.intentos: dict[uuid.UUID, ResultadoDePago] = {}
        self.pedidos = []
        self.consultas = []
        self.fallar = list(fallar or [])
        self.circuito_abierto = False

    def _quizas_fallar(self):
        if self.fallar:
            raise self.fallar.pop(0)

    def crear_intento(self, pedido, clave):
        self.pedidos.append((pedido, clave))
        self._quizas_fallar()
        if clave not in self.intentos:
            iid = f"int-{len(self.intentos) + 1}"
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

    def poner(self, intento_id, estado, **kw):
        for k, i in self.intentos.items():
            if i.intento_id == intento_id:
                self.intentos[k] = replace(i, estado=EstadoIntento(estado), **kw)

    def consultar_intento(self, intento_id):
        self.consultas.append(intento_id)
        self._quizas_fallar()
        return next(i for i in self.intentos.values() if i.intento_id == intento_id)


@pytest.fixture
def m():
    return Mundo()


# --- 5.1 IniciarCheckout ---------------------------------------------------------------------


def test_orden_nueva(m):
    r, pagos, k = m.reserva(), Pagos(), clave()
    res = m.checkout().ejecutar(U1, r.id, k, pagos)
    assert res.nueva and res.orden.estado is EstadoOrden.PENDIENTE
    assert str(res.orden.monto_total) == "39000.00"
    assert res.orden.checkout_url == "http://localhost:3004/checkout/int-1"
    assert m.e.reservas[r.id].estado is EstadoReserva.PROCESANDO_PAGO
    pedido, enviada = pagos.pedidos[0]
    assert enviada == k.valor and pedido.return_url == f"{UI}/compra/{res.orden.id}" and pedido.vence_en == r.vence_en
    assert [e.tipo for e in m.e.outbox] == ["OrdenCreada"]


def test_recupera_la_orden_con_la_misma_y_con_otra_clave(m):
    r, pagos, k = m.reserva(), Pagos(), clave()
    primera = m.checkout().ejecutar(U1, r.id, k, pagos).orden
    for otra in (k, clave()):
        res = m.checkout().ejecutar(U1, r.id, otra, pagos)
        assert not res.nueva and res.orden == m.e.ordenes[primera.id]
    assert len(pagos.intentos) == 1 and len(pagos.pedidos) == 1
    assert [e.tipo for e in m.e.outbox] == ["OrdenCreada"]


def test_misma_clave_para_otra_reserva(m):
    k, pagos = clave(), Pagos()
    m.checkout().ejecutar(U1, m.reserva().id, k, pagos)
    otra = m.reserva()
    with pytest.raises(ClaveIdempotenciaReutilizada):
        m.checkout().ejecutar(U1, otra.id, k, pagos)
    assert m.e.reservas[otra.id].estado is EstadoReserva.PENDIENTE


def test_reserva_ajena_o_inexistente(m):
    r = m.reserva()
    for usuario, rid in ((U2, r.id), (U1, 999)):
        with pytest.raises(ReservaNoEncontrada):
            m.checkout().ejecutar(usuario, rid, clave(), Pagos())
    assert m.e.reservas[r.id].estado is EstadoReserva.PENDIENTE


def test_reserva_vencida_sin_tarea(m):
    r = m.reserva()
    m.reloj.valor = r.vence_en
    with pytest.raises(ReservaNoPagable):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos())
    assert not m.e.ordenes


def test_reserva_ya_vencida(m):
    r = m.reserva(estado=EstadoReserva.VENCIDA)
    with pytest.raises(ReservaNoPagable):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos())


@pytest.mark.parametrize("estado", [EstadoVenta.CANCELADO, EstadoVenta.SUSPENDIDO])
def test_evento_no_habilitado(m, estado):
    m.e.evento = replace(m.e.evento, estado=estado)
    r = m.reserva()
    with pytest.raises(EventoNoALaVenta):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos())
    assert m.e.reservas[r.id].estado is EstadoReserva.PENDIENTE and not m.e.ordenes


def test_payments_no_disponible_y_reintento(m):
    r, k = m.reserva(), clave()
    pagos = Pagos(fallar=[PagosNoDisponible("caído")])
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, r.id, k, pagos)
    (orden,) = m.e.ordenes.values()
    assert orden.intento_pago_id is None and m.e.reservas[r.id].estado is EstadoReserva.PROCESANDO_PAGO
    res = m.checkout().ejecutar(U1, r.id, clave(), pagos)
    assert not res.nueva and res.orden.checkout_url is not None
    assert {c for _, c in pagos.pedidos} == {k.valor}  # siempre la clave con la que se creó la orden


def test_payments_rechaza(m):
    r = m.reserva()
    with pytest.raises(PagosRechazo):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos(fallar=[PagosRechazo("422", 422)]))
    (orden,) = m.e.ordenes.values()
    assert orden.intento_pago_id is None


def test_orden_sin_intento_vencida_no_llama_a_payments(m):
    r = m.reserva()
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos(fallar=[PagosNoDisponible("x")]))
    m.reloj.valor = r.vence_en + timedelta(seconds=1)
    pagos = Pagos()
    with pytest.raises(ReservaNoPagable):
        m.checkout().ejecutar(U1, r.id, clave(), pagos)
    assert pagos.pedidos == []


def test_reserva_en_pago_vencida_con_intento_devuelve_la_orden(m):
    r, pagos = m.reserva(), Pagos()
    orden = m.checkout().ejecutar(U1, r.id, clave(), pagos).orden
    m.reloj.valor = r.vence_en + timedelta(minutes=5)
    assert m.checkout().ejecutar(U1, r.id, clave(), pagos).orden.checkout_url == orden.checkout_url


def test_transaccion_b_no_vincula_si_la_orden_ya_vencio(m):
    r = m.reserva()
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos(fallar=[PagosNoDisponible("x")]))
    (orden,) = m.e.ordenes.values()

    class Vencedora(Pagos):
        def crear_intento(self, pedido, k):
            resultado = super().crear_intento(pedido, k)
            m.e.ordenes[orden.id] = orden.vencer()  # la tarea la venció mientras payments respondía
            return resultado

    with pytest.raises(ReservaNoPagable):
        m.checkout().ejecutar(U1, r.id, clave(), Vencedora())
    assert m.e.ordenes[orden.id].intento_pago_id is None


def test_orden_pagada_se_devuelve(m):
    r, pagos = m.reserva(), Pagos()
    orden = m.checkout().ejecutar(U1, r.id, clave(), pagos).orden
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    AplicarResultadoDePago(m.uow, m.reloj).ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id))
    assert m.checkout().ejecutar(U1, r.id, clave(), pagos).orden.estado is EstadoOrden.PAGADA


# --- 5.2 AplicarResultadoDePago --------------------------------------------------------------


def en_pago(m, pagos=None):
    pagos = pagos or Pagos()
    r = m.reserva()
    orden = m.checkout().ejecutar(U1, r.id, clave(), pagos).orden
    return r, orden, pagos


def aplicar(m, orden, pagos):
    return AplicarResultadoDePago(m.uow, m.reloj).ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id))


def test_aprobado_confirma_y_emite_tickets(m):
    r, orden, pagos = en_pago(m)
    aprobado_en = AHORA + timedelta(minutes=3)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=aprobado_en)
    assert aplicar(m, orden, pagos) == "pagada"
    assert m.e.ordenes[orden.id].estado is EstadoOrden.PAGADA and m.e.ordenes[orden.id].pagada_en == aprobado_en
    assert m.e.reservas[r.id].estado is EstadoReserva.CONFIRMADA
    assert m.e.vendidas == [r.id] and len(m.e.tickets) == 4
    assert [e.tipo for e in m.e.outbox][-1] == "CompraConfirmada"


def test_ya_pagada_no_emite_otra_vez(m):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    aplicar(m, orden, pagos)
    assert aplicar(m, orden, pagos) == "sin_cambios"
    assert len(m.e.tickets) == 4 and [e.tipo for e in m.e.outbox].count("CompraConfirmada") == 1


def test_vencido_libera_y_vence(m):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "vencido")
    assert aplicar(m, orden, pagos) == "vencida"
    assert m.e.ordenes[orden.id].estado is EstadoOrden.VENCIDA
    assert m.e.reservas[r.id].estado is EstadoReserva.VENCIDA and m.e.liberadas == [r.id]
    assert [e.tipo for e in m.e.outbox][-1] == "ReservaVencida" and not m.e.tickets
    assert aplicar(m, orden, pagos) == "sin_cambios" and m.e.liberadas == [r.id]


@pytest.mark.parametrize("estado", ["pendiente", "en_gateway"])
def test_en_curso_no_cambia_nada(m, estado):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, estado)
    assert aplicar(m, orden, pagos) == "sin_cambios"
    assert m.e.ordenes[orden.id].pendiente and m.e.reservas[r.id].estado is EstadoReserva.PROCESANDO_PAGO


def test_monto_distinto_es_anomalia(m):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA, monto=Decimal("1.00"))
    assert aplicar(m, orden, pagos) == "anomalia"
    assert m.e.ordenes[orden.id].pendiente and not m.e.tickets


def test_otro_intento_es_anomalia(m):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    ajeno = replace(pagos.consultar_intento(orden.intento_pago_id), intento_id="int-x")
    assert AplicarResultadoDePago(m.uow, m.reloj).ejecutar(orden, ajeno) == "anomalia"
    assert not m.e.tickets


# --- 5.3 ConsultarPagosEnCurso y ActualizarCompra -------------------------------------------


def tarea(m):
    return ConsultarPagosEnCurso(m.uow, sales_ui_url=UI, reloj=m.reloj)


def test_tarea_aplica_aprobados_y_deja_los_en_curso(m):
    pagos = Pagos()
    _, aprobada, _ = en_pago(m, pagos)
    _, en_curso, _ = en_pago(m, pagos)
    pagos.poner(aprobada.intento_pago_id, "aprobado", aprobado_en=AHORA)
    pagos.poner(en_curso.intento_pago_id, "en_gateway")
    assert tarea(m).ejecutar(pagos) == 1
    assert m.e.ordenes[aprobada.id].estado is EstadoOrden.PAGADA and m.e.ordenes[en_curso.id].pendiente


def test_tarea_crea_el_intento_faltante_con_la_reserva_vigente(m):
    r = m.reserva()
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos(fallar=[PagosNoDisponible("x")]))
    pagos = Pagos()
    assert tarea(m).ejecutar(pagos) == 0
    (orden,) = m.e.ordenes.values()
    assert orden.checkout_url == "http://localhost:3004/checkout/int-1" and len(pagos.pedidos) == 1
    assert pagos.pedidos[0][1] == orden.clave


def test_tarea_vence_la_orden_sin_intento_con_la_reserva_vencida(m):
    r = m.reserva()
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos(fallar=[PagosNoDisponible("x")]))
    m.reloj.valor = r.vence_en
    pagos = Pagos()
    assert tarea(m).ejecutar(pagos) == 1
    (orden,) = m.e.ordenes.values()
    assert orden.estado is EstadoOrden.VENCIDA and m.e.reservas[r.id].estado is EstadoReserva.VENCIDA
    assert m.e.liberadas == [r.id] and pagos.pedidos == []


def test_una_falla_no_frena_las_demas(m):
    pagos = Pagos()
    _, primera, _ = en_pago(m, pagos)
    _, segunda, _ = en_pago(m, pagos)
    pagos.poner(segunda.intento_pago_id, "aprobado", aprobado_en=AHORA)
    pagos.fallar = [PagosNoDisponible("x")]  # falla la consulta de la primera
    assert tarea(m).ejecutar(pagos) == 1
    assert m.e.ordenes[primera.id].pendiente and m.e.ordenes[segunda.id].estado is EstadoOrden.PAGADA


def test_circuito_abierto_corta_el_ciclo(m):
    pagos = Pagos()
    en_pago(m, pagos)
    pagos.circuito_abierto = True
    consultas = len(pagos.consultas)
    assert tarea(m).ejecutar(pagos) == 0 and len(pagos.consultas) == consultas


def test_actualizar_compra_consulta_y_aplica(m):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    vista = ActualizarCompra(m.uow, m.lectura, m.reloj).ejecutar(orden.id, U1, False, pagos)
    assert vista.orden.estado is EstadoOrden.PAGADA and len(vista.tickets) == 4
    assert vista.reserva.id == r.id and vista.evento_nombre == "Recital X"


def test_actualizar_compra_con_payments_caido(m):
    r, orden, pagos = en_pago(m)
    pagos.fallar = [PagosNoDisponible("x")]
    vista = ActualizarCompra(m.uow, m.lectura, m.reloj).ejecutar(orden.id, U1, False, pagos)
    assert vista.orden.pendiente and vista.tickets == []


def test_actualizar_compra_ajena(m):
    _, orden, pagos = en_pago(m)
    with pytest.raises(OrdenNoEncontrada):
        ActualizarCompra(m.uow, m.lectura, m.reloj).ejecutar(orden.id, U2, False, pagos)


# --- 5.4 consultas ---------------------------------------------------------------------------


def test_consultar_orden(m):
    _, orden, _ = en_pago(m)
    consultar = ConsultarOrden(m.lectura)
    assert consultar.ejecutar(orden.id, U1, False).id == orden.id
    assert consultar.ejecutar(orden.id, U2, True).id == orden.id
    for usuario, oid in ((U2, orden.id), (U1, 999_999)):
        with pytest.raises(OrdenNoEncontrada):
            consultar.ejecutar(oid, usuario, False)


def test_consultar_tickets(m):
    _, orden, pagos = en_pago(m)
    tickets = ConsultarTickets(m.lectura)
    assert tickets.de_orden(orden.id, U1, False) == []
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    aplicar(m, orden, pagos)
    assert len(tickets.de_orden(orden.id, U1, False)) == 4
    assert len(tickets.de_orden(orden.id, U2, True)) == 4
    with pytest.raises(OrdenNoEncontrada):
        tickets.de_orden(orden.id, U2, False)
    assert len(tickets.de_usuario(U1)) == 4 and tickets.de_usuario(U2) == []


def test_consultar_reserva_informa_su_orden(m):
    r = m.reserva()
    consultar = ConsultarReserva(m.uow, m.reloj)
    assert consultar.ejecutar(r.id, U1, False).orden_id is None
    orden = m.checkout().ejecutar(U1, r.id, clave(), Pagos()).orden
    vista = consultar.ejecutar(r.id, U1, False)
    assert (vista.orden_id, vista.estado_efectivo, vista.checkout_url) == (
        orden.id,
        "PROCESANDO_PAGO",
        orden.checkout_url,
    )


# --- etapa1-sales-tickets: detalle por código ---------------------------------------------


def test_ticket_por_codigo(m):
    _, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    aplicar(m, orden, pagos)
    codigo = m.e.tickets[0].codigo
    tickets = ConsultarTickets(m.lectura)
    assert tickets.por_codigo(codigo, U1, False).codigo == codigo
    assert tickets.por_codigo(codigo, U2, True).codigo == codigo
    with pytest.raises(TicketNoEncontrado) as ajeno:
        tickets.por_codigo(codigo, U2, False)
    with pytest.raises(TicketNoEncontrado) as inexistente:
        tickets.por_codigo(uuid.uuid4(), U1, False)
    with pytest.raises(TicketNoEncontrado):
        tickets.por_codigo(codigo, None, False)
    assert str(ajeno.value) == str(inexistente.value) and str(codigo) not in str(ajeno.value)
