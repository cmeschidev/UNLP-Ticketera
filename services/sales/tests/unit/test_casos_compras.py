"""Casos de uso de compras con dobles en memoria (sin base ni red), tareas 5.1–5.4."""

import copy
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal

import pytest
from fabricas import AHORA, OWNER, CacheFalsa, config

from sales.application.compras import (
    ActualizarCompra,
    AplicarResultadoDePago,
    ConsultarOrden,
    ConsultarPagosEnCurso,
    ConsultarTickets,
    IniciarCheckout,
    VencerOrdenSinIntento,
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
from sales.domain.inventario import InventarioDeEvento
from sales.domain.invitados import TokenInvitado, hash_token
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
    tokens: dict = field(default_factory=dict)  # hash → TokenInvitado
    verificaciones: dict = field(default_factory=dict)  # reserva_id → VerificacionComprador
    envios: dict = field(default_factory=dict)  # (orden_id, canal) → EnvioDeConfirmacion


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

    def orden_por_clave(self, dueño, clave):
        return next((o for o in self.e.ordenes.values() if (o.dueño, o.clave) == (dueño, clave)), None)

    # invitados y verificación del comprador
    def token_por_hash(self, hash_token):
        return self.e.tokens.get(hash_token)

    def verificacion(self, reserva_id):
        return self.e.verificaciones.get(reserva_id)

    def guardar_verificacion(self, verificacion):
        self.e.verificaciones[verificacion.reserva_id] = verificacion

    def orden_de_reserva(self, reserva_id):
        return next((o for o in self.e.ordenes.values() if o.reserva_id == reserva_id), None)

    def orden(self, orden_id):
        return self.e.ordenes.get(orden_id)

    bloquear_orden = orden

    def guardar_orden_nueva(self, orden):
        if self.orden_por_clave(orden.dueño, orden.clave):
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

    # envíos de confirmación (etapa2-sales-compra-confirmada)
    def registrar_envios(self, envios):
        for envio in envios:
            self.e.envios.setdefault((envio.orden_id, envio.canal), envio)

    def reclamar_envios(self, ahora, limite, lease_hasta):
        from sales.domain.confirmaciones import EstadoEnvio

        listos = sorted(
            (e for e in self.e.envios.values() if e.estado is EstadoEnvio.PENDIENTE and e.proximo_intento_en <= ahora),
            key=lambda e: (e.proximo_intento_en, e.orden_id),
        )[:limite]
        for e in listos:
            self.e.envios[(e.orden_id, e.canal)] = replace(e, proximo_intento_en=lease_hasta)
        return listos

    def guardar_envio(self, envio):
        self.e.envios[(envio.orden_id, envio.canal)] = envio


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

    def token_por_hash(self, hash_token):
        return self.e.tokens.get(hash_token)

    def orden_por_codigo_compra(self, hash_codigo):
        return next((o for o in self.e.ordenes.values() if o.codigo_compra_hash == hash_codigo), None)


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
        invitado_id=t.invitado_id,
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

    def invitado(self, token="token-de-ana") -> uuid.UUID:
        """Un token de invitado vigente (24 h); devuelve el id de su fila."""
        fila = TokenInvitado(
            uuid.uuid4(), hash_token(token), self.reloj.ahora(), self.reloj.ahora() + timedelta(hours=24)
        )
        self.e.tokens[fila.hash] = fila
        return fila.id

    def reserva_de_invitado(self, invitado_id, **kw) -> Reserva:
        r = replace(self.reserva(**kw), usuario_id=None, invitado_id=invitado_id)
        self.e.reservas[r.id] = r
        return r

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


def test_reserva_vigente_puede_pagar_tras_el_cierre_de_venta(m):
    """Las reservas ya creadas no cambian: el checkout solo exige reserva vigente y evento HABILITADO."""
    inicio = AHORA + timedelta(days=30)
    m.reloj.valor = inicio - timedelta(minutes=30)
    r = m.reserva(creada=inicio - timedelta(minutes=35))
    pagos = Pagos()

    res = m.checkout().ejecutar(U1, r.id, clave(), pagos)

    assert res.orden.estado is EstadoOrden.PENDIENTE
    assert m.e.reservas[r.id].estado is EstadoReserva.PROCESANDO_PAGO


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
    assert vista.evento is m.e.evento  # fecha, lugar e imagen para el banner de la página


def test_actualizar_compra_con_payments_caido(m):
    r, orden, pagos = en_pago(m)
    pagos.fallar = [PagosNoDisponible("x")]
    vista = ActualizarCompra(m.uow, m.lectura, m.reloj).ejecutar(orden.id, U1, False, pagos)
    assert vista.orden.pendiente and vista.tickets == []
    assert vista.evento.nombre == "Recital X"  # el banner no depende de payments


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


# --- etapa2-sales-checkout-invitado: checkout y consultas de un invitado (tareas 5.2–5.4) ---------

TOKEN = "token-de-ana"


def _verificado(m, reserva, email="ana@example.com"):
    from sales.domain.comprador import DatosDeComprador, VerificacionComprador

    datos = DatosDeComprador.crear("Ana", "Pérez", email, "+5492215550101")
    v = VerificacionComprador.nueva(reserva.id, datos, m.reloj.ahora()).verificada_sin_codigo(m.reloj.ahora())
    m.e.verificaciones[reserva.id] = v
    return datos


def _invitado_con_reserva(m, verificado=True):
    r = m.reserva_de_invitado(m.invitado(TOKEN))
    datos = _verificado(m, r) if verificado else None
    return r, datos


def _como_invitado(token=TOKEN, usuario=None, puede=True):
    from sales.application.compras import QuienPaga

    return QuienPaga(usuario_id=usuario, puede_comprar=puede, token_invitado=token)


def test_checkout_de_un_invitado_verificado(m):
    r, datos = _invitado_con_reserva(m)
    pagos = Pagos()
    res = m.checkout().ejecutar(_como_invitado(), r.id, clave(), pagos)
    assert res.nueva and res.orden.usuario_id is None and res.orden.invitado_id == r.invitado_id
    assert res.orden.comprador == datos
    ((pedido, _),) = pagos.pedidos
    assert pedido.cliente_id == f"invitado:{res.orden.id}"
    assert pedido.return_url == f"{UI}/compra/{res.orden.id}"
    assert m.e.reservas[r.id].estado is EstadoReserva.PROCESANDO_PAGO


def test_checkout_de_un_invitado_sin_verificar_o_sin_datos(m):
    from sales.domain.comprador import DatosDeComprador, VerificacionComprador
    from sales.domain.errores import CompradorNoVerificado

    r, _ = _invitado_con_reserva(m, verificado=False)
    with pytest.raises(CompradorNoVerificado):
        m.checkout().ejecutar(_como_invitado(), r.id, clave(), Pagos())
    datos = DatosDeComprador.crear("Ana", "Pérez", "ana@example.com")
    m.e.verificaciones[r.id] = VerificacionComprador.nueva(r.id, datos, m.reloj.ahora())
    with pytest.raises(CompradorNoVerificado):
        m.checkout().ejecutar(_como_invitado(), r.id, clave(), Pagos())
    assert not m.e.ordenes and m.e.reservas[r.id].estado is EstadoReserva.PENDIENTE


def test_checkout_con_token_ajeno_o_sin_credenciales(m):
    from sales.domain.errores import InvitadoNoIdentificado

    r, _ = _invitado_con_reserva(m)
    m.invitado("token-de-otro")
    with pytest.raises(ReservaNoEncontrada):
        m.checkout().ejecutar(_como_invitado("token-de-otro"), r.id, clave(), Pagos())
    for token in (None, "desconocido"):
        with pytest.raises(InvitadoNoIdentificado):
            m.checkout().ejecutar(_como_invitado(token), r.id, clave(), Pagos())
    assert not m.e.ordenes


def test_reserva_de_usuario_con_solo_un_token(m):
    m.invitado(TOKEN)
    r = m.reserva(usuario=U1)
    with pytest.raises(ReservaNoEncontrada):
        m.checkout().ejecutar(_como_invitado(), r.id, clave(), Pagos())


def test_usuario_sin_customer_no_paga_su_reserva(m):
    from sales.domain.errores import CompraNoPermitida

    r = m.reserva(usuario=U1)
    with pytest.raises(CompraNoPermitida):
        m.checkout().ejecutar(_como_invitado(None, usuario=U1, puede=False), r.id, clave(), Pagos())


def test_sesion_de_customer_paga_como_invitado(m):
    r, _ = _invitado_con_reserva(m)
    pagos = Pagos()
    res = m.checkout().ejecutar(_como_invitado(usuario=U2), r.id, clave(), pagos)
    assert res.orden.usuario_id is None and res.orden.invitado_id == r.invitado_id
    assert pagos.pedidos[0][0].cliente_id == f"invitado:{res.orden.id}"


def test_misma_clave_en_dos_reservas_del_invitado(m):
    invitado = m.invitado(TOKEN)
    r1, r2 = m.reserva_de_invitado(invitado), m.reserva_de_invitado(invitado)
    _verificado(m, r1)
    _verificado(m, r2)
    k = clave()
    m.checkout().ejecutar(_como_invitado(), r1.id, k, Pagos())
    with pytest.raises(ClaveIdempotenciaReutilizada):
        m.checkout().ejecutar(_como_invitado(), r2.id, k, Pagos())


def test_checkout_repetido_del_invitado_devuelve_la_misma_orden(m):
    r, _ = _invitado_con_reserva(m)
    pagos = Pagos()
    primera = m.checkout().ejecutar(_como_invitado(), r.id, clave(), pagos).orden
    otra = m.checkout().ejecutar(_como_invitado(), r.id, clave(), pagos)
    assert not otra.nueva and otra.orden.id == primera.id and len(pagos.pedidos) == 1


def _compra_de_invitado_pagada(m):
    r, _ = _invitado_con_reserva(m)
    pagos = Pagos()
    orden = m.checkout().ejecutar(_como_invitado(), r.id, clave(), pagos).orden
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    assert AplicarResultadoDePago(m.uow, m.reloj).ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id)) == (
        "pagada"
    )
    return r, orden, pagos


