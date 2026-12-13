"""Casos de uso de compras: checkout, resultado del pago, órdenes en curso y consultas
(change etapa1-sales-checkout, design D1–D5, D7 y D10).

Son sincrónicos: la API, las páginas y la tarea los ejecutan en un hilo. La pasarela de pagos se
recibe en cada ejecución porque lleva el token de servicio vigente.
"""

import hmac
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sales.application.inventario import RefrescarDisponibilidad, RelojSistema
from sales.application.reservas import invitado_vigente
from sales.domain.codigo_compra import CLAVE_DESARROLLO, CodigosDeCompra, es_valido
from sales.domain.comprador import DatosDeCuenta
from sales.domain.compras import (
    DatosDeEvento,
    EmisorDeTickets,
    EstadoIntento,
    EstadoOrden,
    Orden,
    PedidoDeIntento,
    ResultadoDePago,
    SolicitudDeCheckout,
    compra_confirmada,
    orden_creada,
)
from sales.domain.confirmaciones import (
    LEASE,
    EnvioDeConfirmacion,
    EstadoEnvio,
    envios_para,
    pedido_de_confirmacion,
)
from sales.domain.errores import (
    ClaveIdempotenciaReutilizada,
    CompradorNoVerificado,
    CompraNoEncontrada,
    CompraNoPermitida,
    EventoNoALaVenta,
    InvitadoNoIdentificado,
    OrdenNoEncontrada,
    PagosNoDisponible,
    PagosRechazo,
    ReservaNoEncontrada,
    ReservaNoPagable,
    TicketNoEncontrado,
)
from sales.domain.puertos import (
    CacheDeInventario,
    CuentasDeIdentity,
    FabricaLecturaDeCompras,
    LimitadorDeConsultas,
    NotificadorDeConfirmaciones,
    PasarelaDePagos,
    Reloj,
    TicketVista,
    UnidadDeTrabajo,
    UnidadDeTrabajoCompras,
)
from sales.domain.reservas import ClaveIdempotencia, Reserva, reserva_vencida
from sales.domain.valores import EstadoReserva, EstadoVenta
from ticketera_logging import get_logger

log = get_logger("sales.compras")

LOTE_PAGOS = 100
LOTE_CONFIRMACIONES = 20
LIMITE_TICKETS = 200


@dataclass(frozen=True)
class QuienPaga:
    """Quién pide el checkout (design D7 de etapa2-sales-checkout-invitado): el usuario de la sesión
    (si la hay), si esa sesión puede comprar (`customer` sin `admin` ni `event_owner`) y el token de
    invitado del pedido (si lo trae). `access_token` es el token de la sesión, para leer nombre y email
    de la cuenta en identity (design D5 de etapa2-sales-compra-confirmada)."""

    usuario_id: uuid.UUID | None = None
    puede_comprar: bool = True
    token_invitado: str | None = field(default=None, repr=False)
    access_token: str | None = field(default=None, repr=False)

    @classmethod
    def de(cls, valor: "QuienPaga | uuid.UUID") -> "QuienPaga":
        return valor if isinstance(valor, QuienPaga) else cls(usuario_id=valor)


@dataclass(frozen=True)
class ResultadoCheckout:
    orden: Orden
    nueva: bool  # True → 201; False → 200 (orden recuperada)


class CompletarIntento:
    """Crea el intento de pago de una orden que todavía no lo tiene (fuera de toda transacción) y lo
    guarda con la transacción B. Lo usan el checkout y la tarea de órdenes en curso (design D1, D5)."""

    def __init__(self, uow: UnidadDeTrabajoCompras, sales_ui_url: str, reloj: Reloj) -> None:
        self.uow = uow
        self.sales_ui_url = sales_ui_url
        self.reloj = reloj

    def ejecutar(self, orden: Orden, reserva: Reserva, evento: DatosDeEvento, pagos: PasarelaDePagos) -> Orden:
        if orden.intento_pago_id is not None:
            return orden
        if self.reloj.ahora() >= reserva.vence_en:
            # Con la reserva vencida, la orden sin intento se vence localmente (D5): no se crea otro.
            raise ReservaNoPagable(f"la reserva {reserva.id} venció sin intento de pago")
        pedido = PedidoDeIntento.para(orden, reserva, evento, self.sales_ui_url)
        intento = pagos.crear_intento(pedido, orden.clave)  # PagosNoDisponible / PagosRechazo
        with self.uow() as repo:
            if repo.vincular_intento(orden.id, intento.intento_id, intento.checkout_url):
                log.info("intento_de_pago_creado", orden_id=orden.id, intento_id=intento.intento_id)
                return orden.vincular_intento(intento.intento_id, intento.checkout_url)
            actual = repo.bloquear_orden(orden.id)
        if actual is not None and actual.intento_pago_id is not None:
            return actual  # otra solicitud lo guardó (es el mismo intento: payments es idempotente)
        raise ReservaNoPagable(f"la orden {orden.id} ya no está pendiente")


