"""Lógica de los gateways simulados sobre su propia tabla (`fake_gw_cobro`).

Estados de un cobro: `iniciado` → `aprobado` | `rechazado` | `pendiente` | `abandonado`; uno
`pendiente` todavía se puede aprobar o rechazar. Una acción sobre un cobro ya resuelto no lo cambia.
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from payments.fake_gateways.protocolo import ETIQUETAS, PREFIJOS
from payments.infrastructure.models import FakeGwCobroRow

ACCIONES = {"aprobar": "aprobado", "rechazar": "rechazado", "pendiente": "pendiente", "abandonar": "abandonado"}
RESUELTOS = frozenset({"aprobado", "rechazado", "abandonado"})


@dataclass(frozen=True)
class CobroSimulado:
    referencia: str
    gateway: str
    monto: Decimal
    moneda: str
    descripcion: str
    return_url: str
    estado: str

    @property
    def etiqueta(self) -> str:
        return ETIQUETAS[self.gateway]


def _a_cobro(r: FakeGwCobroRow) -> CobroSimulado:
    return CobroSimulado(r.referencia, r.gateway, r.monto, r.moneda, r.descripcion, r.return_url, r.estado)


def estado_automatico(monto: Decimal) -> str:
    """Montos de prueba deterministas: `.13` se rechaza, `.99` queda pendiente, el resto se aprueba."""
    centavos = f"{monto:.2f}"[-2:]
    return {"13": "rechazado", "99": "pendiente"}.get(centavos, "aprobado")


class FakeGatewayService:
    def __init__(self, engine: Engine, public_ui_url: str) -> None:
        self.engine = engine
        self.public_ui_url = public_ui_url

    def url_pago(self, gateway: str, referencia: str) -> str:
        return f"{self.public_ui_url}/fake-gw/{gateway}/pagar/{referencia}"

    def crear(
        self, gateway: str, clave: str, *, monto: Decimal, moneda: str, descripcion: str, return_url: str
    ) -> CobroSimulado:
        """Crea el cobro; con la misma `clave` de idempotencia devuelve el mismo."""
        ahora = datetime.now(UTC)
        referencia = PREFIJOS[gateway] + secrets.token_hex(8)
        with Session(self.engine) as s, s.begin():
            s.execute(
                insert(FakeGwCobroRow)
                .values(
                    referencia=referencia,
                    gateway=gateway,
                    clave_idempotencia=clave,
                    monto=monto,
                    moneda=moneda,
                    descripcion=descripcion[:500],
                    return_url=return_url,
                    estado="iniciado",
                    creado_en=ahora,
                    actualizado_en=ahora,
                )
                .on_conflict_do_nothing(index_elements=["gateway", "clave_idempotencia"])
            )
            r = s.execute(
                select(FakeGwCobroRow).where(
                    FakeGwCobroRow.gateway == gateway, FakeGwCobroRow.clave_idempotencia == clave
                )
            ).scalar_one()
            return _a_cobro(r)

    def consultar(self, gateway: str, referencia: str) -> CobroSimulado | None:
        with Session(self.engine) as s:
            r = s.execute(
                select(FakeGwCobroRow).where(FakeGwCobroRow.gateway == gateway, FakeGwCobroRow.referencia == referencia)
            ).scalar_one_or_none()
            return _a_cobro(r) if r else None

    def resolver(self, gateway: str, referencia: str, accion: str) -> tuple[CobroSimulado | None, bool]:
        """Aplica una acción de la página de pago. Devuelve el cobro y si cambió."""
        nuevo = ACCIONES[accion]
        with Session(self.engine) as s, s.begin():
            r = s.execute(
                select(FakeGwCobroRow)
                .where(FakeGwCobroRow.gateway == gateway, FakeGwCobroRow.referencia == referencia)
                .with_for_update()
            ).scalar_one_or_none()
            if r is None:
                return None, False
            if r.estado in RESUELTOS or r.estado == nuevo or (r.estado == "pendiente" and nuevo == "abandonado"):
                return _a_cobro(r), False
            s.execute(
                update(FakeGwCobroRow)
                .where(FakeGwCobroRow.referencia == referencia)
                .values(estado=nuevo, actualizado_en=datetime.now(UTC))
            )
            r.estado = nuevo
            return _a_cobro(r), True

    def resolver_automatico(self, gateway: str, referencia: str) -> tuple[CobroSimulado | None, bool]:
        cobro = self.consultar(gateway, referencia)
        if cobro is None:
            return None, False
        accion = {v: k for k, v in ACCIONES.items()}[estado_automatico(cobro.monto)]
        return self.resolver(gateway, referencia, accion)