def test_pago_aprobado_de_un_invitado(m):
    r, orden, _ = _compra_de_invitado_pagada(m)
    assert len(m.e.tickets) == 4
    assert all(t.usuario_id is None and t.invitado_id == r.invitado_id for t in m.e.tickets)
    confirmada = next(e for e in m.e.outbox if e.tipo == "CompraConfirmada")
    assert confirmada.datos["invitado"] is True and confirmada.datos["usuario_id"] is None


def test_consultas_de_un_invitado(m):
    _, orden, pagos = _compra_de_invitado_pagada(m)
    assert ConsultarOrden(m.lectura, m.reloj).ejecutar(orden.id, None, False, TOKEN).id == orden.id
    tickets = ConsultarTickets(m.lectura, reloj=m.reloj).de_orden(orden.id, None, False, TOKEN)
    assert len(tickets) == 4
    uno = ConsultarTickets(m.lectura, reloj=m.reloj).por_codigo(tickets[0].codigo, None, False, TOKEN)
    assert uno.codigo == tickets[0].codigo
    vista = ActualizarCompra(m.uow, m.lectura, m.reloj).ejecutar(orden.id, None, False, pagos, TOKEN)
    assert vista.orden.estado is EstadoOrden.PAGADA and len(vista.tickets) == 4
    # Admin, sí; otro token, un usuario cualquiera o el token vencido, no.
    assert ConsultarOrden(m.lectura, m.reloj).ejecutar(orden.id, U1, True).id == orden.id
    m.invitado("token-de-otro")
    for usuario, token in ((None, "token-de-otro"), (U1, None), (None, None)):
        with pytest.raises(OrdenNoEncontrada):
            ConsultarOrden(m.lectura, m.reloj).ejecutar(orden.id, usuario, False, token)
        with pytest.raises(OrdenNoEncontrada):
            ConsultarTickets(m.lectura, reloj=m.reloj).de_orden(orden.id, usuario, False, token)
        with pytest.raises(TicketNoEncontrado):
            ConsultarTickets(m.lectura, reloj=m.reloj).por_codigo(tickets[0].codigo, usuario, False, token)
        with pytest.raises(OrdenNoEncontrada):
            ActualizarCompra(m.uow, m.lectura, m.reloj).ejecutar(orden.id, usuario, False, pagos, token)
    m.reloj.valor += timedelta(hours=25)
    with pytest.raises(OrdenNoEncontrada):
        ConsultarOrden(m.lectura, m.reloj).ejecutar(orden.id, None, False, TOKEN)