class IniciarCheckout:
    """Crea o recupera la orden de una reserva y su intento de pago (design D1).

    1. Transacción A: reserva `FOR UPDATE` → clave → orden existente o nueva (reserva →
       `PROCESANDO_PAGO`, `OrdenCreada`).
    2. Fuera de la transacción, si falta, el intento en payments con la clave de la orden.
    3. Transacción B: guarda el intento si la orden sigue `PENDIENTE` y sin intento.

    Con sesión, antes de la transacción A y si la reserva todavía no tiene orden, lee de identity el
    nombre y el email de la cuenta para la confirmación (design D5 de etapa2-sales-compra-confirmada).
    Sin respuesta de identity, la orden se crea sin ellos.
    """

    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        *,
        sales_ui_url: str,
        reloj: Reloj | None = None,
        cuentas: CuentasDeIdentity | None = None,
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.completar = CompletarIntento(uow, sales_ui_url, self.reloj)
        self.cuentas = cuentas

    def _datos_de_cuenta(self, quien: QuienPaga, reserva_id: int) -> DatosDeCuenta | None:
        if self.cuentas is None or quien.usuario_id is None or not quien.access_token:
            return None
        with self.uow() as repo:
            if repo.orden_de_reserva(reserva_id) is not None:
                return None  # reintento: la orden ya existe y no cambia
        return self.cuentas.datos_de(quien.access_token)

    def ejecutar(
        self, quien: QuienPaga | uuid.UUID, reserva_id: int, clave: ClaveIdempotencia, pagos: PasarelaDePagos
    ) -> ResultadoCheckout:
        quien = QuienPaga.de(quien)
        solicitud = SolicitudDeCheckout(reserva_id, clave)
        cuenta = self._datos_de_cuenta(quien, reserva_id)
        with self.uow() as repo:
            reserva = self._reserva_del_que_paga(repo, quien, reserva_id)
            por_clave = repo.orden_por_clave(reserva.dueño, clave.valor)
            if por_clave is not None and por_clave.hash_solicitud != solicitud.hash:
                raise ClaveIdempotenciaReutilizada("la clave ya se usó para el checkout de otra reserva")
            orden = repo.orden_de_reserva(reserva_id)
            evento = repo.datos_evento(reserva.evento_id)
            nueva = orden is None
            if orden is None:
                ahora = self.reloj.ahora()
                en_pago = reserva.iniciar_pago(ahora)  # ReservaNoPagable si no está PENDIENTE vigente
                if evento is None or evento.estado is not EstadoVenta.HABILITADO:
                    raise EventoNoALaVenta(f"el evento {reserva.evento_id} no está a la venta")
                comprador = None
                if reserva.invitado_id is not None:
                    verificacion = repo.verificacion(reserva_id)
                    if verificacion is None or not verificacion.verificada:
                        raise CompradorNoVerificado("falta verificar el email del comprador")
                    comprador = verificacion.datos
                orden = repo.guardar_orden_nueva(Orden.para(reserva, solicitud, ahora, comprador, cuenta))
                repo.guardar_estado(en_pago, ahora)
                repo.registrar_evento(orden_creada(orden, ahora))
        if nueva:
            log.info("orden_creada", orden_id=orden.id, reserva_id=reserva_id, monto_total=str(orden.monto_total))
        if orden.estado is EstadoOrden.VENCIDA:
            raise ReservaNoPagable(f"el pago de la reserva {reserva_id} venció")
        if orden.pendiente and orden.intento_pago_id is None:
            orden = self.completar.ejecutar(orden, reserva, evento, pagos)
        return ResultadoCheckout(orden, nueva)

    def _reserva_del_que_paga(self, repo, quien: QuienPaga, reserva_id: int) -> Reserva:
        """La reserva bloqueada si quien pide es su dueño (design D7). Una sesión de `admin` o
        `event_owner` ya la rechazó la API con 403, también sobre una reserva de invitado.

        - Sin sesión ni token vigente: `InvitadoNoIdentificado` (401).
        - Reserva de usuario: la sesión del dueño, que además puede comprar (403 si no).
        - Reserva de invitado: el token dueño, haya o no sesión (el dueño se fija al reservar).
        """
        fila = invitado_vigente(repo, quien.token_invitado, self.reloj.ahora())
        if quien.usuario_id is None and fila is None:
            raise InvitadoNoIdentificado("falta la sesión o un token de invitado vigente")
        reserva = repo.bloquear_reserva(reserva_id)
        if reserva is not None and reserva.usuario_id is not None and reserva.usuario_id == quien.usuario_id:
            if not quien.puede_comprar:
                raise CompraNoPermitida("tu usuario no puede comprar entradas")
            return reserva
        if (
            reserva is not None
            and reserva.invitado_id is not None
            and fila is not None
            and fila.id == reserva.invitado_id
        ):
            return reserva
        raise ReservaNoEncontrada(f"no existe la reserva {reserva_id}")


