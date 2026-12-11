"""Token de checkout de un comprador invitado, derivado con HMAC-SHA256 del id del intento.

Es siempre el mismo para un intento, así la consulta del intento y un reintento idempotente devuelven
la misma `checkout_url` sin guardar el token. Cambiar el secreto invalida los checkouts abiertos.
"""

import base64
import hashlib
import hmac

LARGO_TOKEN = 32


class FirmaHmac:
    def __init__(self, secreto: str) -> None:
        if not secreto:
            raise ValueError("Falta el secreto del token de checkout")
        self._clave = secreto.encode()

    def firmar(self, intento_id: str) -> str:
        digest = hmac.new(self._clave, f"checkout:{intento_id}".encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")[:LARGO_TOKEN]

    def verificar(self, intento_id: str, token: str | None) -> bool:
        if not token:
            return False
        return hmac.compare_digest(self.firmar(intento_id).encode(), token.encode())