# --- etapa2-sales-compra-confirmada: código de compra y envíos con el pago aprobado (tarea 4.1) ----


def test_pago_aprobado_de_un_invitado_asigna_el_codigo_y_encola_los_envios(m):
    from sales.domain.codigo_compra import CLAVE_DESARROLLO, CodigosDeCompra
    from sales.domain.confirmaciones import Canal, EstadoEnvio

    _, orden, _ = _compra_de_invitado_pagada(m)
    pagada = m.e.ordenes[orden.id]
    assert pagada.codigo_compra_hash == CodigosDeCompra(CLAVE_DESARROLLO).hash_de_orden(orden.id)
    assert sorted((c.value, e.estado) for (_, c), e in m.e.envios.items()) == [
        ("email", EstadoEnvio.PENDIENTE),
        ("sms", EstadoEnvio.PENDIENTE),
    ]
    assert m.e.envios[(orden.id, Canal.EMAIL)].proximo_intento_en == m.reloj.ahora()


def test_pago_aprobado_de_un_usuario_sin_codigo(m):
    r, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    from structlog.testing import capture_logs

    with capture_logs() as logs:
        assert aplicar(m, orden, pagos) == "pagada"
    assert m.e.ordenes[orden.id].codigo_compra_hash is None
    assert m.e.envios == {}  # la orden no tiene los datos de la cuenta
    assert ("confirmacion_sin_email", orden.id) in [(e["event"], e.get("orden_id")) for e in logs]


