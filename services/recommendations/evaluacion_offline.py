"""Evaluación offline del motor contra el dataset generado de 1.500 eventos y sus 300 personas.

No toca servicios: arma candidatos desde las instantáneas del paquete `ticketera-eventos-ar`
(eventos + lugares) y perfiles sintéticos desde `personas.jsonl` (gustos por género, ciudad y
provincia), y corre el motor puro de `domain.motor`.

Supuestos de la simulación (declarados para no sobreinterpretar):
- `ahora` = 2027-01-05 y venta abierta para todos (el dataset trae `inicio_venta` en 2027).
- El género se mapea al tipo de catalog con la correspondencia que ya usa el propio dataset
  (`generos.csv` → `tipo_catalog`: `fiesta/*`→`folk`, `cultura/*`→`folk`/`teatro`, etc.),
  igual que hace el adaptador de carga; no hay mapeo a mano en este script.
- Las vistas simuladas tienen timestamp (hace 1 h y hace 20 h) para ejercitar el decaimiento
  temporal de la ventana de 24 h (vida media 12 h).
- Las compras simuladas se eligen con semilla determinista entre los géneros que la persona
  declara con peso ≥ 0,5, prefiriendo su provincia. Es comportamiento derivado de los gustos
  declarados: por eso se mide contra dos líneas base separadas (solo preferencias guardadas vs.
  historial completo) y no como precisión absoluta.
- Los vendidos por evento son pseudoaleatorios con semilla fija (el dataset no trae ventas).

Uso (desde la raíz del repo): `uv run python services/recommendations/evaluacion_offline.py`
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

from recommendations.domain.eventos import CompraHistorial, EventoCandidato
from recommendations.domain.motor import recomendar
from recommendations.domain.preferencias import Preferencia

RAIZ = Path(__file__).resolve().parents[2]
DATOS = (
    RAIZ / "packages" / "ticketera-eventos-ar" / "src" / "ticketera_eventos_ar" / "datos" / "generado" / "instantaneas"
)
AHORA = datetime(2027, 1, 5, 15, 0, tzinfo=UTC)
VENTA_ABIERTA = datetime(2026, 12, 1, tzinfo=UTC)
ART = ZoneInfo("America/Argentina/Buenos_Aires")


def cargar():
    lugares = {}
    with open(DATOS / "lugares.csv", encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            lugares[fila["id"]] = fila
    # Correspondencia género → tipo de catalog del propio dataset (generos.csv: tipo_catalog).
    tipo_por_genero = {}
    with open(DATOS / "generos.csv", encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            tipo_por_genero[fila["id"]] = fila["tipo_catalog"] or None
    eventos: list[EventoCandidato] = []
    genero_por_evento: dict[str, str] = {}
    for linea in (DATOS / "eventos.jsonl").read_text(encoding="utf-8").splitlines():
        e = json.loads(linea)
        lugar = lugares.get(e["lugar"], {})
        fecha = e["fecha"]
        hora = e["hora"]
        inicio = datetime.combine(
            datetime.strptime(fecha, "%Y-%m-%d").date(),
            time.fromisoformat(hora if len(hora) > 5 else hora + ":00"),
            tzinfo=ART,
        ).astimezone(UTC)
        eventos.append(
            EventoCandidato(
                id=e["titulo"],
                nombre=e["titulo"],
                inicio=inicio,
                inicio_venta=VENTA_ABIERTA,
                lugar=e["lugar"],
                ciudad=lugar.get("ciudad"),
                provincia=lugar.get("provincia"),
                tipo=tipo_por_genero.get(e["genero"]),
                owner_id=e.get("productora"),
                precio_desde=None,
                imagen_tile=None,
            )
        )
        genero_por_evento[e["titulo"]] = e["genero"]
    personas = [json.loads(linea) for linea in (DATOS / "personas.jsonl").read_text(encoding="utf-8").splitlines()]
    return eventos, genero_por_evento, personas, tipo_por_genero


def main() -> None:
    eventos, genero_por_evento, personas, tipo_por_genero = cargar()
    rng_vendidos = random.Random(42)
    vendidos = {e.id: rng_vendidos.randint(0, 500) for e in eventos}
    por_provincia: dict[str, list[EventoCandidato]] = {}
    for e in eventos:
        por_provincia.setdefault(e.provincia or "", []).append(e)

    metricas = Counter()
    ejemplos = []
    for persona in personas:
        semilla = int(hashlib.sha256(persona["nombre"].encode()).hexdigest()[:8], 16)
        rng = random.Random(semilla)
        gustos = {g: w for g, w in persona["generos"].items() if w >= 0.5}
        # Compras simuladas: de sus géneros, primero en su provincia.
        pool = [e for e in eventos if genero_por_evento[e.id] in gustos]
        pool.sort(key=lambda e: (e.provincia != persona["provincia"], rng.random()))
        compras = pool[:4]
        historial = [CompraHistorial(e.id, rng.randint(1, 3), AHORA) for e in compras]
        # Vistas con timestamp: una reciente (1 h) y una vieja (20 h, decaimiento ≈ 0,31).
        vistos = (
            [(pool[4], AHORA - timedelta(hours=1)), (pool[5], AHORA - timedelta(hours=20))] if len(pool) > 5 else []
        )
        tipo_guardado = tipo_por_genero.get(max(gustos, key=gustos.get)) if gustos else None
        preferencias = Preferencia(
            usuario_id=persona["nombre"],
            provincia=persona["provincia"],
            ciudad=persona["ciudad"],
            tipos=(tipo_guardado,) if tipo_guardado else (),
        )
        relevantes = {
            e.id
            for e in eventos
            if gustos.get(genero_por_evento[e.id], 0) >= 0.5 and e.id not in {c.id for c in compras}
        }

        completo = recomendar(
            candidatos=eventos,
            vendidos=vendidos,
            historial=historial,
            preferencias=preferencias,
            zona_explicita=None,
            vistos=vistos,
            contexto=None,
            ahora=AHORA,
            limite=5,
        )
        base = recomendar(
            candidatos=eventos,
            vendidos=vendidos,
            historial=None,
            preferencias=preferencias,
            zona_explicita=None,
            vistos=[],
            contexto=None,
            ahora=AHORA,
            limite=5,
        )

        def precision(bloque, relevantes=relevantes) -> float:
            return sum(1 for r in bloque if r.evento.id in relevantes) / max(1, len(bloque))

        metricas["personas"] += 1
        metricas["p5_completo"] += precision(completo.recomendados)
        metricas["p5_solo_preferencias"] += precision(base.recomendados)
        metricas["hit5_completo"] += bool(set(r.evento.id for r in completo.recomendados) & relevantes)
        metricas["hit5_base"] += bool(set(r.evento.id for r in base.recomendados) & relevantes)
        metricas["top1_misma_provincia"] += bool(
            completo.recomendados and completo.recomendados[0].evento.provincia == persona["provincia"]
        )
        metricas["porque_top1"] += bool(
            completo.porque_viste
            and (
                completo.porque_viste[0].evento.lugar in {v.lugar for v, _ in vistos}
                or completo.porque_viste[0].evento.owner_id in {v.owner_id for v, _ in vistos}
            )
        )
        metricas["populares_en_provincia"] += sum(
            1 for r in completo.populares if r.evento.provincia == persona["provincia"]
        ) / max(1, len(completo.populares))
        if len(ejemplos) < 3 and completo.recomendados:
            ejemplos.append((persona, compras, completo))

    n = max(1, metricas["personas"])
    print(f"Eventos: {len(eventos)} | Personas: {metricas['personas']}")
    print(f"P@5 recomendados (historial+vistas+preferencias): {metricas['p5_completo'] / n:.3f}")
    print(f"P@5 solo preferencias declaradas (línea base):    {metricas['p5_solo_preferencias'] / n:.3f}")
    print(f"Hit@5 completo: {metricas['hit5_completo'] / n:.3f} | Hit@5 base: {metricas['hit5_base'] / n:.3f}")
    print(f"Top-1 de «Recomendados» en la provincia de la persona: {metricas['top1_misma_provincia'] / n:.3f}")
    print(
        f"Populares en la provincia de la persona (promedio del bloque): {metricas['populares_en_provincia'] / n:.3f}"
    )
    print(f"«Porque viste» top-1 con mismo lugar u organizador que lo visto: {metricas['porque_top1'] / n:.3f}")
    print()
    for persona, compras, resultado in ejemplos:
        print(f"== {persona['nombre']} — {persona['ciudad']}, {persona['provincia']} — gustos: {persona['generos']}")
        print(f"   Compras simuladas: {[c.nombre for c in compras]}")
        for r in resultado.recomendados[:3]:
            print(
                f"   • {r.evento.nombre} ({r.evento.tipo or 'sin tipo'}, {r.evento.ciudad}) "
                f"puntaje={r.puntaje:.3f} motivos={list(r.motivos)}"
            )


if __name__ == "__main__":
    main()
