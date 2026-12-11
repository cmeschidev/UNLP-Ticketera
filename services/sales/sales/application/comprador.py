"""Casos de uso del comprador invitado: guardar sus datos, reenviar el código y verificarlo (design D2,
D4 y D6 de etapa2-sales-checkout-invitado).

Los tres reconocen al invitado por su token y toman `SELECT ... FOR UPDATE` de la reserva, el mismo
lock que el checkout: se serializan entre sí y con él. El envío por notifications ocurre fuera de la
transacción. El turno de envío (`enviado_en`) se toma antes de enviar, así un reenvío simultáneo ve
el turno ocupado; si notifications no acepta el envío, se libera y se puede pedir otro enseguida.

Con `SALES_VERIFICACION_EMAIL=false` guardar los datos deja la verificación hecha, sin código.
"""

from dataclasses import dataclass, field
from datetime import datetime

from sales.application.inventario import RelojSistema
from sales.application.reservas import invitado_vigente
from sales.domain.comprador import (
    CodigosDeVerificacion,
    DatosDeComprador,
    EnvioDeCodigo,
    VerificacionComprador,
)
from sales.domain.errores import (
    DatosDeCompradorRequeridos,
    InvitadoNoIdentificado,
    NotificacionesNoDisponibles,
    ReservaNoEncontrada,
    ReservaNoPagable,
)
from sales.domain.puertos import Notificador, Reloj, UnidadDeTrabajoCompras
from sales.domain.reservas import Reserva
from sales.domain.valores import EstadoReserva
from ticketera_logging import get_logger

log = get_logger("sales.comprador")


@dataclass(frozen=True)
class _PorEnviar:
    verificacion: VerificacionComprador
    codigo: str | None = field(default=None, repr=False)


def reserva_del_invitado(repo, reserva_id: int, token: str | None, ahora: datetime) -> Reserva:
    """La reserva bloqueada, si es del invitado del token y todavía se puede pagar.

    Sin token vigente → `InvitadoNoIdentificado` (401); de otro dueño o inexistente →
    `ReservaNoEncontrada`; con orden o no `PENDIENTE` vigente → `ReservaNoPagable`."""
    fila = invitado_vigente(repo, token, ahora)
    if fila is None:
        raise InvitadoNoIdentificado("falta un token de invitado vigente")
    reserva = repo.bloquear_reserva(reserva_id)
    if reserva is None or reserva.invitado_id != fila.id:
        raise ReservaNoEncontrada(f"no existe la reserva {reserva_id}")
    if repo.orden_de_reserva(reserva_id) is not None or reserva.estado_efectivo(ahora) is not EstadoReserva.PENDIENTE:
        raise ReservaNoPagable(f"la reserva {reserva_id} ya no se puede pagar")
    return reserva


class _CasoDelComprador:
    def __init__(
        self,
        uow: UnidadDeTrabajoCompras,
        codigos: CodigosDeVerificacion,
        *,
        verificacion_email: bool = True,
        reloj: Reloj | None = None,
    ) -> None:
        self.uow = uow
        self.codigos = codigos
        self.verificacion_email = verificacion_email
        self.reloj = reloj or RelojSistema()

    def _con_codigo_nuevo(self, v: VerificacionComprador, reserva: Reserva, ahora: datetime) -> _PorEnviar:
        """Un código nuevo para enviar (lanza `ReenvioDemasiadoPronto` antes de los 60 segundos)."""
        codigo = self.codigos.generar()
        return _PorEnviar(v.con_codigo(self.codigos.hash(reserva.id, codigo), ahora, reserva.vence_en), codigo)

    def _enviar(self, por_enviar: _PorEnviar, notificador: Notificador, ahora: datetime) -> VerificacionComprador:
        v = por_enviar.verificacion
        if por_enviar.codigo is None:
            return v
        try:
            notificador.enviar_codigo(EnvioDeCodigo.para(v, por_enviar.codigo, ahora))
        except NotificacionesNoDisponibles:
            with self.uow() as repo:
                repo.bloquear_reserva(v.reserva_id)
                actual = repo.verificacion(v.reserva_id)
                if actual is not None:
                    repo.guardar_verificacion(actual.envio_fallido(v.enviado_en))
            log.warning("codigo_de_verificacion_no_enviado", reserva_id=v.reserva_id)
            raise
        log.info("codigo_de_verificacion_enviado", reserva_id=v.reserva_id)
        return v


