"""Límites por IP de los compradores invitados en Redis: ventana fija con `INCR` + `EXPIRE NX`
(design D5 de etapa2-sales-reserva-invitado, el mismo patrón que el login de identity).

| Clave | Límite por defecto | Cuenta |
|---|---|---|
| `sales:ratelimit:invitado:reservas:ip:<ip>` | 10 cada 10 min | cada reserva nueva de un invitado |
| `sales:ratelimit:invitado:tokens:ip:<ip>` | 5 cada 60 min | cada token de invitado emitido |

Cualquier error de Redis deja pasar el pedido (fail-open) y registra una advertencia: el límite de
reservas activas por token, que vive en PostgreSQL, se sigue aplicando.
"""

from dataclasses import dataclass

import redis

from sales.domain.errores import DemasiadosPedidos
from ticketera_logging import get_logger

log = get_logger("sales.ratelimit")

PREFIJO = "sales:ratelimit:invitado"


@dataclass(frozen=True)
class Limite:
    maximo: int
    ventana_segundos: int


class LimitadorRedis:
    def __init__(self, client: redis.Redis, limites: dict[str, Limite]) -> None:
        self.client = client
        self.limites = limites

    @staticmethod
    def clave(recurso: str, ip: str) -> str:
        return f"{PREFIJO}:{recurso}:ip:{ip}"

    def consumir(self, recurso: str, ip: str) -> None:
        limite = self.limites[recurso]
        clave = self.clave(recurso, ip)
        try:
            pipe = self.client.pipeline(transaction=False)
            pipe.incr(clave)
            pipe.expire(clave, limite.ventana_segundos, nx=True)
            pipe.ttl(clave)
            pedidos, _, ttl = pipe.execute()
        except Exception as exc:  # noqa: BLE001 - cualquier falla de Redis deja pasar (fail-open)
            log.warning("ratelimit_no_disponible", recurso=recurso, error_type=type(exc).__name__)
            return
        if int(pedidos) > limite.maximo:
            espera = int(ttl) if ttl and int(ttl) > 0 else limite.ventana_segundos
            log.info("ratelimit_invitado_superado", recurso=recurso)
            raise DemasiadosPedidos(espera)