def test_pago_aprobado_de_un_usuario_con_cuenta(m):
    from dataclasses import replace as _replace

    from sales.domain.comprador import DatosDeCuenta
    from sales.domain.confirmaciones import Canal

    r, orden, pagos = en_pago(m)
    m.e.ordenes[orden.id] = _replace(m.e.ordenes[orden.id], cuenta=DatosDeCuenta("Juan", "juan@example.com"))
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    aplicar(m, orden, pagos)
    assert list(m.e.envios) == [(orden.id, Canal.EMAIL)]


def test_codigo_con_la_clave_configurada(m):
    from sales.domain.codigo_compra import CodigosDeCompra

    r, _ = _invitado_con_reserva(m)
    pagos = Pagos()
    orden = m.checkout().ejecutar(_como_invitado(), r.id, clave(), pagos).orden
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    codigos = CodigosDeCompra("otra-clave")
    AplicarResultadoDePago(m.uow, m.reloj, codigos=codigos).ejecutar(
        orden, pagos.consultar_intento(orden.intento_pago_id)
    )
    assert m.e.ordenes[orden.id].codigo_compra_hash == codigos.hash_de_orden(orden.id)


def test_monto_distinto_sin_codigo_ni_envios(m):
    r, _ = _invitado_con_reserva(m)
    pagos = Pagos()
    orden = m.checkout().ejecutar(_como_invitado(), r.id, clave(), pagos).orden
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA, monto=Decimal("1.00"))
    assert AplicarResultadoDePago(m.uow, m.reloj).ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id)) == (
        "anomalia"
    )
    assert m.e.ordenes[orden.id].codigo_compra_hash is None and m.e.envios == {}


def test_resultado_aplicado_dos_veces_un_envio_por_canal(m):
    _, orden, pagos = _compra_de_invitado_pagada(m)
    AplicarResultadoDePago(m.uow, m.reloj).ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id))
    assert len(m.e.envios) == 2


# --- etapa2-sales-compra-confirmada: datos de la cuenta en el checkout con sesión (tarea 4.2) -----


class CuentasFalsas:
    def __init__(self, datos=None):
        from sales.domain.comprador import DatosDeCuenta

        self.datos = datos if datos is not None else DatosDeCuenta("Juan Pérez", "juan@example.com")
        self.llamadas: list[str] = []

    def datos_de(self, access_token):
        self.llamadas.append(access_token)
        return self.datos or None


def _con_sesion(usuario=U1, token="tok-juan"):
    from sales.application.compras import QuienPaga

    return QuienPaga(usuario_id=usuario, access_token=token)


def test_checkout_con_sesion_guarda_los_datos_de_la_cuenta(m):
    cuentas = CuentasFalsas()
    r = m.reserva()
    caso = IniciarCheckout(m.uow, sales_ui_url=UI, reloj=m.reloj, cuentas=cuentas)
    orden = caso.ejecutar(_con_sesion(), r.id, clave(), Pagos()).orden
    assert cuentas.llamadas == ["tok-juan"]
    assert (orden.email_comprador, orden.nombre_comprador) == ("juan@example.com", "Juan Pérez")
    assert m.e.ordenes[orden.id].cuenta == cuentas.datos


