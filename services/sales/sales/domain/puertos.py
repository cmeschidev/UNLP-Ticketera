"""Puertos del dominio de sales: lo que el dominio y la aplicación necesitan de afuera."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sales.domain.comprador import DatosDeCuenta, EnvioDeCodigo, VerificacionComprador
from sales.domain.compras import DatosDeEvento, Orden, PedidoDeIntento, ResultadoDePago, Ticket
from sales.domain.configuracion import ConfiguracionDeVenta
from sales.domain.confirmaciones import EnvioDeConfirmacion, PedidoDeConfirmacion
from sales.domain.inventario import InventarioDeEvento
from sales.domain.invitados import Dueño, TokenInvitado
from sales.domain.reservas import EventoDeDominio, PlanDeReserva, Reserva
from sales.domain.valores import EstadoReserva, ResultadoIntento


@dataclass(frozen=True)
class CompraResumen:
    """Entradas efectivamente vendidas de un usuario en un evento (solo tickets VALIDO)."""

    evento_id: str
    tickets: int
    ultima_compra: datetime


class RepositorioHistorial(Protocol):
    """Agregados de compra para el servicio de recomendaciones (solo lectura, en SQL)."""

    def compras_de_usuario(self, usuario_id: uuid.UUID) -> list[CompraResumen]:
        """Compras confirmadas por evento (incluye eventos pasados), lo más reciente primero."""
        ...

    def vendidos_por_evento(self) -> list[tuple[str, int]]:
        """Entradas vendidas (tickets VALIDO) por evento, de mayor a menor."""
        ...


class CatalogoDeEventos(Protocol):
    def obtener_configuracion(self, evento_id: str) -> ConfiguracionDeVenta:
        """Configuración de venta vigente, con todos sus asientos.

        Lanza `EventoNoEncontrado`, `CatalogoNoDisponible`, `CatalogoRechazo` o
        `ConfiguracionInvalida`.
        """
        ...


@dataclass(frozen=True)
class ListadoDeCatalog:
    """Eventos publicados en el listado de catalog, tal como llegan (se convierten de a uno, para
    que uno inválido no frene a los demás). `completo` es falso si no se pudo leer alguna página:
    entonces no se suspende ningún evento ausente (design D5 de etapa1-sales-eventos-catalog)."""

    eventos: tuple[Mapping[str, Any], ...]
    completo: bool


class ListadoDeEventos(Protocol):
    def listar(self) -> ListadoDeCatalog:
        """Todas las páginas del listado público. Lanza `CatalogoNoDisponible` o `CatalogoRechazo`
        si catalog no responde o rechaza la primera página."""
        ...


class RepositorioInventario(Protocol):
    def bloquear_evento(self, evento_id: str) -> None:
        """Serializa las escrituras del inventario de un evento hasta el fin de la transacción.
        Lanza `CatalogoNoDisponible` si no se obtiene el lock a tiempo."""
        ...

    def obtener(self, evento_id: str) -> InventarioDeEvento | None: ...

    def crear(self, config: ConfiguracionDeVenta, ahora: datetime) -> bool:
        """Crea el inventario inicial. Devuelve False si el evento ya existía (no cambia nada)."""
        ...

    def actualizar(self, config: ConfiguracionDeVenta, ahora: datetime) -> None:
        """Actualiza estado, nombre, owner, fechas y nombres de sectores."""
        ...

    def eventos_habilitados(self) -> list[str]:
        """Ids de los eventos `HABILITADO`."""
        ...

    def suspender(self, evento_id: str, ahora: datetime) -> bool:
        """Pasa el evento de `HABILITADO` a `SUSPENDIDO`. Devuelve False si no estaba `HABILITADO`."""
        ...


# Unidad de trabajo: un contexto que abre una transacción, hace COMMIT al salir bien y ROLLBACK
# ante una excepción.
UnidadDeTrabajo = Callable[[], AbstractContextManager[RepositorioInventario]]


class CacheDeInventario(Protocol):
    """Copia del inventario de cada evento para mostrar la disponibilidad (ADR-0003).

    Nunca decide una reserva. Ninguna operación lanza: si la caché falla, `leer` devuelve `None` y
    `escribir` no hace nada. Después del commit de cada cambio de inventario hay que reescribir la
    copia del evento (`RefrescarDisponibilidad`). Hoy lo hacen `ReservarEntradas`,
    `VencerReservas.vencer`, `AplicarResultadoDePago`, `VencerOrdenSinIntento`,
    `SincronizarInventario` y `SuspenderEvento`: un caso de uso nuevo que cambie el inventario
    tiene que sumarse a esa lista.
    """

    def leer(self, evento_id: str) -> InventarioDeEvento | None:
        """La copia vigente, o `None` si no hay o si la caché no respondió."""
        ...

    def escribir(self, inventario: InventarioDeEvento, leido_en: int, *, esperar: bool = True) -> None:
        """Guarda la copia con su vencimiento corto. Una falla se ignora.

        `leido_en` es `time.time_ns()` tomado **antes** de leer `inventario` de la base: una
        escritura con una marca más vieja que la guardada se descarta, para que un refresco lento
        no pise una copia más nueva. Con `esperar=False` la escritura sigue en segundo plano y no
        demora a quien la pide (la usa la consulta sin copia)."""
        ...


class SinCache:
    """Caché apagada: no guarda nada, así todas las lecturas van a la base."""

    def leer(self, evento_id: str) -> InventarioDeEvento | None:
        return None

    def escribir(self, inventario: InventarioDeEvento, leido_en: int, *, esperar: bool = True) -> None:
        return None


class Reloj(Protocol):
    def ahora(self) -> datetime: ...


# --- Reservas -------------------------------------------------------------------------------


class RepositorioDeInvitados(Protocol):
    """Tokens de invitado (solo su hash) y reservas activas de cada uno (etapa2-sales-reserva-invitado)."""

    def guardar_token(self, token: TokenInvitado) -> None: ...

    def token_por_hash(self, hash_token: str) -> TokenInvitado | None: ...

    def bloquear_invitado(self, invitado_id: uuid.UUID) -> None:
        """Advisory lock transaccional del invitado: serializa sus reservas para contar las activas.
        Se toma antes que el de la clave (design D5)."""
        ...

    def reservas_activas_de_invitado(self, invitado_id: uuid.UUID, ahora: datetime) -> int:
        """`PENDIENTE` vigentes y `PROCESANDO_PAGO` del invitado."""
        ...


class RepositorioReservas(RepositorioDeInvitados, Protocol):
    """Operaciones de una transacción de reservas. El orden global de locks es: reserva →
    estado_venta_evento → inventario_asiento (por id) → inventario_sector (por id) (design D2)."""

    def bloquear_clave(self, dueño: Dueño, clave: uuid.UUID) -> None:
        """Advisory lock transaccional `sales:reserva:<u:usuario | i:invitado>:<clave>`."""
        ...

    def buscar_por_clave(self, dueño: Dueño, clave: uuid.UUID) -> Reserva | None: ...

    def inventario_para_reservar(self, evento_id: str) -> InventarioDeEvento | None:
        """Inventario del evento con `FOR SHARE` sobre `estado_venta_evento`."""
        ...

    def apartar(self, plan: PlanDeReserva) -> None:
        """Bloquea los asientos (`FOR UPDATE`) y descuenta el cupo de los sectores con `UPDATE`
        condicional. Lanza `AsientosNoDisponibles` o `CupoInsuficiente`."""
        ...

    def guardar_nueva(self, reserva: Reserva) -> Reserva:
        """Inserta la reserva y sus ítems y pasa sus asientos a `RESERVADO`. Devuelve la reserva con id."""
        ...

    def obtener(self, reserva_id: int) -> Reserva | None: ...

    def reservas_de_usuario(
        self, usuario_id: uuid.UUID, estados: Sequence[EstadoReserva], limite: int, offset: int = 0
    ) -> Sequence[Reserva]:
        """Reservas del usuario en esos estados, más recientes primero (fuente del carrito)."""
        ...

    def bloquear_reserva(self, reserva_id: int) -> Reserva | None:
        """`SELECT ... FOR UPDATE` de la reserva."""
        ...

    def ids_vencidas(self, ahora: datetime, limite: int) -> list[int]:
        """Ids de reservas `PENDIENTE` con `vence_en <= ahora` (`FOR UPDATE SKIP LOCKED`)."""
        ...

    def liberar_inventario(self, reserva: Reserva, ahora: datetime) -> None:
        """Asientos `RESERVADO` de la reserva → `DISPONIBLE` y resta de `cantidad_reservada`."""
        ...

    def guardar_estado(self, reserva: Reserva, ahora: datetime) -> None:
        """Estado y `confirmada_en` de la reserva."""
        ...

    def registrar_evento(self, evento: EventoDeDominio) -> None:
        """Inserta el evento en el outbox, en esta misma transacción."""
        ...


UnidadDeTrabajoReservas = Callable[[], AbstractContextManager[RepositorioReservas]]


@dataclass(frozen=True)
class LocksTomados:
    claves: tuple[str, ...] = ()
    token: str = ""


class LocksRapidos(Protocol):
    """Locks cortos (Redis) para fallar rápido. Nunca son la garantía: si no están, se sigue."""

    def adquirir(
        self, asientos: Sequence[int], sectores: Sequence[int], token: str, espera_sector_ms: int
    ) -> LocksTomados:
        """Asiento tomado por otro token → `AsientosNoDisponibles` (sin esperar). Sector tomado →
        espera acotada y, si se agota, sigue sin ese lock. Redis caído → sigue sin locks."""
        ...

    def liberar(self, tomados: LocksTomados) -> None:
        """Borra solo las claves que siguen teniendo el token. Nunca lanza."""
        ...


class LimitadorDeInvitados(Protocol):
    """Límites por IP de los invitados (design D5). Si el almacén no responde, deja pasar."""

    def consumir(self, recurso: str, ip: str) -> None:
        """Cuenta un pedido de `recurso` (`reservas` o `tokens`) para la IP. Por encima del límite de
        su ventana lanza `DemasiadosPedidos` con los segundos que faltan."""
        ...


@dataclass(frozen=True)
class IntentoDeReserva:
    """Sin dueño (`usuario_id` e `invitado_id` nulos) si un invitado fue rechazado antes de tener
    token. Nunca guarda el token ni la IP."""

    clave: uuid.UUID
    evento_id: str
    usuario_id: uuid.UUID | None
    resultado: ResultadoIntento
    duracion_ms: int
    reserva_id: int | None = None
    codigo_error: str | None = None
    detalle_error: dict | None = None
    invitado_id: uuid.UUID | None = None


class RegistroDeIntentos(Protocol):
    def registrar(self, intento: IntentoDeReserva) -> None:
        """En su propia transacción. Nunca lanza: una falla solo se loguea."""
        ...


# --- Checkout, órdenes y tickets (etapa1-sales-checkout) -------------------------------------


class RepositorioCompras(RepositorioReservas, Protocol):
    """Operaciones de órdenes y tickets en la misma transacción que las de reservas. Orden global de
    locks: reserva → orden → estado_venta_evento → inventario_asiento → inventario_sector (design D2)."""

    def datos_evento(self, evento_id: str) -> DatosDeEvento | None:
        """`estado_venta_evento` con `FOR SHARE`."""
        ...

    def orden_por_clave(self, dueño: Dueño, clave: uuid.UUID) -> Orden | None: ...

    def orden_de_reserva(self, reserva_id: int) -> Orden | None: ...

    def orden(self, orden_id: int) -> Orden | None:
        """La orden sin bloquearla."""
        ...

    def bloquear_orden(self, orden_id: int) -> Orden | None:
        """`SELECT ... FOR UPDATE` de la orden."""
        ...

    def guardar_orden_nueva(self, orden: Orden) -> Orden:
        """Inserta la orden. La misma clave del usuario en otra orden → `ClaveIdempotenciaReutilizada`."""
        ...

    def vincular_intento(self, orden_id: int, intento_id: str, checkout_url: str) -> bool:
        """Guarda el intento solo si la orden sigue `PENDIENTE` y sin intento. Devuelve si lo guardó."""
        ...

    def guardar_estado_orden(self, orden: Orden, ahora: datetime) -> None: ...

    def ordenes_en_curso(self, limite: int) -> list[int]:
        """Ids de órdenes `PENDIENTE` cuya reserva está `PROCESANDO_PAGO`, las más viejas primero."""
        ...

    def confirmar_inventario(self, reserva: Reserva, ahora: datetime) -> None:
        """Asientos de la reserva `RESERVADO` → `VENDIDO` y, por sector, reservadas → vendidas."""
        ...

    def guardar_tickets(self, tickets: Sequence[Ticket]) -> None: ...

    def verificacion(self, reserva_id: int) -> VerificacionComprador | None:
        """Los datos del comprador de una reserva de invitado y su verificación (sin bloquear: el
        lock es el de la reserva)."""
        ...

    def guardar_verificacion(self, verificacion: VerificacionComprador) -> None:
        """Inserta o reemplaza la verificación de la reserva."""
        ...

    # --- compra confirmada (etapa2-sales-compra-confirmada, design D2 y D3) ---

    def registrar_envios(self, envios: Sequence[EnvioDeConfirmacion]) -> None:
        """Inserta los envíos de confirmación; uno que ya existe para la orden y el canal se ignora."""
        ...

    def reclamar_envios(self, ahora: datetime, limite: int, lease_hasta: datetime) -> list[EnvioDeConfirmacion]:
        """Envíos `PENDIENTE` con `proximo_intento_en <= ahora`, con `FOR UPDATE SKIP LOCKED`; les
        pone `proximo_intento_en = lease_hasta` para que otra instancia no los tome."""
        ...

    def guardar_envio(self, envio: EnvioDeConfirmacion) -> None:
        """Actualiza estado, intentos, próximo intento, `enviado_en` y el último error."""
        ...


UnidadDeTrabajoCompras = Callable[[], AbstractContextManager[RepositorioCompras]]


class Notificador(Protocol):
    """Notifications (envío directo, `POST /api/v1/envios`). Lanza `NotificacionesNoDisponibles` si
    el envío no se aceptó, por la causa que sea."""

    def enviar_codigo(self, envio: EnvioDeCodigo) -> None:
        """Idempotente por `envio.clave` (`Idempotency-Key`)."""
        ...


class LimitadorDeConsultas(Protocol):
    """Intentos fallidos de "Ver mi compra" por IP y por email u orden (design D6 de
    etapa2-sales-compra-confirmada). Si el almacén no responde, deja pasar."""

    def intentar(self, ip: str | None, email: str | None, orden_id: int | None) -> Any:
        """Cuenta un intento antes de consultar; por encima del límite lanza `DemasiadosIntentos`.
        Devuelve un recibo para `devolver` si la consulta acierta."""
        ...

    def devolver(self, recibo: Any) -> None: ...


class NotificadorDeConfirmaciones(Protocol):
    """Notifications, plantilla `compra-confirmada` (design D4 de etapa2-sales-compra-confirmada).
    Lanza `NotificacionesNoDisponibles` si el envío no se aceptó; los reintentos son de la tarea."""

    def enviar_confirmacion(self, pedido: PedidoDeConfirmacion) -> None:
        """Idempotente por `pedido.clave` (`Idempotency-Key`)."""
        ...


class CuentasDeIdentity(Protocol):
    """Identity, `GET /api/v1/users/me` con el token del usuario (design D5). Nunca lanza."""

    def datos_de(self, access_token: str) -> DatosDeCuenta | None:
        """Nombre y email de la cuenta, o None si identity no respondió o rechazó el token."""
        ...


class PasarelaDePagos(Protocol):
    """Payments (contrato `payments/payment-intents`). Lanza `PagosNoDisponible` (reintentable),
    `PagosRechazo` (4xx o fuera de contrato) o `TokenRechazado` (401)."""

    def crear_intento(self, pedido: PedidoDeIntento, clave: uuid.UUID) -> ResultadoDePago:
        """Idempotente por `clave` (`Idempotency-Key`)."""
        ...

    def consultar_intento(self, intento_id: str) -> ResultadoDePago: ...


@dataclass(frozen=True)
class TicketVista:
    codigo: uuid.UUID
    estado: str
    orden_id: int
    evento_id: str
    evento_nombre: str
    evento_inicia_en: datetime
    sector_evento_id: str
    sector_nombre: str
    asiento_evento_id: str | None
    fila: str | None
    numero: int | None
    precio_pagado: str
    creado_en: datetime
    usuario_id: uuid.UUID | None = None  # dueño del ticket, para decidir el acceso (no se expone)
    evento_finaliza_en: datetime | None = None
    invitado_id: uuid.UUID | None = None  # o el invitado dueño (etapa2-sales-checkout-invitado)
    # Descriptivos del evento para mis entradas (etapa2-sales-mis-entradas-visual); nulos si catalog no los informó.
    evento_lugar: str | None = None
    evento_imagen_hero: str | None = None
    evento_imagen_tile: str | None = None


class LecturaDeCompras(Protocol):
    """Consultas de órdenes y tickets, sin locks ni efectos."""

    def obtener_orden(self, orden_id: int) -> Orden | None: ...

    def tickets_de_orden(self, orden_id: int) -> list[TicketVista]: ...

    def tickets_de_usuario(self, usuario_id: uuid.UUID, limite: int) -> list[TicketVista]: ...

    def ticket_por_codigo(self, codigo: uuid.UUID) -> TicketVista | None:
        """El ticket con ese código público, o None."""
        ...

    def token_por_hash(self, hash_token: str) -> TokenInvitado | None:
        """Para reconocer al invitado dueño por su token (etapa2-sales-checkout-invitado, D9)."""
        ...

    def orden_por_codigo_compra(self, hash_codigo: str) -> Orden | None:
        """La orden con ese hash de código de compra (etapa2-sales-compra-confirmada, D6), o None."""
        ...


# `with lectura() as repo:` abre una transacción de solo lectura.
FabricaLecturaDeCompras = Callable[[], AbstractContextManager[LecturaDeCompras]]
