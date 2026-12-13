"""Etapa de artistas: resuelve cada slug de `pares.csv` contra Wikidata, o lo descarta.

Criterio inequívoco: entre los resultados de la búsqueda, exactamente uno tiene al menos un
género (P136) que mapea a la taxonomía existente. Las obras (álbumes, canciones, discografías)
no cuentan como elegibles aunque tengan género: lo que se resuelve es la persona o el grupo.
Sin género mapeable es `sin_genero`; con más de un elegible es `ambiguo`. No se restringe la
nacionalidad: el origen (P495) se conserva como dato, no como filtro. Los géneros sin
correspondencia en la taxonomía se conservan crudos en la instantánea (`generos_wikidata`) para
medir la cobertura y ampliar el mapeo con datos.
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import tempfile
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ticketera_eventos_ar.construccion.pares import INSTANTANEA_PARES
from ticketera_eventos_ar.construccion.resolucion import cargar_estado, elegir, frecuencias, procesar, resumen
from ticketera_eventos_ar.construccion.wikidata import (
    ClienteWikidata,
    ResolucionFallida,
    etiqueta,
    valores_qid,
)

ETAPA = "artistas"
INSTANTANEA_ARTISTAS = INSTANTANEA_PARES.parent / "artistas.csv"

# Etiqueta normalizada (sin acentos) -> género de la taxonomía. Orden: lo específico primero.
MAPEO_GENEROS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("cuarteto",), "musica/cuarteto"),
    (("cumbia",), "musica/cumbia"),
    (("hard rock", "rock and roll", "rock"), "musica/rock"),
    (("pop",), "musica/pop"),
    (("jazz",), "musica/jazz"),
    (("tango",), "musica/tango"),
    (("folklore", "folkloric", "folk"), "musica/folklore"),
    (("electronica", "electronic", "dance music", "techno", "house"), "musica/electronica"),
    (("clasica", "classical"), "musica/clasica"),
    (("opera",), "musica/opera"),
    (("indie",), "musica/indie"),
    (("trap", "hip hop", "rap"), "musica/trap"),
    (("ballet",), "danza/ballet"),
    (("musical",), "teatro/musical"),
    (("comedia", "comedy"), "teatro/comedia"),
    (("circo", "circus"), "teatro/circo"),
    # Sin entrada para "drama": en Wikidata es sobre todo el género del cine, no del teatro,
    # y mapearlo resuelve películas como si fueran artistas (verificado en la prueba controlada).
)


def _normalizar(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def mapear_genero(etiqueta_genero: str) -> str | None:
    normalizada = _normalizar(etiqueta_genero)
    if any(marca in normalizada for marca in ("televis", "pelicula", "cinematograf", "film")):
        return None  # género de cine/TV, no de un artista escénico/musical
    for claves, genero in MAPEO_GENEROS:
        if any(clave in normalizada for clave in claves):
            return genero
    return None


_MARCAS_OBRA = ("album", "sencillo", "single", "cancion", "discografia", "discography")


def _es_obra(entidad: Mapping[str, Any], tipos: Mapping[str, Any]) -> bool:
    """True si algún P31 dice álbum/canción/discografía (entidad-obra, no el artista)."""
    for qid in valores_qid(entidad, "P31"):
        texto = _normalizar(etiqueta(tipos.get(qid) or {"id": qid}))
        if any(marca in texto for marca in _MARCAS_OBRA):
            return True
    return False


def _generos_de(cliente: ClienteWikidata, entidad: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """(géneros de la taxonomía, etiquetas crudas de Wikidata) de una entidad artista."""
    qids = valores_qid(entidad, "P136")
    if not qids:
        return [], []
    etiquetas = cliente.entidades(qids)
    crudos: list[str] = []
    mapeados: list[str] = []
    for qid in qids:
        crudo = etiqueta(etiquetas.get(qid) or {"id": qid})
        crudos.append(crudo)
        genero = mapear_genero(crudo)
        if genero and genero not in mapeados:
            mapeados.append(genero)
    return mapeados, crudos


def resolver_artista(slug: str, cliente: ClienteWikidata, frecuencia: int) -> dict[str, Any]:
    nombre_busqueda = slug.replace("-", " ")
    hits = cliente.buscar_multilingue(nombre_busqueda)
    base: dict[str, Any] = {
        "slug": slug,
        "nombre": "",
        "origen": "",
        "qid": "",
        "referencia": "",
        "generos": "",
        "generos_wikidata": "",
        "estado": "",
        "motivo": "",
        "frecuencia": frecuencia,
    }
    if not hits:
        return {**base, "estado": "no_encontrado", "motivo": "sin resultados en Wikidata"}

    entidades = cliente.entidades([str(h["id"]) for h in hits])
    tipos_qid = [qid for e in entidades.values() for qid in valores_qid(e, "P31")]
    tipos = cliente.entidades(tipos_qid) if tipos_qid else {}
    elegibles: list[tuple[Mapping[str, Any], list[str], list[str]]] = []
    for entidad in entidades.values():
        if _es_obra(entidad, tipos):
            continue
        mapeados, crudos = _generos_de(cliente, entidad)
        if mapeados:
            elegibles.append((entidad, mapeados, crudos))

    if not elegibles:
        return {**base, "estado": "sin_genero", "motivo": "sin género mapeable a la taxonomía"}
    if len(elegibles) > 1:
        qids = ",".join(sorted(str(e.get("id")) for e, _, _ in elegibles))
        return {**base, "estado": "ambiguo", "motivo": f"con género mapeable: {qids}"}

    entidad, mapeados, crudos = elegibles[0]
    qid = str(entidad.get("id"))
    origen = ""
    paises = valores_qid(entidad, "P495")
    if paises:
        origen = etiqueta(cliente.entidades(paises[:1]).get(paises[0]) or {"id": paises[0]})
    return {
        **base,
        "nombre": etiqueta(entidad),
        "origen": origen,
        "qid": qid,
        "referencia": f"https://www.wikidata.org/wiki/{qid}",
        "generos": ";".join(mapeados),
        "generos_wikidata": ";".join(crudos),
        "estado": "resuelto",
        "motivo": "",
    }


COLUMNAS = [
    "slug",
    "nombre",
    "origen",
    "qid",
    "referencia",
    "generos",
    "generos_wikidata",
    "estado",
    "motivo",
    "frecuencia",
]


def escribir_snapshot(resultados: dict[str, dict[str, Any]], salida: Path) -> None:
    salida.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNAS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for slug in sorted(resultados):
        writer.writerow(resultados[slug])
    fd, temporal = tempfile.mkstemp(prefix=".artistas-", suffix=".csv", dir=salida.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as archivo:
            archivo.write(buffer.getvalue())
        os.replace(temporal, salida)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


def main(argv: list[str] | None = None, *, cliente: ClienteWikidata | None = None) -> int:
    parser = argparse.ArgumentParser(prog="resolver-artistas", description="Resuelve artistas contra Wikidata.")
    parser.add_argument("--entrada", type=Path, default=INSTANTANEA_PARES, help="instantánea de pares")
    parser.add_argument("--salida", type=Path, default=INSTANTANEA_ARTISTAS, help="instantánea de artistas")
    parser.add_argument("--estado", type=Path, default=None, help="estado reanudable (junto a la salida)")
    parser.add_argument("--limite", type=int, default=None, help="procesar solo una muestra (mitad frecuentes)")
    parser.add_argument("--seleccion", choices=("mixta", "frecuentes"), default="mixta")
    parser.add_argument("--semilla", type=int, default=20261211)
    parser.add_argument("--intervalo", type=float, default=1.0, help="segundos entre consultas a Wikidata")
    args = parser.parse_args(argv)

    ruta_estado = args.estado or args.salida.with_name(f"{args.salida.stem}-estado.json")
    conteo = frecuencias(args.entrada, "artista")
    ya = cargar_estado(ruta_estado, ETAPA)
    candidatos = elegir(conteo, args.limite, args.semilla, excluidos=ya.keys(), modo=args.seleccion)
    propio = cliente is None
    cliente = cliente or ClienteWikidata(intervalo=args.intervalo)
    try:
        resultados = procesar(
            candidatos,
            lambda slug: resolver_artista(slug, cliente, conteo[slug]),
            ruta_estado=ruta_estado,
            etapa=ETAPA,
            ya_hechos=ya,
        )
    except ResolucionFallida as exc:
        print(f"error: {exc} (el estado quedó guardado para reanudar)", file=sys.stderr)
        return 1
    finally:
        if propio:
            cliente.cerrar()
    acumulado = {**ya, **resultados}
    escribir_snapshot(acumulado, args.salida)
    print(
        f"{args.salida}: {len(resultados)} candidatos procesados en esta corrida "
        f"({cliente.consultas} consultas); acumulado: {resumen(acumulado.values())}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
