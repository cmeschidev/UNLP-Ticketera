"""Serialización de plantillas a JSONB y carga inicial congelada en la migración."""

import importlib.util
from dataclasses import replace
from pathlib import Path

import pytest

from notifications.domain.plantillas import (
    COMPLETAR_REGISTRO,
    COMPRA_CONFIRMADA,
    CORTESIA_EMITIDA,
    PLANTILLAS_IDENTITY,
    PLANTILLAS_SISTEMA,
    VERIFICACION_EMAIL,
    Plantilla,
    VarianteSms,
)
from notifications.infrastructure.plantillas_json import (
    variables_a_json,
    variables_de_json,
    variantes_a_json,
    variantes_de_json,
)

VERSIONES = Path(__file__).resolve().parents[2] / "alembic" / "versions"
MIGRACION = VERSIONES / "9c3e5b7a2d41_cola_y_plantillas.py"
MIGRACION_COMPRA = VERSIONES / "b7e4d2a9c513_plantillas_de_compra.py"
MIGRACION_IDENTITY = VERSIONES / "d4a1f7c3e925_plantillas_de_identity.py"


@pytest.mark.parametrize("p", [*PLANTILLAS_SISTEMA, Plantilla(nombre="solo-sms", sms=VarianteSms("hola"))])
def test_ida_y_vuelta(p):
    email, sms = variantes_de_json(variantes_a_json(p))
    assert replace(p, variables=variables_de_json(variables_a_json(p.variables)), email=email, sms=sms) == p


def test_valores_por_defecto_de_variables():
    [v] = variables_de_json([{"nombre": "x"}])
    assert (v.requerida, v.secreta, v.descripcion) == (True, False, "")


def _migracion(ruta: Path):
    spec = importlib.util.spec_from_file_location(ruta.stem, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _como_json(plantillas) -> list[dict]:
    return [
        {
            "nombre": p.nombre,
            "descripcion": p.descripcion,
            "variables": variables_a_json(p.variables),
            "variantes": variantes_a_json(p),
        }
        for p in plantillas
    ]


def test_la_migracion_carga_las_plantillas_del_sistema_del_dominio():
    modulo = _migracion(MIGRACION)
    assert _como_json([CORTESIA_EMITIDA, COMPLETAR_REGISTRO]) == modulo.PLANTILLAS_SISTEMA
    assert "sms" in modulo.PLANTILLAS_SISTEMA[1]["variantes"] and COMPLETAR_REGISTRO.sms is not None


def test_la_migracion_de_compra_carga_las_plantillas_de_compra_del_dominio():
    modulo = _migracion(MIGRACION_COMPRA)
    assert _como_json([VERIFICACION_EMAIL, COMPRA_CONFIRMADA]) == modulo.PLANTILLAS_SISTEMA


def test_la_migracion_de_identity_carga_las_plantillas_de_identity_del_dominio():
    assert _como_json(PLANTILLAS_IDENTITY) == _migracion(MIGRACION_IDENTITY).PLANTILLAS_SISTEMA


def test_las_migraciones_cubren_todas_las_plantillas_del_sistema():
    migraciones = (MIGRACION, MIGRACION_COMPRA, MIGRACION_IDENTITY)
    nombres = [p["nombre"] for m in migraciones for p in _migracion(m).PLANTILLAS_SISTEMA]
    assert nombres == [p.nombre for p in PLANTILLAS_SISTEMA]
