"""Etapa de fuentes nacionales: descarga y normalización de los recursos del SINCA.

Descarga los CSV públicos del portal de datos abiertos del Ministerio de Cultura
(`datos.cultura.gob.ar`, CKAN, licencia CC-BY-4.0 de los paquetes usados) fijando cada
recurso por su ID. Los bytes crudos se preservan tal cual en `datos/etapas/fuentes/crudo/`
con un `metadatos.json` de procedencia (URL, fecha de consulta, licencia, sha256), y solo
desde ahí se derivan las instantáneas normalizadas:

- `lugares-fuentes.csv`: salas de teatro, centros culturales y casas del Bicentenario,
  con provincias resueltas por código INDEC, coordenadas validadas y la capacidad tal cual
  viene (vacía si falta: en esta etapa no se estima ni se inventa nada).
- `fiestas.csv`: fiestas y festivales, con su temática, mes, duración y asistentes
  aproximados históricos **preservados como dato histórico**: jamás se interpretan como
  capacidad de un recinto.

Cada recurso se puede refrescar por separado (`--recurso`): la descarga reemplaza solo su
crudo y las salidas normalizadas se regeneran desde los crudos presentes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx

from ticketera_eventos_ar.construccion.pares import INSTANTANEA_PARES
from ticketera_eventos_ar.modelo import ZONA

ETAPA = "fuentes-nacionales"
BASE_PORTAL = "https://datos.cultura.gob.ar"
UA = "TiketeAR-DatasetBuilder/0.1 (https://github.com/cmeschidev/UNLP-Ticketera; dataset de eventos academico)"
ATRIBUCION = "Sistema de Información Cultural de la Argentina (SINCA) — Ministerio de Cultura de la Nación (CC-BY-4.0)"

DATOS_ETAPAS = INSTANTANEA_PARES.parent
CARPETA_CRUDA = DATOS_ETAPAS / "fuentes" / "crudo"
METADATOS = DATOS_ETAPAS / "fuentes" / "metadatos.json"
LUGARES_FUENTES = DATOS_ETAPAS / "lugares-fuentes.csv"
FIESTAS_SINCA = DATOS_ETAPAS / "fiestas.csv"

# Código de provincia de dos dígitos del SINCA -> nombre oficial. Ojo: en los cuatro archivos
# del SINCA el código 14 es Córdoba, 18 Corrientes, 22 Chaco y 26 Chubut (verificado contra el
# texto de provincia y las coordenadas de cada fila), que no es la asignación estándar del INDEC
# para esos cuatro códigos. Se usa la codificación de la fuente porque texto y coordenadas
# coinciden entre sí en el 100 % de las filas (salvo una fila de teatro suelto).
PROVINCIA_POR_CODIGO = {
    "02": "Ciudad Autónoma de Buenos Aires",
    "06": "Buenos Aires",
    "10": "Catamarca",
    "14": "Córdoba",
    "18": "Corrientes",
    "22": "Chaco",
    "26": "Chubut",
    "30": "Entre Ríos",
    "34": "Formosa",
    "38": "Jujuy",
    "42": "La Pampa",
    "46": "La Rioja",
    "50": "Mendoza",
    "54": "Misiones",
    "58": "Neuquén",
    "62": "Río Negro",
    "66": "Salta",
    "70": "San Juan",
    "74": "San Luis",
    "78": "Santa Cruz",
    "82": "Santa Fe",
    "86": "Santiago del Estero",
    "90": "Tucumán",
    "94": "Tierra del Fuego",
}
LAT_MIN, LAT_MAX = -55.5, -21.0
LON_MIN, LON_MAX = -74.0, -53.0


@dataclass(frozen=True)
class RecursoSinca:
    clave: str
    paquete: str
    recurso_id: str
    archivo_crudo: str
    tipo_sala: str | None  # None para fiestas (no es un recurso de lugares)
    tipo_estimado: int
    fuente: str


RECURSOS: dict[str, RecursoSinca] = {
    "teatro": RecursoSinca(
        clave="teatro",
        paquete="espacios-culturales-argentina-sinca",
        recurso_id="87ebac9c-774c-4ef2-afa7-044c41ee4190",
        archivo_crudo="teatro.csv",
        tipo_sala="teatro",
        tipo_estimado=0,
        fuente="sinca-salas-teatro",
    ),
    "centros": RecursoSinca(
        clave="centros",
        paquete="espacios-culturales-argentina-sinca",
        recurso_id="0e9a431c-b4f7-455b-aa1a-f419b5740900",
        archivo_crudo="centros.csv",
        tipo_sala="auditorio",
        tipo_estimado=1,
        fuente="sinca-centros-culturales",
    ),
    "casas": RecursoSinca(
        clave="casas",
        paquete="espacios-culturales-argentina-sinca",
        recurso_id="8d0b7f33-d570-4189-9961-9e907193aebc",
        archivo_crudo="casas.csv",
        tipo_sala="auditorio",
        tipo_estimado=1,
        fuente="sinca-casas-bicentenario",
    ),
    "fiestas": RecursoSinca(
        clave="fiestas",
        paquete="agentes-culturales-argentina",
        recurso_id="d948730c-e029-49c2-b63d-86fac65ac30a",
        archivo_crudo="fiestas.csv",
        tipo_sala=None,
        tipo_estimado=0,
        fuente="sinca-fiestas-festivales",
    ),
}
CLAVES_LUGARES = ("teatro", "centros", "casas")


class FuentesFallidas(Exception):
    """La descarga de un recurso falló; no se regeneran las salidas."""


def _norm(texto: str) -> str:
    sin_marcas = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_marcas).strip()


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _norm(texto)).strip("-")


def _decodificar(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _filas(raw: bytes) -> list[dict[str, str]]:
    texto = _decodificar(raw)
    muestra = texto[:4000]
    delimitador = ";" if muestra.count(";") > muestra.count(",") else ","
    return [_limpiar(fila) for fila in csv.DictReader(io.StringIO(texto), delimiter=delimitador)]


def _limpiar(fila: Mapping[str, Any]) -> dict[str, str]:
    # DictReader pone las columnas excedentes bajo la clave None (una lista): se ignoran.
    return {_norm(k): (v.strip() if isinstance(v, str) else "") for k, v in fila.items() if k is not None}


def _campo(fila: Mapping[str, str], *nombres: str) -> str:
    for nombre in nombres:
        if fila.get(nombre):
            return fila[nombre]
    return ""


def _entero(valor: str) -> int | None:
    limpio = valor.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", limpio):  # miles con punto: "2.500" son dos mil quinientos
        limpio = limpio.replace(".", "")
    try:
        numero = float(limpio.replace(",", "."))
    except ValueError:
        return None
    return int(numero) if numero > 0 else None


def _coordenadas(fila: Mapping[str, str]) -> tuple[float, float] | None:
    lat_crudo = _campo(fila, "latitud").replace(",", ".")
    lon_crudo = _campo(fila, "longitud").replace(",", ".")
    try:
        lat, lon = float(lat_crudo), float(lon_crudo)
    except ValueError:
        return None
    if not (LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX):
        return None
    return lat, lon


def _provincia(fila: Mapping[str, str]) -> tuple[str, str]:
    """(provincia_id normalizado de dos dígitos, nombre oficial INDEC)."""
    crudo = _campo(fila, "id_provincia", "provincia_id", "id_prov", "cod_prov")
    digitos = re.sub(r"\D", "", crudo)
    codigo = digitos.zfill(2)[-2:] if digitos else ""
    return codigo, PROVINCIA_POR_CODIGO.get(codigo, "")


def _referencia(recurso: RecursoSinca) -> str:
    return f"{BASE_PORTAL}/dataset/{recurso.paquete}/archivo/{recurso.recurso_id}"


@dataclass
class InformeRecurso:
    clave: str
    filas_crudas: int = 0
    normalizados: int = 0
    duplicados: int = 0
    descartes: Counter[str] | None = None

    def __post_init__(self) -> None:
        if self.descartes is None:
            self.descartes = Counter()


def normalizar_lugares(
    crudos: Mapping[str, bytes],
) -> tuple[list[dict[str, Any]], dict[str, InformeRecurso]]:
    """Normaliza los recursos de lugares, en orden de prioridad teatro > centros > casas."""
    salida: list[dict[str, Any]] = []
    informes: dict[str, InformeRecurso] = {}
    vistos: set[tuple[str, str, str]] = set()
    for clave in CLAVES_LUGARES:
        recurso = RECURSOS[clave]
        if clave not in crudos:
            continue
        informe = InformeRecurso(clave=clave)
        informes[clave] = informe
        filas = _filas(crudos[clave])
        informe.filas_crudas = len(filas)
        assert informe.descartes is not None
        for fila in filas:
            nombre = _campo(fila, "nombre")
            if not nombre:
                informe.descartes["sin_nombre"] += 1
                continue
            coordenadas = _coordenadas(fila)
            if coordenadas is None:
                informe.descartes["coordenadas_invalidas"] += 1
                continue
            codigo, provincia = _provincia(fila)
            if not provincia:
                informe.descartes["provincia_desconocida"] += 1
                continue
            localidad = _campo(fila, "localidad")
            # Clave por coordenadas redondeadas: el nombre solo repite en localidades distintas.
            clave_dedup = (_slug(nombre), codigo, round(coordenadas[0], 3), round(coordenadas[1], 3))
            if clave_dedup in vistos:
                informe.duplicados += 1
                continue
            vistos.add(clave_dedup)
            capacidad = _entero(_campo(fila, "capacidad"))
            salida.append(
                {
                    "slug": _slug(nombre),
                    "nombre": nombre,
                    "direccion": _campo(fila, "domicilio", "direccion"),
                    "ciudad": localidad,
                    "provincia": provincia,
                    "provincia_id": codigo,
                    "departamento": _campo(fila, "departamento"),
                    "latitud": round(coordenadas[0], 6),
                    "longitud": round(coordenadas[1], 6),
                    "capacidad": capacidad if capacidad is not None else "",
                    "capacidad_estimada": 0,
                    "tipo_sala": recurso.tipo_sala or "",
                    "tipo_estimado": recurso.tipo_estimado,
                    "fuente": recurso.fuente,
                    "referencia": _referencia(recurso),
                    "fecha_actualizacion": _campo(fila, "ano_actualizacion", "anio_actualizacion", "actualizacion"),
                    "recurso": clave,
                }
            )
            informe.normalizados += 1
    salida.sort(key=lambda r: (r["provincia_id"], _norm(str(r["ciudad"])), r["slug"]))
    return salida, informes


COLUMNAS_FIESTAS = [
    "slug",
    "nombre",
    "categoria",
    "tematica_principal",
    "tematica_secundaria",
    "provincia",
    "provincia_id",
    "departamento",
    "localidad",
    "latitud",
    "longitud",
    "mes_realizacion",
    "duracion_dias",
    "periodicidad",
    "tipo_entrada",
    "modalidad",
    "asistentes_aprox",
    "anio_primera_edicion",
    "ultimo_anio_realizacion",
    "fuente",
    "referencia",
    "fecha_actualizacion",
]


def normalizar_fiestas(raw: bytes, *, fecha_actualizacion: str) -> tuple[list[dict[str, Any]], InformeRecurso]:
    """Normaliza fiestas sin reinterpretar nada: `asistentes_aprox` queda como dato histórico."""
    recurso = RECURSOS["fiestas"]
    informe = InformeRecurso(clave="fiestas")
    assert informe.descartes is not None
    salida: list[dict[str, Any]] = []
    vistos: set[tuple[str, str, str]] = set()
    filas = _filas(raw)
    informe.filas_crudas = len(filas)
    for fila in filas:
        nombre = _campo(fila, "nombre")
        if not nombre:
            informe.descartes["sin_nombre"] += 1
            continue
        coordenadas = _coordenadas(fila)
        if coordenadas is None:
            informe.descartes["coordenadas_invalidas"] += 1
            continue
        codigo, provincia = _provincia(fila)
        if not provincia:
            informe.descartes["provincia_desconocida"] += 1
            continue
        localidad = _campo(fila, "localidad/paraje", "localidad")
        clave_dedup = (_slug(nombre), codigo, round(coordenadas[0], 3), round(coordenadas[1], 3))
        if clave_dedup in vistos:
            informe.duplicados += 1
            continue
        vistos.add(clave_dedup)
        asistentes = _entero(_campo(fila, "cantidad aprox de asistentes"))
        salida.append(
            {
                "slug": _slug(nombre),
                "nombre": nombre,
                "categoria": _campo(fila, "categoria"),
                "tematica_principal": _campo(fila, "tematica_principal"),
                "tematica_secundaria": _campo(fila, "tematica_secundaria"),
                "provincia": provincia,
                "provincia_id": codigo,
                "departamento": _campo(fila, "departamento"),
                "localidad": localidad,
                "latitud": round(coordenadas[0], 6),
                "longitud": round(coordenadas[1], 6),
                "mes_realizacion": _campo(fila, "mes de realizacion"),
                "duracion_dias": _campo(fila, "duracion (dias)"),
                "periodicidad": _campo(fila, "periodicidad"),
                "tipo_entrada": _campo(fila, "tipo_entrada"),
                "modalidad": _campo(fila, "modalidad"),
                "asistentes_aprox": asistentes
                if asistentes is not None
                else _campo(fila, "cantidad aprox de asistentes"),
                "anio_primera_edicion": _campo(fila, "ano_primera_edicion", "año_primera_edicion"),
                "ultimo_anio_realizacion": _campo(fila, "ultimo ano de realizacion", "último ano de realizacion"),
                "fuente": recurso.fuente,
                "referencia": _referencia(recurso),
                "fecha_actualizacion": fecha_actualizacion,
            }
        )
        informe.normalizados += 1
    salida.sort(key=lambda r: (r["provincia_id"], _norm(str(r["localidad"])), r["slug"]))
    return salida, informe


def _escribir_csv(filas: list[dict[str, Any]], columnas: list[str], salida: Path) -> None:
    salida.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columnas, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(filas)
    _escribir_bytes(salida, buffer.getvalue().encode("utf-8"))


def _escribir_bytes(salida: Path, contenido: bytes) -> None:
    salida.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix=".fuentes-", suffix=".tmp", dir=salida.parent)
    try:
        with os.fdopen(fd, "wb") as archivo:
            archivo.write(contenido)
        os.replace(temporal, salida)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


COLUMNAS_LUGARES = [
    "slug",
    "nombre",
    "direccion",
    "ciudad",
    "provincia",
    "provincia_id",
    "departamento",
    "latitud",
    "longitud",
    "capacidad",
    "capacidad_estimada",
    "tipo_sala",
    "tipo_estimado",
    "fuente",
    "referencia",
    "fecha_actualizacion",
    "recurso",
]


def _cliente(transport: httpx.BaseTransport | None) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA}, timeout=120, transport=transport, follow_redirects=True)


def _get_json(cliente: httpx.Client, url: str) -> dict[str, Any]:
    try:
        respuesta = cliente.get(url)
        respuesta.raise_for_status()
        return respuesta.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise FuentesFallidas(f"no se pudo leer {url}: {exc}") from exc


def descargar_recurso(cliente: httpx.Client, url: str) -> bytes:
    try:
        respuesta = cliente.get(url)
        respuesta.raise_for_status()
        return respuesta.content
    except httpx.HTTPError as exc:
        raise FuentesFallidas(f"no se pudo descargar {url}: {exc}") from exc


def main(argv: list[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="extraer-fuentes",
        description="Descarga y normaliza los recursos del SINCA (salas, centros, casas, fiestas).",
    )
    parser.add_argument(
        "--recurso", action="append", choices=sorted(RECURSOS), help="recurso a refrescar (todos si se omite)"
    )
    parser.add_argument("--sin-descargar", action="store_true", help="regenerar desde los crudos ya presentes")
    parser.add_argument("--fecha", type=date.fromisoformat, default=None, help="fecha de consulta (hoy, hora AR)")
    parser.add_argument("--carpeta-cruda", type=Path, default=CARPETA_CRUDA)
    parser.add_argument("--metadatos", type=Path, default=METADATOS)
    parser.add_argument("--salida-lugares", type=Path, default=LUGARES_FUENTES)
    parser.add_argument("--salida-fiestas", type=Path, default=FIESTAS_SINCA)
    args = parser.parse_args(argv)

    fecha_consulta = (args.fecha or datetime.now(ZONA).date()).isoformat()
    claves = args.recurso or list(RECURSOS)
    metadatos: dict[str, Any] = {}
    if args.metadatos.exists():
        metadatos = json.loads(args.metadatos.read_text(encoding="utf-8"))

    if not args.sin_descargar:
        try:
            with _cliente(transport) as cliente:
                paquetes: dict[str, dict[str, Any]] = {}
                for clave in claves:
                    recurso = RECURSOS[clave]
                    if recurso.paquete not in paquetes:
                        datos = _get_json(cliente, f"{BASE_PORTAL}/api/3/action/package_show?id={recurso.paquete}")
                        paquetes[recurso.paquete] = datos["result"]
                    paquete = paquetes[recurso.paquete]
                    fila = next((r for r in paquete.get("resources") or [] if r.get("id") == recurso.recurso_id), None)
                    if fila is None:
                        raise FuentesFallidas(f"el recurso {recurso.recurso_id} no está en {recurso.paquete}")
                    crudo = descargar_recurso(cliente, str(fila["url"]))
                    _escribir_bytes(args.carpeta_cruda / recurso.archivo_crudo, crudo)
                    metadatos.setdefault("recursos", {})[clave] = {
                        "recurso_id": recurso.recurso_id,
                        "paquete": recurso.paquete,
                        "nombre": fila.get("name"),
                        "url_descarga": fila.get("url"),
                        "modificado": fila.get("modified") or fila.get("last_modified"),
                        "tamano_metadato": fila.get("size"),
                        "bytes_descargados": len(crudo),
                        "sha256": hashlib.sha256(crudo).hexdigest(),
                        "fecha_consulta": fecha_consulta,
                    }
                    # Procedencia persistida tras cada descarga: si la corrida se corta, lo
                    # ya bajado queda asentado y las salidas anteriores no se regeneran.
                    metadatos["atribucion"] = ATRIBUCION
                    metadatos["licencias"] = {
                        "espacios-culturales-argentina-sinca": "CC-BY-4.0",
                        "agentes-culturales-argentina": "CC-BY-4.0",
                    }
                    metadatos["fecha_consulta"] = fecha_consulta
                    _escribir_bytes(
                        args.metadatos,
                        json.dumps(metadatos, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8"),
                    )
        except FuentesFallidas as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    crudos: dict[str, bytes] = {}
    for clave, recurso in RECURSOS.items():
        ruta = args.carpeta_cruda / recurso.archivo_crudo
        if ruta.exists():
            crudos[clave] = ruta.read_bytes()
    faltantes = [c for c in claves if c not in crudos]
    if faltantes:
        print(f"error: faltan los crudos de {faltantes}; descargá esos recursos primero", file=sys.stderr)
        return 1

    lugares, informes_lugares = normalizar_lugares({k: crudos[k] for k in CLAVES_LUGARES if k in crudos})
    _escribir_csv(lugares, COLUMNAS_LUGARES, args.salida_lugares)
    mensajes = []
    for informe in informes_lugares.values():
        assert informe.descartes is not None
        mensajes.append(
            f"{informe.clave}: {informe.filas_crudas} filas, {informe.normalizados} normalizados, "
            f"{informe.duplicados} duplicados, descartes {dict(informe.descartes)}"
        )
    print(f"{args.salida_lugares}: {len(lugares)} lugares <- " + "; ".join(mensajes))

    if "fiestas" in crudos:
        fiestas, informe = normalizar_fiestas(
            crudos["fiestas"],
            fecha_actualizacion=str(metadatos.get("recursos", {}).get("fiestas", {}).get("modificado", ""))[:10],
        )
        _escribir_csv(fiestas, COLUMNAS_FIESTAS, args.salida_fiestas)
        assert informe.descartes is not None
        print(
            f"{args.salida_fiestas}: {len(fiestas)} fiestas de {informe.filas_crudas} filas, "
            f"{informe.duplicados} duplicados, descartes {dict(informe.descartes)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
