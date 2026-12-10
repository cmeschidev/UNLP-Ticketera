"""Canales de envío y validación del destinatario de cada canal."""

import re
from enum import StrEnum

from notifications.domain.errores import DestinoInvalido


class Canal(StrEnum):
    EMAIL = "email"
    SMS = "sms"


# Validación sintáctica simple: admite dominios locales como `ticketera.local` (los de los usuarios demo),
# que `email-validator` rechaza por ser de uso especial.
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
# E.164: "+" y de 8 a 15 dígitos, sin empezar en 0.
TELEFONO_E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def validar_destino(canal: Canal, *, email: str | None = None, telefono: str | None = None) -> str:
    """El destino del pedido para el canal (email normalizado o teléfono); `DestinoInvalido` si no sirve."""
    if canal is Canal.EMAIL:
        valor = (email or "").strip()
        if not valor:
            raise DestinoInvalido("destinatario.email", "El canal email necesita destinatario.email")
        if len(valor) > 320 or not EMAIL_RE.match(valor):
            raise DestinoInvalido("destinatario.email", f"Email inválido: {valor!r}")
        local, dominio = valor.rsplit("@", 1)
        return f"{local}@{dominio.lower()}"
    valor = (telefono or "").strip()
    if not valor:
        raise DestinoInvalido("destinatario.telefono", "El canal sms necesita destinatario.telefono")
    if not TELEFONO_E164.match(valor):
        raise DestinoInvalido(
            "destinatario.telefono", "El teléfono debe estar en formato E.164: + y de 8 a 15 dígitos (+5492215550101)"
        )
    return valor
