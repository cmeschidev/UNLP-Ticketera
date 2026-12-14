"""Caché de la disponibilidad sin Redis: el objeto nulo y la conversión del inventario."""

import json
from dataclasses import replace

import pytest
from fabricas import config, sector_general, sector_numerado

from sales.domain.inventario import InventarioDeEvento
from sales.domain.puertos import SinCache
from sales.domain.valores import EstadoAsiento
from sales.infrastructure.cache_inventario import CopiaIlegible, a_json, desde_json


def test_sin_cache_no_guarda_nada():
    cache = SinCache()
    inventario = InventarioDeEvento.desde_configuracion(config(101))
    assert cache.escribir(inventario, 0) is None
    assert cache.leer("101") is None


# --- Conversión JSON (design D3) ---


def _con_movimiento() -> InventarioDeEvento:
    inv = InventarioDeEvento.desde_configuracion(config(101, sectores=(sector_numerado(1011), sector_general(1012))))
    numerado, general = inv.sectores
    asientos = list(numerado.asientos)
    asientos[0] = replace(asientos[0], estado=EstadoAsiento.RESERVADO)
    asientos[1] = replace(asientos[1], estado=EstadoAsiento.VENDIDO)
    numerado = replace(numerado, asientos=tuple(asientos), cantidad_reservada=1, cantidad_vendida=1)
    general = replace(general, cantidad_reservada=7, cantidad_vendida=30)
    return replace(inv, sectores=(numerado, general))


def test_ida_y_vuelta_conserva_el_agregado():
    inv = _con_movimiento()
    assert desde_json(a_json(inv)) == inv


def test_ida_y_vuelta_acepta_bytes():
    inv = _con_movimiento()
    assert desde_json(a_json(inv).encode()) == inv


def test_formato_compacto():
    datos = json.loads(a_json(_con_movimiento()))
    numerado, general = datos["sectores"]
    assert numerado["asientos"][0][1:] == ["A", 1, "RESERVADO"]
    assert numerado["precio"] == "15000.00"
    assert general["asientos"] == []
    assert datos["inicia_en"].endswith("+00:00")


@pytest.mark.parametrize(
    "texto",
    ["no es json", "[]", "{}", '{"f": 99}', '{"f": 1, "evento_id": "1"}'],
)
def test_json_invalido_se_rechaza(texto):
    with pytest.raises(CopiaIlegible):
        desde_json(texto)


def test_estado_desconocido_se_rechaza():
    datos = json.loads(a_json(_con_movimiento()))
    datos["sectores"][0]["asientos"][0][3] = "flotando"
    with pytest.raises(CopiaIlegible):
        desde_json(json.dumps(datos))


def test_fecha_sin_zona_se_rechaza():
    datos = json.loads(a_json(_con_movimiento()))
    datos["ventas"][0] = "2026-11-21T12:00:00"
    with pytest.raises(CopiaIlegible):
        desde_json(json.dumps(datos))
