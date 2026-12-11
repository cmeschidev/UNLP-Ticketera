"""Implementaciones en memoria de los puertos, para los tests unitarios de la aplicación."""

import copy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from payments.application.casos import Dependencias
from payments.domain.comision import PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.domain.ledger import Transaccion
from payments.domain.liquidacion import Liquidacion
from payments.domain.pago import ABIERTOS, EstadoExterno, EstadoIntento, IntentoDePago
from payments.domain.puertos import (
    ClaveDuplicada,
    CobroIniciado,
    CobroPendiente,
    FirmaInvalida,
    GatewayNoDisponible,
    Notificacion,
    OrdenDuplicada,
    RegistroIdempotencia,
)
from payments.domain.retencion import EstadoRetencion, RetencionDeEvento

D = Decimal
ORIGENES = frozenset({"http://localhost:3003"})


class FakeReloj:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)

    def ahora(self) -> datetime:
        return self.now

    def avanzar(self, **kw) -> None:
        self.now += timedelta(**kw)


class FirmaFake:
    """Token predecible para los tests: `tok-<intento_id>`."""

    def firmar(self, intento_id: str) -> str:
        return f"tok-{intento_id}"

    def verificar(self, intento_id: str, token: str | None) -> bool:
        return token == self.firmar(intento_id)


@dataclass
class Store:
    intentos: dict[str, IntentoDePago] = field(default_factory=dict)
    idempotencia: dict[tuple[str, str], RegistroIdempotencia] = field(default_factory=dict)
    transacciones: list[Transaccion] = field(default_factory=list)
    retenciones: dict[str, RetencionDeEvento] = field(default_factory=dict)
    liquidaciones: list[Liquidacion] = field(default_factory=list)
    bitacora: list[tuple[str | None, str, dict]] = field(default_factory=list)
    notificaciones: list[dict] = field(default_factory=list)
    outbox: list = field(default_factory=list)


class _Intentos:
    def __init__(self, s: Store) -> None:
        self.s = s

    def agregar(self, i):
        if any(x.orden_id == i.orden_id for x in self.s.intentos.values()):
            raise OrdenDuplicada()
        self.s.intentos[i.id] = copy.deepcopy(i)

    def por_id(self, intento_id, *, bloquear=False):
        i = self.s.intentos.get(intento_id)
        return copy.deepcopy(i) if i else None

    def por_orden(self, orden_id):
        return next((copy.deepcopy(i) for i in self.s.intentos.values() if i.orden_id == orden_id), None)

    def por_cobro(self, gateway, referencia, *, bloquear=False):
        return next(
            (copy.deepcopy(i) for i in self.s.intentos.values() if i.cobro_por_referencia(gateway, referencia)), None
        )

    def guardar(self, i):
        self.s.intentos[i.id] = copy.deepcopy(i)

    def ids_para_vencer(self, ahora, limite):
        return [
            i.id
            for i in self.s.intentos.values()
            if i.estado in (EstadoIntento.PENDIENTE, EstadoIntento.EN_GATEWAY) and i.vence_en <= ahora
        ][:limite]

    def cobros_sin_novedades(self, antes_de, limite):
        return [
            CobroPendiente(i.id, c.id, c.gateway, c.referencia)
            for i in self.s.intentos.values()
            if i.estado is EstadoIntento.EN_GATEWAY
            for c in i.cobros
            if c.estado in ABIERTOS and c.referencia and c.actualizado_en <= antes_de
        ][:limite]


class _Idempotencia:
    def __init__(self, s: Store) -> None:
        self.s = s

    def obtener(self, clave, operacion):
        return self.s.idempotencia.get((clave, operacion))

    def guardar(self, clave, operacion, registro):
        if (clave, operacion) in self.s.idempotencia:
            raise ClaveDuplicada()
        self.s.idempotencia[(clave, operacion)] = registro


class _Ledger:
    def __init__(self, s: Store) -> None:
        self.s = s

    def registrar(self, t):
        if any((x.origen_tipo, x.origen_id) == (t.origen_tipo, t.origen_id) for x in self.s.transacciones):
            return False
        self.s.transacciones.append(t)
        return True

    def _asientos(self):
        return [a for t in self.s.transacciones for a in t.asientos]

    def saldo(self, cuenta, *, evento_id=None):
        return sum(
            (
                a.haber - a.debe
                for a in self._asientos()
                if a.cuenta == cuenta and (evento_id is None or a.evento_id == evento_id)
            ),
            D("0.00"),
        )

    def saldos_por_evento(self, cuenta):
        r: dict[str, Decimal] = {}
        for a in self._asientos():
            if a.cuenta == cuenta and a.evento_id:
                r[a.evento_id] = r.get(a.evento_id, D("0.00")) + a.haber - a.debe
        return {k: v for k, v in sorted(r.items()) if v != 0}

    def saldos(self):
        r: dict[str, Decimal] = {}
        for a in self._asientos():
            r[a.cuenta] = r.get(a.cuenta, D("0.00")) + a.haber - a.debe
        return dict(sorted(r.items()))

    def owners_con_disponible(self):
        return [
            c.split(":")[1]
            for c, v in self.saldos().items()
            if c.startswith("owner:") and c.endswith(":disponible") and v > 0
        ]


