"""Puertos del dominio: gateway de pago, reloj y persistencia (implementados en `infrastructure`)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol, Self

from payments.domain.eventos import EventoDominio
from payments.domain.ledger import Transaccion
from payments.domain.liquidacion import Liquidacion
from payments.domain.pago import EstadoExterno, IntentoDePago
from payments.domain.retencion import EstadoRetencion, RetencionDeEvento

# --- Gateway de pago ------------------------------------------------------------------------------


class GatewayError(Exception):
    """Base de los errores al hablar con un gateway."""


class GatewayNoDisponible(GatewayError):
    """El gateway no respondió (timeout, red, 5xx, circuito abierto) tras los reintentos."""


class GatewayRechazoPedido(GatewayError):
    """El gateway rechazó el pedido (4xx): es un error del pedido, no del gateway."""


class FirmaInvalida(GatewayError):
    """La notificación no tiene una firma válida del gateway."""


@dataclass(frozen=True)
class CobroIniciado:
    referencia: str
    url_pago: str


@dataclass(frozen=True)
class Notificacion:
    """Lo único que se toma de un webhook: a qué cobro se refiere. El estado se consulta aparte."""

    referencia: str


@dataclass(frozen=True)
class PedidoDeCobro:
    clave_idempotencia: str
    monto: Decimal
    moneda: str
    descripcion: str
    return_url: str


class GatewayDePago(Protocol):
    nombre: str
    etiqueta: str

    def crear_cobro(self, pedido: PedidoDeCobro) -> CobroIniciado: ...

    def consultar(self, referencia: str) -> EstadoExterno: ...

    def verificar_notificacion(self, headers: Mapping[str, str], cuerpo: bytes) -> Notificacion: ...

    def disponible(self) -> bool:
        """`False` si su circuito está abierto (el checkout lo muestra no disponible)."""
        ...

    def reembolsar(self, referencia: str, monto: Decimal) -> None:
        """Etapa III."""
        ...


class Reloj(Protocol):
    def ahora(self) -> datetime: ...


class FirmaDeCheckout(Protocol):
    """Token de checkout de un comprador invitado: siempre el mismo para un intento y nunca guardado."""

    def firmar(self, intento_id: str) -> str: ...

    def verificar(self, intento_id: str, token: str | None) -> bool: ...


# --- Persistencia ---------------------------------------------------------------------------------


class OrdenDuplicada(Exception):
    """Ya existe un intento para esa `orden_id` (lo garantiza la base)."""


class ClaveDuplicada(Exception):
    """Otro pedido registró la misma clave de idempotencia a la vez."""


@dataclass(frozen=True)
class RegistroIdempotencia:
    hash_cuerpo: str
    codigo: int
    respuesta: Any


@dataclass(frozen=True)
class CobroPendiente:
    intento_id: str
    cobro_id: str
    gateway: str
    referencia: str


class IntentoRepository(Protocol):
    def agregar(self, intento: IntentoDePago) -> None:
        """Lanza `OrdenDuplicada` si la orden ya tiene un intento."""
        ...

    def por_id(self, intento_id: str, *, bloquear: bool = False) -> IntentoDePago | None: ...

    def por_orden(self, orden_id: str) -> IntentoDePago | None: ...

    def por_cobro(self, gateway: str, referencia: str, *, bloquear: bool = False) -> IntentoDePago | None: ...

    def guardar(self, intento: IntentoDePago) -> None: ...

    def ids_para_vencer(self, ahora: datetime, limite: int) -> Sequence[str]: ...

    def cobros_sin_novedades(self, antes_de: datetime, limite: int) -> Sequence[CobroPendiente]: ...


class IdempotenciaRepository(Protocol):
    def obtener(self, clave: str, operacion: str) -> RegistroIdempotencia | None: ...

    def guardar(self, clave: str, operacion: str, registro: RegistroIdempotencia) -> None:
        """Lanza `ClaveDuplicada` si la clave ya existe."""
        ...


class LedgerRepository(Protocol):
    def registrar(self, transaccion: Transaccion) -> bool:
        """Guarda la transacción. Devuelve `False` (sin guardar) si su origen ya tiene una."""
        ...

    def saldo(self, cuenta: str, *, evento_id: str | None = None) -> Decimal:
        """Haber menos debe de la cuenta (opcionalmente solo los asientos del evento)."""
        ...

    def saldos_por_evento(self, cuenta: str) -> Mapping[str, Decimal]: ...

    def saldos(self) -> Mapping[str, Decimal]: ...

    def owners_con_disponible(self) -> Sequence[str]: ...


class RetencionRepository(Protocol):
    def asegurar(self, retencion: RetencionDeEvento) -> tuple[RetencionDeEvento, bool]:
        """Inserta la retención si el evento no tiene una y devuelve la del evento, bloqueada
        hasta el commit, y si la creó."""
        ...

    def por_evento(self, evento_id: str, *, bloquear: bool = False) -> RetencionDeEvento | None: ...

    def guardar(self, retencion: RetencionDeEvento) -> None: ...

    def ids_liberables(self, ahora: datetime, limite: int) -> Sequence[str]: ...

    def listar(self, estado: EstadoRetencion | None = None) -> Sequence[RetencionDeEvento]: ...


class LiquidacionRepository(Protocol):
    def bloquear_owner(self, owner_id: str) -> None:
        """Serializa las liquidaciones de un owner hasta el commit."""
        ...

    def agregar(self, liquidacion: Liquidacion) -> None: ...

    def listar(self, owner_id: str | None = None) -> Sequence[Liquidacion]: ...

    def total_liquidado(self, owner_id: str) -> Decimal: ...


class BitacoraRepository(Protocol):
    def registrar(self, intento_id: str | None, tipo: str, detalle: Mapping[str, Any], *, ts: datetime) -> None: ...

    def notificacion(
        self, *, gateway: str, referencia: str | None, firma_valida: bool, intento_id: str | None, ts: datetime
    ) -> None: ...


class Outbox(Protocol):
    def registrar(self, evento: EventoDominio) -> None: ...


class UnitOfWork(Protocol):
    """Transacción: lo hecho dentro se confirma con `commit()` o no se confirma."""

    intentos: IntentoRepository
    idempotencia: IdempotenciaRepository
    ledger: LedgerRepository
    retenciones: RetencionRepository
    liquidaciones: LiquidacionRepository
    bitacora: BitacoraRepository
    outbox: Outbox

    def __enter__(self) -> Self: ...

    def __exit__(self, *exc: object) -> None: ...

    def commit(self) -> None: ...
