"""Casos de uso de reservas con dobles en memoria (sin base ni Redis)."""

import uuid
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from datetime import timedelta

import pytest
from fabricas import AHORA, config, sector_general, sector_numerado

from sales.application.reservas import (
    ConsultarReserva,
    ListarReservasDelUsuario,
    ReservarEntradas,
    VencerReservas,
    token_de_locks,
)
from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaReutilizada,
    CupoInsuficiente,
    EventoNoALaVenta,
    EventoNoEncontrado,
    ReservaNoEncontrada,
    ReservaOcupada,
)
from sales.domain.inventario import InventarioDeEvento
from sales.domain.puertos import LocksTomados
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado
from sales.domain.valores import EstadoAsiento, EstadoReserva, EstadoVenta, ResultadoIntento

PLATEA, CAMPO = "11", "12"
A1, A2 = "11000", "11001"
U1 = uuid.UUID("77777777-7777-4777-8777-777777777777")


class Reloj:
    def __init__(self):
        self.valor = AHORA

    def ahora(self):
        return self.valor


class Base:
    """Estado en memoria: un evento, sus asientos y cupos, las reservas y el outbox."""

    def __init__(self, inventario: InventarioDeEvento):
        self.inventario = inventario
        self.asientos = {
            a.asiento_evento_id: (EstadoAsiento.DISPONIBLE, None) for s in inventario.sectores for a in s.asientos
        }
        self.reservado = {s.sector_evento_id: 0 for s in inventario.sectores}
        self.reservas = {}
        self.outbox = []
        self.fallar_en: str | None = None  # nombre de método que lanza ReservaOcupada

    def foto(self) -> InventarioDeEvento:
        sectores = tuple(
            replace(
                s,
                cantidad_reservada=self.reservado[s.sector_evento_id],
                asientos=tuple(replace(a, estado=self.asientos[a.asiento_evento_id][0]) for a in s.asientos),
            )
            for s in self.inventario.sectores
        )
        return replace(self.inventario, sectores=sectores)


class Repo:
    def __init__(self, base: Base):
        self.b = base
        self.cambios = []

    def _quizas_fallar(self, metodo):
        if self.b.fallar_en == metodo:
            raise ReservaOcupada("lock_timeout")

    def bloquear_clave(self, usuario_id, clave):
        self._quizas_fallar("bloquear_clave")

    def buscar_por_clave(self, usuario_id, clave):
        return next((r for r in self.b.reservas.values() if (r.usuario_id, r.clave) == (usuario_id, clave)), None)

    def inventario_para_reservar(self, evento_id):
        return self.b.foto() if evento_id == self.b.inventario.evento_id else None

    def apartar(self, plan):
        self._quizas_fallar("apartar")
        ocupados = [
            ln.asiento.asiento_evento_id
            for ln in plan.lineas
            if ln.asiento and self.b.asientos[ln.asiento.asiento_evento_id][0] is not EstadoAsiento.DISPONIBLE
        ]
        if ocupados:
            raise AsientosNoDisponibles(ocupados)
        foto = {s.sector_evento_id: s for s in self.b.foto().sectores}
        for sid, n in sorted(plan.cantidades_por_sector.items()):
            if foto[sid].disponibles < n:
                raise CupoInsuficiente([sid])
            self.cambios.append(("sector", sid, n))

    def guardar_nueva(self, reserva):
        reserva = replace(reserva, id=len(self.b.reservas) + 1)
        self.cambios.append(("reserva", reserva))
        return reserva

    def obtener(self, reserva_id):
        return self.b.reservas.get(reserva_id)

    def reservas_de_usuario(self, usuario_id, estados, limite, offset=0):
        propias = [r for r in self.b.reservas.values() if r.usuario_id == usuario_id and r.estado in estados]
        propias.sort(key=lambda r: (r.creada_en, r.id), reverse=True)
        return propias[offset : offset + limite]

    bloquear_reserva = obtener

    def orden_de_reserva(self, reserva_id):
        return None

    def ids_vencidas(self, ahora, limite):
        return sorted(r.id for r in self.b.reservas.values() if r.vencida(ahora))[:limite]

    def liberar_inventario(self, reserva, ahora):
        self.cambios.append(("liberar", reserva))

    def guardar_estado(self, reserva, ahora):
        self.cambios.append(("estado", reserva))

    def registrar_evento(self, evento):
        self.cambios.append(("outbox", evento))

    def commit(self):
        for c in self.cambios:
            if c[0] == "sector":
                self.b.reservado[c[1]] += c[2]
            elif c[0] == "reserva":
                r = c[1]
                self.b.reservas[r.id] = r
                for i in r.items:
                    if i.asiento_evento_id:
                        self.b.asientos[i.asiento_evento_id] = (EstadoAsiento.RESERVADO, r.id)
            elif c[0] == "liberar":
                r = c[1]
                for i in r.items:
                    if i.asiento_evento_id:
                        self.b.asientos[i.asiento_evento_id] = (EstadoAsiento.DISPONIBLE, None)
                    self.b.reservado[i.sector_evento_id] -= i.cantidad
            elif c[0] == "estado":
                self.b.reservas[c[1].id] = c[1]
            elif c[0] == "outbox":
                self.b.outbox.append(c[1])


