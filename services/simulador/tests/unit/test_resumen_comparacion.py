"""Artefactos sintéticos: no se necesita Locust, Docker ni red."""

import csv
import json
from importlib import util
from pathlib import Path

import pytest

RUTA = Path(__file__).resolve().parents[2] / "comparacion" / "resumir.py"
SPEC = util.spec_from_file_location("resumen_comparacion", RUTA)
assert SPEC is not None and SPEC.loader is not None
resumir = util.module_from_spec(SPEC)
SPEC.loader.exec_module(resumir)


def snapshot(catalog, sales, *, aciertos, fallos, errores):
    return {
        servicio: {
            "servicio": servicio,
            "habilitada": habilitada,
            "errores": errores,
            "datos": {dato: {"aciertos": aciertos, "fallos": fallos, "tasa_aciertos": 0.1}},
        }
        for servicio, dato, habilitada in (("catalog", "listado", catalog), ("sales", "disponibilidad", sales))
    }


def guardar_json(ruta, valor):
    ruta.write_text(json.dumps(valor), encoding="utf-8-sig")


def csv_locust(ruta, requests=20):
    columnas = ["Type", "Name", *resumir.METRICAS_LOCUST.values()]
    valores = dict.fromkeys(columnas, "10")
    valores.update({"Request Count": requests, "Failure Count": min(2, requests), "Requests/s": 2.5, "95%": 321})
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, columnas)
        escritor.writeheader()
        escritor.writerow(valores | {"Type": "GET", "Name": "catalog búsqueda"})
        escritor.writerow(valores | {"Type": "", "Name": "Aggregated"})


@pytest.mark.parametrize("orden", [list(resumir.MODOS), list(reversed(resumir.MODOS))])
def test_resumen_de_tres_corridas_usa_stats_medidas_y_descuenta_warmup(tmp_path, orden):
    corridas = []
    for i, modo in enumerate(orden):
        catalog, sales = resumir.MODOS[modo]
        corrida = f"abc-c{i}"
        corridas.append(
            dict(modo=modo, id=corrida, catalog=catalog, sales=sales, salida_warmup=0, salida_locust=1, publicados=1487)
        )
        csv_locust(tmp_path / f"{corrida}_stats.csv")
        csv_locust(tmp_path / f"{corrida}-w_stats.csv", requests=999)
        for fase, hits, misses, errors in (("inicial", 10, 1, 1), ("warmup", 100, 40, 2), ("final", 108, 42, 5)):
            guardar_json(
                tmp_path / f"{corrida}-{fase}.json",
                snapshot(catalog, sales, aciertos=hits, fallos=misses, errores=errors),
            )

    ruta = tmp_path / "manifiesto.json"
    guardar_json(ruta, dict(estado="medido", publicados=1487, sha_desplegado="a" * 40, corridas=corridas))
    resumir.generar(ruta)
    with (tmp_path / "resumen.csv").open(encoding="utf-8-sig", newline="") as archivo:
        filas = list(csv.DictReader(archivo))

    assert len(filas) == 12
    # El orden de las tablas no depende del orden de ejecución.
    assert list(dict.fromkeys(fila["modo"] for fila in filas)) == list(resumir.MODOS)
    busqueda, agregado = filas[:2]
    assert busqueda["operacion"] == "catalog búsqueda"
    assert agregado["operacion"] == "Aggregated"
    assert busqueda["requests"] == "20"
    assert busqueda["tasa_errores"] == "0.1"
    assert busqueda["p95_ms"] == "321.0"
    assert busqueda["requests_s"] == "2.5"
    assert filas[-1]["habilitada"] == "True"
    assert filas[-1]["aciertos"] == "8"
    assert filas[-1]["fallos"] == "2"
    assert filas[-1]["tasa_aciertos"] == "0.8"
    assert filas[-1]["errores_cache"] == "3"
    informe = (tmp_path / "resumen.md").read_text(encoding="utf-8")
    assert "1487" in informe and "80.00%" in informe and "0 / 1" in informe
    assert f"Orden de ejecución: {', '.join(orden)}." in informe


@pytest.mark.parametrize("primero, ultimo", [(None, 10), (10, None), (0, 0)])
def test_sin_datos_o_sin_lecturas_no_hay_tasa(primero, ultimo):
    base = snapshot(False, False, aciertos=primero, fallos=0, errores=1)
    final = snapshot(False, False, aciertos=ultimo, fallos=0, errores=2)
    catalog, _ = resumir.filas_cache("sin-cache", base, final)
    assert catalog["aciertos"] == (0 if primero == ultimo == 0 else None)
    assert catalog["tasa_aciertos"] is None
    assert catalog["errores_cache"] == 1


def test_rechaza_contadores_reiniciados_y_switch_incorrecto():
    base = snapshot(True, False, aciertos=15, fallos=0, errores=0)
    final = snapshot(True, False, aciertos=10, fallos=0, errores=0)
    with pytest.raises(ValueError, match="retrocedió"):
        resumir.filas_cache("solo-catalog", base, final)
    with pytest.raises(ValueError, match="configuración de caché inesperada"):
        resumir.filas_cache("sin-cache", base, final)


def test_rechaza_corrida_sin_requests(tmp_path):
    ruta = tmp_path / "vacio_stats.csv"
    csv_locust(ruta, requests=0)
    with pytest.raises(ValueError, match="no hubo requests"):
        resumir.filas_locust("sin-cache", ruta)


def test_rechaza_manifiesto_incompleto(tmp_path):
    ruta = tmp_path / "manifiesto.json"
    guardar_json(ruta, {"estado": "incompleto", "corridas": []})
    with pytest.raises(ValueError, match="tres corridas"):
        resumir.generar(ruta)


def test_rechaza_un_orden_distinto_de_los_previstos(tmp_path):
    ruta = tmp_path / "manifiesto.json"
    corridas = [{"modo": modo} for modo in ("solo-catalog", "sin-cache", "ambas")]
    guardar_json(ruta, {"estado": "medido", "corridas": corridas})
    with pytest.raises(ValueError, match="en el inverso"):
        resumir.generar(ruta)