class AplicarResultadoDePago:
    """Aplica el estado final de un intento a su orden, una sola vez (design D3 y D10). Idempotente
    por estado: reserva y orden se bloquean y se vuelve a mirar si la orden sigue `PENDIENTE`.

    Con el pago aprobado, en la misma transacción, asigna el código de compra a la orden de un
    invitado y encola los envíos de confirmación (design D1 y D2 de etapa2-sales-compra-confirmada)."""

    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        reloj: Reloj | None = None,
        emisor: EmisorDeTickets | None = None,
        codigos: CodigosDeCompra | None = None,
        *,
        lectura_inventario: UnidadDeTrabajo | None = None,
        cache: CacheDeInventario | None = None,
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.emisor = emisor or EmisorDeTickets()
        self.codigos = codigos or CodigosDeCompra(CLAVE_DESARROLLO)
        self.refrescar = RefrescarDisponibilidad(lectura_inventario, cache)

    def ejecutar(self, orden: Orden, resultado: ResultadoDePago) -> str:
        """Devuelve `pagada`, `vencida`, `sin_cambios` o `anomalia`."""
        if not resultado.estado.final:
            return "sin_cambios"
        with self.uow() as repo:
            reserva = repo.bloquear_reserva(orden.reserva_id)
            actual = repo.bloquear_orden(orden.id)
            if reserva is None or actual is None or not actual.pendiente:
                return "sin_cambios"
            if actual.intento_pago_id != resultado.intento_id:
                return self._anomalia(actual, resultado, "intento_distinto")
            ahora = self.reloj.ahora()
            if resultado.estado is EstadoIntento.APROBADO:
                if reserva.estado is not EstadoReserva.PROCESANDO_PAGO:
                    return self._anomalia(actual, resultado, "reserva_no_vigente")
                if resultado.monto != actual.monto_total.valor or resultado.moneda != actual.moneda:
                    return self._anomalia(actual, resultado, "monto_distinto")
                repo.confirmar_inventario(reserva, ahora)
                repo.guardar_estado(reserva.confirmar(ahora), ahora)
                pagada = actual.pagar(resultado.aprobado_en or ahora)
                if pagada.es_de_invitado:
                    pagada = pagada.con_codigo_compra(self.codigos.hash_de_orden(pagada.id))
                repo.guardar_estado_orden(pagada, ahora)
                tickets = self.emisor.emitir(reserva, pagada, ahora)
                repo.guardar_tickets(tickets)
                repo.registrar_evento(compra_confirmada(pagada, tickets, ahora))
                envios = envios_para(pagada, ahora)
                if envios:
                    repo.registrar_envios(envios)
                else:
                    log.warning("confirmacion_sin_email", orden_id=pagada.id)
                desenlace = "pagada"
            else:  # vencido
                if reserva.estado is not EstadoReserva.PROCESANDO_PAGO:
                    return "sin_cambios"
                _vencer(repo, reserva, actual, ahora)
                desenlace = "vencida"
        # Pagada (reservado -> vendido) o vencida (se libera): el inventario cambió.
        self.refrescar.ejecutar(reserva.evento_id)
        log.info("resultado_de_pago_aplicado", orden_id=orden.id, intento_id=resultado.intento_id, resultado=desenlace)
        return desenlace

    @staticmethod
    def _anomalia(orden: Orden, resultado: ResultadoDePago, motivo: str) -> str:
        log.error(
            "pago_anomalo",
            motivo=motivo,
            orden_id=orden.id,
            intento_id=resultado.intento_id,
            monto_esperado=str(orden.monto_total),
            monto_recibido=str(resultado.monto),
        )
        return "anomalia"