class GuardarComprador(_CasoDelComprador):
    """`PUT /reservations/{id}/comprador`: guarda los datos y, si cambiaron o no hay un código vigente,
    manda uno nuevo."""

    def ejecutar(
        self, reserva_id: int, token: str | None, datos: DatosDeComprador, notificador: Notificador
    ) -> VerificacionComprador:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            reserva = reserva_del_invitado(repo, reserva_id, token, ahora)
            actual = repo.verificacion(reserva_id)
            v = (
                VerificacionComprador.nueva(reserva_id, datos, ahora)
                if actual is None
                else actual.con_datos(datos, ahora)
            )
            if not self.verificacion_email:
                v = v.verificada_sin_codigo(ahora)
                por_enviar = _PorEnviar(v)
            elif v.verificada or (v is actual and v.hash_codigo is not None):
                por_enviar = _PorEnviar(v)  # mismos datos: no se reenvía
            else:
                por_enviar = self._con_codigo_nuevo(v, reserva, ahora)
            if por_enviar.verificacion is not actual:
                repo.guardar_verificacion(por_enviar.verificacion)
        return self._enviar(por_enviar, notificador, ahora)


class ReenviarCodigo(_CasoDelComprador):
    """`POST /reservations/{id}/comprador/codigo`: un código nuevo al email guardado."""

    def ejecutar(self, reserva_id: int, token: str | None, notificador: Notificador) -> VerificacionComprador:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            reserva = reserva_del_invitado(repo, reserva_id, token, ahora)
            actual = repo.verificacion(reserva_id)
            if actual is None:
                raise DatosDeCompradorRequeridos("primero hay que guardar los datos del comprador")
            if actual.verificada:
                return actual
            if not self.verificacion_email:
                v = actual.verificada_sin_codigo(ahora)
                repo.guardar_verificacion(v)
                return v
            por_enviar = self._con_codigo_nuevo(actual, reserva, ahora)
            repo.guardar_verificacion(por_enviar.verificacion)
        return self._enviar(por_enviar, notificador, ahora)


class VerificarCodigo(_CasoDelComprador):
    """`POST /reservations/{id}/comprador/verificacion`: un intento fallido se guarda antes de responder."""

    def ejecutar(self, reserva_id: int, token: str | None, codigo: str) -> VerificacionComprador:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            reserva_del_invitado(repo, reserva_id, token, ahora)
            actual = repo.verificacion(reserva_id)
            if actual is None:
                raise DatosDeCompradorRequeridos("primero hay que guardar los datos del comprador")
            v, error = actual.verificar(codigo, self.codigos, ahora)
            if v is not actual:
                repo.guardar_verificacion(v)
        if error is not None:
            log.info("codigo_de_verificacion_rechazado", reserva_id=reserva_id, code=error.code)
            raise error
        if v is not actual:
            log.info("email_verificado", reserva_id=reserva_id)
        return v


class ConsultarComprador(_CasoDelComprador):
    """Los datos y el estado de la verificación de una reserva de invitado, para su página. Sin efectos
    ni locks; None si el token no es del dueño o no hay datos guardados."""

    def ejecutar(self, reserva_id: int, token: str | None) -> VerificacionComprador | None:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            fila = invitado_vigente(repo, token, ahora)
            reserva = repo.obtener(reserva_id)
            if fila is None or reserva is None or reserva.invitado_id != fila.id:
                return None
            return repo.verificacion(reserva_id)
