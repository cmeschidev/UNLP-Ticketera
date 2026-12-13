"""Cliente mínimo de Wikidata para las etapas de resolución, con cortesía y reintentos.

Aplica la etiqueta de uso de la API de MediaWiki: User-Agent identificable, espaciado mínimo
entre consultas (1 s por defecto) y reintentos acotados ante 429/5xx respetando `Retry-After`.
El transporte y el reloj son inyectables para probar sin red.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "TiketeAR-DatasetBuilder/0.1 (https://github.com/cmeschidev/UNLP-Ticketera; dataset de eventos academico)"
ARGENTINA_QID = "Q414"


class ResolucionFallida(Exception):
    """La consulta falló de forma persistente; la corrida se puede reanudar desde el estado."""


def etiqueta(entidad: Mapping[str, Any]) -> str:
    """Nombre visible: etiqueta en español, en inglés o, en última instancia, el QID."""
    etiquetas = entidad.get("labels") or {}
    for idioma in ("es", "en"):
        valor = (etiquetas.get(idioma) or {}).get("value")
        if valor:
            return str(valor)
    return str(entidad.get("id") or "")


def valores_qid(entidad: Mapping[str, Any], propiedad: str) -> list[str]:
    valores: list[str] = []
    for claim in (entidad.get("claims") or {}).get(propiedad) or []:
        datavalue = (claim.get("mainsnak") or {}).get("datavalue") or {}
        if datavalue.get("type") == "wikibase-entityid":
            valor = (datavalue.get("value") or {}).get("id")
            if valor:
                valores.append(str(valor))
    return valores


def valor_cantidad(entidad: Mapping[str, Any], propiedad: str) -> int | None:
    for claim in (entidad.get("claims") or {}).get(propiedad) or []:
        datavalue = (claim.get("mainsnak") or {}).get("datavalue") or {}
        if datavalue.get("type") != "quantity":
            continue
        amount = (datavalue.get("value") or {}).get("amount")
        try:
            return int(round(float(str(amount).lstrip("+"))))
        except (TypeError, ValueError):
            continue
    return None


def valor_coordenadas(entidad: Mapping[str, Any], propiedad: str = "P625") -> tuple[float, float] | None:
    for claim in (entidad.get("claims") or {}).get(propiedad) or []:
        datavalue = (claim.get("mainsnak") or {}).get("datavalue") or {}
        if datavalue.get("type") == "globecoordinate":
            valor = datavalue.get("value") or {}
            return float(valor["latitude"]), float(valor["longitude"])
    return None


class ClienteWikidata:
    """wbsearchentities + wbgetentities con espaciado, reintentos acotados y UA identificable."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        intervalo: float = 1.0,
        max_intentos: int = 4,
        reloj: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
        timeout: float = 30.0,
    ) -> None:
        self._cliente = httpx.Client(
            base_url="https://www.wikidata.org/w/",
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )
        self._intervalo = intervalo
        self._max_intentos = max_intentos
        self._reloj = reloj
        self._dormir = dormir
        self._ultima = 0.0
        self.consultas = 0

    def cerrar(self) -> None:
        self._cliente.close()

    def __enter__(self) -> ClienteWikidata:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cerrar()

    def _esperar_turno(self) -> None:
        resto = self._intervalo - (self._reloj() - self._ultima)
        if resto > 0:
            self._dormir(resto)

    def _get(self, params: Mapping[str, Any]) -> dict[str, Any]:
        ultimo_error: Exception | None = None
        for intento in range(self._max_intentos):
            self._esperar_turno()
            self._ultima = self._reloj()
            self.consultas += 1
            try:
                respuesta = self._cliente.get("api.php", params={"format": "json", "formatversion": 2, **params})
            except httpx.HTTPError as exc:
                ultimo_error = exc
                self._dormir(min(2.0**intento, 30.0))
                continue
            if respuesta.status_code == 429 or respuesta.status_code >= 500:
                ultimo_error = ResolucionFallida(f"HTTP {respuesta.status_code} en {params.get('action')}")
                retry_after = respuesta.headers.get("Retry-After")
                espera = min(float(retry_after), 60.0) if retry_after else min(2.0**intento, 30.0)
                self._dormir(espera)
                continue
            respuesta.raise_for_status()
            return respuesta.json()
        raise ResolucionFallida(
            f"consulta a Wikidata falló tras {self._max_intentos} intentos: {params.get('action')} ({ultimo_error})"
        )

    def buscar(self, nombre: str, *, idioma: str = "es", limite: int = 5) -> list[dict[str, Any]]:
        datos = self._get(
            {
                "action": "wbsearchentities",
                "search": nombre,
                "language": idioma,
                "type": "item",
                "limit": limite,
            }
        )
        return list(datos.get("search") or [])

    def buscar_multilingue(self, nombre: str, *, limite: int = 5) -> list[dict[str, Any]]:
        """Busca en español y, solo si no hay hits, en inglés (la etiqueta puede no existir en es)."""
        hits = self.buscar(nombre, idioma="es", limite=limite)
        return hits or self.buscar(nombre, idioma="en", limite=limite)

    def entidades(self, qids: list[str]) -> dict[str, Any]:
        if not qids:
            return {}
        datos = self._get(
            {
                "action": "wbgetentities",
                "ids": "|".join(dict.fromkeys(qids)),
                "props": "labels|descriptions|claims",
                "languages": "es|en",
            }
        )
        return dict(datos.get("entities") or {})