def _vencer(repo, reserva: Reserva, orden: Orden, ahora) -> None:
    """Libera el inventario y vence reserva y orden (misma operación que la tarea de vencimiento)."""
    repo.liberar_inventario(reserva, ahora)
    vencida = reserva.vencer_pago()
    repo.guardar_estado(vencida, ahora)
    repo.guardar_estado_orden(orden.vencer(), ahora)
    repo.registrar_evento(reserva_vencida(vencida, ahora))


class VencerOrdenSinIntento:
    """Una orden sin intento cuya reserva llegó a `vence_en` se vence localmente (design D5)."""

    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        reloj: Reloj | None = None,
        *,
        lectura_inventario: UnidadDeTrabajo | None = None,
        cache: CacheDeInventario | None = None,
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.refrescar = RefrescarDisponibilidad(lectura_inventario, cache)

    def ejecutar(self, orden: Orden) -> bool:
        with self.uow() as repo:
            reserva = repo.bloquear_reserva(orden.reserva_id)
            actual = repo.bloquear_orden(orden.id)
            ahora = self.reloj.ahora()
            if (
                reserva is None
                or actual is None
                or not actual.pendiente
                or actual.intento_pago_id is not None
                or reserva.estado is not EstadoReserva.PROCESANDO_PAGO
                or ahora < reserva.vence_en
            ):
                return False
            _vencer(repo, reserva, actual, ahora)
        self.refrescar.ejecutar(reserva.evento_id)
        log.info("orden_sin_intento_vencida", orden_id=orden.id, reserva_id=orden.reserva_id)
        return True


class ConsultarPagosEnCurso:
    """Ciclo de la tarea periódica (design D4 y D5): por cada orden `PENDIENTE` con la reserva
    `PROCESANDO_PAGO`, consulta su intento y aplica el resultado; sin intento, lo crea (reserva
    vigente) o vence la orden (reserva vencida). Una falla en una orden no frena a las demás; con el
    circuito hacia payments abierto se corta el ciclo."""

    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        *,
        sales_ui_url: str,
        reloj: Reloj | None = None,
        lote: int = LOTE_PAGOS,
        codigos: CodigosDeCompra | None = None,
        lectura_inventario: UnidadDeTrabajo | None = None,
        cache: CacheDeInventario | None = None,
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.lote = lote
        refresco = {"lectura_inventario": lectura_inventario, "cache": cache}
        self.aplicar = AplicarResultadoDePago(uow, self.reloj, codigos=codigos, **refresco)
        self.completar = CompletarIntento(uow, sales_ui_url, self.reloj)
        self.vencer = VencerOrdenSinIntento(uow, self.reloj, **refresco)

    def hay_ordenes_en_curso(self) -> bool:
        with self.uow() as repo:
            return bool(repo.ordenes_en_curso(1))

    def ejecutar(self, pagos: PasarelaDePagos) -> int:
        """Devuelve la cantidad de órdenes que cambiaron."""
        with self.uow() as repo:
            ids = repo.ordenes_en_curso(self.lote)
        cambiadas = 0
        for orden_id in ids:
            if getattr(pagos, "circuito_abierto", False):
                log.warning("consulta_de_pagos_cortada", motivo="circuito_abierto", pendientes=len(ids))
                break
            try:
                cambiadas += self.procesar(orden_id, pagos)
            except (PagosNoDisponible, PagosRechazo, ReservaNoPagable) as exc:
                log.warning("consulta_de_pago_fallida", orden_id=orden_id, error=exc.code)
            except Exception as exc:  # noqa: BLE001  (una orden no frena a las demás)
                log.error("consulta_de_pago_error", orden_id=orden_id, error_type=type(exc).__name__)
        return cambiadas

    def procesar(self, orden_id: int, pagos: PasarelaDePagos) -> int:
        with self.uow() as repo:
            orden = repo.orden(orden_id)
            reserva = repo.obtener(orden.reserva_id) if orden else None
            evento = repo.datos_evento(reserva.evento_id) if reserva else None
        if orden is None or reserva is None or not orden.pendiente:
            return 0
        if orden.intento_pago_id is None:
            if self.reloj.ahora() >= reserva.vence_en:
                return int(self.vencer.ejecutar(orden))
            self.completar.ejecutar(orden, reserva, evento, pagos)
            return 0
        resultado = pagos.consultar_intento(orden.intento_pago_id)
        return int(self.aplicar.ejecutar(orden, resultado) in ("pagada", "vencida"))


