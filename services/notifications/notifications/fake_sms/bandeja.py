"""Datos del gateway SMS simulado, en Redis (compartidos por todos los procesos).

- Bandeja: lista `notifications:simulador_de_sms:bandeja`, la más reciente primero, hasta 500 (`LPUSH` + `LTRIM`).
  Se vacía al arrancar el servicio: nada queda entre reinicios, como en Mailpit.
- Fallas: hash `notifications:simulador_de_sms:fallas` con `caido`, `latencia_ms` y `tasa_error`.

Los números que terminan en `0000` no existen: el simulador los rechaza con 404, para probar
`destinatario_rechazado`.
"""

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import redis

CLAVE_BANDEJA = "notifications:simulador_de_sms:bandeja"
CLAVE_FALLAS = "notifications:simulador_de_sms:fallas"
MAX_BANDEJA = 500
SUFIJO_INEXISTENTE = "0000"


@dataclass(frozen=True)
class SmsRecibido:
    mensaje_id: str
    para: str
    texto: str
    recibido_en: str


@dataclass(frozen=True)
class FallasSms:
    caido: bool = False
    latencia_ms: int = 0
    tasa_error: float = 0.0


def numero_inexistente(para: str) -> bool:
    return para.endswith(SUFIJO_INEXISTENTE)


class BandejaSms:
    """Lanza `redis.RedisError` si Redis no está: la API lo traduce a 503."""

    def __init__(self, client: redis.Redis) -> None:
        self.client = client

    def recibir(self, para: str, texto: str) -> SmsRecibido:
        sms = SmsRecibido(str(uuid.uuid4()), para, texto, datetime.now(UTC).isoformat())
        with self.client.pipeline() as p:
            p.lpush(CLAVE_BANDEJA, json.dumps(asdict(sms), ensure_ascii=False))
            p.ltrim(CLAVE_BANDEJA, 0, MAX_BANDEJA - 1)
            p.execute()
        return sms

    def listar(self, limite: int = MAX_BANDEJA) -> list[SmsRecibido]:
        return [SmsRecibido(**json.loads(x)) for x in self.client.lrange(CLAVE_BANDEJA, 0, limite - 1)]

    def vaciar(self) -> None:
        self.client.delete(CLAVE_BANDEJA)

    def fallas(self) -> FallasSms:
        h = self.client.hgetall(CLAVE_FALLAS)
        h = {
            (k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
            for k, v in h.items()
        }
        return FallasSms(
            caido=h.get("caido") == "1",
            latencia_ms=int(h.get("latencia_ms") or 0),
            tasa_error=float(h.get("tasa_error") or 0),
        )

    def guardar_fallas(self, f: FallasSms) -> None:
        self.client.hset(
            CLAVE_FALLAS,
            mapping={"caido": str(int(f.caido)), "latencia_ms": str(f.latencia_ms), "tasa_error": str(f.tasa_error)},
        )
