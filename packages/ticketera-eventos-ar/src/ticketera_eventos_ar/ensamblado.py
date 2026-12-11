"""Ensamblado determinista del SQLite a partir de las instantáneas, sin red.

Con las mismas instantáneas el contenido es el mismo y, con la misma versión de SQLite, también los bytes: se inserta en un orden
estable, no se guardan marcas de tiempo ni rutas, se corre `VACUUM` y el archivo se reemplaza de forma
atómica. Si alguna regla de calidad falla, no se escribe nada.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from importlib.resources import files
from pathlib import Path

from ticketera_eventos_ar import calidad
from ticketera_eventos_ar.calidad import ErrorCalidad
from ticketera_eventos_ar.instantaneas import InstantaneaInvalida, leer
from ticketera_eventos_ar.modelo import VERSION_ESQUEMA, Dataset, crear_esquema

DATOS = Path(str(files("ticketera_eventos_ar") / "datos"))
INSTANTANEAS = DATOS / "instantaneas"
SQLITE = DATOS / "eventos-ar.sqlite"


class EnsambladoFallido(Exception):
    def __init__(self, errores: list[ErrorCalidad]):
        self.errores = errores
        super().__init__(f"{len(errores)} errores de calidad")


def preparar(carpeta: Path = INSTANTANEAS) -> Dataset:
    """Lee y valida las instantáneas; devuelve el dataset o lanza `EnsambladoFallido`."""
    ds, errores = leer(carpeta)
    errores += calidad.validar(ds)
    if errores:
        raise EnsambladoFallido(errores)
    return ds


def escribir(ds: Dataset, salida: Path) -> None:
    """Escribe el dataset en `salida` de forma atómica y reproducible."""
    salida.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix=".eventos-ar-", suffix=".sqlite", dir=salida.parent)
    os.close(fd)
    os.unlink(temporal)
    try:
        con = sqlite3.connect(temporal)
        try:
            crear_esquema(con)
            with con:
                _insertar(con, ds)
            con.execute("VACUUM")
        finally:
            con.close()
        os.replace(temporal, salida)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)


def _insertar(con: sqlite3.Connection, ds: Dataset) -> None:
    m = ds.metadatos
    metadatos = {
        "version": m.version,
        "semilla": str(m.semilla),
        "ventana_desde": m.ventana_desde.isoformat(),
        "ventana_hasta": m.ventana_hasta.isoformat(),
        "fecha_precios": m.fecha_precios.isoformat(),
        "version_esquema": str(VERSION_ESQUEMA),
    }
    con.executemany("INSERT INTO metadatos VALUES (?, ?)", sorted(metadatos.items()))
    con.executemany(
        "INSERT INTO genero VALUES (?, ?, ?, ?)",
        [(g.id, g.categoria, g.nombre, g.tipo_catalog) for g in sorted(ds.generos, key=lambda x: x.id)],
    )
    con.executemany(
        "INSERT INTO lugar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                lu.id,
                lu.nombre,
                lu.direccion,
                lu.ciudad,
                lu.provincia,
                lu.latitud,
                lu.longitud,
                lu.capacidad,
                int(lu.capacidad_estimada),
                lu.tipo_sala,
                lu.fuente,
                lu.referencia,
            )
            for lu in sorted(ds.lugares, key=lambda x: x.id)
        ],
    )
    artistas = sorted(ds.artistas, key=lambda x: x.id)
    con.executemany(
        "INSERT INTO artista VALUES (?, ?, ?, ?, ?)",
        [(a.id, a.nombre, a.origen, a.fuente, a.referencia) for a in artistas],
    )
    con.executemany(
        "INSERT INTO artista_genero VALUES (?, ?, ?)",
        [(a.id, g, i) for a in artistas for i, g in enumerate(a.generos)],
    )
    con.executemany(
        "INSERT INTO productora VALUES (?, ?, ?, ?)",
        [(p.id, p.nombre, p.perfil, p.fuente) for p in sorted(ds.productoras, key=lambda x: x.id)],
    )
    eventos = sorted(ds.eventos, key=lambda x: x.id)
    con.executemany(
        "INSERT INTO evento VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                e.id,
                e.titulo,
                e.descripcion,
                e.fecha.isoformat(),
                e.hora.strftime("%H:%M"),
                e.inicio_venta.isoformat(),
                e.lugar.id,
                e.productora.id,
                e.genero.id,
                e.fuente,
            )
            for e in eventos
        ],
    )
    con.executemany(
        "INSERT INTO evento_artista VALUES (?, ?, ?)",
        [(e.id, a.id, i) for e in eventos for i, a in enumerate(e.artistas)],
    )
    con.executemany(
        "INSERT INTO sector VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (e.id, i, s.nombre, s.clase, int(s.es_numerado), s.filas, s.asientos_por_fila, s.cupo, s.precio)
            for e in eventos
            for i, s in enumerate(e.sectores)
        ],
    )
    personas = sorted(ds.personas, key=lambda x: x.id)
    con.executemany(
        "INSERT INTO persona VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (p.id, p.nombre, p.email, p.ciudad, p.provincia, p.precio_min, p.precio_max, p.compras_por_anio, p.grupo)
            for p in personas
        ],
    )
    con.executemany(
        "INSERT INTO persona_genero VALUES (?, ?, ?)",
        [(p.id, g, peso) for p in personas for g, peso in sorted(p.generos)],
    )


def ensamblar(carpeta: Path = INSTANTANEAS, salida: Path = SQLITE) -> Dataset:
    ds = preparar(carpeta)
    escribir(ds, salida)
    return ds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ensamblar-eventos", description="Arma el SQLite del dataset a partir de las instantáneas, sin red."
    )
    parser.add_argument("--instantaneas", type=Path, default=INSTANTANEAS, help="carpeta de las instantáneas")
    parser.add_argument("--salida", type=Path, default=SQLITE, help="archivo SQLite a escribir")
    args = parser.parse_args(argv)
    try:
        ds = ensamblar(args.instantaneas, args.salida)
    except InstantaneaInvalida as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except EnsambladoFallido as exc:
        for e in exc.errores:
            print(f"error: {e}", file=sys.stderr)
        print(f"{len(exc.errores)} errores: no se escribió {args.salida}", file=sys.stderr)
        return 1
    print(f"{args.salida}: {len(ds.eventos)} eventos, {len(ds.lugares)} lugares, {len(ds.artistas)} artistas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
