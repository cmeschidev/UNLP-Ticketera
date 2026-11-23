"""Protocolo público de los gateways simulados: nombres, formato de los webhooks y sus firmas.

Es lo que en un gateway real sería su documentación: lo usan los gateways simulados para firmar
y los adaptadores de payments para verificar. Las dos variantes difieren donde importa probar el
puerto `GatewayDePago`:

| | Mercado Pago (simulado) | MODO (simulado) |
|---|---|---|
| Header de firma | `X-Signature: ts=<t>,v1=<hmac(secreto, "<t>.<cuerpo>")>` | `X-Modo-Firma: <hmac(secreto, cuerpo)>` |
| Cuerpo | `{"type": "payment", "data": {"id": ref}}` (aviso sin estado) | `{"referencia": ref, "estado": ...}` |
"""

import hashlib
import hmac
import json
import time
from collections.abc import Mapping

ETIQUETAS = {"mercadopago": "Mercado Pago (simulado)", "modo": "MODO (simulado)"}
PREFIJOS = {"mercadopago": "fmp_", "modo": "fmo_"}
TOLERANCIA_TS = 300  # segundos de antigüedad aceptados en la firma de Mercado Pago (simulado)


class FirmaNoValida(Exception):
    pass


def _hmac(secreto: str, mensaje: bytes) -> str:
    return hmac.new(secreto.encode(), mensaje, hashlib.sha256).hexdigest()


def armar_webhook(
    gateway: str, referencia: str, estado: str, secreto: str, *, ahora: float | None = None
) -> tuple[bytes, dict[str, str]]:
    """Cuerpo y headers del webhook que manda el gateway simulado."""
    if gateway == "mercadopago":
        cuerpo = json.dumps({"type": "payment", "data": {"id": referencia}}).encode()
        ts = str(int(ahora if ahora is not None else time.time()))
        firma = _hmac(secreto, ts.encode() + b"." + cuerpo)
        return cuerpo, {"Content-Type": "application/json", "X-Signature": f"ts={ts},v1={firma}"}
    cuerpo = json.dumps({"referencia": referencia, "estado": estado}).encode()
    return cuerpo, {"Content-Type": "application/json", "X-Modo-Firma": _hmac(secreto, cuerpo)}


def verificar_webhook(
    gateway: str, headers: Mapping[str, str], cuerpo: bytes, secreto: str, *, ahora: float | None = None
) -> str:
    """Verifica la firma y devuelve la referencia del cobro. Lanza `FirmaNoValida`."""
    h = {k.lower(): v for k, v in headers.items()}
    try:
        if gateway == "mercadopago":
            partes = dict(p.split("=", 1) for p in h["x-signature"].split(","))
            ts, recibida = partes["ts"], partes["v1"]
            if abs((ahora if ahora is not None else time.time()) - int(ts)) > TOLERANCIA_TS:
                raise FirmaNoValida("firma vencida")
            esperada = _hmac(secreto, ts.encode() + b"." + cuerpo)
        elif gateway == "modo":
            recibida, esperada = h["x-modo-firma"], _hmac(secreto, cuerpo)
        else:
            raise FirmaNoValida("gateway desconocido")
        if not hmac.compare_digest(recibida, esperada):
            raise FirmaNoValida("firma incorrecta")
        datos = json.loads(cuerpo)
        referencia = datos["data"]["id"] if gateway == "mercadopago" else datos["referencia"]
    except (KeyError, ValueError, TypeError) as exc:
        raise FirmaNoValida("webhook mal formado") from exc
    if not isinstance(referencia, str) or not referencia:
        raise FirmaNoValida("webhook sin referencia")
    return referencia
