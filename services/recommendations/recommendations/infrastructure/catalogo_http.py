"""Proveedor de candidatos desde catalog: listado paginado con token de servicio.

- Una pasada por `obtener_eventos` (páginas de 100 hasta `maximo`), filtrando por `desde` en el
  propio catalog. Si una página del medio falla, se devuelve lo ya juntado (degradación parcial
  registrada en el log); si falla la primera, `CatalogoNoDisponible` (el endpoint responde 503).
- El token lo adjunta `ServiceAuth` (con un reintento ante 401), igual que el resto del sistema.
- La hora de Argentina (`fecha_inicio`/`hora_inicio` + `inicio_venta` en UTC) se convierte a UTC
  para comparar contra el reloj del motor.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from recommendations.domain.errores import CatalogoNoDisponible
from recommendations.domain.eventos import EventoCandidato, ResultadoCandidatos
from ticketera_auth import ServiceAuth, ServiceTokenProvider
from ticketera_logging import get_logger, outgoing_headers

log = get_logger("recommendations.catalogo")
ZONA_ARGENTINA = ZoneInfo("America/Argentina/Buenos_Aires")
TAMANO_PAGINA = 100
MAX_PAGINAS = 200


def _inicio_utc(fecha: date, hora: time) -> datetime:
    return datetime.combine(fecha, hora, tzinfo=ZONA_ARGENTINA).astimezone(UTC)


def _a_candidato(datos: dict[str, Any]) -> EventoCandidato:
    fecha = date.fromisoformat(str(datos["fecha_inicio"]))
    hora = time.fromisoformat(str(datos["hora_inicio"]))
    inicio_venta = datetime.fromisoformat(str(datos["inicio_venta"]).replace("Z", "+00:00"))
    if inicio_venta.tzinfo is None:
        raise ValueError("inicio_venta sin zona horaria")
    tipo = datos.get("tipo")
    return EventoCandidato(
        id=str(datos["id"]),
        nombre=str(datos["nombre"]),
        inicio=_inicio_utc(fecha, hora),
        inicio_venta=inicio_venta.astimezone(UTC),
        lugar=datos.get("lugar"),
        ciudad=datos.get("ciudad"),
        provincia=datos.get("provincia"),
        tipo=str(tipo) if tipo is not None else None,
        owner_id=datos.get("owner_id"),
        precio_desde=datos.get("precio_desde"),
        imagen_tile=datos.get("imagen_tile"),
    )


class CatalogoHttp:
    def __init__(
        self,
        base_url: str,
        tokens: ServiceTokenProvider,
        *,
        timeout_seconds: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.timeout = timeout_seconds
        self._transport = transport
        self._auth = ServiceAuth(tokens)

    async def _pagina(
        self,
        client: httpx.AsyncClient,
        page: int,
        desde: date,
        provincia: str | None,
        ciudad: str | None,
    ) -> tuple[list[EventoCandidato], int]:
        params: dict[str, Any] = {"page": page, "size": TAMANO_PAGINA, "desde": desde.isoformat()}
        if provincia:
            params["provincia"] = provincia
        if ciudad:
            params["ciudad"] = ciudad
        try:
            response = await client.get(
                self.base + "/api/v1/events",
                params=params,
                headers=outgoing_headers(),
            )
        except httpx.HTTPError as exc:
            raise CatalogoNoDisponible(f"catalog no respondió: {type(exc).__name__}") from exc
        if response.status_code == 401 or response.status_code == 403:
            raise CatalogoNoDisponible(f"catalog rechazó el token de servicio (HTTP {response.status_code})")
        if response.status_code >= 400:
            raise CatalogoNoDisponible(f"catalog respondió HTTP {response.status_code}")
        try:
            datos = response.json()
            items = datos["items"]
            return [_a_candidato(item) for item in items], int(datos["total"])
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise CatalogoNoDisponible("listado de catalog fuera de contrato") from exc

    async def obtener_eventos(
        self,
        desde: date,
        maximo: int,
        *,
        desde_futuro: date | None = None,
        provincia: str | None = None,
        ciudad: str | None = None,
    ) -> ResultadoCandidatos:
        """Una pasada ascendente por fecha. `maximo` cuenta solo eventos desde `desde_futuro`:
        los pasados del perfil se conservan pero no consumen el tope (sin sesgo hacia atrás;
        el sesgo restante es hacia las fechas más próximas, inherente al orden de catalog)."""
        futuro_desde = desde_futuro or desde
        async with httpx.AsyncClient(auth=self._auth, timeout=self.timeout, transport=self._transport) as client:
            eventos, total = await self._pagina(client, 1, desde, provincia, ciudad)
            parcial = False
            pagina = 1
            while True:
                futuros = sum(1 for e in eventos if e.inicio.date() >= futuro_desde)
                if futuros >= maximo or len(eventos) >= total:
                    break
                pagina += 1
                if pagina > MAX_PAGINAS:
                    log.warning("listado_de_catalogo_demasiado_largo", paginas=MAX_PAGINAS, total=total)
                    parcial = True
                    break
                try:
                    items, total = await self._pagina(client, pagina, desde, provincia, ciudad)
                except CatalogoNoDisponible:
                    log.warning("pagina_de_catalogo_fallida", page=pagina, juntados=len(eventos))
                    parcial = True
                    break
                if not items:
                    break
                eventos.extend(items)
            return ResultadoCandidatos(eventos=eventos, parcial=parcial)
