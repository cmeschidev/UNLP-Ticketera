"""Serialización de plantillas a JSONB y carga inicial congelada en la migración."""

import importlib.util
from dataclasses import replace
from pathlib import Path

import pytest

from notifications.domain.plantillas import COMPLETAR_REGISTRO, PLANTILLAS_SISTEMA, Plantilla, VarianteSms
from notifications.infrastructure.plantillas_json import (
    variables_a_json,
    variables_de_json,
    variantes_a_json,
    variantes_de_json,
)

MIGRACION = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "9c3e5b7a2d41_cola_y_plantillas.py"


@pytest.mark.parametrize("p", [*PLANTILLAS_SISTEMA, Plantilla(nombre="solo-sms", sms=VarianteSms("hola"))])
def test_ida_y_vuelta(p):
    email, sms = variantes_de_json(variantes_a_json(p))
    assert replace(p, variables=variables_de_json(variables_a_json(p.variables)), email=email, sms=sms) == p


def test_valores_por_defecto_de_variables():
    [v] = variables_de_json([{"nombre": "x"}])
    assert (v.requerida, v.secreta, v.descripcion) == (True, False, "")


def test_la_migracion_carga_las_plantillas_del_sistema_del_dominio():
    spec = importlib.util.spec_from_file_location("migracion_cola", MIGRACION)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    esperado = [
        {
            "nombre": p.nombre,
            "descripcion": p.descripcion,
            "variables": variables_a_json(p.variables),
            "variantes": variantes_a_json(p),
        }
        for p in PLANTILLAS_SISTEMA
    ]
    assert esperado == modulo.PLANTILLAS_SISTEMA
    assert "sms" in modulo.PLANTILLAS_SISTEMA[1]["variantes"] and COMPLETAR_REGISTRO.sms is not None