def test_checkout_con_identity_caido_sigue_sin_datos(m):
    cuentas = CuentasFalsas(datos=False)
    r = m.reserva()
    caso = IniciarCheckout(m.uow, sales_ui_url=UI, reloj=m.reloj, cuentas=cuentas)
    res = caso.ejecutar(_con_sesion(), r.id, clave(), Pagos())
    assert res.nueva and res.orden.cuenta is None and res.orden.email_comprador is None


def test_reintento_del_checkout_no_vuelve_a_llamar_a_identity(m):
    cuentas = CuentasFalsas()
    r = m.reserva()
    caso = IniciarCheckout(m.uow, sales_ui_url=UI, reloj=m.reloj, cuentas=cuentas)
    k, pagos = clave(), Pagos()
    primera = caso.ejecutar(_con_sesion(), r.id, k, pagos).orden
    otra = caso.ejecutar(_con_sesion(), r.id, k, pagos)
    assert not otra.nueva and otra.orden.cuenta == primera.cuenta and len(cuentas.llamadas) == 1


def test_checkout_de_un_invitado_no_llama_a_identity(m):
    cuentas = CuentasFalsas()
    r, datos = _invitado_con_reserva(m)
    caso = IniciarCheckout(m.uow, sales_ui_url=UI, reloj=m.reloj, cuentas=cuentas)
    orden = caso.ejecutar(_como_invitado(), r.id, clave(), Pagos()).orden
    assert cuentas.llamadas == [] and orden.comprador == datos and orden.cuenta is None


def test_customer_que_paga_una_reserva_de_invitado_no_guarda_su_cuenta(m):
    from sales.application.compras import QuienPaga

    cuentas = CuentasFalsas()
    r, datos = _invitado_con_reserva(m)
    caso = IniciarCheckout(m.uow, sales_ui_url=UI, reloj=m.reloj, cuentas=cuentas)
    quien = QuienPaga(usuario_id=U2, token_invitado=TOKEN, access_token="tok-otro")
    orden = caso.ejecutar(quien, r.id, clave(), Pagos()).orden
    assert orden.comprador == datos and orden.cuenta is None


# --- etapa2-sales-compra-confirmada: tarea de confirmaciones (tarea 4.3) ---------------------------


class NotificadorFalso:
    def __init__(self, falla=None):
        self.falla = falla
        self.pedidos = []

    def enviar_confirmacion(self, pedido):
        self.pedidos.append(pedido)
        if self.falla is not None:
            raise self.falla


def _confirmaciones(m):
    from sales.application.compras import EnviarConfirmaciones

    return EnviarConfirmaciones(m.uow, m.lectura, sales_ui_url=UI, reloj=m.reloj)


def test_confirmaciones_aceptadas_quedan_enviadas(m):
    from sales.domain.confirmaciones import EstadoEnvio

    _, orden, _ = _compra_de_invitado_pagada(m)
    notificador = NotificadorFalso()
    assert _confirmaciones(m).ejecutar(notificador) == 2
    assert sorted(p.clave for p in notificador.pedidos) == [f"{orden.id}-email", f"{orden.id}-sms"]
    assert {e.estado for e in m.e.envios.values()} == {EstadoEnvio.ENVIADO}
    assert {e.enviado_en for e in m.e.envios.values()} == {m.reloj.ahora()}
    assert _confirmaciones(m).ejecutar(notificador) == 0 and len(notificador.pedidos) == 2


def test_mail_y_sms_de_la_misma_orden_llevan_el_mismo_codigo(m):
    from sales.domain.codigo_compra import CLAVE_DESARROLLO, CodigosDeCompra, formatear

    _, orden, _ = _compra_de_invitado_pagada(m)
    notificador = NotificadorFalso()
    _confirmaciones(m).ejecutar(notificador)
    codigos = {p.parametros["codigo_compra"] for p in notificador.pedidos}
    assert codigos == {formatear(CodigosDeCompra(CLAVE_DESARROLLO).codigo(orden.id))}
    assert {p.parametros["link"] for p in notificador.pedidos} == {
        f"{UI}/mi-compra?orden={orden.id}&codigo={codigos.pop()}"
    }