def uow_de(base):
    @contextmanager
    def uow():
        repo = Repo(base)
        yield repo
        repo.commit()  # solo si no hubo excepción (ROLLBACK = descartar cambios)

    return uow


def lectura_de(base):
    @contextmanager
    def lectura():
        class R:
            def obtener(self, evento_id):
                return base.foto() if evento_id == base.inventario.evento_id else None

        yield R()

    return lectura


class Locks:
    def __init__(self, ocupados=(), caido=False):
        self.ocupados = set(ocupados)
        self.caido = caido
        self.llamadas = []
        self.liberados = []

    def adquirir(self, asientos, sectores, token, espera_sector_ms):
        self.llamadas.append((tuple(asientos), tuple(sectores), token, espera_sector_ms))
        if self.caido:
            return LocksTomados((), token)
        tomados = [a for a in asientos if a in self.ocupados]
        if tomados:
            raise AsientosNoDisponibles(tomados)
        return LocksTomados(tuple(f"k{a}" for a in asientos) + tuple(f"s{s}" for s in sectores), token)

    def liberar(self, tomados):
        self.liberados.append(tomados)


class Registro:
    def __init__(self):
        self.intentos = []

    def registrar(self, intento):
        self.intentos.append(intento)


@pytest.fixture
def mundo():
    base = Base(
        InventarioDeEvento.desde_configuracion(
            config(101, sectores=(sector_numerado(PLATEA), sector_general(CAMPO, capacidad=5)))
        )
    )
    reloj, locks, registro = Reloj(), Locks(), Registro()

    def caso(**kw):
        return ReservarEntradas(
            uow_de(base),
            lectura_de(base),
            kw.get("locks", locks),
            registro,
            ttl_minutos=10,
            max_entradas=10,
            espera_lock_sector_ms=1000,
            reloj=reloj,
        )

    return type(
        "Mundo", (), {"base": base, "reloj": reloj, "locks": locks, "registro": registro, "caso": staticmethod(caso)}
    )


def k():
    return ClaveIdempotencia(uuid.uuid4())


def items(*asientos, campo=0):
    out = [ItemSolicitado(PLATEA, asiento_evento_id=a) for a in asientos]
    if campo:
        out.append(ItemSolicitado(CAMPO, cantidad=campo))
    return out


# --- 5.1 ReservarEntradas ----------------------------------------------------------------------


def test_reserva_nueva(mundo):
    clave = k()
    r = mundo.caso().ejecutar(U1, clave, "101", items(A1, A2, campo=3))
    assert r.nueva and r.reserva.id == 1 and str(r.reserva.total) == "54000.00"
    assert mundo.base.asientos[A1] == (EstadoAsiento.RESERVADO, 1)
    assert mundo.base.reservado == {PLATEA: 2, CAMPO: 3}
    assert [e.tipo for e in mundo.base.outbox] == ["ReservaCreada"]
    (llamada,) = mundo.locks.llamadas
    assert llamada == ((A1, A2), (CAMPO,), token_de_locks(U1, clave), 1000)
    assert len(mundo.locks.liberados) == 1
    (intento,) = mundo.registro.intentos
    assert (intento.resultado, intento.reserva_id, intento.codigo_error) == (ResultadoIntento.EXITO, 1, None)
    assert intento.duracion_ms >= 0


def test_reintento_con_la_misma_clave(mundo):
    clave = k()
    primera = mundo.caso().ejecutar(U1, clave, "101", items(A1, A2, campo=3))
    mundo.reloj.valor = primera.reserva.vence_en + timedelta(hours=1)  # aunque ya haya vencido
    otra = mundo.caso().ejecutar(U1, clave, "101", list(reversed(items(A1, A2, campo=3))))
    assert not otra.nueva and otra.reserva == primera.reserva
    assert mundo.base.reservado == {PLATEA: 2, CAMPO: 3} and len(mundo.base.outbox) == 1
    assert [i.resultado for i in mundo.registro.intentos] == [ResultadoIntento.EXITO, ResultadoIntento.REPETIDA]