# --- consultas -------------------------------------------------------------------------------


def es_dueño(
    repo,
    usuario_dueño: uuid.UUID | None,
    invitado_dueño: uuid.UUID | None,
    usuario_id: uuid.UUID | None,
    token: str | None,
    ahora: datetime,
) -> bool:
    """Si quien consulta es el dueño: por su sesión o por su token de invitado vigente; con los dos,
    alcanza con que coincida uno (design D9 de etapa2-sales-checkout-invitado)."""
    if usuario_id is not None and usuario_dueño == usuario_id:
        return True
    if invitado_dueño is None or not token:
        return False
    fila = invitado_vigente(repo, token, ahora)
    return fila is not None and fila.id == invitado_dueño


def _visible(
    repo, orden: Orden | None, usuario_id: uuid.UUID | None, es_admin: bool, token: str | None, ahora: datetime
) -> Orden:
    if orden is None or not (es_admin or es_dueño(repo, orden.usuario_id, orden.invitado_id, usuario_id, token, ahora)):
        raise OrdenNoEncontrada("no existe la orden")
    return orden


class ConsultarOrden:
    """La orden para su dueño o un `admin`, tal como está en sales (sin consultar a payments)."""

    def __init__(self, lectura: FabricaLecturaDeCompras, reloj: Reloj | None = None) -> None:
        self.lectura = lectura
        self.reloj = reloj or RelojSistema()

    def ejecutar(
        self, orden_id: int, usuario_id: uuid.UUID | None, es_admin: bool, token_invitado: str | None = None
    ) -> Orden:
        with self.lectura() as repo:
            return _visible(
                repo, repo.obtener_orden(orden_id), usuario_id, es_admin, token_invitado, self.reloj.ahora()
            )


class ConsultarTickets:
    def __init__(
        self, lectura: FabricaLecturaDeCompras, *, limite: int = LIMITE_TICKETS, reloj: Reloj | None = None
    ) -> None:
        self.lectura = lectura
        self.limite = limite
        self.reloj = reloj or RelojSistema()

    def de_orden(
        self, orden_id: int, usuario_id: uuid.UUID | None, es_admin: bool, token_invitado: str | None = None
    ) -> list[TicketVista]:
        with self.lectura() as repo:
            _visible(repo, repo.obtener_orden(orden_id), usuario_id, es_admin, token_invitado, self.reloj.ahora())
            return repo.tickets_de_orden(orden_id)

    def de_usuario(self, usuario_id: uuid.UUID) -> list[TicketVista]:
        with self.lectura() as repo:
            return repo.tickets_de_usuario(usuario_id, self.limite)

    def por_codigo(
        self, codigo: uuid.UUID, usuario_id: uuid.UUID | None, es_admin: bool, token_invitado: str | None = None
    ) -> TicketVista:
        """El ticket para su dueño (por sesión o por token de invitado) o un `admin`. Inexistente o ajeno
        → `TicketNoEncontrado` con el mismo mensaje, sin el código (etapa1-sales-tickets, design D2)."""
        with self.lectura() as repo:
            ticket = repo.ticket_por_codigo(codigo)
            visible = ticket is not None and (
                es_admin
                or es_dueño(repo, ticket.usuario_id, ticket.invitado_id, usuario_id, token_invitado, self.reloj.ahora())
            )
        if not visible:
            raise TicketNoEncontrado("no existe el ticket")
        return ticket


