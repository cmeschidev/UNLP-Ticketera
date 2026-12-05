"""`CanalEmail` por SMTP (biblioteca estándar). En el compose, el servidor es Mailpit.

Errores: el servidor rechaza la dirección o responde 5xx → `FallaDefinitiva`; sin conexión, timeout,
respuesta 4xx o desconexión → `FallaTransitoria`. Con el circuito abierto no se intenta conectar.
"""

import smtplib
from email.message import EmailMessage
from email.utils import make_msgid

import pybreaker

from notifications.domain.plantillas import MailRenderizado
from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria


class CanalSmtp:
    def __init__(
        self, host: str, port: int, remitente: str, breaker: pybreaker.CircuitBreaker, *, timeout: float = 5
    ) -> None:
        self.host = host
        self.port = port
        self.remitente = remitente
        self.breaker = breaker
        self.timeout = timeout

    def enviar(self, destinatario: str, mail: MailRenderizado) -> None:
        try:
            self.breaker.call(self._enviar, destinatario, mail)
        except pybreaker.CircuitBreakerError as exc:
            raise FallaTransitoria("smtp: circuito abierto") from exc

    def _mensaje(self, destinatario: str, mail: MailRenderizado) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.remitente
        msg["To"] = destinatario
        msg["Subject"] = mail.asunto
        msg["Message-ID"] = make_msgid(domain="tiketear.local")
        msg.set_content(mail.texto)
        msg.add_alternative(mail.html, subtype="html")
        return msg

    def _enviar(self, destinatario: str, mail: MailRenderizado) -> None:
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                smtp.send_message(self._mensaje(destinatario, mail))
        except smtplib.SMTPRecipientsRefused as exc:
            raise FallaDefinitiva("smtp: dirección rechazada") from exc
        except smtplib.SMTPResponseException as exc:
            if 500 <= exc.smtp_code < 600:
                raise FallaDefinitiva(f"smtp: {exc.smtp_code}") from exc
            raise FallaTransitoria(f"smtp: {exc.smtp_code}") from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise FallaTransitoria(f"smtp: {type(exc).__name__}") from exc
