"""Código de compra de un invitado (design D1 de etapa2-sales-compra-confirmada).

El código se deriva de la orden con HMAC-SHA256 y la clave `SALES_COMPRA_SECRET`: siempre es el
mismo para una orden, así el mail y el SMS coinciden aunque se manden en intentos distintos, y nunca
hace falta guardarlo en claro. La orden guarda solo su hash, también con clave, para encontrarla por
email y código.

Alfabeto de 31 símbolos sin ambiguos (sin `0`, `O`, `1`, `I` ni `L`); 10 símbolos, mostrados en
grupos de 4, 4 y 2 (`K7QF-M2XP-9R`).
"""

import hashlib
import hmac

ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
# Clave de desarrollo: en producción `load_settings` exige otra (design D10).
CLAVE_DESARROLLO = "sales-compra-solo-desarrollo"
LARGO = 10
_GRUPOS = (4, 4, 2)


def normalizar(codigo: str) -> str:
    """Mayúsculas, sin guiones ni espacios: así se compara lo que escribe el comprador."""
    return "".join(c for c in (codigo or "").upper() if c not in "- \t")


def formatear(codigo: str) -> str:
    limpio = normalizar(codigo)
    partes, desde = [], 0
    for largo in _GRUPOS:
        partes.append(limpio[desde : desde + largo])
        desde += largo
    return "-".join(p for p in partes if p)


def es_valido(codigo: str) -> bool:
    limpio = normalizar(codigo)
    return len(limpio) == LARGO and all(c in ALFABETO for c in limpio)


class CodigosDeCompra:
    """Deriva el código de una orden y calcula su hash con la clave `SALES_COMPRA_SECRET`."""

    def __init__(self, secreto: str) -> None:
        self._clave = secreto.encode()

    def codigo(self, orden_id: int) -> str:
        """El código de la orden, sin formato (10 símbolos del alfabeto)."""
        n = int.from_bytes(hmac.new(self._clave, f"codigo-compra:{orden_id}".encode(), hashlib.sha256).digest())
        simbolos = []
        for _ in range(LARGO):
            n, resto = divmod(n, len(ALFABETO))
            simbolos.append(ALFABETO[resto])
        return "".join(simbolos)

    def hash(self, codigo: str) -> str:
        """Hash del código ya normalizado: es lo único que guarda la orden."""
        return hmac.new(self._clave, f"hash:{normalizar(codigo)}".encode(), hashlib.sha256).hexdigest()

    def hash_de_orden(self, orden_id: int) -> str:
        return self.hash(self.codigo(orden_id))
