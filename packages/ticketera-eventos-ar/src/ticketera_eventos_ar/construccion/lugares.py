"""Etapa de lugares: resuelve cada slug de `pares.csv` priorizando el SINCA, o lo descarta.

Orden de fuentes (incremento B): primero la instantánea nacional normalizada
(`lugares-fuentes.csv`, SINCA): match por nombre normalizado y variantes de nombre, aceptado
solo si es un único recinto (una provincia/coordenadas). Wikidata entra como complemento: para
los no cubiertos por el SINCA, para desempatar por coordenadas y para completar con capacidad
real (P1083) un recinto del SINCA que no la trae — nunca para reemplazar un dato oficial válido
por una estimación. La capacidad estimada solo aparece en filas resueltas por Wikidata.

Criterio inequívoco en ambas fuentes: si hay más de un candidato plausible, `ambiguo`.
La instantánea incluye todos los candidatos procesados con su estado y su fuente, para que la
etapa de generación filtre solo los `resuelto` y la trazabilidad conserve los descartes.
"""

from __future__ import annotations

import argparse
import csv
import io
import math
import os
import sys
import tempfile
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ticketera_eventos_ar.construccion.fuentes_nacionales import LUGARES_FUENTES
from ticketera_eventos_ar.construccion.pares import INSTANTANEA_PARES
from ticketera_eventos_ar.construccion.resolucion import (
    Resultado,
    cargar_estado,
    elegir,
    frecuencias,
    procesar,
    resumen,
)
from ticketera_eventos_ar.construccion.wikidata import (
    ARGENTINA_QID,
    ClienteWikidata,
    ResolucionFallida,
    etiqueta,
    valor_cantidad,
    valor_coordenadas,
    valores_qid,
)

ETAPA = "lugares"
INSTANTANEA_LUGARES = INSTANTANEA_PARES.parent / "lugares.csv"

# Caja de Argentina (lat/lon del territorio continental e insular habitado, con margen).
LAT_MIN, LAT_MAX = -55.5, -21.0
LON_MIN, LON_MAX = -74.0, -53.0

CABA_QID = "Q1486"
PROVINCIA_POR_QID: dict[str, str] = {
    CABA_QID: "Ciudad Autónoma de Buenos Aires",
    "Q44754": "Buenos Aires",
    "Q44797": "Mendoza",
    "Q44823": "Santa Fe",
}
PROVINCIAS = {
    "Buenos Aires",
    "Catamarca",
    "Chaco",
    "Chubut",
    "Ciudad Autónoma de Buenos Aires",
    "Córdoba",
    "Corrientes",
    "Entre Ríos",
    "Formosa",
    "Jujuy",
    "La Pampa",
    "La Rioja",
    "Mendoza",
    "Misiones",
    "Neuquén",
    "Río Negro",
    "Salta",
    "San Juan",
    "San Luis",
    "Santa Cruz",
    "Santa Fe",
    "Santiago del Estero",
    "Tierra del Fuego",
    "Tucumán",
}
CAPACIDAD_ESTIMADA_POR_TIPO = {
    "estadio": 30_000,
    "club": 2_500,
    "teatro": 1_200,
    "auditorio": 1_500,
    "boliche": 1_000,
    "aire_libre": 6_000,
}

# P31 frecuentes y verificados en la sonda (dic. 2026). Si el QID no está, manda la etiqueta.
TIPO_POR_QID = {
    "Q483110": "estadio",  # estadio
    "Q1154710": "estadio",  # estadio de fútbol
    "Q24354": "teatro",  # teatro
    "Q8719053": "auditorio",  # sala de conciertos
    "Q41253": "auditorio",  # cine
}
_PRECEDENCIA_TIPO = ("estadio", "teatro", "aire_libre", "auditorio", "boliche", "club")