def test_notifications_caido_suma_un_intento_con_backoff(m):
    from sales.domain.confirmaciones import EstadoEnvio, espera
    from sales.domain.errores import NotificacionesNoDisponibles

    _compra_de_invitado_pagada(m)
    assert _confirmaciones(m).ejecutar(NotificadorFalso(NotificacionesNoDisponibles("caído"))) == 0
    for e in m.e.envios.values():
        assert (e.estado, e.intentos, e.ultimo_error) == (EstadoEnvio.PENDIENTE, 1, "NOTIFICATIONS_UNAVAILABLE")
        assert e.proximo_intento_en == m.reloj.ahora() + espera(1)
    otro = NotificadorFalso()
    assert _confirmaciones(m).ejecutar(otro) == 0 and otro.pedidos == []  # todavía no toca
    m.reloj.valor += espera(1)
    assert _confirmaciones(m).ejecutar(otro) == 2


def test_al_vigesimo_fallo_queda_fallido_y_se_registra(m):
    from dataclasses import replace as _replace

    from structlog.testing import capture_logs

    from sales.domain.confirmaciones import MAX_INTENTOS, Canal, EstadoEnvio
    from sales.domain.errores import NotificacionesNoDisponibles

    _, orden, _ = _compra_de_invitado_pagada(m)
    clave_email = (orden.id, Canal.EMAIL)
    m.e.envios[clave_email] = _replace(m.e.envios[clave_email], intentos=MAX_INTENTOS - 1)
    with capture_logs() as logs:
        _confirmaciones(m).ejecutar(NotificadorFalso(NotificacionesNoDisponibles("caído")))
    assert m.e.envios[clave_email].estado is EstadoEnvio.FALLIDO
    assert m.e.envios[(orden.id, Canal.SMS)].estado is EstadoEnvio.PENDIENTE
    fallidas = [e for e in logs if e["event"] == "confirmacion_fallida"]
    assert [(e["orden_id"], e["canal"], e["intentos"]) for e in fallidas] == [(orden.id, "email", MAX_INTENTOS)]
    assert all("codigo" not in str(e) for e in logs)


def test_un_envio_que_no_se_puede_armar_no_frena_a_los_demas(m):
    from sales.domain.confirmaciones import Canal, EnvioDeConfirmacion, EstadoEnvio

    _, orden, _ = _compra_de_invitado_pagada(m)
    m.e.envios[(4242, Canal.EMAIL)] = EnvioDeConfirmacion.nuevo(4242, Canal.EMAIL, m.reloj.ahora())
    assert _confirmaciones(m).ejecutar(NotificadorFalso()) == 2
    assert m.e.envios[(4242, Canal.EMAIL)].ultimo_error == "ORDER_NOT_FOUND"
    assert m.e.envios[(orden.id, Canal.EMAIL)].estado is EstadoEnvio.ENVIADO


def test_confirmacion_de_un_usuario_con_link_a_la_compra(m):
    from dataclasses import replace as _replace

    from sales.domain.comprador import DatosDeCuenta

    r, orden, pagos = en_pago(m)
    m.e.ordenes[orden.id] = _replace(m.e.ordenes[orden.id], cuenta=DatosDeCuenta("Juan", "juan@example.com"))
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    aplicar(m, orden, pagos)
    notificador = NotificadorFalso()
    assert _confirmaciones(m).ejecutar(notificador) == 1
    (pedido,) = notificador.pedidos
    assert pedido.destinatario == {"email": "juan@example.com"}
    assert pedido.parametros["link"] == f"{UI}/compra/{orden.id}" and "codigo_compra" not in pedido.parametros


# --- etapa2-sales-compra-confirmada: "Ver mi compra" (tarea 4.4) ----------------------------------


class LimitadorFalso:
    def __init__(self, maximo=5):
        self.maximo = maximo
        self.cuentas: dict[str, int] = {}
        self.intentos = []

    def intentar(self, ip, email, orden_id):
        from sales.domain.errores import DemasiadosIntentos

        claves = [f"ip:{ip}"] + ([f"email:{email}"] if email else [f"orden:{orden_id}"])
        self.intentos.append((ip, email, orden_id))
        for c in claves:
            self.cuentas[c] = self.cuentas.get(c, 0) + 1
        if any(self.cuentas[c] > self.maximo for c in claves):
            raise DemasiadosIntentos(900)
        return claves

    def devolver(self, recibo):
        for c in recibo:
            self.cuentas[c] -= 1


def _mi_compra(m, limitador=None):
    from sales.application.compras import ConsultarCompraPorCodigo

    return ConsultarCompraPorCodigo(m.lectura, limitador or LimitadorFalso())


