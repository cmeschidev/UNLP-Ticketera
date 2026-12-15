"""Resume una comparación de cachés a partir de los artefactos locales, sin red."""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

MODOS = {"sin-cache": (False, False), "solo-catalog": (True, False), "ambas": (True, True)}
DATOS = {"catalog": "listado", "sales": "disponibilidad"}
METRICAS_LOCUST = {
    "requests": "Request Count",
    "errores": "Failure Count",
    "media_ms": "Average Response Time",
    "p50_ms": "Median Response Time",
    "p90_ms": "90%",
    "p95_ms": "95%",
    "p99_ms": "99%",
    "min_ms": "Min Response Time",
    "max_ms": "Max Response Time",
    "requests_s": "Requests/s",
    "errores_s": "Failures/s",
}
COLUMNAS_CACHE = ("habilitada", "aciertos", "fallos", "tasa_aciertos", "errores_cache")
COLUMNAS = ("modo", "clase", "metodo", "operacion", *METRICAS_LOCUST, "tasa_errores", *COLUMNAS_CACHE)


def leer_json(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8-sig"))


def delta(inicial: int | None, final: int | None) -> int | None:
    """No tratar muestras no disponibles o contadores reiniciados como cero."""
    for valor in (inicial, final):
        if valor is not None and (type(valor) is not int or valor < 0):
            raise ValueError("contador de caché inválido")
    if inicial is None or final is None:
        return None
    if final < inicial:
        raise ValueError("contador de caché retrocedió; no se puede calcular el delta")
    return final - inicial


def filas_cache(modo: str, base: dict, final: dict) -> list[dict]:
    filas = []
    for (servicio, dato), esperada in zip(DATOS.items(), MODOS[modo], strict=True):
        a, b = base[servicio], final[servicio]
        if any(r["servicio"] != servicio or r["habilitada"] is not esperada for r in (a, b)):
            raise ValueError(f"{modo}: configuración de caché inesperada para {servicio}")
        d1, d2 = a["datos"][dato], b["datos"][dato]
        aciertos = delta(d1["aciertos"], d2["aciertos"])
        fallos = delta(d1["fallos"], d2["fallos"])
        tasa = None
        if aciertos is not None and fallos is not None and aciertos + fallos:
            tasa = aciertos / (aciertos + fallos)
        filas.append(
            {
                "modo": modo,
                "clase": "cache",
                "operacion": f"{servicio} {dato}",
                "habilitada": esperada,
                "aciertos": aciertos,
                "fallos": fallos,
                "tasa_aciertos": tasa,
                "errores_cache": delta(a["errores"], b["errores"]),
            }
        )
    return filas


def filas_locust(modo: str, ruta: Path) -> list[dict]:
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        if not set(lector.fieldnames or ()).issuperset(("Type", "Name", *METRICAS_LOCUST.values())):
            raise ValueError(f"{ruta.name}: faltan columnas de Locust")
        filas = []
        for r in lector:
            fila = {"modo": modo, "clase": "locust", "metodo": r["Type"], "operacion": r["Name"]}
            completadas = int(r["Request Count"])
            errores = int(r["Failure Count"])
            if not 0 <= errores <= completadas:
                raise ValueError(f"{ruta.name}: conteos de requests inválidos")
            for metrica, columna in METRICAS_LOCUST.items():
                texto = r[columna]
                if metrica in ("requests", "errores"):
                    fila[metrica] = int(texto)
                else:
                    fila[metrica] = float(texto) if texto and texto != "N/A" else None
            fila["tasa_errores"] = errores / completadas if completadas else None
            filas.append(fila)
    total = [r for r in filas if not r["metodo"] and r["operacion"] == "Aggregated"]
    if len(total) != 1 or total[0]["requests"] <= 0:
        raise ValueError(f"{ruta.name}: falta el agregado o no hubo requests")
    return filas


def formato(valor: object) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, float):
        return f"{valor:.2f}"
    return str(valor).replace("|", r"\|").replace("\n", " ")


def tabla(filas: list[dict], columnas: tuple[str, ...]) -> list[str]:
    def linea(textos: list[str]) -> str:
        return "| " + " | ".join(textos) + " |"

    def celda(fila: dict, columna: str) -> str:
        valor = fila.get(columna)
        if columna.startswith("tasa_") and valor is not None:
            return f"{valor:.2%}"
        return formato(valor)

    return [
        linea(list(columnas)),
        linea(["---"] * len(columnas)),
        *(linea([celda(fila, columna) for columna in columnas]) for fila in filas),
    ]


def generar(ruta: Path) -> None:
    manifiesto = leer_json(ruta)
    corridas = manifiesto["corridas"]
    orden = [r["modo"] for r in corridas]
    if manifiesto["estado"] != "medido" or orden not in (list(MODOS), list(reversed(MODOS))):
        raise ValueError("se necesitan las tres corridas medidas en el orden acordado o en el inverso")
    # Las tablas usan siempre el mismo orden, para comparar lotes fila por fila.
    corridas = sorted(corridas, key=lambda r: list(MODOS).index(r["modo"]))
    locust, cache = [], []
    for r in corridas:
        modo, id_corrida = r["modo"], r["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,19}", id_corrida):
            raise ValueError("identificador de corrida inválido")
        if (r["catalog"], r["sales"]) != MODOS[modo] or r["publicados"] != manifiesto["publicados"]:
            raise ValueError(f"{modo}: configuración o total publicado inconsistente")
        locust.extend(filas_locust(modo, ruta.with_name(f"{id_corrida}_stats.csv")))
        base = leer_json(ruta.with_name(f"{id_corrida}-warmup.json"))
        final = leer_json(ruta.with_name(f"{id_corrida}-final.json"))
        cache.extend(filas_cache(modo, base, final))

    with ruta.with_name("resumen.csv").open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, COLUMNAS)
        escritor.writeheader()
        escritor.writerows(locust + cache)
    informe = [
        "# Comparación de cachés",
        "",
        f"SHA desplegado: `{manifiesto['sha_desplegado']}`. Eventos publicados: **{manifiesto['publicados']}**.",
        "",
        f"Orden de ejecución: {', '.join(orden)}.",
        "",
        "Códigos de Locust (warmup / medida; 1 = no pasó los umbrales):",
        *(f"- {r['modo']}: {r['salida_warmup']} / {r['salida_locust']}" for r in corridas),
        "",
        "## Latencia y throughput",
        "",
        *tabla(locust, ("modo", "operacion", *METRICAS_LOCUST, "tasa_errores")),
        "",
        "## Caché (final − posterior al warmup)",
        "",
        *tabla(cache, ("modo", "operacion", *COLUMNAS_CACHE)),
        "",
        "- Catalog: `solo-catalog` vs. `sin-cache` en portada, página siguiente y búsqueda.",
        "- Sales: `ambas` vs. `solo-catalog` en `sales detalle`.",
        "- Efecto combinado: `ambas` vs. `sin-cache`. Las estadísticas de servicio incluyen actividad de fondo.",
        "- `—` significa que la métrica no está disponible o la tasa no tiene denominador.",
    ]
    ruta.with_name("resumen.md").write_text("\n".join(informe) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifiesto", type=Path)
    args = parser.parse_args()
    try:
        generar(args.manifiesto)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"No se pudo resumir: {exc}\n")


if __name__ == "__main__":
    main()
