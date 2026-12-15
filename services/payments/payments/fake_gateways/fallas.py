"""Fallas inyectables de los gateways simulados, compartidas por todos los procesos (Redis).

Hash `payments:simulador_de_pagos:<gateway>:fallas` con `caido`, `latencia_ms`, `tasa_error` y
`perder_webhooks`. Se inicializa desde las variables `FAKE_GW_<GATEWAY>_*` solo si la clave no
existe (no pisa lo que se cambió en caliente) y el simulador la cambia sin reiniciar. Si Redis
falla, el gateway funciona sin fallas.
"""

from collections.abc import Mapping
from dataclasses import asdict

import redis

from payments.settings import FallasGateway
from ticketera_logging import get_logger

log = get_logger("payments.fake_gateways")


def _clave(gateway: str) -> str:
    return f"payments:simulador_de_pagos:{gateway}:fallas"


def _a_hash(f: FallasGateway) -> dict[str, str]:
    return {k: str(int(v)) if isinstance(v, bool) else str(v) for k, v in asdict(f).items()}


class FallasStore:
    def __init__(self, client: redis.Redis) -> None:
        self.client = client

    def inicializar(self, iniciales: Mapping[str, FallasGateway]) -> None:
        for gateway, fallas in iniciales.items():
            try:
                if not self.client.exists(_clave(gateway)):
                    self.client.hset(_clave(gateway), mapping=_a_hash(fallas))
            except redis.RedisError as exc:
                log.warning("fallas_no_inicializadas", gateway=gateway, error_type=type(exc).__name__)

    def obtener(self, gateway: str) -> FallasGateway:
        try:
            h = self.client.hgetall(_clave(gateway))
        except redis.RedisError as exc:
            log.warning("fallas_no_disponibles", gateway=gateway, error_type=type(exc).__name__)
            return FallasGateway()
        if not h:
            return FallasGateway()
        h = {
            (k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
            for k, v in h.items()
        }
        return FallasGateway(
            caido=h.get("caido") == "1",
            latencia_ms=int(h.get("latencia_ms") or 0),
            tasa_error=float(h.get("tasa_error") or 0),
            perder_webhooks=h.get("perder_webhooks") == "1",
        )

    def guardar(self, gateway: str, fallas: FallasGateway) -> None:
        self.client.hset(_clave(gateway), mapping=_a_hash(fallas))
        log.info("fallas_cambiadas", gateway=gateway, **asdict(fallas))