def _codigo(orden_id):
    from sales.domain.codigo_compra import CLAVE_DESARROLLO, CodigosDeCompra, formatear

    return formatear(CodigosDeCompra(CLAVE_DESARROLLO).codigo(orden_id))


def test_ver_mi_compra_por_email_y_codigo(m):
    _, orden, _ = _compra_de_invitado_pagada(m)
    email = m.e.ordenes[orden.id].email_comprador
    codigo = _codigo(orden.id).replace("-", "").lower()
    compra = _mi_compra(m).ejecutar(codigo, email=email.upper(), ip="1.1.1.1")
    assert compra.orden.id == orden.id and compra.orden.estado is EstadoOrden.PAGADA
    assert compra.tickets and compra.evento_nombre == compra.tickets[0].evento_nombre


def test_ver_mi_compra_por_orden_y_codigo(m):
    _, orden, _ = _compra_de_invitado_pagada(m)
    compra = _mi_compra(m).ejecutar(_codigo(orden.id), orden_id=orden.id, ip="1.1.1.1")
    assert compra.orden.id == orden.id


def test_ver_mi_compra_falla_igual_en_todos_los_casos(m):
    from sales.domain.errores import CompraNoEncontrada

    _, orden, _ = _compra_de_invitado_pagada(m)
    email = m.e.ordenes[orden.id].email_comprador
    otro_codigo = _codigo(orden.id + 1)
    casos = [
        dict(codigo=otro_codigo, email=email),
        dict(codigo=_codigo(orden.id), email="otro@example.com"),
        dict(codigo=otro_codigo, orden_id=orden.id),
        dict(codigo=_codigo(orden.id), orden_id=orden.id + 1),
        dict(codigo="no-es-un-codigo", email=email),
    ]
    mensajes = set()
    for caso in casos:
        with pytest.raises(CompraNoEncontrada) as exc:
            _mi_compra(m).ejecutar(caso.pop("codigo"), ip="1.1.1.1", **caso)
        mensajes.add(str(exc.value))
    assert mensajes == {"No encontramos una compra con esos datos"}


def test_ver_mi_compra_no_muestra_ordenes_de_usuario_ni_sin_pagar(m):
    from dataclasses import replace as _replace

    from sales.domain.errores import CompraNoEncontrada

    r, orden_usuario, pagos = en_pago(m)
    pagos.poner(orden_usuario.intento_pago_id, "aprobado", aprobado_en=AHORA)
    aplicar(m, orden_usuario, pagos)
    with pytest.raises(CompraNoEncontrada):
        _mi_compra(m).ejecutar(_codigo(orden_usuario.id), orden_id=orden_usuario.id)
    _, orden, _ = _compra_de_invitado_pagada(m)
    m.e.ordenes[orden.id] = _replace(m.e.ordenes[orden.id], estado=EstadoOrden.PENDIENTE)
    with pytest.raises(CompraNoEncontrada):
        _mi_compra(m).ejecutar(_codigo(orden.id), orden_id=orden.id)


def test_ver_mi_compra_solo_cuenta_los_fallos(m):
    from sales.domain.errores import CompraNoEncontrada

    _, orden, _ = _compra_de_invitado_pagada(m)
    limitador = LimitadorFalso()
    caso = _mi_compra(m, limitador)
    for _ in range(10):
        caso.ejecutar(_codigo(orden.id), orden_id=orden.id, ip="1.1.1.1")
    assert limitador.cuentas == {"ip:1.1.1.1": 0, f"orden:{orden.id}": 0}
    with pytest.raises(CompraNoEncontrada):
        caso.ejecutar(_codigo(orden.id + 1), orden_id=orden.id, ip="1.1.1.1")
    assert limitador.cuentas["ip:1.1.1.1"] == 1


def test_ver_mi_compra_por_encima_del_limite_no_consulta(m):
    from sales.domain.errores import CompraNoEncontrada, DemasiadosIntentos

    _, orden, _ = _compra_de_invitado_pagada(m)
    limitador = LimitadorFalso(maximo=5)
    caso = _mi_compra(m, limitador)
    for _ in range(5):
        with pytest.raises(CompraNoEncontrada):
            caso.ejecutar(_codigo(orden.id + 1), orden_id=orden.id, ip="1.1.1.1")
    consultas = []
    original = m.lectura

    def lectura_espiada():
        consultas.append(1)
        return original()

    caso.lectura = lectura_espiada
    with pytest.raises(DemasiadosIntentos):
        caso.ejecutar(_codigo(orden.id), orden_id=orden.id, ip="1.1.1.1")  # aunque el código sea correcto
    assert consultas == []


