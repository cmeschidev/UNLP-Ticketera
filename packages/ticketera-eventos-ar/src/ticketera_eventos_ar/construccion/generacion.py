"""Generador reproducible del dataset ampliado (objetivo inicial 1.500 eventos, hasta 5.000).

Combina dos fuentes sin que ninguna domine mecánicamente:

- **Fiestas del SINCA** (`semillas-fiestas.csv`): eventos comunitarios/culturales con su
  localidad, mes habitual real o generado-semilla, género temático y cero artistas salvo
  flag en contrario. El lugar se reutiliza del SINCA cuando hay uno en la misma localidad;
  esa asociación es **sintética por proximidad** (la fiesta no nombra un recinto) y así queda
  asentada en el reporte. Sin lugar en la localidad se crea uno sintético, con capacidad
  estimada por `capacidad_sintetica()` y referencia a la semilla.
- **Pares de Ticketek** (`pares.csv`): solo pares cuyo artista está resuelto (Wikidata/fase 1)
  y cuyo lugar está resuelto sin ambigüedad (SINCA por variantes o Wikidata). Son referencias
  históricas artista–lugar: el evento generado es una edición futura sintética de ese vínculo.

El muestreo es estratificado por provincia (pesos de raíz cuadrada) y por fuente (cuota
70/30 flexible según disponibilidad real, con redistribución asentada en el reporte), con
orden por hash de la semilla: misma entrada y semilla dan el mismo dataset. Si la cantidad
pedida supera los pools, se generan ediciones adicionales de las mismas semillas (otra fecha
sembrada), nunca eventos repetidos idénticos. La salida vive en `datos/generado/`
(instantáneas + SQLite + reporte) y no pisa la fase 1; el ensamblado y el cargador existentes
lo consumen tal cual.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import random
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from importlib.resources import files
from pathlib import Path
from typing import Any

from ticketera_eventos_ar.calidad import validar
from ticketera_eventos_ar.construccion.fiestas import asignar_mes, capacidad_sintetica
from ticketera_eventos_ar.construccion.fuentes_nacionales import LUGARES_FUENTES, PROVINCIA_POR_CODIGO
from ticketera_eventos_ar.construccion.lugares import IndiceSinca
from ticketera_eventos_ar.construccion.pares import INSTANTANEA_PARES
from ticketera_eventos_ar.ensamblado import ensamblar
from ticketera_eventos_ar.instantaneas import leer

DATOS = Path(str(files("ticketera_eventos_ar") / "datos"))
BASE = DATOS / "instantaneas"
SALIDA_GENERADA = DATOS / "generado"
ETAPAS = INSTANTANEA_PARES.parent
SEMILLAS_FIESTAS = ETAPAS / "semillas-fiestas.csv"
WIKI_LUGARES = ETAPAS / "lugares.csv"
WIKI_ARTISTAS = ETAPAS / "artistas.csv"

SEMILLA_DEFECTO = 20261211
CANTIDAD_MAXIMA = 5000


def _norm(texto: str) -> str:
    sin_marcas = "".join(c for c in unicodedata.normalize("NFD", str(texto).lower()) if unicodedata.category(c) != "Mn")
    return " ".join(sin_marcas.split())


def _slug(texto: str) -> str:
    return "-".join(_norm(texto).split()).strip("-")


def _hash(clave: str) -> int:
    return int.from_bytes(hashlib.sha256(clave.encode()).digest()[:8], "big")


def _rng(semilla: int, *partes: object) -> random.Random:
    return random.Random(_hash(":".join(str(p) for p in (semilla, *partes))))


def _leer_csv(ruta: Path) -> list[dict[str, str]]:
    with ruta.open(encoding="utf-8", newline="") as archivo:
        return list(csv.DictReader(archivo))


# ---------------------------------------------------------------------------
# Pools
# ---------------------------------------------------------------------------

_PROVINCIA_ID_POR_NOMBRE = {_norm(nombre): codigo for codigo, nombre in PROVINCIA_POR_CODIGO.items()}


def _provincia_id_de(nombre: str) -> str:
    return _PROVINCIA_ID_POR_NOMBRE.get(_norm(nombre), "")


def _lugar_desde_sinca(fila: Mapping[str, Any]) -> dict[str, Any]:
    capacidad_cruda = str(fila.get("capacidad") or "").strip()
    capacidad = int(float(capacidad_cruda)) if capacidad_cruda else None
    tipo = str(fila.get("tipo_sala") or "auditorio")
    if capacidad is None:
        capacidad, _regla = capacidad_sintetica(None, tipo)
        estimada = 1
    else:
        estimada = int(fila.get("capacidad_estimada") or 0)
    direccion = str(fila.get("direccion") or "").strip() or f"S/N, {fila.get('ciudad', '')}"
    return {
        "id": str(fila.get("slug") or _slug(str(fila.get("nombre") or "lugar"))),
        "nombre": str(fila.get("nombre") or ""),
        "direccion": direccion[:200],
        "ciudad": str(fila.get("ciudad") or ""),
        "provincia": str(fila.get("provincia") or ""),
        "provincia_id": str(fila.get("provincia_id") or _provincia_id_de(str(fila.get("provincia") or ""))),
        "latitud": float(fila.get("latitud") or 0),
        "longitud": float(fila.get("longitud") or 0),
        "capacidad": capacidad,
        "capacidad_estimada": estimada,
        "tipo_sala": tipo,
        "fuente": "real",
        "referencia": str(fila.get("referencia") or ""),
    }


def _lugar_desde_wikidata(fila: Mapping[str, Any]) -> dict[str, Any]:
    capacidad_cruda = str(fila.get("capacidad") or "").strip()
    return {
        "id": str(fila.get("slug") or _slug(str(fila.get("nombre") or "lugar"))),
        "nombre": str(fila.get("nombre") or ""),
        "direccion": f"S/N, {fila.get('ciudad', '')}",
        "ciudad": str(fila.get("ciudad") or ""),
        "provincia": str(fila.get("provincia") or ""),
        "provincia_id": _provincia_id_de(str(fila.get("provincia") or "")),
        "latitud": float(fila.get("latitud") or 0),
        "longitud": float(fila.get("longitud") or 0),
        "capacidad": int(float(capacidad_cruda)) if capacidad_cruda else 1_000,
        "capacidad_estimada": int(fila.get("capacidad_estimada") or 0),
        "tipo_sala": str(fila.get("tipo_sala") or "auditorio"),
        "fuente": "real",
        "referencia": str(fila.get("referencia") or ""),
    }


def resolver_lugar_par(
    slug: str,
    *,
    indice_sinca: IndiceSinca,
    wiki_lugares: Mapping[str, Mapping[str, Any]],
    curados: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], str] | None:
    if slug in curados:
        return dict(curados[slug]), "curado"
    coincidencias = indice_sinca.buscar(slug)
    recintos = {
        (str(f.get("provincia_id")), round(float(f.get("latitud") or 0), 3), round(float(f.get("longitud") or 0), 3))
        for f in coincidencias
    }
    if len(recintos) == 1:
        return _lugar_desde_sinca(coincidencias[0]), "sinca"
    fila_wiki = wiki_lugares.get(slug)
    if fila_wiki is not None and fila_wiki.get("estado") == "resuelto":
        return _lugar_desde_wikidata(fila_wiki), "wikidata"
    return None


# ---------------------------------------------------------------------------
# Fechas, sectores y precios
# ---------------------------------------------------------------------------

_PREF_HORA = {
    "musica": (20, 21, 21),
    "teatro": (20, 21),
    "danza": (19, 20),
    "fiesta": (18, 19, 20, 21),
    "cultura": (17, 18, 19, 20),
}


def _hora_para(genero: str, rng: random.Random) -> str:
    opciones = _PREF_HORA.get(genero.split("/")[0], (19, 20, 21))
    return f"{rng.choice(opciones):02d}:00"


def _dias_candidatos(anio: int, mes: int, categoria: str) -> list[date]:
    import calendar

    dias = calendar.monthrange(anio, mes)[1]
    preferidos = [4, 5, 6] if categoria == "Carnaval" or mes == 2 else [3, 4, 5, 6]  # viernes a domingo
    candidatos = [date(anio, mes, d) for d in range(1, dias + 1) if date(anio, mes, d).weekday() in preferidos]
    if mes == 1:
        candidatos = [d for d in candidatos if d.day >= 8] or candidatos
    return candidatos


def _fecha_en_mes(anio: int, mes: int, rng: random.Random, categoria: str) -> date:
    return rng.choice(_dias_candidatos(anio, mes, categoria))


def _elegir_fecha(
    anio: int, mes: int, categoria: str, rng: random.Random, titulo: str, usadas: set[tuple[str, str]]
) -> date:
    """Día dentro del mes elegido (nunca fuera de la ventana), sin repetir título+fecha."""
    candidatos = _dias_candidatos(anio, mes, categoria)
    rng.shuffle(candidatos)
    for candidata in candidatos:
        if (titulo, candidata.isoformat()) not in usadas:
            return candidata
    return candidatos[0]


def _inicio_venta(fecha: date, rng: random.Random) -> datetime:
    from ticketera_eventos_ar.modelo import ZONA

    venta = fecha - timedelta(days=rng.randint(14, 45))
    if venta < date(fecha.year, 1, 1):
        venta = max(date(fecha.year, 1, 1), fecha - timedelta(days=7))
    return datetime.combine(venta, time(10, 0), tzinfo=ZONA)


PLANTILLAS_SECTORES: dict[str, list[tuple[str, str, bool, float]]] = {
    "teatro": [("Platea", "platea", True, 0.55), ("Pullman", "preferencial", True, 0.45)],
    "auditorio": [("Platea", "platea", True, 0.60), ("Palcos", "vip", True, 0.40)],
    "estadio": [("Campo", "general", False, 0.60), ("Platea", "platea", True, 0.40)],
    "club": [("General", "general", False, 0.70), ("VIP", "vip", False, 0.30)],
    "boliche": [("General", "general", False, 0.75), ("VIP", "vip", False, 0.25)],
    "aire_libre": [("General", "general", False, 0.70), ("Preferencial", "preferencial", False, 0.30)],
}
_BANDAS_PRECIO = {
    "general": (6_000, 10_000),
    "preferencial": (11_000, 16_000),
    "platea": (17_000, 24_000),
    "vip": (25_000, 36_000),
}
_MULT_GENERO = {"musica": 1.15, "teatro": 1.0, "danza": 1.0, "fiesta": 0.85, "cultura": 0.85}


def _precio(clase: str, genero: str, rng: random.Random) -> int:
    minimo, maximo = _BANDAS_PRECIO[clase]
    mult = _MULT_GENERO.get(genero.split("/")[0], 1.0)
    valor = rng.uniform(minimo, maximo) * mult
    return max(500, round(valor / 500) * 500)


def plantilla_sectores(
    tipo_sala: str, capacidad: int, genero: str, rng: random.Random, tope_numerados: int
) -> list[dict[str, Any]]:
    """Sectores por tipo de sala, escalados a la capacidad, con tope de asientos numerados."""
    definiciones = PLANTILLAS_SECTORES[tipo_sala]
    sectores: list[dict[str, Any]] = []
    for nombre, clase, numerado, fraccion in definiciones:
        cupo = int(capacidad * fraccion)
        if numerado:
            filas = cupo // 10
            if filas < 1:
                continue
            sectores.append(
                {
                    "nombre": nombre,
                    "clase": clase,
                    "numerado": True,
                    "filas": filas,
                    "precio": _precio(clase, genero, rng),
                }
            )
        else:
            if cupo < 1:
                cupo = max(1, capacidad - sum(s.get("cupo", 0) + s.get("filas", 0) * 10 for s in sectores))
            sectores.append(
                {
                    "nombre": nombre,
                    "clase": clase,
                    "numerado": False,
                    "cupo": cupo,
                    "precio": _precio(clase, genero, rng),
                }
            )
    if not sectores:
        sectores.append(
            {
                "nombre": "General",
                "clase": "general",
                "numerado": False,
                "cupo": capacidad,
                "precio": _precio("general", genero, rng),
            }
        )

    total_numerados = sum(s["filas"] * 10 for s in sectores if s["numerado"])
    if total_numerados > tope_numerados:
        factor = tope_numerados / total_numerados
        for sector in sectores:
            if sector["numerado"]:
                sector["filas"] = max(1, int(sector["filas"] * factor))
    # Los numerados recortados por filas nunca superan la capacidad del lugar (calidad).
    return sectores


def descripcion_fiesta(semilla: Mapping[str, Any], rng: random.Random) -> str:
    plantillas = [
        "{nombre} en {localidad}, {provincia}: {categoria} de carácter {tematica}, habitual en {mes}.",
        "Celebración tradicional {nombre} en {localidad} ({provincia}), durante {mes}.",
        "{nombre}: {categoria} que convoca a {localidad} y la región cada {mes}.",
    ]
    return rng.choice(plantillas).format(
        nombre=str(semilla.get("nombre") or ""),
        localidad=str(semilla.get("localidad") or ""),
        provincia=str(semilla.get("provincia") or ""),
        categoria=str(semilla.get("categoria") or "").lower(),
        tematica=str(semilla.get("tematica_principal") or "").lower(),
        mes=str(semilla.get("mes_habitual") or "temporada").lower(),
    )[:1000]


def descripcion_par(artista: Mapping[str, Any], lugar: Mapping[str, Any], rng: random.Random) -> str:
    plantillas = [
        "{artista} en {lugar}, {ciudad}: una noche para encontrarse con sus canciones en vivo.",
        "El escenario de {lugar} recibe a {artista} en {ciudad}.",
        "{artista} llega a {lugar} ({ciudad}) con un show para recorrer su repertorio.",
    ]
    return rng.choice(plantillas).format(
        artista=str(artista.get("nombre") or ""),
        lugar=str(lugar.get("nombre") or ""),
        ciudad=str(lugar.get("ciudad") or ""),
    )[:1000]


# ---------------------------------------------------------------------------
# Muestreo estratificado reproducible
# ---------------------------------------------------------------------------


def _orden_hash(semilla: int, fuente: str, slug: str, edicion: int = 1) -> int:
    return _hash(f"{semilla}:{fuente}:{slug}:{edicion}")


def _cuotas_por_provincia(conteos: Counter[str], cantidad: int) -> dict[str, int]:
    """Reparto por provincia con pesos de raíz cuadrada y resto mayor."""
    total = sum(math.sqrt(n) for n in conteos.values())
    if total == 0 or cantidad == 0:
        return {prov: 0 for prov in conteos}
    cuotas = {prov: cantidad * math.sqrt(n) / total for prov, n in conteos.items()}
    asignado = {prov: min(int(cuotas[prov]), conteos[prov]) for prov in conteos}
    faltan = cantidad - sum(asignado.values())
    orden = sorted(conteos, key=lambda p: (-(cuotas[p] - int(cuotas[p])), p))
    indice = 0
    while faltan > 0 and any(asignado[p] < conteos[p] for p in conteos):
        prov = orden[indice % len(orden)]
        if asignado[prov] < conteos[prov]:
            asignado[prov] += 1
            faltan -= 1
        indice += 1
    return asignado


def _elegir_estrato(
    pool: list[dict[str, Any]], cantidad: int, semilla: int, fuente: str, edicion: int = 1
) -> list[dict[str, Any]]:
    """Selección estratificada por provincia; no repite semillas dentro de una edición."""
    if cantidad <= 0:
        return []
    if cantidad >= len(pool):
        return sorted(pool, key=lambda x: _orden_hash(semilla, fuente, str(x["_clave"]), edicion))
    por_provincia: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in pool:
        por_provincia[str(item["_provincia_id"])].append(item)
    cuotas = _cuotas_por_provincia(Counter({p: len(v) for p, v in por_provincia.items()}), cantidad)
    elegidos: list[dict[str, Any]] = []
    for provincia, items in por_provincia.items():
        ordenados = sorted(items, key=lambda x: _orden_hash(semilla, fuente, str(x["_clave"]), edicion))
        elegidos.extend(ordenados[: cuotas.get(provincia, 0)])
    if len(elegidos) < cantidad:  # cupos recortados por disponibilidad: completar por hash global
        restantes = [x for x in pool if x not in elegidos]
        restantes.sort(key=lambda x: _orden_hash(semilla, fuente, str(x["_clave"]), edicion))
        elegidos.extend(restantes[: cantidad - len(elegidos)])
    return elegidos


# ---------------------------------------------------------------------------
# Productoras y personas expandidas (deterministas)
# ---------------------------------------------------------------------------

_REGIONES = ["sur", "norte", "pampa", "litoral", "cuyo", "patagonia", "centro", "nea", "noa", "oeste"]
_RUBROS = ["rock", "folklore", "teatro", "fiestas populares", "electrónica"]
_PRIMEROS = ["Martín", "Lucía", "Tomás", "Valentina", "Santiago", "Camila", "Joaquín", "Martina", "Benjamín", "Sofía"]
_APELLIDOS = ["González", "Rodríguez", "Gómez", "Fernández", "López", "Díaz", "Martínez", "Pérez", "Sánchez", "Romero"]


def productoras_ampliadas(base: list[dict[str, str]], semilla: int) -> list[dict[str, str]]:
    salida = list(base)
    vistos = {p["id"] for p in salida}
    rng = random.Random(semilla)
    n = 0
    while len(salida) < 40:
        region = _REGIONES[n % len(_REGIONES)]
        rubro = _RUBROS[(n // len(_REGIONES)) % len(_RUBROS)]
        slug = _slug(f"prod-{region}-{rubro}-{n // (len(_REGIONES) * len(_RUBROS)) + 1}")
        n += 1
        if slug in vistos:
            continue
        vistos.add(slug)
        salida.append(
            {
                "id": slug,
                "nombre": f"Producciones {region.title()} {rubro.title()}",
                "perfil": f"{rubro} en la región {region}, con foco en {region}",
            }
        )
        _ = rng  # la elección de productora por evento usa su propio RNG con semilla
    return salida


def personas_ampliadas(
    base: list[dict[str, Any]], generos: list[str], provincias: list[tuple[str, str]], semilla: int
) -> list[dict[str, Any]]:
    salida = list(base)
    rng = random.Random(_hash(f"{semilla}:personas"))
    indice = len(salida)
    while len(salida) < 300:
        indice += 1
        generos_elegidos = rng.sample(generos, k=rng.randint(2, 3))
        ciudad_prov = rng.choice(provincias)
        minimo = rng.randrange(5_000, 20_001, 500)
        salida.append(
            {
                "nombre": f"{rng.choice(_PRIMEROS)} {rng.choice(_APELLIDOS)}",
                "email": f"persona.{indice:03d}@ejemplo.test",
                "ciudad": ciudad_prov[0],
                "provincia": ciudad_prov[1],
                "generos": {g: round(rng.uniform(0.3, 1.0), 1) for g in generos_elegidos},
                "precio_min": minimo,
                "precio_max": minimo + rng.randrange(5_000, 30_001, 500),
                "compras_por_anio": rng.randint(1, 12),
                "grupo": rng.randint(1, 6),
            }
        )
    return salida


def elegir_productora(productoras: list[dict[str, str]], genero: str, provincia: str, rng: random.Random) -> str:
    claves = [genero.split("/")[0], genero.split("/")[1]]
    candidatas = [
        p for p in productoras if any(c in _norm(p["perfil"]) for c in claves) or _norm(provincia) in _norm(p["perfil"])
    ]
    return str(rng.choice(candidatas or productoras)["id"])


# ---------------------------------------------------------------------------
# Construcción de eventos
# ---------------------------------------------------------------------------


def _distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _tipo_sala_fiesta(semilla: Mapping[str, Any]) -> str:
    """Tipo del lugar sintético por naturaleza del evento (nunca un recinto real inventado)."""
    if _norm(str(semilla.get("tematica_principal"))) == "artistica":
        return "auditorio"
    return "aire_libre"


def _evento_base(
    *,
    titulo: str,
    descripcion: str,
    fecha: date,
    hora: str,
    venta: Any,
    lugar_id: str,
    productora_id: str,
    genero: str,
    artistas: list[str],
    sectores: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "titulo": titulo[:200],
        "descripcion": descripcion,
        "fecha": fecha.isoformat(),
        "hora": hora,
        "inicio_venta": venta.strftime("%Y-%m-%dT%H:%M"),
        "lugar": lugar_id,
        "productora": productora_id,
        "genero": genero,
        "artistas": artistas,
        "sectores": sectores,
    }


def generar(
    *,
    cantidad: int = 1500,
    semilla: int = SEMILLA_DEFECTO,
    tope_numerados: int = 1500,
    cuota_fiestas: float = 0.7,
    carpeta_base: Path = BASE,
    ruta_pares: Path = INSTANTANEA_PARES,
    ruta_semillas: Path = SEMILLAS_FIESTAS,
    ruta_lugares_sinca: Path = LUGARES_FUENTES,
    ruta_wiki_lugares: Path = WIKI_LUGARES,
    ruta_wiki_artistas: Path = WIKI_ARTISTAS,
) -> dict[str, Any]:
    """Genera el dataset ampliado en memoria y devuelve filas + reporte (no escribe nada).

    Devuelve {"lugares": [...], "artistas": [...], "productoras": [...], "personas": [...],
    "eventos": [...], "reporte": {...}} listos para volcar como instantáneas.
    """
    metadatos_base = json.loads((carpeta_base / "metadatos.json").read_text(encoding="utf-8"))
    anio = date.fromisoformat(metadatos_base["ventana_desde"]).year

    generos_base = _leer_csv(carpeta_base / "generos.csv")
    lugares_curados = {r["id"]: r for r in _leer_csv(carpeta_base / "lugares.csv")}
    artistas_curados = {r["id"]: r for r in _leer_csv(carpeta_base / "artistas.csv")}
    productoras_base = _leer_csv(carpeta_base / "productoras.csv")
    personas_base = [
        json.loads(linea)
        for linea in (carpeta_base / "personas.jsonl").read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]
    eventos_curados = [
        json.loads(linea)
        for linea in (carpeta_base / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]

    indice_sinca = IndiceSinca.desde_archivo(ruta_lugares_sinca)
    lugares_sinca = _leer_csv(ruta_lugares_sinca)
    wiki_lugares = {r["slug"]: r for r in _leer_csv(ruta_wiki_lugares)}
    wiki_artistas = {r["slug"]: r for r in _leer_csv(ruta_wiki_artistas) if r.get("estado") == "resuelto"}
    artistas_resueltos: dict[str, dict[str, Any]] = {}
    for slug, fila in artistas_curados.items():
        artistas_resueltos[slug] = {
            "id": slug,
            "nombre": fila["nombre"],
            "origen": fila.get("origen", ""),
            "generos": [g.strip() for g in str(fila.get("generos", "")).split(";") if g.strip()],
            "fuente": "real",
            "referencia": fila.get("referencia", ""),
        }
    for slug, fila in wiki_artistas.items():
        if slug not in artistas_resueltos:
            artistas_resueltos[slug] = {
                "id": slug,
                "nombre": fila["nombre"],
                "origen": fila.get("origen", ""),
                "generos": [g for g in str(fila.get("generos", "")).split(";") if g],
                "fuente": "real",
                "referencia": fila.get("referencia", ""),
            }
    curados_lugares_rows = {
        slug: {
            "slug": slug,
            "nombre": f["nombre"],
            "direccion": f["direccion"],
            "ciudad": f["ciudad"],
            "provincia": f["provincia"],
            "provincia_id": _provincia_id_de(f["provincia"]),
            "latitud": f["latitud"],
            "longitud": f["longitud"],
            "capacidad": f["capacidad"],
            "capacidad_estimada": f["capacidad_estimada"],
            "tipo_sala": f["tipo_sala"],
            "fuente": f["fuente"],
            "referencia": f["referencia"],
            "recurso": "curado",
        }
        for slug, f in lugares_curados.items()
    }

    pares = _leer_csv(ruta_pares)
    pool_pares: list[dict[str, Any]] = []
    for par in pares:
        artista = artistas_resueltos.get(par["artista"])
        if not artista or not artista["generos"]:
            continue
        resuelto = resolver_lugar_par(
            par["lugar"], indice_sinca=indice_sinca, wiki_lugares=wiki_lugares, curados=curados_lugares_rows
        )
        if resuelto is None:
            continue
        fila_lugar, origen_lugar = resuelto
        pool_pares.append(
            {
                "_clave": f"{par['artista']}@{{par_lugar}}".format(par_lugar=par["lugar"]),
                "_provincia_id": fila_lugar.get("provincia_id")
                or _provincia_id_de(str(fila_lugar.get("provincia") or "")),
                "_artista": artista,
                "_lugar_fila": fila_lugar,
                "_origen_lugar": origen_lugar,
                "_par": par,
            }
        )

    semillas = [r for r in _leer_csv(ruta_semillas) if r.get("utilizable") == "1"]
    pool_fiestas = [{**s, "_clave": s["slug"], "_provincia_id": s["provincia_id"]} for s in semillas]

    cantidad_nueva = max(0, cantidad - len(eventos_curados))
    cuota_pares_pedida = round(cantidad_nueva * (1 - cuota_fiestas))
    eventos_fiesta, eventos_par = _muestrear_con_ediciones(
        pool_fiestas, pool_pares, cantidad_nueva, cuota_pares_pedida, semilla
    )

    productoras = productoras_ampliadas(productoras_base, semilla)
    lugares_por_id: dict[str, dict[str, Any]] = {}
    for slug, fila in curados_lugares_rows.items():
        lugares_por_id[slug] = _fila_lugar_instantanea(fila, slug)
    artistas_usados: dict[str, dict[str, Any]] = dict(artistas_curados)
    sinca_por_localidad: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for fila in lugares_sinca:
        sinca_por_localidad[(_norm(fila.get("ciudad", "")), str(fila.get("provincia_id")))].append(fila)

    sinteticos_por_localidad: dict[tuple[str, str], dict[str, Any]] = {}
    nuevos: list[dict[str, Any]] = []
    trazabilidad: list[dict[str, Any]] = []
    fechas_titulos: set[tuple[str, str]] = {(str(e["titulo"]), str(e["fecha"])) for e in eventos_curados}

    def registrar_lugar(fila_lugar: dict[str, Any]) -> str:
        lid = str(fila_lugar["id"])
        if lid in lugares_por_id and lugares_por_id[lid] != fila_lugar:
            sufijo = 2
            while f"{lid}-{sufijo}" in lugares_por_id:
                sufijo += 1
            lid = f"{lid}-{sufijo}"
            fila_lugar = {**fila_lugar, "id": lid}
        lugares_por_id[lid] = fila_lugar
        return lid

    for item, edicion in eventos_fiesta:
        sem = item
        rng = _rng(semilla, "fiesta", sem["slug"], edicion)
        lugar_fila, origen_asociacion, regla_cap = _lugar_para_fiesta(
            sem, sinca_por_localidad, sinteticos_por_localidad, rng
        )
        genero = str(sem["genero_asignado"])
        fecha = _elegir_fecha(
            anio, int(sem["mes_numero"]), str(sem["categoria"]), rng, str(sem["nombre"])[:200], fechas_titulos
        )
        fechas_titulos.add((str(sem["nombre"])[:200], fecha.isoformat()))
        evento = _evento_base(
            titulo=str(sem["nombre"]),
            descripcion=descripcion_fiesta(sem, rng),
            fecha=fecha,
            hora=_hora_para(genero, rng),
            venta=_inicio_venta(fecha, rng),
            lugar_id=registrar_lugar(lugar_fila),
            productora_id=elegir_productora(productoras, genero, str(sem["provincia"]), rng),
            genero=genero,
            artistas=[],
            sectores=plantilla_sectores(
                str(lugar_fila["tipo_sala"]), int(lugar_fila["capacidad"]), genero, rng, tope_numerados
            ),
        )
        nuevos.append(evento)
        trazabilidad.append(
            {
                "titulo": evento["titulo"],
                "fecha": evento["fecha"],
                "fuente_evento": "sinca-fiesta",
                "semilla": sem["slug"],
                "referencia_semilla": sem.get("referencia", ""),
                "lugar_id": evento["lugar"],
                "lugar_origen": origen_asociacion,
                "capacidad_regla": regla_cap,
                "genero": genero,
                "mapeo": sem.get("mapeo", ""),
                "mes_fuente": sem.get("mes_fuente", ""),
                "edicion": edicion,
            }
        )

    for item, edicion in eventos_par:
        artista = item["_artista"]
        lugar_fila = item["_lugar_fila"]
        rng = _rng(semilla, "par", item["_clave"], edicion)
        genero = str(rng.choice(artista["generos"]))
        mes = asignar_mes(item["_clave"], "Fiesta y/o festival", semilla)
        titulo = f"{artista['nombre']} en {lugar_fila['nombre']}"[:200]
        fecha = _elegir_fecha(anio, mes, genero.split("/")[0], rng, titulo, fechas_titulos)
        fechas_titulos.add((titulo, fecha.isoformat()))
        if artista["id"] not in artistas_usados:
            artistas_usados[str(artista["id"])] = {
                "id": str(artista["id"]),
                "nombre": str(artista["nombre"]),
                "origen": str(artista.get("origen", "")),
                "generos": ";".join(artista["generos"]),
                "fuente": "real",
                "referencia": str(artista.get("referencia", "")),
            }
        evento = _evento_base(
            titulo=titulo,
            descripcion=descripcion_par(artista, lugar_fila, rng),
            fecha=fecha,
            hora=_hora_para(genero, rng),
            venta=_inicio_venta(fecha, rng),
            lugar_id=registrar_lugar(
                _fila_lugar_instantanea(lugar_fila, str(lugar_fila.get("id") or lugar_fila.get("slug") or "lugar"))
            ),
            productora_id=elegir_productora(productoras, genero, str(lugar_fila.get("provincia") or ""), rng),
            genero=genero,
            artistas=[str(artista["id"])],
            sectores=plantilla_sectores(
                str(lugar_fila["tipo_sala"]), int(lugar_fila["capacidad"]), genero, rng, tope_numerados
            ),
        )
        nuevos.append(evento)
        trazabilidad.append(
            {
                "titulo": evento["titulo"],
                "fecha": evento["fecha"],
                "fuente_evento": "ticketek-par",
                "semilla": item["_clave"],
                "referencia_semilla": str(item["_par"].get("url_origen", "")),
                "lugar_id": evento["lugar"],
                "lugar_origen": item["_origen_lugar"],
                "capacidad_regla": str(lugar_fila.get("capacidad_fuente", "")),
                "genero": genero,
                "mapeo": "par-artista-lugar",
                "mes_fuente": "generado-semilla",
                "edicion": edicion,
            }
        )

    nuevos.sort(key=lambda e: (e["fecha"], e["titulo"]))
    trazabilidad.sort(key=lambda t: (t["fecha"], t["titulo"]))
    eventos_todos = list(eventos_curados) + nuevos

    provincias_personas = sorted({(str(lu["ciudad"]), str(lu["provincia"])) for lu in lugares_por_id.values()})
    personas = personas_ampliadas(personas_base, [g["id"] for g in generos_base], provincias_personas, semilla)

    volumen = _volumen(eventos_todos)
    reporte = {
        "cantidad_pedida": cantidad,
        "cantidad_nueva_generada": len(nuevos),
        "curados_incluidos": len(eventos_curados),
        "cuota_pares_pedida": cuota_pares_pedida,
        "pares_generados": sum(1 for t in trazabilidad if t["fuente_evento"] == "ticketek-par"),
        "fiestas_generadas": sum(1 for t in trazabilidad if t["fuente_evento"] == "sinca-fiesta"),
        "ediciones": dict(Counter(str(t["edicion"]) for t in trazabilidad)),
        "pool_pares_elegible": len(pool_pares),
        "pool_fiestas": len(pool_fiestas),
        "volumen": volumen,
        "por_provincia": dict(
            sorted(
                Counter(
                    str(next((lu["provincia"] for lu in lugares_por_id.values() if lu["id"] == e["lugar"]), ""))
                    for e in nuevos
                ).items()
            )
        ),
        "por_genero": dict(sorted(Counter(str(e["genero"]) for e in nuevos).items())),
        "lugares_por_origen": dict(Counter(t["lugar_origen"] for t in trazabilidad)),
        "tope_numerados": tope_numerados,
        "semilla": semilla,
    }
    return {
        "lugares": [lugares_por_id[k] for k in sorted(lugares_por_id)],
        "artistas": [artistas_usados[k] for k in sorted(artistas_usados)],
        "productoras": productoras,
        "personas": personas,
        "eventos": eventos_todos,
        "trazabilidad": trazabilidad,
        "reporte": reporte,
        "metadatos_base": metadatos_base,
    }


def _fila_lugar_instantanea(fila: Mapping[str, Any], slug: str) -> dict[str, Any]:
    """Fila de lugar en formato de instantáneas (sin columnas de etapa)."""
    capacidad = fila.get("capacidad")
    return {
        "id": slug,
        "nombre": str(fila.get("nombre") or ""),
        "direccion": str(fila.get("direccion") or f"S/N, {fila.get('ciudad', '')}")[:200],
        "ciudad": str(fila.get("ciudad") or ""),
        "provincia": str(fila.get("provincia") or ""),
        "latitud": float(fila.get("latitud") or 0),
        "longitud": float(fila.get("longitud") or 0),
        "capacidad": int(float(capacidad)) if str(capacidad or "").strip() else 1000,
        "capacidad_estimada": str(fila.get("capacidad_estimada") or "0"),
        "tipo_sala": str(fila.get("tipo_sala") or "auditorio"),
        "fuente": str(fila.get("fuente") or "real"),
        "referencia": str(fila.get("referencia") or ""),
    }


def _volumen(eventos: list[dict[str, Any]]) -> dict[str, int]:
    sectores = 0
    asientos = 0
    cupos = 0
    for evento in eventos:
        for sector in evento.get("sectores", []):
            sectores += 1
            if sector.get("numerado"):
                asientos += int(sector.get("filas") or 0) * 10
            else:
                cupos += int(sector.get("cupo") or 0)
    return {"sectores": sectores, "asientos_numerados": asientos, "cupos_generales": cupos}


def _muestrear_con_ediciones(
    pool_fiestas: list[dict[str, Any]],
    pool_pares: list[dict[str, Any]],
    cantidad_nueva: int,
    cuota_pares_pedida: int,
    semilla: int,
) -> tuple[list[tuple[dict[str, Any], int]], list[tuple[dict[str, Any], int]]]:
    """Reparto 70/30 flexible: si un pool no alcanza, el faltante pasa al otro (con ediciones)."""

    def tomar(pool: list[dict[str, Any]], n: int, fuente: str) -> list[tuple[dict[str, Any], int]]:
        elegidos: list[tuple[dict[str, Any], int]] = []
        edicion = 1
        while len(elegidos) < n and pool:
            lote = _elegir_estrato(
                pool, min(n - len(elegidos), len(pool) * (1 if edicion == 1 else 1)), semilla, fuente, edicion
            )
            # En ediciones >1 se re-muestrea todo el pool con otra semilla de orden.
            usados = {id(x[0]) for x in elegidos}
            for item in lote:
                if id(item) in usados:
                    continue
                elegidos.append((item, edicion))
                usados.add(id(item))
                if len(elegidos) >= n:
                    break
            edicion += 1
            if edicion > 20:
                break
        return elegidos

    pendientes_pares = min(cuota_pares_pedida, cantidad_nueva)
    pares_elegidos = tomar(pool_pares, pendientes_pares, "pares") if pool_pares else []
    fiestas_objetivo = cantidad_nueva - len(pares_elegidos)
    fiestas_elegidos = tomar(pool_fiestas, fiestas_objetivo, "fiestas") if pool_fiestas else []
    faltan = cantidad_nueva - len(pares_elegidos) - len(fiestas_elegidos)
    if faltan > 0 and pool_pares:
        pares_elegidos += tomar(pool_pares, len(pares_elegidos) + faltan, "pares")[len(pares_elegidos) :]
    return fiestas_elegidos, pares_elegidos


def _lugar_para_fiesta(
    semilla: Mapping[str, Any],
    sinca_por_localidad: dict[tuple[str, str], list[dict[str, str]]],
    sinteticos: dict[tuple[str, str], dict[str, Any]],
    rng: random.Random,
) -> tuple[dict[str, Any], str, str]:
    """Lugar para una fiesta: SINCA en la misma localidad (asociación sintética) o sintético nuevo."""
    clave_localidad = (_norm(str(semilla.get("localidad") or "")), str(semilla.get("provincia_id") or ""))
    candidatas = sinca_por_localidad.get(clave_localidad, [])
    if candidatas:
        fila = min(
            candidatas,
            key=lambda f: _distancia_km(
                float(semilla.get("latitud") or 0),
                float(semilla.get("longitud") or 0),
                float(f.get("latitud") or 0),
                float(f.get("longitud") or 0),
            ),
        )
        lugar = _fila_lugar_instantanea(
            {
                **fila,
                "slug": fila.get("slug"),
                "capacidad_estimada": fila.get("capacidad_estimada", "0"),
                "fuente": "real",
            },
            str(fila.get("slug") or _slug(str(fila.get("nombre") or "lugar"))),
        )
        if not str(fila.get("capacidad") or "").strip():
            capacidad, regla = capacidad_sintetica(None, str(lugar["tipo_sala"]))
            lugar["capacidad"] = capacidad
            lugar["capacidad_estimada"] = "1"
            return lugar, "sinca-misma-localidad-asociacion-sintetica", regla
        return lugar, "sinca-misma-localidad-asociacion-sintetica", "capacidad-sinca"

    if clave_localidad in sinteticos:
        return sinteticos[clave_localidad], "sintetico-reutilizado-localidad", "capacidad-sintetica-previa"
    tipo = _tipo_sala_fiesta(semilla)
    asistentes_crudo = str(semilla.get("asistentes_aprox_historico") or "").strip()
    asistentes = int(float(asistentes_crudo.replace(".", "").replace(",", "."))) if asistentes_crudo.isdigit() else None
    if asistentes is None:
        try:
            asistentes = int(float(asistentes_crudo.replace(".", ""))) if asistentes_crudo else None
        except ValueError:
            asistentes = None
    capacidad, regla = capacidad_sintetica(asistentes, tipo)
    lugar = {
        "id": f"predio-{_slug(str(semilla.get('localidad') or 'localidad'))}-{semilla.get('provincia_id', '')}",
        "nombre": f"Predio {semilla.get('localidad', '')}"[:200],
        "direccion": f"S/N, {semilla.get('localidad', '')}"[:200],
        "ciudad": str(semilla.get("localidad") or ""),
        "provincia": str(semilla.get("provincia") or ""),
        "latitud": float(semilla.get("latitud") or 0),
        "longitud": float(semilla.get("longitud") or 0),
        "capacidad": capacidad,
        "capacidad_estimada": "1",
        "tipo_sala": tipo,
        "fuente": "sintetico",
        "referencia": str(semilla.get("referencia") or ""),
    }
    sinteticos[clave_localidad] = lugar
    return lugar, "sintetico-nuevo", regla


def _tipo_sala_fiesta(semilla: Mapping[str, Any]) -> str:
    if (
        _norm(str(semilla.get("tematica_principal") or "")) == "artistica"
        or str(semilla.get("genero_asignado") or "") == "cultura/artistica"
    ):
        return "auditorio"
    return "aire_libre"


def escribir_salida(resultado: Mapping[str, Any], carpeta: Path, *, semilla: int) -> dict[str, Any]:
    """Vuelca instantáneas + SQLite + reporte en `carpeta`; valida antes de ensamblar."""
    instantaneas = carpeta / "instantaneas"
    instantaneas.mkdir(parents=True, exist_ok=True)

    def escribir_csv(nombre: str, filas: list[dict[str, Any]], columnas: list[str]) -> None:
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=columnas, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(filas)
        _escribir_bytes(instantaneas / nombre, buffer.getvalue().encode("utf-8"))

    def _escribir_bytes(salida: Path, contenido: bytes) -> None:
        fd, temporal = tempfile.mkstemp(prefix=".generado-", suffix=".tmp", dir=salida.parent)
        try:
            with os.fdopen(fd, "wb") as archivo:
                archivo.write(contenido)
            os.replace(temporal, salida)
        finally:
            if os.path.exists(temporal):
                os.unlink(temporal)

    escribir_csv(
        "generos.csv",
        _leer_csv(BASE / "generos.csv"),
        ["id", "categoria", "nombre", "tipo_catalog"],
    )
    escribir_csv(
        "lugares.csv",
        resultado["lugares"],  # type: ignore[arg-type]
        [
            "id",
            "nombre",
            "direccion",
            "ciudad",
            "provincia",
            "latitud",
            "longitud",
            "capacidad",
            "capacidad_estimada",
            "tipo_sala",
            "fuente",
            "referencia",
        ],
    )
    escribir_csv(
        "artistas.csv",
        resultado["artistas"],  # type: ignore[arg-type]
        ["id", "nombre", "origen", "generos", "fuente", "referencia"],
    )
    escribir_csv(
        "productoras.csv",
        resultado["productoras"],  # type: ignore[arg-type]
        ["id", "nombre", "perfil"],
    )
    personas_txt = "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in resultado["personas"])  # type: ignore[attr-defined]
    _escribir_bytes(instantaneas / "personas.jsonl", personas_txt.encode("utf-8"))
    eventos_txt = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in resultado["eventos"])  # type: ignore[attr-defined]
    _escribir_bytes(instantaneas / "eventos.jsonl", eventos_txt.encode("utf-8"))
    metadatos = dict(resultado["metadatos_base"])  # type: ignore[arg-type]
    metadatos["version"] = "2.0.0"
    metadatos["semilla"] = semilla
    _escribir_bytes(
        instantaneas / "metadatos.json", json.dumps(metadatos, ensure_ascii=False, indent=1).encode("utf-8")
    )

    ds, errores_ref = leer(instantaneas)
    errores = errores_ref + validar(ds)
    if errores:
        raise ValueError(f"el dataset generado no pasa la calidad: {[str(e) for e in errores[:5]]}")
    ensamblar(instantaneas, carpeta / "eventos-ar.sqlite")
    _escribir_bytes(
        carpeta / "reporte-generacion.json",
        json.dumps(
            {"reporte": resultado["reporte"], "trazabilidad": resultado["trazabilidad"]},
            ensure_ascii=False,
            indent=1,
        ).encode("utf-8"),
    )
    return resultado["reporte"]  # type: ignore[return-value]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="generar-eventos",
        description="Genera el dataset ampliado (fiestas SINCA + pares Ticketek resueltos) con semilla fija.",
    )
    parser.add_argument("--cantidad", type=int, default=1500, help="eventos totales del dataset generado (100-5000)")
    parser.add_argument("--semilla", type=int, default=SEMILLA_DEFECTO)
    parser.add_argument("--tope-numerados", type=int, default=1500)
    parser.add_argument("--cuota-fiestas", type=float, default=0.7)
    parser.add_argument("--salida", type=Path, default=SALIDA_GENERADA)
    args = parser.parse_args(argv)
    if not 100 <= args.cantidad <= CANTIDAD_MAXIMA:
        print(f"error: --cantidad debe estar entre 100 y {CANTIDAD_MAXIMA}", file=sys.stderr)
        return 2
    resultado = generar(
        cantidad=args.cantidad,
        semilla=args.semilla,
        tope_numerados=args.tope_numerados,
        cuota_fiestas=args.cuota_fiestas,
    )
    try:
        reporte = escribir_salida(resultado, args.salida, semilla=args.semilla)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"{args.salida}: {reporte['cantidad_nueva_generada']} eventos nuevos "
        f"(fiestas {reporte['fiestas_generadas']}, pares {reporte['pares_generados']}), "
        f"volumen: {reporte['volumen']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
