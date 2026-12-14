"""Etapa de pares: extracción de pares artista–lugar desde el sitemap de Ticketek.

Lee el índice de sitemaps declarado en el `robots.txt` público de Ticketek (y sus hijos),
sin abrir ninguna página del sitio, y escribe una instantánea CSV con un par por fila
(`datos/etapas/pares.csv`). Cada fila conserva su trazabilidad: la URL exacta de donde salió,
el sitemap que la contenía, la fuente y la fecha de consulta.

La extracción es pura sobre la lista de URLs ya descargadas: cada URL cae en un par o en un
descarte motivado (`seccion`, `sin_par`, `slug_invalido`, `duplicado`), y el conteo cuadra
(`urls_totales = pares + descartes`). La escritura de la instantánea es atómica: si la descarga
falla, el archivo anterior queda intacto.
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from importlib.resources import files
from pathlib import Path
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree

import httpx

from ticketera_eventos_ar.modelo import ZONA

URL_INDICE_TICKETEK = "https://www.ticketek.com.ar/sitemap.xml"
FUENTE = "sitemap-ticketek"
DATOS = Path(str(files("ticketera_eventos_ar") / "datos"))
INSTANTANEA_PARES = DATOS / "etapas" / "pares.csv"

# Primer segmento de las secciones del sitio: URLs como `musica/jazz` son páginas de
# categoría, no un artista en un lugar. Es el conocimiento mínimo del sitio para no
# confundirlas con pares; un par falso que pase este filtro lo descarta la etapa de resolución.
SECCIONES = frozenset({"musica", "teatro", "deportes", "familia", "especiales", "newsite", "content"})

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

MOTIVOS = ("seccion", "sin_par", "slug_invalido", "duplicado")


class ParesFallidos(Exception):
    """La descarga o el parseo del sitemap falló; no se escribe ninguna instantánea."""


@dataclass(frozen=True)
class Par:
    artista: str
    lugar: str
    url_origen: str
    sitemap: str


@dataclass(frozen=True)
class ResultadoPares:
    pares: tuple[Par, ...]
    urls_totales: int
    sitemaps: int
    descartes: Mapping[str, int]


def _segmentos(url: str) -> list[str]:
    return [unquote(segmento) for segmento in urlparse(url).path.split("/") if segmento]


def _nombre_sitemap(url: str) -> str:
    segmentos = _segmentos(url)
    return segmentos[-1] if segmentos else url


def extraer_pares(entradas: Iterable[tuple[str, str]]) -> ResultadoPares:
    """Extrae los pares de una lista de `(loc, sitemap)` ya descargada, sin hacer red."""
    entradas = list(entradas)
    pares: dict[tuple[str, str], Par] = {}
    descartes: Counter[str] = Counter()
    totales = 0
    for loc, sitemap in entradas:
        totales += 1
        segmentos = _segmentos(loc)
        if len(segmentos) != 2:
            descartes["sin_par"] += 1
            continue
        artista, lugar = (segmento.strip().lower() for segmento in segmentos)
        if artista in SECCIONES:
            descartes["seccion"] += 1
            continue
        if not _SLUG.fullmatch(artista) or not _SLUG.fullmatch(lugar):
            descartes["slug_invalido"] += 1
            continue
        clave = (artista, lugar)
        if clave in pares:
            descartes["duplicado"] += 1
            # Gana la aparición lexicográficamente menor: el resultado no depende del orden de entrada.
            if (sitemap, loc) < (pares[clave].sitemap, pares[clave].url_origen):
                pares[clave] = Par(artista=artista, lugar=lugar, url_origen=loc, sitemap=sitemap)
            continue
        pares[clave] = Par(artista=artista, lugar=lugar, url_origen=loc, sitemap=sitemap)

    ordenados = tuple(pares[clave] for clave in sorted(pares))
    return ResultadoPares(
        pares=ordenados,
        urls_totales=totales,
        sitemaps=len({sitemap for _, sitemap in entradas}),
        descartes={motivo: descartes[motivo] for motivo in MOTIVOS},
    )


def _locs(xml_bytes: bytes) -> tuple[bool, list[str]]:
    """(`es_indice`, locs) de un sitemap, sin importar el namespace concreto."""
    try:
        raiz = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise ParesFallidos(f"XML de sitemap inválido: {exc}") from exc
    etiqueta = raiz.tag.rsplit("}", 1)[-1]
    if etiqueta not in {"sitemapindex", "urlset"}:
        raise ParesFallidos(f"el documento no es un sitemap (raíz {etiqueta!r})")
    return etiqueta == "sitemapindex", [
        (elemento.text or "").strip() for elemento in raiz.iter() if elemento.tag.rsplit("}", 1)[-1] == "loc"
    ]


def _descargar(client: httpx.Client, url: str) -> tuple[bool, list[str]]:
    try:
        respuesta = client.get(url)
        respuesta.raise_for_status()
    except httpx.HTTPError as exc:
        raise ParesFallidos(f"no se pudo descargar {url}: {exc}") from exc
    return _locs(respuesta.content)


def descargar(url_indice: str, *, transport: httpx.BaseTransport | None = None) -> list[tuple[str, str]]:
    """Descarga el sitemap (índice o urlset) y devuelve `(loc, sitemap)` por URL."""
    with httpx.Client(timeout=60, transport=transport, follow_redirects=True) as client:
        es_indice, locs = _descargar(client, url_indice)
        if not es_indice:
            return [(loc, _nombre_sitemap(url_indice)) for loc in locs]
        entradas: list[tuple[str, str]] = []
        for hija in locs:
            _, locs_hija = _descargar(client, hija)
            entradas.extend((loc, _nombre_sitemap(hija)) for loc in locs_hija)
        return entradas


def escribir_snapshot(resultado: ResultadoPares, salida: Path, *, fecha_consulta: date) -> None:
    """Escribe la instantánea en `salida` de forma atómica (temporal + `os.replace`)."""
    salida.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["artista", "lugar", "url_origen", "sitemap", "fuente", "fecha_consulta"])
    for par in resultado.pares:
        writer.writerow([par.artista, par.lugar, par.url_origen, par.sitemap, FUENTE, fecha_consulta.isoformat()])
    contenido = buffer.getvalue().encode("utf-8")

    fd, temporal = tempfile.mkstemp(prefix=".pares-", suffix=".csv", dir=salida.parent)
    try:
        with os.fdopen(fd, "wb") as archivo:
            archivo.write(contenido)
        os.replace(temporal, salida)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


def obtener(
    url_indice: str = URL_INDICE_TICKETEK,
    *,
    transport: httpx.BaseTransport | None = None,
) -> ResultadoPares:
    return extraer_pares(descargar(url_indice, transport=transport))


def main(argv: list[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="extraer-pares",
        description="Extrae los pares artista–lugar del sitemap de Ticketek a su instantánea.",
    )
    parser.add_argument("--url", default=URL_INDICE_TICKETEK, help="URL del sitemap índice (o de un urlset)")
    parser.add_argument("--salida", type=Path, default=INSTANTANEA_PARES, help="instantánea CSV a escribir")
    parser.add_argument("--fecha", type=date.fromisoformat, default=None, help="fecha de consulta (hoy, hora AR)")
    args = parser.parse_args(argv)
    fecha = args.fecha or datetime.now(ZONA).date()
    try:
        resultado = obtener(args.url, transport=transport)
    except ParesFallidos as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    escribir_snapshot(resultado, args.salida, fecha_consulta=fecha)
    print(
        f"{args.salida}: {len(resultado.pares)} pares únicos de {resultado.urls_totales} URLs "
        f"en {resultado.sitemaps} sitemap(s); descartes: "
        + ", ".join(f"{motivo}={cantidad}" for motivo, cantidad in resultado.descartes.items() if cantidad)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