@dataclass(frozen=True)
class VistaCompra:
    orden: Orden
    reserva: Reserva
    evento_nombre: str
    tickets: list[TicketVista] = field(default_factory=list)
    # True solo cuando se consultó a payments en esta carga; habilita el link "Continuar el pago".
    pago_consultado: bool = False
    # Fecha, lugar e imagen para el banner de la página (etapa2-sales-compra-visual); None si no existe.
    evento: DatosDeEvento | None = None


class ActualizarCompra:
    """Para la página de regreso (`/compra/{orden_id}`, design D7): con la orden `PENDIENTE` y su
    intento, consulta a payments y aplica el resultado; después devuelve la compra. Si payments no
    responde, devuelve la compra como está."""

    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        lectura: FabricaLecturaDeCompras,
        reloj: Reloj | None = None,
        codigos: CodigosDeCompra | None = None,
        *,
        lectura_inventario: UnidadDeTrabajo | None = None,
        cache: CacheDeInventario | None = None,
    ) -> None:
        self.uow = uow
        self.lectura = lectura
        self.reloj = reloj or RelojSistema()
        self.aplicar = AplicarResultadoDePago(
            uow, reloj, codigos=codigos, lectura_inventario=lectura_inventario, cache=cache
        )

    def ejecutar(
        self,
        orden_id: int,
        usuario_id: uuid.UUID | None,
        es_admin: bool,
        pagos: PasarelaDePagos | None,
        token_invitado: str | None = None,
    ) -> VistaCompra:
        with self.lectura() as repo:
            orden = _visible(
                repo, repo.obtener_orden(orden_id), usuario_id, es_admin, token_invitado, self.reloj.ahora()
            )
        pago_consultado = False
        if pagos is not None and orden.pendiente and orden.intento_pago_id is not None:
            try:
                resultado = pagos.consultar_intento(orden.intento_pago_id)
                pago_consultado = True
                self.aplicar.ejecutar(orden, resultado)
            except (PagosNoDisponible, PagosRechazo) as exc:
                log.warning("consulta_de_pago_fallida", orden_id=orden_id, error=exc.code)
        with self.uow() as repo:
            reserva = repo.obtener(orden.reserva_id)
            evento = repo.datos_evento(orden.evento_id)
        with self.lectura() as repo:
            orden = repo.obtener_orden(orden_id)
            tickets = repo.tickets_de_orden(orden_id)
        return VistaCompra(orden, reserva, evento.nombre if evento else "", tickets, pago_consultado, evento)


