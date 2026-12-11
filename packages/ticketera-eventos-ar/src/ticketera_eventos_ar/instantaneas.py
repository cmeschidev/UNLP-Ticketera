"""Lectura de las instantáneas en texto (CSV, JSONL y JSON) y resolución de sus referencias.

Formatos (una fila o línea por registro, en UTF-8):

- `generos.csv`: id, categoria, nombre, tipo_catalog
- `lugares.csv`: id, nombre, direccion, ciudad, provincia, latitud, longitud, capacidad,
  capacidad_estimada (0/1), tipo_sala, fuente, referencia
- `artistas.csv`: id, nombre, origen, generos (separados por `;`), fuente, referencia
- `productoras.csv`: id, nombre, perfil
- `personas.jsonl`: nombre, email, ciudad, provincia, generos ({genero: peso}), precio_min, precio_max,
  compras_por_anio, grupo. El id (`p-001`…) sale del orden.
- `eventos.jsonl`: titulo, descripcion, fecha (AAAA-MM-DD), hora (HH:MM), inicio_venta (AAAA-MM-DDTHH:MM,
  hora de Buenos Aires), lugar, productora, genero, artistas (lista de ids) y sectores
  ({nombre, clase, numerado, filas | cupo, precio}). El id (`e-0001`…) sale del orden.
- `metadatos.json`: version, semilla, ventana_desde, ventana_hasta, fecha_precios.
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, time
from pathlib import Path

from ticketera_eventos_ar.calidad import ErrorCalidad
from ticketera_eventos_ar.modelo import (
    ASIENTOS_POR_FILA,
    ZONA,
    Artista,
    Dataset,
    Evento,
    Genero,
    Lugar,
    Metadatos,
    Persona,
    Productora,
    Sector,
)


class InstantaneaInvalida(Exception):
    """Un archivo falta o tiene un formato que no se puede leer."""


def _csv(carpeta: Path, nombre: str) -> list[dict[str, str]]:
    ruta = carpeta / nombre
    if not ruta.is_file():
        raise InstantaneaInvalida(f"falta la instantánea {ruta}")
    with ruta.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _jsonl(carpeta: Path, nombre: str) -> list[dict]:
    ruta = carpeta / nombre
    if not ruta.is_file():
        raise InstantaneaInvalida(f"falta la instantánea {ruta}")
    filas = []
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        if linea.strip():
            try:
                filas.append(json.loads(linea))
            except json.JSONDecodeError as exc:
                raise InstantaneaInvalida(f"{ruta}:{n}: JSON inválido ({exc.msg})") from exc
    return filas


def leer(carpeta: Path) -> tuple[Dataset, list[ErrorCalidad]]:
    """Lee las instantáneas y resuelve las referencias.

    Devuelve el dataset con los registros que se pudieron resolver y los errores de referencia: un
    evento con un lugar, productora, género o artista inexistente no entra al dataset.
    """
    try:
        m = json.loads((carpeta / "metadatos.json").read_text(encoding="utf-8"))
        metadatos = Metadatos(
            version=str(m["version"]),
            semilla=int(m["semilla"]),
            ventana_desde=date.fromisoformat(m["ventana_desde"]),
            ventana_hasta=date.fromisoformat(m["ventana_hasta"]),
            fecha_precios=date.fromisoformat(m["fecha_precios"]),
        )
        generos = [
            Genero(id=f["id"], categoria=f["categoria"], nombre=f["nombre"], tipo_catalog=f["tipo_catalog"])
            for f in _csv(carpeta, "generos.csv")
        ]
        lugares = [
            Lugar(
                id=f["id"],
                nombre=f["nombre"],
                direccion=f["direccion"],
                ciudad=f["ciudad"],
                provincia=f["provincia"],
                latitud=float(f["latitud"]),
                longitud=float(f["longitud"]),
                capacidad=int(f["capacidad"]),
                capacidad_estimada=f["capacidad_estimada"].strip() == "1",
                tipo_sala=f["tipo_sala"],
                fuente=f["fuente"],
                referencia=f["referencia"],
            )
            for f in _csv(carpeta, "lugares.csv")
        ]
        artistas = [
            Artista(
                id=f["id"],
                nombre=f["nombre"],
                origen=f["origen"],
                generos=tuple(g.strip() for g in f["generos"].split(";") if g.strip()),
                fuente=f["fuente"],
                referencia=f["referencia"],
            )
            for f in _csv(carpeta, "artistas.csv")
        ]
        productoras = [
            Productora(id=f["id"], nombre=f["nombre"], perfil=f["perfil"], fuente="sintetico")
            for f in _csv(carpeta, "productoras.csv")
        ]
        personas = [
            Persona(
                id=f"p-{n:03d}",
                nombre=f["nombre"],
                email=f["email"],
                ciudad=f["ciudad"],
                provincia=f["provincia"],
                generos=tuple((g, float(p)) for g, p in f["generos"].items()),
                precio_min=int(f["precio_min"]),
                precio_max=int(f["precio_max"]),
                compras_por_anio=int(f["compras_por_anio"]),
                grupo=int(f["grupo"]),
            )
            for n, f in enumerate(_jsonl(carpeta, "personas.jsonl"), start=1)
        ]
        crudos = _jsonl(carpeta, "eventos.jsonl")
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise InstantaneaInvalida(f"formato inválido en {carpeta}: {exc!r}") from exc
    except OSError as exc:
        raise InstantaneaInvalida(str(exc)) from exc

    por_id = {
        "lugar": {x.id: x for x in lugares},
        "productora": {x.id: x for x in productoras},
        "genero": {x.id: x for x in generos},
        "artista": {x.id: x for x in artistas},
    }
    eventos: list[Evento] = []
    errores: list[ErrorCalidad] = []
    for n, f in enumerate(crudos, start=1):
        eid = f"e-{n:04d}"
        faltan = [
            f"{tipo} inexistente: {valor}"
            for tipo, valor in (
                ("lugar", f.get("lugar")),
                ("productora", f.get("productora")),
                ("genero", f.get("genero")),
            )
            if valor not in por_id[tipo]
        ] + [f"artista inexistente: {a}" for a in f.get("artistas", []) if a not in por_id["artista"]]
        if faltan:
            errores += [ErrorCalidad(f"evento {eid}", "referencias", d) for d in faltan]
            continue
        try:
            eventos.append(_evento(eid, f, por_id))
        except (KeyError, ValueError, TypeError) as exc:
            raise InstantaneaInvalida(f"eventos.jsonl:{n}: formato inválido ({exc!r})") from exc

    ds = Dataset(
        metadatos=metadatos,
        generos=tuple(generos),
        lugares=tuple(lugares),
        artistas=tuple(artistas),
        productoras=tuple(productoras),
        eventos=tuple(eventos),
        personas=tuple(personas),
    )
    return ds, errores


def _evento(eid: str, f: dict, por_id: dict) -> Evento:
    sectores = []
    for s in f["sectores"]:
        numerado = bool(s["numerado"])
        sectores.append(
            Sector(
                nombre=s["nombre"],
                clase=s["clase"],
                es_numerado=numerado,
                precio=int(s["precio"]),
                filas=int(s["filas"]) if numerado else None,
                asientos_por_fila=int(s.get("asientos_por_fila", ASIENTOS_POR_FILA)) if numerado else None,
                cupo=None if numerado else int(s["cupo"]),
            )
        )
    return Evento(
        id=eid,
        titulo=f["titulo"],
        descripcion=f["descripcion"],
        fecha=date.fromisoformat(f["fecha"]),
        hora=time.fromisoformat(f["hora"]),
        inicio_venta=datetime.fromisoformat(f["inicio_venta"]).replace(tzinfo=ZONA),
        lugar=por_id["lugar"][f["lugar"]],
        productora=por_id["productora"][f["productora"]],
        genero=por_id["genero"][f["genero"]],
        artistas=tuple(por_id["artista"][a] for a in f["artistas"]),
        sectores=tuple(sectores),
        fuente="sintetico",
    )
