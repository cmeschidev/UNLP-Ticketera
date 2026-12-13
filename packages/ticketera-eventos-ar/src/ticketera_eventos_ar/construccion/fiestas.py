"""Etapa de semillas de fiestas: convierte la instantánea del SINCA en semillas de generación.

Lee `fiestas.csv` (normalizada en el incremento A, sin descargar nada) y escribe
`semillas-fiestas.csv`: cada fiesta conserva su clasificación original (categoría y temáticas
tal cual vienen del SINCA) y suma el género de la taxonomía cuando la temática lo permite,
el número de mes habitual, y la marca explícita de qué es dato histórico real y qué atributo
sintético deberá generar la etapa de generación (fecha/hora exactas, lugar, descripción,
sectores, precios, inicio de venta, productora). Los asistentes aproximados quedan como
`asistentes_aprox_historico`: jamás se interpretan como capacidad de un recinto, y ningún
recinto se presupone (el tipo de sala no se infiere en esta etapa).

Ajustes previos a la generación ya aplicados sin tocar el esquema: la calidad admite eventos
sin artistas y lugares sintéticos con referencia a la semilla y capacidad marcada como
estimada; la taxonomía suma géneros temáticos (`fiesta/*`, `cultura/*`) cuya correspondencia con
los seis tipos de Catalog es una aproximación documentada (folk como tradición popular para las
celebraciones comunitarias; no hay tipo de feria/exposición en Catalog); y el mes faltante se
asigna por generación **sembrada y ponderada** (`mes_fuente=generado-semilla`), nunca como dato
histórico. La capacidad sintética estimada para futuros lugares se acota con
`capacidad_sintetica()`: los asistentes históricos son público acumulado, no ocupación
simultánea, así que se aplica un factor de simultaneidad y topes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import sys
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ticketera_eventos_ar.construccion.fuentes_nacionales import FIESTAS_SINCA

ETAPA = "semillas-fiestas"
SALIDA_SEMILLAS = FIESTAS_SINCA.parent / "semillas-fiestas.csv"

MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

# Temáticas (principal o secundaria, ya normalizadas) que no describen un espectáculo con
# artistas: la naturaleza del evento es comunitaria, cívica, religiosa o productiva.
SIN_ARTISTAS = ("religiosa", "civico", "productiva", "gastronom", "tradicional", "pueblos indigenas", "otra")

CAMPOS_POR_GENERAR = "fecha;hora;lugar;descripcion;sectores;precios;inicio_venta;productora"


def _norm(texto: str) -> str:
    sin_marcas = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return " ".join(sin_marcas.split())


def mapear_tematica(categoria: str, tematica_principal: str, tematica_secundaria: str) -> tuple[str, str]:
    """(género de la taxonomía, regla aplicada), conservando siempre la clasificación original.

    Cada temática del SINCA mapea a un género que describe su naturaleza, sin forzar géneros
    musicales: solo «Folclórico» es música/folklore (lo dice la fuente). El carnaval **no** es
    cuarteto: es `fiesta/carnaval`. ``cultura/general`` es el cajón honesto para «Otra»/``s/d``
    sin secundaria mapeable. La correspondencia con los tipos de Catalog vive en `generos.csv`
    y es una aproximación documentada en el design del change.
    """
    textos = [_norm(tematica_principal), _norm(tematica_secundaria)]

    def hay(clave: str) -> bool:
        return any(clave in t for t in textos)

    if hay("folclor"):
        return "musica/folklore", "tematica-folclorica"
    if _norm(categoria) == "carnaval" or hay("carnaval"):
        return "fiesta/carnaval", "categoria-carnaval"
    if hay("tradicional"):
        return "fiesta/tradicional", "tematica-tradicional"
    if hay("indigena"):
        return "fiesta/originarios", "tematica-pueblos-originarios"
    if hay("religiosa"):
        return "fiesta/patronal", "tematica-religiosa"
    if hay("civico") or _norm(categoria) == "aniversario":
        return "cultura/aniversario", "tematica-civica"
    if hay("gastronom"):
        return "cultura/gastronomica", "tematica-gastronomica"
    if hay("productiva"):
        return "cultura/productiva", "tematica-productiva"
    if hay("artistica"):
        return "cultura/artistica", "tematica-artistica"
    return "cultura/general", "reserva-general"


def artistas_requeridos(tematica_principal: str, categoria: str) -> str:
    """`no` para celebraciones comunitarias/cívicas/productivas; `opcional` para las demás."""
    principal = _norm(tematica_principal)
    if principal == "artistica" or _norm(categoria) == "carnaval" or "folclor" in principal:
        return "opcional"
    if any(clave in principal for clave in SIN_ARTISTAS) or not principal or principal == "s/d":
        return "no"
    return "opcional"


def mes_numero(mes: str) -> int | None:
    return MESES.get(_norm(mes))


SEMILLA_ASIGNACION = 20261211
# Pesos observados en el SINCA (fiestas con mes informado, dic. 2026): febrero concentra la
# temporada de festivales. Solo se usan para asignar los meses faltantes, nunca para los reales.
PESOS_MES = {1: 297, 2: 465, 3: 154, 4: 103, 5: 112, 6: 69, 7: 158, 8: 148, 9: 197, 10: 211, 11: 254, 12: 160}
PESOS_MES_CARNAVAL = {2: 70, 3: 30}


def asignar_mes(slug: str, categoria: str, semilla: int = SEMILLA_ASIGNACION) -> int:
    """Mes sintético reproducible para una fiesta sin mes: hash del slug + pesos observados.

    Determinista e independiente del orden de entrada (no usa el `hash()` de Python). Los
    carnavales solo caen en febrero/marzo, como en la fuente.
    """
    pesos = PESOS_MES_CARNAVAL if _norm(categoria) == "carnaval" else PESOS_MES
    total = sum(pesos.values())
    digest = hashlib.sha256(f"{semilla}:{slug}".encode()).digest()
    objetivo = int.from_bytes(digest[:8], "big") % total
    acumulado = 0
    for mes in sorted(pesos):
        acumulado += pesos[mes]
        if objetivo < acumulado:
            return mes
    return 12  # inalcanzable: objetivo < total


CAPACIDAD_MINIMA = 200
CAPACIDAD_MAXIMA = 20_000
#: La asistencia histórica es público acumulado (a veces de varios días), no ocupación
#: simultánea: la capacidad sintética estimada es una fracción acotada de aquella cantidad.
FACTOR_SIMULTANEIDAD_ASISTENCIA = 0.25
CAPACIDAD_POR_DEFECTO = {
    "aire_libre": 4_000,
    "teatro": 800,
    "auditorio": 1_500,
    "club": 2_000,
    "estadio": 20_000,
    "boliche": 800,
}


def capacidad_sintetica(asistentes_historicos: int | None, tipo_sala: str) -> tuple[int, str]:
    """(capacidad estimada, regla): acotada y con trazabilidad de su procedencia.

    Con asistentes históricos: `round(asistentes * FACTOR_SIMULTANEIDAD_ASISTENCIA)` acotada a
    [CAPACIDAD_MINIMA, CAPACIDAD_MAXIMA]. Sin asistentes: default por tipo de sala. La regla
    devuelta (`asistentes-historicos-x0.25` o `default-<tipo>`) es la que la generación
    persistirá como trazabilidad de la estimación.
    """
    if asistentes_historicos:
        estimada = round(asistentes_historicos * FACTOR_SIMULTANEIDAD_ASISTENCIA / 10) * 10
        acotada = max(CAPACIDAD_MINIMA, min(CAPACIDAD_MAXIMA, estimada))
        return int(acotada), "asistentes-historicos-x0.25"
    return CAPACIDAD_POR_DEFECTO[tipo_sala], f"default-{tipo_sala}"


COLUMNAS = [
    "slug",
    "nombre",
    "categoria",
    "tematica_principal",
    "tematica_secundaria",
    "genero_asignado",
    "mapeo",
    "artistas_requeridos",
    "provincia",
    "provincia_id",
    "departamento",
    "localidad",
    "latitud",
    "longitud",
    "mes_habitual",
    "mes_numero",
    "mes_fuente",
    "duracion_dias",
    "periodicidad",
    "asistentes_aprox_historico",
    "anio_primera_edicion",
    "ultimo_anio_realizacion",
    "utilizable",
    "motivo_no_utilizable",
    "campos_por_generar",
    "fuente",
    "referencia",
    "fecha_actualizacion",
]


def procesar(
    filas: list[Mapping[str, Any]], semilla: int = SEMILLA_ASIGNACION
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Fiestas normalizadas del SINCA -> semillas, con el informe de cobertura por motivo.

    Toda fiesta queda utilizable: el mapeo temático siempre asigna un género (con reserva
    honesta para lo desconocido) y el mes faltante se asigna con semilla (`mes_fuente`), así
    que ninguna semilla necesita el recurso de excluirse. El informe separa mes real de mes
    generado para que la cobertura honesta se pueda auditar.
    """
    semillas: list[dict[str, Any]] = []
    motivos: Counter[str] = Counter()
    for fila in filas:
        genero, regla = mapear_tematica(
            str(fila.get("categoria") or ""),
            str(fila.get("tematica_principal") or ""),
            str(fila.get("tematica_secundaria") or ""),
        )
        numero_real = mes_numero(str(fila.get("mes_realizacion") or ""))
        if numero_real is not None:
            numero, mes_fuente = numero_real, "sinca"
            motivos["con_mes_real"] += 1
        else:
            numero = asignar_mes(str(fila.get("slug") or ""), str(fila.get("categoria") or ""), semilla)
            mes_fuente = "generado-semilla"
            motivos["mes_generado"] += 1
        motivos["total"] += 1
        motivos["con_genero"] += 1
        motivos["utilizables"] += 1
        motivo = ""
        semillas.append(
            {
                "slug": fila.get("slug", ""),
                "nombre": fila.get("nombre", ""),
                "categoria": fila.get("categoria", ""),
                "tematica_principal": fila.get("tematica_principal", ""),
                "tematica_secundaria": fila.get("tematica_secundaria", ""),
                "genero_asignado": genero,
                "mapeo": regla,
                "artistas_requeridos": artistas_requeridos(
                    str(fila.get("tematica_principal") or ""), str(fila.get("categoria") or "")
                ),
                "provincia": fila.get("provincia", ""),
                "provincia_id": fila.get("provincia_id", ""),
                "departamento": fila.get("departamento", ""),
                "localidad": fila.get("localidad", ""),
                "latitud": fila.get("latitud", ""),
                "longitud": fila.get("longitud", ""),
                "mes_habitual": fila.get("mes_realizacion", ""),
                "mes_numero": numero,
                "mes_fuente": mes_fuente,
                "duracion_dias": fila.get("duracion_dias", ""),
                "periodicidad": fila.get("periodicidad", ""),
                "asistentes_aprox_historico": fila.get("asistentes_aprox", ""),
                "anio_primera_edicion": fila.get("anio_primera_edicion", ""),
                "ultimo_anio_realizacion": fila.get("ultimo_anio_realizacion", ""),
                "utilizable": 1,
                "motivo_no_utilizable": motivo,
                "campos_por_generar": CAMPOS_POR_GENERAR,
                "fuente": fila.get("fuente", ""),
                "referencia": fila.get("referencia", ""),
                "fecha_actualizacion": fila.get("fecha_actualizacion", ""),
            }
        )
    semillas.sort(key=lambda r: (str(r["provincia_id"]), _norm(str(r["localidad"])), str(r["slug"])))
    return semillas, dict(motivos)


def escribir_snapshot(semillas: list[dict[str, Any]], salida: Path) -> None:
    salida.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNAS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(semillas)
    contenido = buffer.getvalue().encode("utf-8")
    fd, temporal = tempfile.mkstemp(prefix=".semillas-", suffix=".csv", dir=salida.parent)
    try:
        with os.fdopen(fd, "wb") as archivo:
            archivo.write(contenido)
        os.replace(temporal, salida)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="extraer-semillas", description="Convierte las fiestas del SINCA en semillas de generación."
    )
    parser.add_argument("--entrada", type=Path, default=FIESTAS_SINCA, help="instantánea de fiestas del SINCA")
    parser.add_argument("--salida", type=Path, default=SALIDA_SEMILLAS, help="instantánea de semillas")
    args = parser.parse_args(argv)
    if not args.entrada.exists():
        print(f"error: no existe la instantánea de fiestas en {args.entrada}", file=sys.stderr)
        return 1
    with args.entrada.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    semillas, informe = procesar(filas)
    escribir_snapshot(semillas, args.salida)
    utilizables = sum(int(s["utilizable"]) for s in semillas)
    print(f"{args.salida}: {len(semillas)} semillas ({utilizables} utilizables); informe: {informe}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
