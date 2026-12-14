from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from ticketera_estadisticas import RUTA, EstadoServicio, Numero, Tabla, rol_lector, roles_de_lectura

AHORA = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def estado(**cambios):
    datos = {
        "servicio": "sales",
        "version": "0.3.0",
        "salud": "ok",
        "calculado_en": AHORA.isoformat(),
        "dependencias": [{"nombre": "postgres", "tipo": "base", "estado": "ok"}],
        "indicadores": [
            {"tipo": "numero", "clave": "vendidas_hoy", "etiqueta": "Vendidas hoy", "valor": 12, "unidad": "entradas"},
            {
                "tipo": "tabla",
                "clave": "por_estado",
                "etiqueta": "Por estado",
                "columnas": ["estado", "cantidad"],
                "filas": [["VALIDO", 10], ["ANULADO", 2]],
            },
        ],
    }
    datos.update(cambios)
    return datos


def test_estado_completo_valido_y_serializable():
    e = EstadoServicio.model_validate(estado())
    assert e.servicio == "sales" and e.salud == "ok"
    assert isinstance(e.indicadores[0], Numero) and isinstance(e.indicadores[1], Tabla)
    vuelta = EstadoServicio.model_validate_json(e.model_dump_json())
    assert vuelta == e
    assert e.model_dump(mode="json")["dependencias"] == [
        {"nombre": "postgres", "tipo": "base", "estado": "ok", "detalle": None}
    ]


def test_salud_desconocida():
    with pytest.raises(ValidationError, match="salud"):
        EstadoServicio.model_validate(estado(salud="regular"))


def test_tipo_de_dependencia_desconocido():
    with pytest.raises(ValidationError, match="tipo"):
        EstadoServicio.model_validate(estado(dependencias=[{"nombre": "x", "tipo": "cola", "estado": "ok"}]))


def test_numero_sin_datos_con_nota():
    e = EstadoServicio.model_validate(
        estado(
            indicadores=[
                {
                    "tipo": "numero",
                    "clave": "vendidas_hoy",
                    "etiqueta": "Vendidas hoy",
                    "valor": None,
                    "nota": "sin datos todavía",
                }
            ]
        )
    )
    assert e.indicadores[0].valor is None and e.indicadores[0].nota == "sin datos todavía"


@pytest.mark.parametrize("fila", [["VALIDO"], ["VALIDO", 1, "de más"]])
def test_fila_con_celdas_de_menos_o_de_mas(fila):
    tabla = {"tipo": "tabla", "clave": "t", "etiqueta": "T", "columnas": ["a", "b"], "filas": [["x", 1], fila]}
    with pytest.raises(ValidationError, match="la fila 1"):
        EstadoServicio.model_validate(estado(indicadores=[tabla]))


def test_claves_repetidas():
    n = {"tipo": "numero", "clave": "eventos_vigentes", "etiqueta": "Eventos", "valor": 1}
    with pytest.raises(ValidationError, match="eventos_vigentes"):
        EstadoServicio.model_validate(estado(indicadores=[n, n]))


def test_tipo_de_indicador_desconocido():
    with pytest.raises(ValidationError):
        EstadoServicio.model_validate(estado(indicadores=[{"tipo": "grafico", "clave": "g", "etiqueta": "G"}]))


def test_campos_extra_rechazados():
    with pytest.raises(ValidationError, match="extra"):
        EstadoServicio.model_validate(estado(otro=1))


def test_calculado_en_sin_zona_rechazado():
    with pytest.raises(ValidationError, match="zona horaria"):
        EstadoServicio.model_validate(estado(calculado_en="2026-12-14T12:00:00"))


def test_calculado_en_se_normaliza_a_utc():
    argentina = timezone(timedelta(hours=-3))
    e = EstadoServicio.model_validate(estado(calculado_en=datetime(2026, 12, 14, 9, 0, tzinfo=argentina)))
    assert e.calculado_en == AHORA and e.calculado_en.tzinfo == UTC


def test_ruta_y_roles():
    assert RUTA == "/api/v1/estadisticas"
    assert rol_lector("sales") == "sales:stats_reader"
    assert roles_de_lectura("catalog") == ("admin", "catalog:admin")
    with pytest.raises(ValueError):
        rol_lector("Sales Admin")
