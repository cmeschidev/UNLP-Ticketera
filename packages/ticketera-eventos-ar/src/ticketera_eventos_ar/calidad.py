"""Reglas de calidad del dataset (spec `platform/event-dataset`).

Cada regla devuelve todos los errores que encuentra, con el registro y la regla, para que el
ensamblado los informe juntos y los tests puedan verificar el SQLite versionado con las mismas
funciones.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ticketera_eventos_ar.modelo import (
    ASIENTOS_POR_FILA,
    CAPACIDAD_GENERAL_MAX,
    CAPACIDAD_NUMERADO_MAX,
    CLASES_SECTOR,
    DESCRIPCION_MAX,
    DIRECCION_MAX,
    LUGAR_MAX,
    NOMBRE_MAX,
    NOMBRE_SECTOR_MAX,
    PRECIO_MULTIPLO,
    TIPOS_CATALOG,
    TIPOS_SALA,
    Dataset,
    Evento,
)

# Rectángulo que contiene a la Argentina continental: detecta coordenadas invertidas o de otro país.
LATITUD = (-56.0, -21.0)
LONGITUD = (-74.0, -53.0)
DOMINIOS_DE_PRUEBA = (".test", ".example", ".invalid", "@example.com", "@example.org", "@example.net")


@dataclass(frozen=True)
class ErrorCalidad:
    registro: str  # por ejemplo "evento e-0003" o "lugar teatro-gran-rex"
    regla: str  # "sectores", "precios", "fechas", "textos", "referencias", "fuente", ...
    detalle: str

    def __str__(self) -> str:
        return f"{self.registro}: [{self.regla}] {self.detalle}"


def _e(registro: str, regla: str, detalle: str) -> ErrorCalidad:
    return ErrorCalidad(registro, regla, detalle)


def validar_ids_unicos(ds: Dataset) -> list[ErrorCalidad]:
    errores = []
    for nombre, items in (
        ("genero", ds.generos),
        ("lugar", ds.lugares),
        ("artista", ds.artistas),
        ("productora", ds.productoras),
        ("evento", ds.eventos),
        ("persona", ds.personas),
    ):
        for i, n in Counter(x.id for x in items).items():
            if n > 1:
                errores.append(_e(f"{nombre} {i}", "ids", f"el id aparece {n} veces"))
    return errores


def validar_generos(ds: Dataset) -> list[ErrorCalidad]:
    errores = []
    for g in ds.generos:
        if g.tipo_catalog not in TIPOS_CATALOG:
            errores.append(_e(f"genero {g.id}", "correspondencia", f"tipo de catalog inválido: {g.tipo_catalog!r}"))
        if g.id != f"{g.categoria}/{g.nombre}":
            errores.append(_e(f"genero {g.id}", "correspondencia", "el id debe ser <categoria>/<nombre>"))
    return errores


def validar_lugares(ds: Dataset) -> list[ErrorCalidad]:
    errores = []
    for lu in ds.lugares:
        r = f"lugar {lu.id}"
        if lu.capacidad <= 0:
            errores.append(_e(r, "lugares", "la capacidad debe ser mayor que cero"))
        if lu.tipo_sala not in TIPOS_SALA:
            errores.append(_e(r, "lugares", f"tipo de sala inválido: {lu.tipo_sala!r}"))
        if not (LATITUD[0] <= lu.latitud <= LATITUD[1] and LONGITUD[0] <= lu.longitud <= LONGITUD[1]):
            errores.append(_e(r, "lugares", "las coordenadas no caen en la Argentina"))
        if not lu.ciudad.strip() or not lu.provincia.strip():
            errores.append(_e(r, "lugares", "faltan la ciudad o la provincia"))
        if not 1 <= len(lu.nombre.strip()) <= LUGAR_MAX:
            errores.append(_e(r, "textos", f"el nombre debe tener entre 1 y {LUGAR_MAX} caracteres"))
        if not 1 <= len(lu.direccion.strip()) <= DIRECCION_MAX:
            errores.append(_e(r, "textos", f"la dirección debe tener entre 1 y {DIRECCION_MAX} caracteres"))
    return errores


def validar_fuentes(ds: Dataset) -> list[ErrorCalidad]:
    """Lugares y artistas son reales y citan su referencia; productoras y eventos son sintéticos.

    Un lugar sintético (p. ej. el predio de una fiesta sin recinto identificado) también vale si
    cita su semilla de origen y su capacidad está marcada como estimada: lo que no se permite es
    disfrazar de real lo que no se verificó, ni estimar sin decirlo.
    """
    errores = []
    for lugar in ds.lugares:
        registro = f"lugar {lugar.id}"
        if lugar.fuente == "real":
            if not lugar.referencia.strip():
                errores.append(_e(registro, "fuente", "un registro real necesita su referencia"))
        elif lugar.fuente == "sintetico":
            if not lugar.referencia.strip():
                errores.append(_e(registro, "fuente", "un lugar sintético necesita la referencia de su semilla"))
            if not lugar.capacidad_estimada:
                errores.append(_e(registro, "fuente", "un lugar sintético debe marcar su capacidad como estimada"))
        else:
            errores.append(_e(registro, "fuente", f"debe ser real o sintético, no {lugar.fuente!r}"))
    for registro, fuente, referencia in [(f"artista {x.id}", x.fuente, x.referencia) for x in ds.artistas]:
        if fuente != "real":
            errores.append(_e(registro, "fuente", f"debe ser real, no {fuente!r}"))
        elif not referencia.strip():
            errores.append(_e(registro, "fuente", "un registro real necesita su referencia"))
    for registro, fuente in [(f"productora {x.id}", x.fuente) for x in ds.productoras] + [
        (f"evento {x.id}", x.fuente) for x in ds.eventos
    ]:
        if fuente != "sintetico":
            errores.append(_e(registro, "fuente", f"debe ser sintético, no {fuente!r}"))
    return errores


def validar_referencias(ds: Dataset) -> list[ErrorCalidad]:
    """Todo evento referencia lugar, productora, género y artistas del dataset; lo mismo artistas y personas."""
    errores = []
    lugares = {x.id for x in ds.lugares}
    productoras = {x.id for x in ds.productoras}
    generos = {x.id for x in ds.generos}
    artistas = {x.id for x in ds.artistas}
    for ev in ds.eventos:
        r = f"evento {ev.id}"
        if ev.lugar.id not in lugares:
            errores.append(_e(r, "referencias", f"lugar inexistente: {ev.lugar.id}"))
        if ev.productora.id not in productoras:
            errores.append(_e(r, "referencias", f"productora inexistente: {ev.productora.id}"))
        if ev.genero.id not in generos:
            errores.append(_e(r, "referencias", f"género inexistente: {ev.genero.id}"))
        # Cero artistas es válido: las fiestas comunitarias del SINCA no siempre tienen
        # intérpretes asociados, y forzarles uno inventaría un dato (ver design del change).
        errores += [_e(r, "referencias", f"artista inexistente: {a.id}") for a in ev.artistas if a.id not in artistas]
    for a in ds.artistas:
        if not a.generos:
            errores.append(_e(f"artista {a.id}", "referencias", "necesita al menos un género"))
        errores += [
            _e(f"artista {a.id}", "referencias", f"género inexistente: {g}") for g in a.generos if g not in generos
        ]
    for p in ds.personas:
        errores += [
            _e(f"persona {p.id}", "referencias", f"género inexistente: {g}") for g, _ in p.generos if g not in generos
        ]
    return errores


def validar_textos(ds: Dataset) -> list[ErrorCalidad]:
    errores = []
    for ev in ds.eventos:
        r = f"evento {ev.id}"
        if not 1 <= len(ev.titulo.strip()) <= NOMBRE_MAX:
            errores.append(_e(r, "textos", f"el título debe tener entre 1 y {NOMBRE_MAX} caracteres"))
        if not 1 <= len(ev.descripcion.strip()) <= DESCRIPCION_MAX:
            errores.append(
                _e(
                    r,
                    "textos",
                    f"la descripción debe tener entre 1 y {DESCRIPCION_MAX} caracteres ({len(ev.descripcion)})",
                )
            )
        for s in ev.sectores:
            if not 1 <= len(s.nombre.strip()) <= NOMBRE_SECTOR_MAX:
                errores.append(_e(r, "textos", f"el sector {s.nombre!r} supera {NOMBRE_SECTOR_MAX} caracteres"))
    return errores


def validar_sectores(ev: Evento) -> list[ErrorCalidad]:
    r = f"evento {ev.id}"
    errores = []
    if not ev.sectores:
        return [_e(r, "sectores", "necesita al menos un sector")]
    nombres = Counter(s.nombre for s in ev.sectores)
    errores += [_e(r, "sectores", f"sector repetido: {n!r}") for n, c in nombres.items() if c > 1]
    for s in ev.sectores:
        if s.clase not in CLASES_SECTOR:
            errores.append(_e(r, "sectores", f"clase inválida en {s.nombre!r}: {s.clase!r}"))
        if s.es_numerado:
            if s.asientos_por_fila != ASIENTOS_POR_FILA:
                errores.append(_e(r, "sectores", f"{s.nombre!r} debe tener {ASIENTOS_POR_FILA} asientos por fila"))
            if not s.filas or s.filas < 1 or s.cupo is not None:
                errores.append(_e(r, "sectores", f"{s.nombre!r} numerado necesita filas y no lleva cupo"))
            elif s.capacidad > CAPACIDAD_NUMERADO_MAX:
                errores.append(_e(r, "sectores", f"{s.nombre!r} supera {CAPACIDAD_NUMERADO_MAX} asientos"))
        else:
            if not s.cupo or s.cupo < 1 or s.filas is not None or s.asientos_por_fila is not None:
                errores.append(_e(r, "sectores", f"{s.nombre!r} general necesita cupo y no lleva filas"))
            elif s.cupo > CAPACIDAD_GENERAL_MAX:
                errores.append(_e(r, "sectores", f"{s.nombre!r} supera {CAPACIDAD_GENERAL_MAX} de cupo"))
    total = sum(s.capacidad for s in ev.sectores)
    if total > ev.lugar.capacidad:
        errores.append(
            _e(r, "capacidad", f"los sectores suman {total} y el lugar {ev.lugar.id} admite {ev.lugar.capacidad}")
        )
    return errores


def validar_precios(ev: Evento) -> list[ErrorCalidad]:
    r = f"evento {ev.id}"
    errores = [
        _e(r, "precios", f"{s.nombre!r}: el precio debe ser positivo y múltiplo de {PRECIO_MULTIPLO}")
        for s in ev.sectores
        if s.precio <= 0 or s.precio % PRECIO_MULTIPLO
    ]
    for a in ev.sectores:
        for b in ev.sectores:
            ra, rb = CLASES_SECTOR.get(a.clase), CLASES_SECTOR.get(b.clase)
            if ra is not None and rb is not None and ra > rb and a.precio < b.precio:
                errores.append(_e(r, "precios", f"{a.nombre!r} ({a.clase}) no puede costar menos que {b.nombre!r}"))
    return errores


def validar_fechas(ds: Dataset) -> list[ErrorCalidad]:
    m = ds.metadatos
    errores = []
    if m.ventana_desde > m.ventana_hasta:
        errores.append(_e("metadatos", "fechas", "la ventana de referencia está invertida"))
    for ev in ds.eventos:
        r = f"evento {ev.id}"
        if not m.ventana_desde <= ev.fecha <= m.ventana_hasta:
            errores.append(_e(r, "fechas", f"la fecha {ev.fecha} cae fuera de la ventana"))
        if not m.ventana_desde <= ev.inicio_venta.date() <= m.ventana_hasta:
            errores.append(_e(r, "fechas", f"el inicio de venta {ev.inicio_venta.date()} cae fuera de la ventana"))
        if ev.inicio_venta.tzinfo is None:
            errores.append(_e(r, "fechas", "el inicio de venta necesita zona horaria"))
        elif ev.inicio_venta >= ev.inicio:
            errores.append(_e(r, "fechas", "el inicio de venta debe ser anterior al inicio del evento"))
    return errores


def validar_personas(ds: Dataset) -> list[ErrorCalidad]:
    errores = []
    for p in ds.personas:
        r = f"persona {p.id}"
        if not p.generos or any(peso <= 0 for _, peso in p.generos):
            errores.append(_e(r, "personas", "necesita géneros preferidos con peso mayor que cero"))
        if not 0 < p.precio_min <= p.precio_max:
            errores.append(_e(r, "personas", "el rango de precio es inválido"))
        if p.grupo < 1 or p.compras_por_anio < 1:
            errores.append(_e(r, "personas", "el grupo y la frecuencia de compra deben ser al menos 1"))
        if not p.email.lower().endswith(DOMINIOS_DE_PRUEBA):
            errores.append(_e(r, "personas", f"el email debe usar un dominio de prueba: {p.email}"))
    return errores


def validar(ds: Dataset) -> list[ErrorCalidad]:
    """Todas las reglas, en un orden estable."""
    errores = (
        validar_ids_unicos(ds)
        + validar_generos(ds)
        + validar_lugares(ds)
        + validar_fuentes(ds)
        + validar_referencias(ds)
        + validar_textos(ds)
        + validar_fechas(ds)
        + validar_personas(ds)
    )
    for ev in ds.eventos:
        errores += validar_sectores(ev) + validar_precios(ev)
    return errores
