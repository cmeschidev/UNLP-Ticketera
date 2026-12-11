"""Modelo del dataset: esquema SQLite, dataclasses inmutables de lectura y límites de catalog.

Los límites copian los de catalog (`catalog.domain.evento` y `catalog.domain.sector`) para que todo
evento del dataset se pueda cargar por su API sin rechazos. Si catalog los cambia, se cambian acá.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

VERSION_ESQUEMA = 1
ZONA = ZoneInfo("America/Argentina/Buenos_Aires")

# Límites de catalog.
NOMBRE_MAX = 200
LUGAR_MAX = 200
DIRECCION_MAX = 200
DESCRIPCION_MAX = 1000
NOMBRE_SECTOR_MAX = 100
CAPACIDAD_NUMERADO_MAX = 10_000
CAPACIDAD_GENERAL_MAX = 100_000
# Restricción transitoria de catalog y sales (2026-12-08): los numerados tienen filas de 10.
ASIENTOS_POR_FILA = 10

PRECIO_MULTIPLO = 500
TIPOS_CATALOG = ("concierto", "jazz", "teatro", "electronica", "folk", "danza")
TIPOS_SALA = ("estadio", "club", "teatro", "auditorio", "boliche", "aire_libre")
FUENTES = ("real", "sintetico")

# Clase comercial del sector: ordena los precios dentro de un evento (VIP ≥ platea ≥ general).
CLASES_SECTOR = {"general": 0, "preferencial": 1, "platea": 1, "vip": 2}

ESQUEMA = """
CREATE TABLE metadatos (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE genero (
    id TEXT PRIMARY KEY,
    categoria TEXT NOT NULL,
    nombre TEXT NOT NULL,
    tipo_catalog TEXT NOT NULL
);
CREATE TABLE lugar (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    direccion TEXT NOT NULL,
    ciudad TEXT NOT NULL,
    provincia TEXT NOT NULL,
    latitud REAL NOT NULL,
    longitud REAL NOT NULL,
    capacidad INTEGER NOT NULL,
    capacidad_estimada INTEGER NOT NULL,
    tipo_sala TEXT NOT NULL,
    fuente TEXT NOT NULL,
    referencia TEXT NOT NULL
);
CREATE TABLE artista (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    origen TEXT NOT NULL,
    fuente TEXT NOT NULL,
    referencia TEXT NOT NULL
);
CREATE TABLE artista_genero (
    artista_id TEXT NOT NULL REFERENCES artista(id),
    genero_id TEXT NOT NULL REFERENCES genero(id),
    orden INTEGER NOT NULL,
    PRIMARY KEY (artista_id, genero_id)
);
CREATE TABLE productora (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    perfil TEXT NOT NULL,
    fuente TEXT NOT NULL
);
CREATE TABLE evento (
    id TEXT PRIMARY KEY,
    titulo TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    fecha TEXT NOT NULL,
    hora TEXT NOT NULL,
    inicio_venta TEXT NOT NULL,
    lugar_id TEXT NOT NULL REFERENCES lugar(id),
    productora_id TEXT NOT NULL REFERENCES productora(id),
    genero_id TEXT NOT NULL REFERENCES genero(id),
    fuente TEXT NOT NULL
);
CREATE TABLE evento_artista (
    evento_id TEXT NOT NULL REFERENCES evento(id),
    artista_id TEXT NOT NULL REFERENCES artista(id),
    orden INTEGER NOT NULL,
    PRIMARY KEY (evento_id, artista_id)
);
CREATE TABLE sector (
    evento_id TEXT NOT NULL REFERENCES evento(id),
    orden INTEGER NOT NULL,
    nombre TEXT NOT NULL,
    clase TEXT NOT NULL,
    es_numerado INTEGER NOT NULL,
    filas INTEGER,
    asientos_por_fila INTEGER,
    cupo INTEGER,
    precio INTEGER NOT NULL,
    PRIMARY KEY (evento_id, orden)
);
CREATE TABLE persona (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    email TEXT NOT NULL,
    ciudad TEXT NOT NULL,
    provincia TEXT NOT NULL,
    precio_min INTEGER NOT NULL,
    precio_max INTEGER NOT NULL,
    compras_por_anio INTEGER NOT NULL,
    grupo INTEGER NOT NULL
);
CREATE TABLE persona_genero (
    persona_id TEXT NOT NULL REFERENCES persona(id),
    genero_id TEXT NOT NULL REFERENCES genero(id),
    peso REAL NOT NULL,
    PRIMARY KEY (persona_id, genero_id)
);
"""


def crear_esquema(conexion: sqlite3.Connection) -> None:
    """Crea las tablas con pragmas fijos, para que el archivo sea reproducible."""
    conexion.execute("PRAGMA page_size = 4096")
    conexion.execute("PRAGMA journal_mode = DELETE")
    conexion.executescript(ESQUEMA)
    conexion.execute(f"PRAGMA user_version = {VERSION_ESQUEMA}")


@dataclass(frozen=True)
class Genero:
    id: str  # "<categoria>/<nombre>", por ejemplo "musica/cuarteto"
    categoria: str
    nombre: str
    tipo_catalog: str


@dataclass(frozen=True)
class Lugar:
    id: str
    nombre: str
    direccion: str
    ciudad: str
    provincia: str
    latitud: float
    longitud: float
    capacidad: int
    capacidad_estimada: bool
    tipo_sala: str
    fuente: str
    referencia: str


@dataclass(frozen=True)
class Artista:
    id: str
    nombre: str
    origen: str
    generos: tuple[str, ...]
    fuente: str
    referencia: str


@dataclass(frozen=True)
class Productora:
    id: str  # slug
    nombre: str
    perfil: str
    fuente: str


@dataclass(frozen=True)
class Sector:
    nombre: str
    clase: str
    es_numerado: bool
    precio: int
    filas: int | None = None
    asientos_por_fila: int | None = None
    cupo: int | None = None

    @property
    def capacidad(self) -> int:
        if self.es_numerado:
            return (self.filas or 0) * (self.asientos_por_fila or 0)
        return self.cupo or 0


@dataclass(frozen=True)
class Evento:
    id: str
    titulo: str
    descripcion: str
    fecha: date
    hora: time
    inicio_venta: datetime
    lugar: Lugar
    productora: Productora
    genero: Genero
    artistas: tuple[Artista, ...]
    sectores: tuple[Sector, ...]
    fuente: str

    @property
    def inicio(self) -> datetime:
        return datetime.combine(self.fecha, self.hora, tzinfo=ZONA)


@dataclass(frozen=True)
class Persona:
    id: str
    nombre: str
    email: str
    ciudad: str
    provincia: str
    generos: tuple[tuple[str, float], ...]  # (genero_id, peso)
    precio_min: int
    precio_max: int
    compras_por_anio: int
    grupo: int


@dataclass(frozen=True)
class Metadatos:
    version: str
    semilla: int
    ventana_desde: date
    ventana_hasta: date
    fecha_precios: date
    version_esquema: int = VERSION_ESQUEMA


@dataclass(frozen=True)
class Dataset:
    """El dataset completo en memoria, tal como se ensambla o se lee."""

    metadatos: Metadatos
    generos: tuple[Genero, ...]
    lugares: tuple[Lugar, ...]
    artistas: tuple[Artista, ...]
    productoras: tuple[Productora, ...]
    eventos: tuple[Evento, ...]
    personas: tuple[Persona, ...]
