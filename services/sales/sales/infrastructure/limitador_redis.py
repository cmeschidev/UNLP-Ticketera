"""Límites por IP de los compradores invitados en Redis: ventana fija con `INCR` + `EXPIRE NX`
(design D5 de etapa2-sales-reserva-invitado, el mismo patrón que el login de identity).

| Clave | Límite por defecto | Cuenta |
|---|---|---|
| `sales:ratelimit:invitado:reservas:ip:<ip>` | 10 cada 10 min | cada reserva nueva de un invitado |
| `sales:ratelimit:invitado:tokens:ip:<ip>` | 5 cada 60 min | cada token de invitado emitido |

Cualquier error de Redis deja pasar el pedido (fail-open) y registra una advertencia: el límite de
reservas activas por token, que vive en PostgreSQL, se sigue aplicando.
"""

import hashlib
from dataclasses import dataclass, field

import redis

from sales.domain.errores import DemasiadosIntentos, DemasiadosPedidos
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


# --- "Ver mi compra" (etapa2-sales-compra-confirmada, design D6) ----------------------------------

PREFIJO_MI_COMPRA = "sales:ratelimit:micompra"


@dataclass(frozen=True)
class Recibo:
    """Las claves que contó un intento, para devolverlo si la consulta acierta."""

    claves: tuple[str, ...] = field(default_factory=tuple)


class LimitadorMiCompra:
    """Intentos fallidos de "Ver mi compra" por IP y por email (o por orden), en ventanas fijas.

    Cada consulta cuenta (`INCR`) antes de buscar la compra y, si acierta, devuelve su intento
    (`DECR`): así solo cuentan los fallos y, con consultas simultáneas, no pasan más de `maximo`
    fallos por ventana. El email se guarda como sha256, nunca en claro. Si Redis falla, deja pasar.
    """

    def __init__(self, client: redis.Redis, limite: Limite) -> None:
        self.client = client
        self.limite = limite

    @staticmethod
    def claves(ip: str | None, email: str | None, orden_id: int | None) -> tuple[str, ...]:
        claves = []
        if ip:
            claves.append(f"{PREFIJO_MI_COMPRA}:ip:{ip}")
        if email:
            claves.append(f"{PREFIJO_MI_COMPRA}:email:{hashlib.sha256(email.strip().lower().encode()).hexdigest()}")
        elif orden_id is not None:
            claves.append(f"{PREFIJO_MI_COMPRA}:orden:{orden_id}")
        return tuple(claves)

    def intentar(self, ip: str | None, email: str | None, orden_id: int | None) -> Recibo:
        claves = self.claves(ip, email, orden_id)
        if not claves:
            return Recibo()
        try:
            pipe = self.client.pipeline(transaction=False)
            for clave in claves:
                pipe.incr(clave)
                pipe.expire(clave, self.limite.ventana_segundos, nx=True)
                pipe.ttl(clave)
            resultados = pipe.execute()
        except Exception as exc:  # noqa: BLE001 - cualquier falla de Redis deja pasar (fail-open)
            log.warning("limite_no_disponible", recurso="mi_compra", error_type=type(exc).__name__)
            return Recibo()
        espera = 0
        for i in range(len(claves)):
            cuenta, _, ttl = resultados[3 * i : 3 * i + 3]
            if int(cuenta) > self.limite.maximo:
                espera = max(espera, int(ttl) if ttl and int(ttl) > 0 else self.limite.ventana_segundos)
        if espera:
            log.info("ratelimit_mi_compra_superado")
            raise DemasiadosIntentos(espera, f"demasiados intentos; probá de nuevo en {max(1, espera)} segundos")
        return Recibo(claves)

    def devolver(self, recibo: Recibo) -> None:
        if not recibo.claves:
            return
        try:
            pipe = self.client.pipeline(transaction=False)
            for clave in recibo.claves:
                pipe.decr(clave)
            pipe.execute()
        except Exception as exc:  # noqa: BLE001
            log.warning("limite_no_disponible", recurso="mi_compra", error_type=type(exc).__name__)
