"""`CifradorDeSecretos` con Fernet (`cryptography`).

`MultiFernet`: la primera clave de `NOTIFICATIONS_CLAVE_CIFRADO` cifra y todas descifran, así se puede
rotar agregando una clave nueva adelante sin perder los envíos pendientes cifrados con la anterior.
"""

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from notifications.domain.puertos import SecretoIlegible


class CifradorFernet:
    def __init__(self, claves: tuple[str, ...] | list[str]) -> None:
        if not claves:
            raise ValueError("Hace falta al menos una clave Fernet")
        self._fernet = MultiFernet([Fernet(c.encode() if isinstance(c, str) else c) for c in claves])

    def cifrar(self, secretos: dict[str, Any]) -> bytes:
        return self._fernet.encrypt(json.dumps(secretos, ensure_ascii=False).encode())

    def descifrar(self, cifrado: bytes) -> dict[str, Any]:
        try:
            return json.loads(self._fernet.decrypt(bytes(cifrado)))
        except (InvalidToken, ValueError, TypeError) as exc:
            raise SecretoIlegible("no se pudo descifrar con las claves configuradas") from exc
