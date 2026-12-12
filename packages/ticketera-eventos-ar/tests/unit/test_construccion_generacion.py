"""Generador: determinismo, calidad, topes, cuotas y compatibilidad con el adaptador (sin red)."""

import random
import tempfile
from pathlib import Path

from test_adaptador import EventoGestionIn

from ticketera_eventos_ar.carga.adaptador import adaptar
from ticketera_eventos_ar.construccion.generacion import (
    _cuotas_por_provincia,
    _elegir_estrato,
    escribir_salida,
    generar,
    main,
    plantilla_sectores,
)
from ticketera_eventos_ar.lectura import abrir


def test_generacion_chica_es_determinista_y_pasa_calidad(tmp_path):
    primera = generar(cantidad=100)
    segunda = generar(cantidad=100)
    assert primera["eventos"] == segunda["eventos"]
    assert primera["lugares"] == segunda["lugares"]

    reporte = escribir_salida(primera, tmp_path / "generado", semilla=20261211)
    assert reporte["cantidad_nueva_generada"] == 69  # 100 totales menos los 31 curados
    assert (tmp_path / "generado" / "eventos-ar.sqlite").exists()


def test_generacion_respeta_tope_y_adaptador():
    resultado = generar(cantidad=150)
    reporte = resultado["reporte"]
    assert reporte["pool_pares_elegible"] > 0
    assert reporte["pares_generados"] <= reporte["pool_pares_elegible"]

    for crudo in resultado["eventos"][31:]:  # los curados de fase 1 tienen su propio tope (3000)
        numerados = sum(s["filas"] * 10 for s in crudo["sectores"] if s["numerado"])
        assert numerados <= 1500
        assert crudo["genero"]  # todo evento tiene género (nunca vacío)

    # Compatibilidad con el contrato de catalog vía el adaptador del cargador, contra el SQLite
    # generado (lectura -> adaptar -> espejo de EventoGestionIn).
    with tempfile.TemporaryDirectory() as tmp:
        escribir_salida(resultado, Path(tmp) / "g", semilla=20261211)
        with abrir(str(Path(tmp) / "g" / "eventos-ar.sqlite")) as lector:
            eventos = lector.eventos()
    assert len(eventos) == 150
    for evento in eventos:
        cuerpo = EventoGestionIn.model_validate(adaptar(evento))
        assert cuerpo.tipo is not None


def test_plantilla_sectores_tope_y_precios():
    rng = random.Random(7)
    sectores = plantilla_sectores("teatro", 10_000, "musica/rock", rng, tope_numerados=200)
    assert sum(s["filas"] * 10 for s in sectores if s["numerado"]) <= 200
    assert all(s["precio"] % 500 == 0 and s["precio"] > 0 for s in sectores)


def test_cuotas_por_provincia_reparten_y_acotan():
    from collections import Counter

    conteos = Counter({"a": 100, "b": 4, "c": 1})
    cuotas = _cuotas_por_provincia(conteos, 10)
    assert sum(cuotas.values()) == 10
    assert cuotas["c"] <= 1
    assert cuotas["a"] > cuotas["b"] >= cuotas["c"]


def test_elegir_estrato_es_reproducible():
    pool = [{"_clave": f"s{n}", "_provincia_id": "02"} for n in range(50)]
    uno = _elegir_estrato(pool, 10, 20261211, "fiestas")
    dos = _elegir_estrato(list(reversed(pool)), 10, 20261211, "fiestas")
    assert [x["_clave"] for x in uno] == [x["_clave"] for x in dos]


def test_cli_rechaza_cantidad_fuera_de_rango(capsys):
    assert main(["--cantidad", "50"]) == 2
    assert main(["--cantidad", "9000"]) == 2
    assert "error:" in capsys.readouterr().err
