"""API de lectura del dataset: abre el SQLite en solo lectura y devuelve las dataclasses del modelo.

    from ticketera_eventos_ar.lectura import abrir

    with abrir() as lector:
        folk = lector.eventos(tipo="folk", provincia="Córdoba")

Por defecto abre el SQLite versionado del paquete. La conexión usa `mode=ro`: no crea el archivo si no
existe, rechaza las escrituras y admite varios procesos leyendo a la vez.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time
from pathlib import Path

from ticketera_eventos_ar.ensamblado import SQLITE
from ticketera_eventos_ar.modelo import (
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


class Lector:
    """Consultas sobre una conexión de solo lectura. Usar con `with` o cerrar con `cerrar()`."""

    def __init__(self, ruta: Path | str = SQLITE):
        self.ruta = Path(ruta)
        if not self.ruta.is_file():
            raise FileNotFoundError(f"no existe el dataset {self.ruta}")
        uri = self.ruta.resolve().as_uri() + "?mode=ro"
        self.conexion = sqlite3.connect(uri, uri=True)

    def __enter__(self) -> Lector:
        return self

    def __exit__(self, *exc) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        self.conexion.close()

    def _filas(self, sql: str, parametros: tuple = ()) -> list[tuple]:
        return self.conexion.execute(sql, parametros).fetchall()

    # Catálogos simples

    def metadatos(self) -> Metadatos:
        m = dict(self._filas("SELECT clave, valor FROM metadatos"))
        return Metadatos(
            version=m["version"],
            semilla=int(m["semilla"]),
            ventana_desde=date.fromisoformat(m["ventana_desde"]),
            ventana_hasta=date.fromisoformat(m["ventana_hasta"]),
            fecha_precios=date.fromisoformat(m["fecha_precios"]),
            version_esquema=int(m["version_esquema"]),
        )

    def generos(self) -> list[Genero]:
        return [Genero(*f) for f in self._filas("SELECT id, categoria, nombre, tipo_catalog FROM genero ORDER BY id")]

    def correspondencia(self) -> dict[str, str]:
        """Género → tipo de evento de catalog."""
        return dict(self._filas("SELECT id, tipo_catalog FROM genero ORDER BY id"))

    def lugares(self) -> list[Lugar]:
        return [
            Lugar(*f[:8], bool(f[8]), *f[9:])
            for f in self._filas(
                "SELECT id, nombre, direccion, ciudad, provincia, latitud, longitud, capacidad,"
                " capacidad_estimada, tipo_sala, fuente, referencia FROM lugar ORDER BY id"
            )
        ]

    def artistas(self) -> list[Artista]:
        generos: dict[str, list[str]] = {}
        for artista_id, genero_id in self._filas(
            "SELECT artista_id, genero_id FROM artista_genero ORDER BY artista_id, orden"
        ):
            generos.setdefault(artista_id, []).append(genero_id)
        return [
            Artista(id=i, nombre=n, origen=o, generos=tuple(generos.get(i, ())), fuente=f, referencia=r)
            for i, n, o, f, r in self._filas("SELECT id, nombre, origen, fuente, referencia FROM artista ORDER BY id")
        ]

    def productoras(self) -> list[Productora]:
        return [Productora(*f) for f in self._filas("SELECT id, nombre, perfil, fuente FROM productora ORDER BY id")]

    def personas(self) -> list[Persona]:
        generos: dict[str, list[tuple[str, float]]] = {}
        for persona_id, genero_id, peso in self._filas(
            "SELECT persona_id, genero_id, peso FROM persona_genero ORDER BY persona_id, genero_id"
        ):
            generos.setdefault(persona_id, []).append((genero_id, peso))
        return [
            Persona(
                id=f[0],
                nombre=f[1],
                email=f[2],
                ciudad=f[3],
                provincia=f[4],
                generos=tuple(generos.get(f[0], ())),
                precio_min=f[5],
                precio_max=f[6],
                compras_por_anio=f[7],
                grupo=f[8],
            )
            for f in self._filas(
                "SELECT id, nombre, email, ciudad, provincia, precio_min, precio_max, compras_por_anio, grupo"
                " FROM persona ORDER BY id"
            )
        ]

    # Eventos

    def eventos(
        self,
        *,
        tipo: str | None = None,
        genero: str | None = None,
        provincia: str | None = None,
        ciudad: str | None = None,
        productora: str | None = None,
    ) -> list[Evento]:
        """Eventos con sus artistas y sectores. Los filtros se combinan con AND."""
        condiciones, parametros = [], []
        for columna, valor in (
            ("g.tipo_catalog", tipo),
            ("e.genero_id", genero),
            ("l.provincia", provincia),
            ("l.ciudad", ciudad),
            ("e.productora_id", productora),
        ):
            if valor is not None:
                condiciones.append(f"{columna} = ?")
                parametros.append(valor)
        donde = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
        filas = self._filas(
            "SELECT e.id, e.titulo, e.descripcion, e.fecha, e.hora, e.inicio_venta, e.lugar_id, e.productora_id,"
            " e.genero_id, e.fuente FROM evento e JOIN genero g ON g.id = e.genero_id"
            f" JOIN lugar l ON l.id = e.lugar_id {donde} ORDER BY e.id",
            tuple(parametros),
        )
        if not filas:
            return []
        lugares = {x.id: x for x in self.lugares()}
        productoras = {x.id: x for x in self.productoras()}
        generos = {x.id: x for x in self.generos()}
        artistas = {x.id: x for x in self.artistas()}
        por_evento: dict[str, list[Artista]] = {}
        for evento_id, artista_id in self._filas(
            "SELECT evento_id, artista_id FROM evento_artista ORDER BY evento_id, orden"
        ):
            por_evento.setdefault(evento_id, []).append(artistas[artista_id])
        sectores: dict[str, list[Sector]] = {}
        for evento_id, *s in self._filas(
            "SELECT evento_id, nombre, clase, es_numerado, precio, filas, asientos_por_fila, cupo"
            " FROM sector ORDER BY evento_id, orden"
        ):
            nombre, clase, numerado, precio, filas_, asientos, cupo = s
            sectores.setdefault(evento_id, []).append(
                Sector(nombre, clase, bool(numerado), precio, filas=filas_, asientos_por_fila=asientos, cupo=cupo)
            )
        return [
            Evento(
                id=i,
                titulo=titulo,
                descripcion=descripcion,
                fecha=date.fromisoformat(fecha),
                hora=time.fromisoformat(hora),
                inicio_venta=datetime.fromisoformat(venta).astimezone(ZONA),
                lugar=lugares[lugar],
                productora=productoras[prod],
                genero=generos[gen],
                artistas=tuple(por_evento.get(i, ())),
                sectores=tuple(sectores.get(i, ())),
                fuente=fuente,
            )
            for i, titulo, descripcion, fecha, hora, venta, lugar, prod, gen, fuente in filas
        ]

    def dataset(self) -> Dataset:
        """Todo el dataset en memoria."""
        return Dataset(
            metadatos=self.metadatos(),
            generos=tuple(self.generos()),
            lugares=tuple(self.lugares()),
            artistas=tuple(self.artistas()),
            productoras=tuple(self.productoras()),
            eventos=tuple(self.eventos()),
            personas=tuple(self.personas()),
        )


def abrir(ruta: Path | str = SQLITE) -> Lector:
    """Abre el dataset en solo lectura; por defecto, el SQLite versionado del paquete."""
    return Lector(ruta)
