"""Adaptador del puerto `CuentasDeIdentity` (design D5 de etapa2-sales-compra-confirmada).

`GET /api/v1/users/me` con el access token del propio usuario, para guardar su nombre y su email en
la orden y poder mandarle el mail de compra confirmada. Un solo intento con timeout corto: si
identity no responde, rechaza el token o devuelve algo inesperado, devuelve `None` y el checkout
sigue sin esos datos. Nunca registra el token, el nombre ni el email.
"""

import httpx

from sales.domain.comprador import DatosDeCuenta
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("sales.identity")

RUTA = "/api/v1/users/me"


class CuentasHttp:
    def __init__(self, base_url: str, *, timeout_seconds: float = 2.0, client: httpx.Client | None = None) -> None:
        self.base = base_url.rstrip("/")
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=min(1.0, timeout_seconds)))

    def datos_de(self, access_token: str) -> DatosDeCuenta | None:
        if not access_token:
            return None
        try:
            response = self.client.get(
                self.base + RUTA, headers={**outgoing_headers(), "Authorization": f"Bearer {access_token}"}
            )
        except httpx.HTTPError as exc:
            log.warning("datos_de_cuenta_no_disponibles", error_type=type(exc).__name__)
            return None
        if response.status_code != 200:
            log.warning("datos_de_cuenta_no_disponibles", status_code=response.status_code)
            return None
        try:
            cuerpo = response.json()
            email = str(cuerpo.get("email") or "").strip()
            # Una cuenta sin nombre igual recibe el mail: se saluda con la parte local del email.
            nombre = str(cuerpo.get("nombre") or "").strip() or email.split("@")[0]
            return DatosDeCuenta.crear(nombre, email)
        except (ValueError, AttributeError) as exc:
            log.warning("datos_de_cuenta_no_disponibles", error_type=type(exc).__name__)
            return None
