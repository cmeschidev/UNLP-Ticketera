"""Recuperación de contraseña con un link de un solo uso (design D4 y D6).

El pedido responde lo mismo exista o no la cuenta: los casos que no mandan nada terminan sin error.
Ni el link ni el email van a los logs.
"""

import uuid

from identity.application.errors import DatosInvalidos, LimiteExcedido, TokenRecuperacionInvalido
from identity.application.ports import LimitadorNoDisponible, NotificacionesNoDisponibles
from identity.application.use_cases import _CasoDeUso
from identity.domain.errors import DatoInvalido, OperacionNoPermitida
from identity.domain.recuperacion import TokenRecuperacion, hash_token
from identity.domain.values import Email, validar_password
from ticketera_logging import get_logger

log = get_logger("identity.recuperacion")

TOKEN_MAXIMO = 512


class SolicitarRecuperacion(_CasoDeUso):
    def __call__(self, *, email: str, ip: str) -> None:
        """Lanza `LimiteExcedido` solo por el límite por IP; cualquier otro caso termina igual."""
        self._limitar_ip(ip)
        try:
            email_vo = Email.crear(email)
        except DatoInvalido:
            log.info("recuperacion_pedida", enviada=False)
            return
        with self.deps.uow() as uow:
            usuario = uow.usuarios.por_email(email_vo)
        if usuario is None or not usuario.activo:
            log.info("recuperacion_pedida", enviada=False)
            return

        reservado, con_limite = self._reservar(email_vo.valor)
        if not reservado:
            log.info("recuperacion_limitada_por_email")
            return

        token, valor = TokenRecuperacion.emitir(usuario.id, ahora=self.deps.clock.ahora())
        with self.deps.uow() as uow:
            uow.recuperaciones.guardar(token)
            uow.commit()

        try:
            if self.deps.notificador is None:
                raise NotificacionesNoDisponibles("identity no tiene configurado el envío a notificaciones")
            self.deps.notificador.enviar_recuperacion(
                email=email_vo.valor,
                nombre=usuario.nombre,
                link=f"{self.deps.url_restablecer}?token={valor}",
                clave=str(uuid.uuid4()),
            )
        except NotificacionesNoDisponibles as exc:
            self._deshacer(usuario.id, token, email_vo.valor if con_limite else None)
            log.error("recuperacion_envio_fallido", motivo=str(exc))
            return
        log.info("recuperacion_pedida", enviada=True)

    def _limitar_ip(self, ip: str) -> None:
        try:
            retry_after = self.deps.limiter.registrar_pedido_recuperacion(ip)
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")
            return
        if retry_after is not None:
            log.warning("recuperacion_limitada")
            raise LimiteExcedido(retry_after)

    def _reservar(self, email: str) -> tuple[bool, bool]:
        """`(reservado, con_limite)`: sin Redis el envío sigue, sin límite que deshacer."""
        try:
            return self.deps.limiter.reservar_envio_recuperacion(email), True
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")
            return True, False

    def _deshacer(self, usuario_id: str, token: TokenRecuperacion, email: str | None) -> None:
        """El link no salió: no queda un token vivo y el pedido no cuenta para el límite."""
        with self.deps.uow() as uow:
            uow.recuperaciones.anular(usuario_id, token.token_hash)
            uow.commit()
        if email is None:
            return
        try:
            self.deps.limiter.liberar_envio_recuperacion(email)
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")


class RestablecerContrasena(_CasoDeUso):
    def __call__(self, *, token: str, password: str) -> None:
        """Lanza `DatosInvalidos` (sin consumir el token) o `TokenRecuperacionInvalido`."""
        try:
            validar_password(password)
        except DatoInvalido as exc:
            raise DatosInvalidos({exc.campo: exc.mensaje}) from None
        if not token or len(token) > TOKEN_MAXIMO:
            raise TokenRecuperacionInvalido()
        password_hash = self.deps.hasher.hash(password)  # fuera de la transacción: es lento
        ahora = self.deps.clock.ahora()
        with self.deps.uow() as uow:
            usuario_id = uow.recuperaciones.consumir(hash_token(token), ahora)
            usuario = uow.usuarios.por_id_bloqueado(usuario_id) if usuario_id else None
            if usuario is None:
                raise TokenRecuperacionInvalido()
            try:
                evento = usuario.restablecer_password(password_hash, ahora=ahora)
            except OperacionNoPermitida:
                raise TokenRecuperacionInvalido() from None  # sin commit: el token no queda usado
            uow.usuarios.cambiar_password(usuario.id, password_hash)
            uow.sesiones.revocar_de_usuario(usuario.id, ahora)
            uow.outbox.registrar(evento)
            uow.commit()
        log.info("contrasena_restablecida", afectado_id=usuario.id)
