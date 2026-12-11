"""Canal email por SMTP (biblioteca estándar). En el compose, el servidor es Mailpit.

El mail es `multipart/alternative` (texto y HTML); el HTML va en un `multipart/related` con el logo de
tiketeAR en línea (`Content-ID: <logo-tiketear>`), que el layout referencia como `cid:logo-tiketear`.

Errores: el servidor rechaza la dirección o responde 5xx → `FallaDefinitiva`; sin conexión, timeout,
respuesta 4xx o desconexión → `FallaTransitoria`. Con el circuito abierto no se intenta conectar.
"""

import base64
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid
from functools import cache
from pathlib import Path

import pybreaker

from notifications.domain.plantillas import MensajeRenderizado
from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria
from notifications.domain.renderizado import LOGO_CID

LOGO_PNG = Path(__file__).resolve().parents[1] / "assets" / "logo-mail.png"


@cache
def logo_png() -> bytes:
    return LOGO_PNG.read_bytes()


@cache
def logo_data_uri() -> str:
    """El logo embebido, para las vistas previas en el navegador (no hay `cid:` fuera de un mail)."""
    return "data:image/png;base64," + base64.b64encode(logo_png()).decode()


class CanalSmtp:
    def __init__(
        self, host: str, port: int, remitente: str, breaker: pybreaker.CircuitBreaker, *, timeout: float = 5
    ) -> None:
        self.host = host
        self.port = port
        self.remitente = remitente
        self.breaker = breaker
        self.timeout = timeout

    def enviar(self, destinatario: str, mail: MensajeRenderizado) -> None:
        try:
            self.breaker.call(self._enviar, destinatario, mail)
        except pybreaker.CircuitBreakerError as exc:
            raise FallaTransitoria("smtp: circuito abierto") from exc

    def _mensaje(self, destinatario: str, mail: MensajeRenderizado) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.remitente
        msg["To"] = destinatario
        msg["Subject"] = mail.asunto
        msg["Message-ID"] = make_msgid(domain="tiketear.local")
        msg.set_content(mail.texto)
        msg.add_alternative(mail.html, subtype="html")
        if f"cid:{LOGO_CID}" in mail.html:
            html = msg.get_payload()[1]
            html.add_related(
                logo_png(), "image", "png", cid=f"<{LOGO_CID}>", disposition="inline", filename="tiketear.png"
            )
        return msg

    def _enviar(self, destinatario: str, mail: MensajeRenderizado) -> None:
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