def _normalizar(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def _en_argentina(lat: float, lon: float) -> bool:
    return LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX


def tipo_por_etiqueta(etiqueta_normalizada: str) -> str | None:
    """Tipo de sala desde el texto de una etiqueta de P31 (o del nombre, como último recurso)."""
    reglas = [
        ("estadio", ("estadio", "stadium", "arena")),
        ("teatro", ("teatro", "theatre")),
        ("aire_libre", ("anfiteatro", "amphitheater", "amphitheatre")),
        (
            "auditorio",
            ("sala de conciertos", "auditorio", "auditorium", "concert hall", "music venue", "cine", "cinema"),
        ),
        ("boliche", ("boliche", "nightclub", "disco")),
        ("club", ("club",)),
    ]
    for tipo, claves in reglas:
        if any(clave in etiqueta_normalizada for clave in claves):
            return tipo
    return None


@dataclass(frozen=True)
class CandidatoLugar:
    entidad: Mapping[str, Any]
    coordenadas: tuple[float, float]


def _pasa_filtro_argentina(entidad: Mapping[str, Any]) -> CandidatoLugar | None:
    paises = valores_qid(entidad, "P17")
    if paises and ARGENTINA_QID not in paises:
        return None
    coordenadas = valor_coordenadas(entidad)
    if coordenadas is None or not _en_argentina(*coordenadas):
        return None
    return CandidatoLugar(entidad=entidad, coordenadas=coordenadas)


def _cadena_ubicacion(cliente: ClienteWikidata, qid_inicial: str) -> list[tuple[str, str]]:
    """Cadena P131 hacia arriba (hasta la Argentina), como [(qid, etiqueta), ...] desde el lugar."""
    cadena: list[tuple[str, str]] = []
    vistos: set[str] = set()
    actual = qid_inicial
    for _ in range(6):
        if actual in vistos:
            break
        vistos.add(actual)
        entidad = cliente.entidades([actual]).get(actual) or {}
        cadena.append((actual, etiqueta(entidad)))
        if actual == ARGENTINA_QID:
            break
        padres = [padre for padre in valores_qid(entidad, "P131") if padre not in vistos]
        if not padres:
            break
        actual = padres[0]  # la cadena principal: el primer P131 en cada nivel
    return cadena


def _ciudad_provincia(cadena: list[tuple[str, str]]) -> tuple[str, str]:
    """Ciudad = primer nivel sobre el lugar; provincia = QID conocido o etiqueta provincial."""
    niveles = cadena[1:]  # sin el lugar mismo
    for qid, _ in niveles:
        if qid == CABA_QID:
            return "Buenos Aires", PROVINCIA_POR_QID[CABA_QID]
    for qid, nombre in niveles:
        if qid in PROVINCIA_POR_QID:
            ciudad = next((n for _, n in niveles if n != nombre), nombre)
            return ciudad, PROVINCIA_POR_QID[qid]
    for indice, (_, nombre) in enumerate(niveles):
        if nombre in PROVINCIAS:
            ciudad = niveles[indice - 1][1] if indice > 0 else nombre
            return ciudad, nombre
    ciudad = niveles[0][1] if niveles else ""
    return ciudad, ""


def _tipo_sala(cliente: ClienteWikidata, entidad: Mapping[str, Any], capacidad: int | None) -> tuple[str, bool]:
    """(tipo, estimado): por P31 si se puede mapear; si no, por capacidad."""
    qids = valores_qid(entidad, "P31")
    tipos = {TIPO_POR_QID[q] for q in qids if q in TIPO_POR_QID}
    if not tipos and qids:
        etiquetas = cliente.entidades(qids)
        for otra in etiquetas.values():
            tipo = tipo_por_etiqueta(_normalizar(etiqueta(otra)))
            if tipo:
                tipos.add(tipo)
    for tipo in _PRECEDENCIA_TIPO:
        if tipo in tipos:
            return tipo, False
    if capacidad is not None and capacidad >= 15_000:
        return "estadio", True
    if capacidad is not None and capacidad >= 4_000:
        return "auditorio", True
    return "teatro", True


def _resolver_wikidata(slug: str, cliente: ClienteWikidata, frecuencia: int) -> Resultado:
    """Resolución solo-Wikidata: dict JSON listo para el estado y para la instantánea."""
    nombre_busqueda = slug.replace("-", " ")
    hits = cliente.buscar_multilingue(nombre_busqueda)
    base: Resultado = {
        "slug": slug,
        "nombre": "",
        "ciudad": "",
        "provincia": "",
        "latitud": "",
        "longitud": "",
        "capacidad": "",
        "capacidad_estimada": 0,
        "tipo_sala": "",
        "tipo_estimado": 0,
        "qid": "",
        "referencia": "",
        "estado": "",
        "motivo": "",
        "frecuencia": frecuencia,
        "fuente": "wikidata",
        "capacidad_fuente": "",
        "referencia_wikidata": "",
    }
    if not hits:
        return {**base, "estado": "no_encontrado", "motivo": "sin resultados en Wikidata"}

    entidades = cliente.entidades([str(h["id"]) for h in hits])
    pasan = [c for e in entidades.values() if (c := _pasa_filtro_argentina(e))]
    if len(pasan) > 1:
        qids = ",".join(sorted(str(c.entidad.get("id")) for c in pasan))
        return {**base, "estado": "ambiguo", "motivo": f"pasan el filtro de Argentina: {qids}"}
    if not pasan:
        fuera = any(
            (paises := valores_qid(e, "P17"))
            and ARGENTINA_QID not in paises
            or ((coords := valor_coordenadas(e)) is not None and not _en_argentina(*coords))
            for e in entidades.values()
        )
        motivo = (
            "con coordenadas o país fuera de Argentina" if fuera else "sin coordenadas en Argentina ni país confirmado"
        )
        return {**base, "estado": "descartado", "motivo": motivo}

    unico = pasan[0]
    entidad = unico.entidad
    qid = str(entidad.get("id"))
    lat, lon = unico.coordenadas
    cadena = _cadena_ubicacion(cliente, qid)
    ciudad, provincia = _ciudad_provincia(cadena)
    capacidad_real = valor_cantidad(entidad, "P1083")
    tipo, tipo_estimado = _tipo_sala(cliente, entidad, capacidad_real)
    capacidad = capacidad_real if capacidad_real is not None else CAPACIDAD_ESTIMADA_POR_TIPO[tipo]
    return {
        **base,
        "nombre": etiqueta(entidad),
        "ciudad": ciudad,
        "provincia": provincia,
        "latitud": round(lat, 6),
        "longitud": round(lon, 6),
        "capacidad": capacidad,
        "capacidad_estimada": int(capacidad_real is None),
        "tipo_sala": tipo,
        "tipo_estimado": int(tipo_estimado),
        "qid": qid,
        "referencia": f"https://www.wikidata.org/wiki/{qid}",
        "estado": "resuelto",
        "motivo": "",
        "fuente": "wikidata",
        "capacidad_fuente": "wikidata" if capacidad_real is not None else "estimada",
        "referencia_wikidata": f"https://www.wikidata.org/wiki/{qid}",
    }


# ---------------------------------------------------------------------------
# Instantánea nacional del SINCA: índice por variantes de nombre
# ---------------------------------------------------------------------------

_GENERICOS_INICIALES = {
    "teatro",
    "cine",
    "complejo",
    "centro",
    "sala",
    "espacio",
    "auditorio",
    "estadio",
    "arena",
    "club",
    "cultural",
    "municipal",
    "provincial",
}


def variantes_nombre(texto: str) -> set[str]:
    """Variantes de slug de un nombre: completo y sin los genéricos iniciales en cadena."""
    tokens = [t for t in _normalizar(texto).split() if t]
    variantes = {"-".join(tokens)}
    restantes = list(tokens)
    while len(restantes) > 1 and restantes[0] in _GENERICOS_INICIALES:
        restantes.pop(0)
        variantes.add("-".join(restantes))
    return variantes


class IndiceSinca:
    """Filas de `lugares-fuentes.csv` indexadas por cada variante de nombre (slug)."""

    def __init__(self, filas: Iterable[Mapping[str, Any]]) -> None:
        self._por_variante: dict[str, list[dict[str, Any]]] = {}
        for fila in filas:
            fila_dict = {str(k): (v if v is not None else "") for k, v in fila.items()}
            for variante in variantes_nombre(str(fila_dict.get("nombre", ""))) | {str(fila_dict.get("slug", ""))}:
                if variante:
                    self._por_variante.setdefault(variante, []).append(fila_dict)

    @classmethod
    def desde_archivo(cls, ruta: Path) -> IndiceSinca:
        with ruta.open(encoding="utf-8", newline="") as archivo:
            return cls(csv.DictReader(archivo))

    def buscar(self, slug: str) -> list[dict[str, Any]]:
        encontradas: dict[int, dict[str, Any]] = {}
        for variante in variantes_nombre(slug.replace("-", " ")):
            for fila in self._por_variante.get(variante, []):
                encontradas[id(fila)] = fila
        return list(encontradas.values())


def _distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _desde_sinca(fila: Mapping[str, Any], slug: str, frecuencia: int) -> Resultado:
    capacidad = str(fila.get("capacidad") or "")
    return {
        "slug": slug,
        "nombre": str(fila.get("nombre") or ""),
        "ciudad": str(fila.get("ciudad") or ""),
        "provincia": str(fila.get("provincia") or ""),
        "latitud": float(fila.get("latitud") or 0) or "",
        "longitud": float(fila.get("longitud") or 0) or "",
        "capacidad": capacidad,
        "capacidad_estimada": 0,
        "tipo_sala": str(fila.get("tipo_sala") or ""),
        "tipo_estimado": int(fila.get("tipo_estimado") or 0),
        "qid": "",
        "referencia": str(fila.get("referencia") or ""),
        "estado": "resuelto",
        "motivo": "",
        "frecuencia": frecuencia,
        "fuente": f"sinca-{fila.get('recurso', '')}",
        "capacidad_fuente": "sinca" if capacidad else "",
        "referencia_wikidata": "",
    }


def _enriquecer_con_wikidata(resultado: Resultado, wiki: Resultado) -> Resultado:
    """Completa QID y capacidad real desde Wikidata sin reemplazar ningún dato del SINCA."""
    enriquecido = dict(resultado)
    enriquecido["qid"] = wiki["qid"]
    enriquecido["referencia_wikidata"] = wiki["referencia_wikidata"]
    if not enriquecido["capacidad"] and wiki["capacidad_fuente"] == "wikidata":
        enriquecido["capacidad"] = wiki["capacidad"]
        enriquecido["capacidad_fuente"] = "wikidata"
    return enriquecido


def resolver_lugar(
    slug: str,
    cliente: ClienteWikidata,
    frecuencia: int,
    indice_sinca: IndiceSinca | None = None,
) -> Resultado:
    """Resuelve un lugar: SINCA primero (match inequívoco), Wikidata como complemento/fallback."""
    if indice_sinca is None:
        return _resolver_wikidata(slug, cliente, frecuencia)

    coincidencias = indice_sinca.buscar(slug)
    recintos = {
        (str(f.get("provincia_id")), round(float(f.get("latitud") or 0), 3), round(float(f.get("longitud") or 0), 3))
        for f in coincidencias
    }
    if len(recintos) == 1:
        resultado = _desde_sinca(coincidencias[0], slug, frecuencia)
        if not resultado["capacidad"]:
            wiki = _resolver_wikidata(slug, cliente, frecuencia)
            if wiki["estado"] == "resuelto":
                resultado = _enriquecer_con_wikidata(resultado, wiki)
        return resultado

    wiki = _resolver_wikidata(slug, cliente, frecuencia)
    if coincidencias:
        if len(recintos) > 1 and wiki is not None and wiki["estado"] == "resuelto":
            cercanas = [
                f
                for f in coincidencias
                if _distancia_km(
                    float(wiki["latitud"]), float(wiki["longitud"]), float(f["latitud"]), float(f["longitud"])
                )
                <= 2.0
            ]
            recintos_cercanos = {
                (
                    str(f.get("provincia_id")),
                    round(float(f.get("latitud") or 0), 3),
                    round(float(f.get("longitud") or 0), 3),
                )
                for f in cercanas
            }
            if len(recintos_cercanos) == 1:
                return _enriquecer_con_wikidata(_desde_sinca(cercanas[0], slug, frecuencia), wiki)
            if len(recintos_cercanos) == 0:
                cercanas = []
        provincias = sorted({str(f.get("provincia") or "") for f in coincidencias})
        return {
            **wiki,
            "nombre": "",
            "ciudad": "",
            "provincia": "",
            "latitud": "",
            "longitud": "",
            "capacidad": "",
            "capacidad_estimada": 0,
            "tipo_sala": "",
            "tipo_estimado": 0,
            "qid": "",
            "referencia": "",
            "estado": "ambiguo",
            "motivo": f"sinca: {len(recintos)} recintos en {provincias}; wikidata: {wiki['estado']}",
            "fuente": "sinca+wikidata",
            "capacidad_fuente": "",
            "referencia_wikidata": "",
        }
    return wiki


COLUMNAS = [
    "slug",
    "nombre",
    "ciudad",
    "provincia",
    "latitud",
    "longitud",
    "capacidad",
    "capacidad_estimada",
    "tipo_sala",
    "tipo_estimado",
    "qid",
    "referencia",
    "estado",
    "motivo",
    "frecuencia",
    "fuente",
    "capacidad_fuente",
    "referencia_wikidata",
]


def escribir_snapshot(resultados: dict[str, Resultado], salida: Path) -> None:
    salida.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNAS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for slug in sorted(resultados):
        writer.writerow(resultados[slug])
    fd, temporal = tempfile.mkstemp(prefix=".lugares-", suffix=".csv", dir=salida.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as archivo:
            archivo.write(buffer.getvalue())
        os.replace(temporal, salida)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


def main(argv: list[str] | None = None, *, cliente: ClienteWikidata | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="resolver-lugares", description="Resuelve lugares: SINCA primero, Wikidata después."
    )
    parser.add_argument("--entrada", type=Path, default=INSTANTANEA_PARES, help="instantánea de pares")
    parser.add_argument("--salida", type=Path, default=INSTANTANEA_LUGARES, help="instantánea de lugares")
    parser.add_argument("--sinca", type=Path, default=LUGARES_FUENTES, help="instantánea nacional del SINCA")
    parser.add_argument("--estado", type=Path, default=None, help="estado reanudable (junto a la salida)")
    parser.add_argument("--limite", type=int, default=None, help="procesar solo una muestra (mitad frecuentes)")
    parser.add_argument("--seleccion", choices=("mixta", "frecuentes"), default="mixta")
    parser.add_argument("--semilla", type=int, default=20261211)
    parser.add_argument("--intervalo", type=float, default=1.0, help="segundos entre consultas a Wikidata")
    args = parser.parse_args(argv)

    ruta_estado = args.estado or args.salida.with_name(f"{args.salida.stem}-estado-v2.json")
    indice_sinca = IndiceSinca.desde_archivo(args.sinca) if args.sinca.exists() else IndiceSinca([])
    conteo = frecuencias(args.entrada, "lugar")
    ya = cargar_estado(ruta_estado, ETAPA)
    candidatos = elegir(conteo, args.limite, args.semilla, excluidos=ya.keys(), modo=args.seleccion)
    propio = cliente is None
    cliente = cliente or ClienteWikidata(intervalo=args.intervalo)
    try:
        resultados = procesar(
            candidatos,
            lambda slug: resolver_lugar(slug, cliente, conteo[slug], indice_sinca),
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
    from collections import Counter

    fuentes = Counter(r.get("fuente", "?") for r in acumulado.values())
    print(
        f"{args.salida}: {len(resultados)} candidatos procesados en esta corrida "
        f"({cliente.consultas} consultas); acumulado: {resumen(acumulado.values())}; fuentes: {dict(sorted(fuentes.items()))}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
