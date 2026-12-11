"""Errores del dominio de sales. Cada uno tiene el código que expone la API."""


class ErrorDeSales(Exception):
    code = "SALES_ERROR"


class EventoNoEncontrado(ErrorDeSales):
    """El evento no existe (en sales o en catalog)."""

    code = "EVENT_NOT_FOUND"


class ConfiguracionInvalida(ErrorDeSales):
    """La configuración de venta que informó catalog no cumple el contrato."""

    code = "CATALOG_INVALID_CONFIGURATION"


class ConfiguracionInmutable(ErrorDeSales):
    """Catalog cambió sectores o asientos de un evento ya sincronizado."""

    code = "IMMUTABLE_CONFIGURATION"


class CatalogoNoDisponible(ErrorDeSales):
    """Catalog (o el token de servicio, o el lock del evento) no está disponible: se puede reintentar."""

    code = "CATALOG_UNAVAILABLE"


class CatalogoRechazo(ErrorDeSales):
    """Catalog rechazó la consulta con un 4xx distinto de 404: error de contrato, no se reintenta."""

    code = "CATALOG_REJECTED"


# --- Reservas -------------------------------------------------------------------------------


class ClaveIdempotenciaRequerida(ErrorDeSales):
    """Falta el header `Idempotency-Key`."""

    code = "IDEMPOTENCY_KEY_REQUIRED"


class ClaveIdempotenciaInvalida(ErrorDeSales):
    """El header `Idempotency-Key` no es un UUID."""

    code = "IDEMPOTENCY_KEY_INVALID"


class ClaveIdempotenciaReutilizada(ErrorDeSales):
    """La misma clave se usó antes con otra solicitud."""

    code = "IDEMPOTENCY_KEY_REUSED"


class SolicitudInvalida(ErrorDeSales):
    """Ítems vacíos, repetidos, de otro evento o incoherentes con el tipo de sector."""

    code = "INVALID_ITEMS"


class DemasiadasEntradas(ErrorDeSales):
    """La reserva supera el máximo de entradas por reserva (y por compra)."""

    code = "TOO_MANY_TICKETS"


class EventoNoALaVenta(ErrorDeSales):
    """El evento existe pero no está `HABILITADO` o está fuera de su ventana de ventas."""

    code = "EVENT_NOT_ON_SALE"


class AsientosNoDisponibles(ErrorDeSales):
    """Algún asiento pedido no está `DISPONIBLE` o lo está reservando otra solicitud."""

    code = "SEATS_NOT_AVAILABLE"

    def __init__(self, asientos: list[str] | tuple[str, ...], mensaje: str | None = None) -> None:
        self.asientos = sorted(asientos)
        super().__init__(mensaje or f"asientos no disponibles: {self.asientos}")


class CupoInsuficiente(ErrorDeSales):
    """Un sector general no tiene cupo para la cantidad pedida."""

    code = "INSUFFICIENT_CAPACITY"

    def __init__(self, sectores: list[str] | tuple[str, ...], mensaje: str | None = None) -> None:
        self.sectores = sorted(sectores)
        super().__init__(mensaje or f"cupo insuficiente en los sectores: {self.sectores}")


class DemasiadasReservasActivas(ErrorDeSales):
    """El token de invitado ya tiene el máximo de reservas sin pagar (`INVITADO_MAX_RESERVAS_ACTIVAS`)."""

    code = "TOO_MANY_ACTIVE_RESERVATIONS"


class DemasiadosPedidos(ErrorDeSales):
    """Una IP superó el límite de reservas o de tokens de invitado de su ventana."""

    code = "TOO_MANY_REQUESTS"

    def __init__(self, segundos: int, mensaje: str | None = None) -> None:
        self.segundos = max(1, int(segundos))
        super().__init__(mensaje or f"demasiados pedidos; probá de nuevo en {self.segundos} segundos")


class ReservaNoEncontrada(ErrorDeSales):
    """La reserva no existe o es de otro usuario (no se revela cuál de los dos)."""

    code = "RESERVATION_NOT_FOUND"


class ReservaOcupada(ErrorDeSales):
    """PostgreSQL no dio un lock a tiempo (`lock_timeout`) o detectó un deadlock: se puede reintentar."""

    code = "RESERVATION_BUSY"