def test_misma_clave_con_otro_contenido(mundo):
    clave = k()
    mundo.caso().ejecutar(U1, clave, "101", items(A1))
    with pytest.raises(ClaveIdempotenciaReutilizada):
        mundo.caso().ejecutar(U1, clave, "101", items(A2))
    assert mundo.base.asientos[A2][0] is EstadoAsiento.DISPONIBLE
    assert mundo.registro.intentos[-1].codigo_error == "IDEMPOTENCY_KEY_REUSED"


def test_asiento_no_disponible(mundo):
    mundo.caso().ejecutar(uuid.uuid4(), k(), "101", items(A2))
    with pytest.raises(AsientosNoDisponibles) as e:
        mundo.caso().ejecutar(U1, k(), "101", items(A1, A2, campo=3))
    assert e.value.asientos == [A2]
    assert mundo.base.asientos[A1][0] is EstadoAsiento.DISPONIBLE and mundo.base.reservado[CAMPO] == 0
    ultimo = mundo.registro.intentos[-1]
    assert (ultimo.resultado, ultimo.codigo_error, ultimo.detalle_error) == (
        ResultadoIntento.RECHAZADO,
        "SEATS_NOT_AVAILABLE",
        {"asientos_evento_id": [A2]},
    )


def test_cupo_insuficiente_por_prechequeo(mundo):
    mundo.caso().ejecutar(uuid.uuid4(), k(), "101", items(campo=4))
    with pytest.raises(CupoInsuficiente):
        mundo.caso().ejecutar(U1, k(), "101", items(A1, campo=2))
    assert len(mundo.locks.llamadas) == 1  # el pre-chequeo rechaza sin tomar locks


def test_cupo_insuficiente_por_update_condicional(mundo):
    """El pre-chequeo vio cupo, pero otra reserva lo tomó antes de la transacción."""
    caso = mundo.caso()
    foto_vieja = mundo.base.foto()

    @contextmanager
    def lectura():
        class R:
            def obtener(self, evento_id):
                return foto_vieja

        yield R()

    caso.lectura = lectura
    mundo.base.reservado[CAMPO] = 4
    with pytest.raises(CupoInsuficiente):
        caso.ejecutar(U1, k(), "101", items(campo=2))
    assert len(mundo.locks.liberados) == 1


def test_lock_de_asiento_tomado(mundo):
    locks = Locks(ocupados={A1})
    with pytest.raises(AsientosNoDisponibles):
        mundo.caso(locks=locks).ejecutar(U1, k(), "101", items(A1))
    assert mundo.base.reservas == {} and locks.liberados == []


def test_espera_de_sector_agotada_continua(mundo):
    """Si el lock del sector no se obtuvo (espera agotada), decide la base: 201 o 409 según el cupo."""
    sin_sector = Locks(caido=True)
    assert mundo.caso(locks=sin_sector).ejecutar(U1, k(), "101", items(campo=5)).nueva
    with pytest.raises(CupoInsuficiente):
        mundo.caso(locks=sin_sector).ejecutar(U1, k(), "101", items(campo=1))


def test_redis_caido(mundo):
    r = mundo.caso(locks=Locks(caido=True)).ejecutar(U1, k(), "101", items(A1))
    assert r.nueva


def test_evento_no_a_la_venta_y_desconocido(mundo):
    mundo.base.inventario = replace(mundo.base.inventario, estado=EstadoVenta.CANCELADO)
    with pytest.raises(EventoNoALaVenta):
        mundo.caso().ejecutar(U1, k(), "101", items(A1))
    with pytest.raises(EventoNoEncontrado):
        mundo.caso().ejecutar(U1, k(), 999, items(A1))
    assert mundo.locks.llamadas == []
    assert [i.codigo_error for i in mundo.registro.intentos] == ["EVENT_NOT_ON_SALE", "EVENT_NOT_FOUND"]


def test_reintento_despues_de_un_rechazo(mundo):
    otro = mundo.caso().ejecutar(uuid.uuid4(), k(), "101", items(A1)).reserva
    clave = k()
    with pytest.raises(AsientosNoDisponibles):
        mundo.caso().ejecutar(U1, clave, "101", items(A1))
    mundo.reloj.valor = otro.vence_en
    VencerReservas(uow_de(mundo.base), mundo.reloj).ejecutar()
    assert mundo.caso().ejecutar(U1, clave, "101", items(A1)).nueva  # la clave no se consumió


def test_reserva_ocupada_se_registra_como_error(mundo):
    mundo.base.fallar_en = "apartar"
    with pytest.raises(ReservaOcupada):
        mundo.caso().ejecutar(U1, k(), "101", items(A1))
    ultimo = mundo.registro.intentos[-1]
    assert (ultimo.resultado, ultimo.codigo_error) == (ResultadoIntento.ERROR, "RESERVATION_BUSY")
    assert len(mundo.locks.liberados) == 1


# --- 5.2 ConsultarReserva y VencerReservas -----------------------------------------------------