class EnviarConfirmaciones:
    """Ciclo de la tarea `confirmaciones` (design D3 de etapa2-sales-compra-confirmada).

    `reclamar` toma hasta 20 envíos `PENDIENTE` vencidos en una transacción corta y les pone un lease
    de 60 s. `enviar` arma cada pedido sin transacción, llama a notifications con la clave
    `<orden_id>-<canal>` y registra el resultado: `ENVIADO`, o un intento más con backoff y, al
    vigésimo, `FALLIDO` con `confirmacion_fallida` en el log. Un envío que falla no frena a los demás.
    """

    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        lectura: FabricaLecturaDeCompras,
        *,
        sales_ui_url: str,
        reloj: Reloj | None = None,
        codigos: CodigosDeCompra | None = None,
        lote: int = LOTE_CONFIRMACIONES,
    ) -> None:
        self.uow = uow
        self.lectura = lectura
        self.sales_ui_url = sales_ui_url
        self.reloj = reloj or RelojSistema()
        self.codigos = codigos or CodigosDeCompra(CLAVE_DESARROLLO)
        self.lote = lote

    def reclamar(self) -> list[EnvioDeConfirmacion]:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            return repo.reclamar_envios(ahora, self.lote, ahora + LEASE)

    def enviar(self, envios: list[EnvioDeConfirmacion], notificador: NotificadorDeConfirmaciones) -> int:
        """Devuelve la cantidad de envíos aceptados por notifications."""
        enviados = 0
        for envio in envios:
            try:
                notificador.enviar_confirmacion(self._pedido(envio))
            except Exception as exc:  # noqa: BLE001  (un envío no frena a los demás)
                self._fallo(envio, getattr(exc, "code", None) or type(exc).__name__)
                continue
            with self.uow() as repo:
                repo.guardar_envio(envio.enviado(self.reloj.ahora()))
            enviados += 1
        return enviados

    def ejecutar(self, notificador: NotificadorDeConfirmaciones) -> int:
        return self.enviar(self.reclamar(), notificador)

    def _pedido(self, envio: EnvioDeConfirmacion):
        with self.lectura() as repo:
            orden = repo.obtener_orden(envio.orden_id)
            if orden is None:
                raise OrdenNoEncontrada(f"orden {envio.orden_id}")
            tickets = repo.tickets_de_orden(orden.id)
        codigo = self.codigos.codigo(orden.id) if orden.es_de_invitado else None
        return pedido_de_confirmacion(envio, orden, tickets, codigo, self.sales_ui_url)

    def _fallo(self, envio: EnvioDeConfirmacion, motivo: str) -> None:
        nuevo = envio.fallo(motivo, self.reloj.ahora())
        with self.uow() as repo:
            repo.guardar_envio(nuevo)
        if nuevo.estado is EstadoEnvio.FALLIDO:
            log.error(
                "confirmacion_fallida",
                orden_id=envio.orden_id,
                canal=envio.canal.value,
                intentos=nuevo.intentos,
                error=motivo,
            )
        else:
            log.warning(
                "confirmacion_reintento",
                orden_id=envio.orden_id,
                canal=envio.canal.value,
                intentos=nuevo.intentos,
                error=motivo,
            )


@dataclass(frozen=True)
class CompraConsultada:
    orden: Orden
    tickets: list[TicketVista]

    @property
    def evento_nombre(self) -> str | None:
        return self.tickets[0].evento_nombre if self.tickets else None


class ConsultarCompraPorCodigo:
    """ "Ver mi compra" (design D6 de etapa2-sales-compra-confirmada): el código de compra con el email
    del comprador o con el id de la orden. Solo cuentan las órdenes de invitado `PAGADA`; cualquier
    otra combinación es `CompraNoEncontrada`, sin decir qué dato falló.

    El limitador cuenta el intento antes de consultar (por encima del límite, `DemasiadosIntentos`
    sin tocar la base) y lo devuelve si la compra aparece: solo cuentan los fallos."""

    def __init__(
        self,
        lectura: FabricaLecturaDeCompras,
        limitador: LimitadorDeConsultas,
        codigos: CodigosDeCompra | None = None,
    ) -> None:
        self.lectura = lectura
        self.limitador = limitador
        self.codigos = codigos or CodigosDeCompra(CLAVE_DESARROLLO)

    def ejecutar(
        self, codigo: str, *, email: str | None = None, orden_id: int | None = None, ip: str | None = None
    ) -> CompraConsultada:
        if (email is None) == (orden_id is None):
            raise ValueError("hace falta el email o el id de la orden, no los dos")
        email = email.strip().lower() if email is not None else None
        recibo = self.limitador.intentar(ip, email, orden_id)
        compra = self._buscar(codigo, email, orden_id)
        if compra is None:
            raise CompraNoEncontrada("No encontramos una compra con esos datos")
        self.limitador.devolver(recibo)
        return compra

    def _buscar(self, codigo: str, email: str | None, orden_id: int | None) -> CompraConsultada | None:
        if not es_valido(codigo):
            return None
        hash_codigo = self.codigos.hash(codigo)
        with self.lectura() as repo:
            if email is not None:
                orden = repo.orden_por_codigo_compra(hash_codigo)
                if orden is None or (orden.email_comprador or "").lower() != email:
                    return None
            else:
                orden = repo.obtener_orden(orden_id)
                if orden is None or orden.codigo_compra_hash is None:
                    return None
                if not hmac.compare_digest(orden.codigo_compra_hash, hash_codigo):
                    return None
            if not orden.es_de_invitado or orden.estado is not EstadoOrden.PAGADA:
                return None
            return CompraConsultada(orden, repo.tickets_de_orden(orden.id))