class _Retenciones:
    def __init__(self, s: Store) -> None:
        self.s = s

    def asegurar(self, r):
        creada = r.evento_id not in self.s.retenciones
        if creada:
            self.s.retenciones[r.evento_id] = copy.deepcopy(r)
        return copy.deepcopy(self.s.retenciones[r.evento_id]), creada

    def por_evento(self, evento_id, *, bloquear=False):
        r = self.s.retenciones.get(evento_id)
        return copy.deepcopy(r) if r else None

    def guardar(self, r):
        self.s.retenciones[r.evento_id] = copy.deepcopy(r)

    def ids_liberables(self, ahora, limite):
        return [r.evento_id for r in self.s.retenciones.values() if r.liberable(ahora)][:limite]

    def listar(self, estado=None):
        return [
            copy.deepcopy(r)
            for r in sorted(self.s.retenciones.values(), key=lambda r: r.libera_en)
            if estado is None or r.estado is estado
        ]


class _Liquidaciones:
    def __init__(self, s: Store) -> None:
        self.s = s

    def bloquear_owner(self, owner_id):
        pass

    def agregar(self, liq):
        self.s.liquidaciones.append(liq)

    def listar(self, owner_id=None):
        return [liq for liq in reversed(self.s.liquidaciones) if owner_id is None or liq.owner_id == owner_id]

    def total_liquidado(self, owner_id):
        return sum((liq.monto for liq in self.s.liquidaciones if liq.owner_id == owner_id), D("0.00"))


class _Bitacora:
    def __init__(self, s: Store) -> None:
        self.s = s

    def registrar(self, intento_id, tipo, detalle, *, ts):
        self.s.bitacora.append((intento_id, tipo, dict(detalle)))

    def notificacion(self, **kw):
        self.s.notificaciones.append(kw)


class _Outbox:
    def __init__(self, s: Store) -> None:
        self.s = s

    def registrar(self, evento):
        self.s.outbox.append(evento)


class FakeUnitOfWork:
    """Trabaja sobre una copia del store y la confirma solo con `commit()`."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def __enter__(self):
        self._work = copy.deepcopy(self._store)
        w = self._work
        self.intentos, self.idempotencia, self.ledger = _Intentos(w), _Idempotencia(w), _Ledger(w)
        self.retenciones, self.liquidaciones = _Retenciones(w), _Liquidaciones(w)
        self.bitacora, self.outbox = _Bitacora(w), _Outbox(w)
        return self

    def __exit__(self, *exc):
        pass

    def commit(self):
        self._store.__dict__.update(copy.deepcopy(self._work).__dict__)


class FakeGateway:
    """Gateway programable: guarda los cobros creados y responde el estado que se le fije."""

    def __init__(self, nombre: str, etiqueta: str | None = None) -> None:
        self.nombre = nombre
        self.etiqueta = etiqueta or f"{nombre} (simulado)"
        self.cobros: dict[str, str] = {}  # clave -> referencia
        self.estados: dict[str, EstadoExterno] = {}
        self.caido = False
        self.abierto = False
        self.consultas = 0
        self.pedidos: list = []

    def crear_cobro(self, pedido):
        self.pedidos.append(pedido)
        if self.caido:
            raise GatewayNoDisponible("caído")
        ref = self.cobros.setdefault(pedido.clave_idempotencia, f"{self.nombre}-{len(self.cobros) + 1}")
        self.estados.setdefault(ref, EstadoExterno.INICIADO)
        return CobroIniciado(ref, f"http://gw/{ref}")

    def consultar(self, referencia):
        self.consultas += 1
        if self.caido:
            raise GatewayNoDisponible("caído")
        return self.estados[referencia]

    def verificar_notificacion(self, headers, cuerpo):
        if headers.get("firma") != "ok":
            raise FirmaInvalida("firma incorrecta")
        return Notificacion(cuerpo.decode())

    def disponible(self):
        return not self.abierto

    def reembolsar(self, referencia, monto):
        raise NotImplementedError


class FakeGateways:
    def __init__(self, *gateways: FakeGateway) -> None:
        self._g = {g.nombre: g for g in gateways}

    def obtener(self, nombre):
        return self._g.get(nombre)

    def todos(self):
        return list(self._g.values())


@dataclass
class Entorno:
    store: Store
    reloj: FakeReloj
    mp: FakeGateway
    modo: FakeGateway
    deps: Dependencias


def crear_entorno(*, porcentaje="10", fija="0", dias=7) -> Entorno:
    store, reloj = Store(), FakeReloj()
    mp, modo = FakeGateway("mercadopago"), FakeGateway("modo")
    deps = Dependencias(
        uow=lambda: FakeUnitOfWork(store),
        gateways=FakeGateways(mp, modo),
        reloj=reloj,
        politica=PoliticaDeComision(D(porcentaje), Dinero.de(fija)),
        vencimiento=timedelta(minutes=15),
        dias_retencion=dias,
        public_ui_url="http://localhost:3004",
        return_url_origins=ORIGENES,
        firma=FirmaFake(),
    )
    return Entorno(store, reloj, mp, modo, deps)


def retenciones_de(store: Store) -> dict[str, EstadoRetencion]:
    return {k: r.estado for k, r in store.retenciones.items()}
