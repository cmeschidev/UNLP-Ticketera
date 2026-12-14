"""Consultas HTTP a los servicios (`/health/ready` y `/api/v1/estadisticas`) y a Mailpit (`/readyz`).

Cada consulta tiene un plazo total (`asyncio.wait_for`, con el DNS incluido) y nunca lanza: una falla
vuelve como resultado con su motivo. Las estadísticas van con el token de servicio del dashboard
(`ServiceAuth`, que reintenta una vez ante 401). El token se pide antes, con su propio plazo: una demora
de identity no se descuenta del plazo de cada servicio. Los resultados pasan por la caché del proceso.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
from pydantic import ValidationError

from dashboard.domain import panel as p
from dashboard.infrastructure.cache import CacheDeConsultas
from dashboard.settings import ServicioConfigurado
from ticketera_auth import AuthConfigError, ServiceAuth, ServiceTokenProvider, ServiceTokenUnavailable
from ticketera_estadisticas import RUTA, Dependencia, EstadoServicio
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("dashboard.fuente")


def _ahora() -> datetime:
    return datetime.now(UTC)


def _dependencias_de_salud(cuerpo: object) -> tuple[Dependencia, ...]:
    """`database` y `redis` del `ReadyOut` de los servicios, si están; no inventa las que faltan."""
    if not isinstance(cuerpo, dict):
        return ()
    deps = []
    for campo, nombre, tipo in (("database", "postgres", "base"), ("redis", "redis", "redis")):
        if isinstance(cuerpo.get(campo), bool):
            deps.append(Dependencia(nombre=nombre, tipo=tipo, estado="ok" if cuerpo[campo] else "caido"))
    return tuple(deps)


class FuenteHttp:
    def __init__(
        self,
        tokens: ServiceTokenProvider,
        cache: CacheDeConsultas,
        *,
        timeout_segundos: float,
        mailpit_url: str | None,
        token_timeout_segundos: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        reloj: Callable[[], datetime] = _ahora,
    ) -> None:
        self.tokens = tokens
        self.cache = cache
        self.timeout = timeout_segundos
        self.token_timeout = token_timeout_segundos
        self.mailpit_url = mailpit_url
        self._transport = transport
        self.reloj = reloj

    async def _get(self, url: str, auth: httpx.Auth | None = None) -> httpx.Response:
        async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
            return await asyncio.wait_for(client.get(url, auth=auth, headers=outgoing_headers()), self.timeout)

    # --- /health/ready ---

    async def _consultar_salud(self, servicio: ServicioConfigurado) -> p.ConsultaSalud:
        try:
            r = await self._get(f"{servicio.url}/health/ready")
        except (TimeoutError, httpx.TimeoutException):
            return p.ConsultaSalud(self.reloj(), False, p.TIMEOUT)
        except httpx.HTTPError:
            return p.ConsultaSalud(self.reloj(), False, p.ERROR_CONEXION)
        if r.status_code not in (200, 503):
            return p.ConsultaSalud(self.reloj(), False, p.error_http(r.status_code))
        try:
            cuerpo = r.json()
        except ValueError:
            cuerpo = None
        if r.status_code == 503 and not isinstance(cuerpo, dict):
            return p.ConsultaSalud(self.reloj(), False, p.error_http(503))
        salud = "ok" if r.status_code == 200 else "degradado"
        return p.ConsultaSalud(self.reloj(), True, None, salud, _dependencias_de_salud(cuerpo))

    async def salud(self, servicio: ServicioConfigurado, *, refrescar: bool = False) -> p.ConsultaSalud:
        return await self.cache.obtener(
            f"salud:{servicio.nombre}", lambda: self._consultar_salud(servicio), refrescar=refrescar
        )

    # --- /api/v1/estadisticas ---

    async def _token_listo(self) -> bool:
        """Pide (o reutiliza) el token con su plazo propio. El proveedor guarda el token y serializa los
        pedidos: las consultas simultáneas de todos los servicios esperan el mismo."""
        try:
            await asyncio.wait_for(self.tokens.get_token(), self.token_timeout)
            return True
        except (TimeoutError, ServiceTokenUnavailable, AuthConfigError):
            return False

    async def _consultar_estadisticas(self, servicio: ServicioConfigurado) -> p.ConsultaEstadisticas:
        if not await self._token_listo():
            return p.ConsultaEstadisticas(self.reloj(), False, p.SIN_TOKEN)
        try:
            r = await self._get(f"{servicio.url}{RUTA}", auth=ServiceAuth(self.tokens))
        except (ServiceTokenUnavailable, AuthConfigError):
            return p.ConsultaEstadisticas(self.reloj(), False, p.SIN_TOKEN)
        except (TimeoutError, httpx.TimeoutException):
            return p.ConsultaEstadisticas(self.reloj(), False, p.TIMEOUT)
        except httpx.HTTPError:
            return p.ConsultaEstadisticas(self.reloj(), False, p.ERROR_CONEXION)
        if r.status_code == 404:
            return p.ConsultaEstadisticas(self.reloj(), False, p.SIN_ESTADISTICAS)
        if r.status_code != 200:
            return p.ConsultaEstadisticas(self.reloj(), False, p.error_http(r.status_code))
        try:
            estado = EstadoServicio.model_validate_json(r.content)
        except (ValidationError, ValueError) as exc:
            log.warning("estadisticas_invalidas", servicio=servicio.nombre, error=str(exc)[:300])
            return p.ConsultaEstadisticas(self.reloj(), False, p.FORMATO_INVALIDO)
        return p.ConsultaEstadisticas(
            self.reloj(), True, None, estado.version, tuple(estado.dependencias), tuple(estado.indicadores)
        )

    async def estadisticas(self, servicio: ServicioConfigurado, *, refrescar: bool = False) -> p.ConsultaEstadisticas:
        return await self.cache.obtener(
            f"estadisticas:{servicio.nombre}", lambda: self._consultar_estadisticas(servicio), refrescar=refrescar
        )

    # --- Mailpit ---

    async def _consultar_mail(self) -> p.ConsultaMail:
        if self.mailpit_url is None:
            return p.ConsultaMail(self.reloj(), "sin_chequeo")
        try:
            r = await self._get(f"{self.mailpit_url}/readyz")
        except (TimeoutError, httpx.TimeoutException):
            return p.ConsultaMail(self.reloj(), "caido", p.TIMEOUT)
        except httpx.HTTPError:
            return p.ConsultaMail(self.reloj(), "caido", p.ERROR_CONEXION)
        if r.status_code != 200:
            return p.ConsultaMail(self.reloj(), "caido", p.error_http(r.status_code))
        return p.ConsultaMail(self.reloj(), "ok")

    async def mail(self, *, refrescar: bool = False) -> p.ConsultaMail:
        return await self.cache.obtener("mail", self._consultar_mail, refrescar=refrescar)