def test_consultar(mundo):
    r = mundo.caso().ejecutar(U1, k(), "101", items(A1)).reserva
    consultar = ConsultarReserva(uow_de(mundo.base), mundo.reloj)
    assert consultar.ejecutar(r.id, U1, False).estado_efectivo == "PENDIENTE"
    assert consultar.ejecutar(r.id, uuid.uuid4(), True).reserva == r  # admin
    with pytest.raises(ReservaNoEncontrada):
        consultar.ejecutar(r.id, uuid.uuid4(), False)  # otro cliente: igual que inexistente
    with pytest.raises(ReservaNoEncontrada):
        consultar.ejecutar(999, U1, True)
    mundo.reloj.valor = r.vence_en
    assert consultar.ejecutar(r.id, U1, False).estado_efectivo == "VENCIDA"  # antes de que corra la tarea
    assert mundo.base.reservas[r.id].estado is EstadoReserva.PENDIENTE
    assert mundo.base.asientos[A1][0] is EstadoAsiento.RESERVADO  # consultar no libera


def test_listar_reservas_del_usuario(mundo):
    propia = mundo.caso().ejecutar(U1, k(), "101", items(A1)).reserva
    mundo.caso().ejecutar(uuid.uuid4(), k(), "101", items(A2))  # otro cliente
    listar = ListarReservasDelUsuario(uow_de(mundo.base), mundo.reloj)

    vistas = listar.ejecutar(U1)
    assert [v.reserva.id for v in vistas] == [propia.id]
    assert (vistas[0].estado_efectivo, vistas[0].orden_id, vistas[0].checkout_url) == ("PENDIENTE", None, None)
    assert listar.ejecutar(uuid.uuid4()) == []  # nunca devuelve reservas ajenas
    assert listar.ejecutar(U1, limite=1, offset=1) == []

    mundo.reloj.valor = propia.vence_en
    vencidas = listar.ejecutar(U1)
    assert vencidas[0].estado_efectivo == "VENCIDA"  # informa vencida sin correr el job
    assert mundo.base.reservas[propia.id].estado is EstadoReserva.PENDIENTE
    assert mundo.base.reservas[propia.id].vence_en == propia.vence_en  # no renueva el TTL
    assert mundo.base.asientos[A1][0] is EstadoAsiento.RESERVADO  # no libera inventario


def test_listar_reservas_incluye_la_orden_y_su_checkout(mundo):
    r = mundo.caso().ejecutar(U1, k(), "101", items(A1)).reserva
    orden = SimpleNamespace(id=55, checkout_url="https://pagos.test/checkout/55")

    @contextmanager
    def uow_con_orden():
        with uow_de(mundo.base)() as repo:
            original = repo.orden_de_reserva
            repo.orden_de_reserva = lambda rid: orden if rid == r.id else original(rid)
            yield repo

    vistas = ListarReservasDelUsuario(uow_con_orden, mundo.reloj).ejecutar(U1)
    assert (vistas[0].orden_id, vistas[0].checkout_url) == (55, "https://pagos.test/checkout/55")


def test_listar_reservas_ordenadas_y_paginadas(mundo):
    primera = mundo.caso().ejecutar(U1, k(), "101", items(A1)).reserva
    segunda = mundo.caso().ejecutar(U1, k(), "101", items(A2)).reserva
    listar = ListarReservasDelUsuario(uow_de(mundo.base), mundo.reloj)

    assert [v.reserva.id for v in listar.ejecutar(U1)] == [segunda.id, primera.id]
    assert [v.reserva.id for v in listar.ejecutar(U1, limite=1, offset=1)] == [primera.id]


def test_vencer_reservas(mundo):
    r = mundo.caso().ejecutar(U1, k(), "101", items(A1, campo=3)).reserva
    vencer = VencerReservas(uow_de(mundo.base), mundo.reloj)
    assert vencer.ejecutar() == 0
    mundo.reloj.valor = r.vence_en
    assert vencer.ejecutar() == 1
    assert mundo.base.reservas[r.id].estado is EstadoReserva.VENCIDA
    assert mundo.base.asientos[A1][0] is EstadoAsiento.DISPONIBLE and mundo.base.reservado[CAMPO] == 0
    assert [e.tipo for e in mundo.base.outbox] == ["ReservaCreada", "ReservaVencida"]
    assert vencer.ejecutar() == 0


def test_lote_lleno_repite(mundo):
    for a in (A1, A2, "11002"):
        mundo.caso().ejecutar(uuid.uuid4(), k(), "101", items(a))
    mundo.reloj.valor = AHORA + timedelta(minutes=10)
    assert VencerReservas(uow_de(mundo.base), mundo.reloj, lote=2).ejecutar() == 3