def test_ver_mi_compra_pide_email_u_orden(m):
    with pytest.raises(ValueError):
        _mi_compra(m).ejecutar("K7QF-M2XP-9R")
    with pytest.raises(ValueError):
        _mi_compra(m).ejecutar("K7QF-M2XP-9R", email="a@example.com", orden_id=1)


# --- write-through de la disponibilidad (etapa2-sales-cache-disponibilidad) --------------------


@contextmanager
def lectura_inventario():
    """Lectura del inventario: alcanza con que exista el evento de la reserva."""

    class R:
        def obtener(self, evento_id):
            return InventarioDeEvento.desde_configuracion(config(evento_id))

    yield R()


def con_cache(cache):
    return {"lectura_inventario": lectura_inventario, "cache": cache}


@pytest.mark.parametrize(("estado", "desenlace"), [("aprobado", "pagada"), ("vencido", "vencida")])
def test_aplicar_refresca_al_pagar_y_al_vencer(m, estado, desenlace):
    _, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, estado, aprobado_en=AHORA)
    cache = CacheFalsa()
    aplicar_ = AplicarResultadoDePago(m.uow, m.reloj, **con_cache(cache))
    assert aplicar_.ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id)) == desenlace
    assert cache.escrituras == ["101"]

    # Repetido: sin cambios, no refresca otra vez.
    assert aplicar_.ejecutar(orden, pagos.consultar_intento(orden.intento_pago_id)) == "sin_cambios"
    assert cache.escrituras == ["101"]


@pytest.mark.parametrize("estado", ["pendiente", "en_gateway"])
def test_aplicar_sin_cambios_no_refresca(m, estado):
    _, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, estado)
    cache = CacheFalsa()
    resultado = pagos.consultar_intento(orden.intento_pago_id)
    assert AplicarResultadoDePago(m.uow, m.reloj, **con_cache(cache)).ejecutar(orden, resultado) == "sin_cambios"
    assert cache.escrituras == []


def test_aplicar_anomalia_no_refresca(m):
    _, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA, monto=Decimal("1.00"))
    cache = CacheFalsa()
    resultado = pagos.consultar_intento(orden.intento_pago_id)
    assert AplicarResultadoDePago(m.uow, m.reloj, **con_cache(cache)).ejecutar(orden, resultado) == "anomalia"
    assert cache.escrituras == []


def test_tarea_pasa_la_cache_al_aplicar_y_al_vencer_sin_intento(m):
    pagos = Pagos()
    _, aprobada, _ = en_pago(m, pagos)
    pagos.poner(aprobada.intento_pago_id, "aprobado", aprobado_en=AHORA)
    sin_intento = m.reserva()
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, sin_intento.id, clave(), Pagos(fallar=[PagosNoDisponible("x")]))
    m.reloj.valor = sin_intento.vence_en

    cache = CacheFalsa()
    caso = ConsultarPagosEnCurso(m.uow, sales_ui_url=UI, reloj=m.reloj, **con_cache(cache))
    assert caso.ejecutar(pagos) == 2
    assert cache.escrituras == ["101", "101"]


def test_vencer_orden_sin_intento_no_refresca_si_no_vencio(m):
    r = m.reserva()
    with pytest.raises(PagosNoDisponible):
        m.checkout().ejecutar(U1, r.id, clave(), Pagos(fallar=[PagosNoDisponible("x")]))
    (orden,) = m.e.ordenes.values()
    cache = CacheFalsa()
    assert VencerOrdenSinIntento(m.uow, m.reloj, **con_cache(cache)).ejecutar(orden) is False  # reserva vigente
    assert cache.escrituras == []
    m.reloj.valor = r.vence_en
    assert VencerOrdenSinIntento(m.uow, m.reloj, **con_cache(cache)).ejecutar(orden) is True
    assert cache.escrituras == ["101"]


def test_actualizar_compra_pasa_la_cache(m):
    _, orden, pagos = en_pago(m)
    pagos.poner(orden.intento_pago_id, "aprobado", aprobado_en=AHORA)
    cache = CacheFalsa()
    ActualizarCompra(m.uow, m.lectura, m.reloj, **con_cache(cache)).ejecutar(orden.id, U1, False, pagos)
    assert cache.escrituras == ["101"]