class TransicionInvalida(ErrorDeSales):
    """Cambio de estado no permitido por el agregado (error de programación)."""

    code = "INVALID_TRANSITION"


# --- Checkout, órdenes y pagos --------------------------------------------------------------


class ReservaNoPagable(ErrorDeSales):
    """La reserva no tiene orden y no está `PENDIENTE` vigente, o su orden quedó sin intento de pago
    al llegar el vencimiento."""

    code = "RESERVATION_NOT_PAYABLE"


class TicketNoEncontrado(ErrorDeSales):
    """El ticket no existe o es de otro usuario (no se revela cuál de los dos)."""

    code = "TICKET_NOT_FOUND"


class OrdenNoEncontrada(ErrorDeSales):
    """La orden no existe o es de otro usuario (no se revela cuál de los dos)."""

    code = "ORDER_NOT_FOUND"


class PagosNoDisponible(ErrorDeSales):
    """Payments no respondió, respondió 5xx, su circuito está abierto o no hay token de servicio:
    se puede reintentar."""

    code = "PAYMENTS_UNAVAILABLE"


class PagosRechazo(ErrorDeSales):
    """Payments rechazó el pedido con un 4xx o respondió fuera de contrato: no se reintenta."""

    code = "PAYMENTS_REJECTED"

    def __init__(self, mensaje: str, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(mensaje)


class TokenRechazado(PagosRechazo):
    """Payments respondió 401: el token de servicio venció o se revocó; se renueva una vez."""


# --- Comprador invitado: datos y verificación del email (etapa2-sales-checkout-invitado) ------------


class CompradorNoVerificado(ErrorDeSales):
    """El checkout de una reserva de invitado sin datos del comprador o sin el email verificado."""

    code = "BUYER_NOT_VERIFIED"


class DatosDeCompradorRequeridos(ErrorDeSales):
    """Se pidió o verificó un código sin haber guardado antes los datos del comprador."""

    code = "BUYER_DATA_REQUIRED"


class CodigoInvalido(ErrorDeSales):
    """El código de verificación no es el vigente; informa cuántos intentos quedan."""

    code = "VERIFICATION_CODE_INVALID"

    def __init__(self, intentos_restantes: int) -> None:
        self.intentos_restantes = max(0, intentos_restantes)
        super().__init__(f"el código no es correcto; quedan {self.intentos_restantes} intentos")


class CodigoVencido(ErrorDeSales):
    """El código venció (o no hay uno enviado): hay que pedir otro."""

    code = "VERIFICATION_CODE_EXPIRED"


class IntentosAgotados(ErrorDeSales):
    """Se agotaron los intentos del código vigente: hay que pedir otro."""

    code = "VERIFICATION_ATTEMPTS_EXCEEDED"


class ReenvioDemasiadoPronto(ErrorDeSales):
    """Todavía no pasaron 60 segundos desde el último envío del código."""

    code = "VERIFICATION_RESEND_TOO_SOON"

    def __init__(self, segundos: int) -> None:
        self.segundos = max(1, int(segundos))
        super().__init__(f"podés pedir otro código en {self.segundos} segundos")


class NotificacionesNoDisponibles(ErrorDeSales):
    """Notifications no aceptó el envío del código (caído, 5xx, rechazo o sin token de servicio)."""

    code = "NOTIFICATIONS_UNAVAILABLE"


class InvitadoNoIdentificado(ErrorDeSales):
    """El pedido no trae sesión ni un token de invitado vigente (la API responde 401)."""

    code = "UNAUTHENTICATED"


class CompraNoPermitida(ErrorDeSales):
    """La sesión no puede pagar esta reserva: sin `customer`, o `admin` o `event_owner` (403)."""

    code = "FORBIDDEN"


# --- compra confirmada y "Ver mi compra" (etapa2-sales-compra-confirmada) -------------------------


class CompraNoEncontrada(ErrorDeSales):
    """Ninguna orden pagada de invitado coincide con el email (o la orden) y el código de compra. El
    mismo error para cualquier combinación incorrecta, sin revelar qué dato falló (design D6)."""

    code = "PURCHASE_NOT_FOUND"


class DemasiadosIntentos(DemasiadosPedidos):
    """Una IP o un email llegó al límite de intentos fallidos de "Ver mi compra" de su ventana."""

    code = "TOO_MANY_ATTEMPTS"
