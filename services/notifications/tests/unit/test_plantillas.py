"""Agregado `Plantilla`: invariantes, parámetros de un envío, secretos y modificación."""

from datetime import UTC, datetime

import pytest

from notifications.domain.canales import Canal
from notifications.domain.errores import PlantillaInvalida
from notifications.domain.plantillas import (
    COMPLETAR_REGISTRO,
    CORTESIA_EMITIDA,
    PLANTILLAS_SISTEMA,
    REDACTADO,
    Plantilla,
    Variable,
    VarianteEmail,
    VarianteSms,
)

AHORA = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def sms(texto: str, *variables: Variable, nombre: str = "recordatorio-evento") -> Plantilla:
    return Plantilla(nombre=nombre, variables=variables, sms=VarianteSms(texto))


def campos_con_error(exc: pytest.ExceptionInfo) -> list[str]:
    return [e.campo for e in exc.value.errores]


def test_las_plantillas_del_sistema_son_validas():
    for p in PLANTILLAS_SISTEMA:
        p.validar()
        assert p.sistema and p.activa and p.version == 1
    assert CORTESIA_EMITIDA.canales == [Canal.EMAIL]
    assert COMPLETAR_REGISTRO.canales == [Canal.EMAIL, Canal.SMS]
    assert COMPLETAR_REGISTRO.secretas == {"link"} and COMPLETAR_REGISTRO.requeridas == {"link"}


@pytest.mark.parametrize("nombre", ["Con-Mayusculas", "con espacios", "-guion", "fin-", "doble--guion", "", "a" * 65])
def test_nombre_en_kebab_case(nombre):
    with pytest.raises(PlantillaInvalida) as exc:
        sms("hola", nombre=nombre).validar()
    assert campos_con_error(exc) == ["nombre"]


def test_al_menos_una_variante():
    with pytest.raises(PlantillaInvalida) as exc:
        Plantilla(nombre="vacia").validar()
    assert campos_con_error(exc) == ["variantes"]


def test_variables_repetidas_o_con_nombre_invalido():
    with pytest.raises(PlantillaInvalida) as exc:
        sms("{{ a }}", Variable("a"), Variable("a"), Variable("Mal-Nombre")).validar()
    assert campos_con_error(exc) == ["variables[1].nombre", "variables[2].nombre"]


def test_variante_con_variable_no_declarada():
    p = Plantilla(
        nombre="saludo",
        variables=(Variable("nombre"),),
        email=VarianteEmail(asunto="Hola", html="<p>{{ nombre }} {{ apellido }}</p>", texto="{{ nombre }}"),
    )
    with pytest.raises(PlantillaInvalida) as exc:
        p.validar()
    assert exc.value.errores[0].campo == "variantes.email.html"
    assert "apellido" in exc.value.errores[0].mensaje


def test_sintaxis_invalida_nombra_la_variante():
    with pytest.raises(PlantillaInvalida) as exc:
        sms("Hola {{ nombre", Variable("nombre")).validar()
    assert campos_con_error(exc) == ["variantes.sms.texto"]
    assert "sintaxis" in exc.value.errores[0].mensaje


def test_las_variables_de_un_bucle_no_cuentan_como_no_declaradas():
    sms("{% for e in entradas %}{{ e.sector }} {{ loop.index }}{% endfor %}", Variable("entradas")).validar()


def test_parametros_requeridos_desconocidos_y_opcionales():
    COMPLETAR_REGISTRO.validar_parametros({"link": "http://x"})
    COMPLETAR_REGISTRO.validar_parametros({"link": "http://x", "nombre": "Ana"})
    with pytest.raises(PlantillaInvalida, match="Faltan parámetros.*link"):
        COMPLETAR_REGISTRO.validar_parametros({"link": "   "})
    with pytest.raises(PlantillaInvalida, match="desconocidos.*token"):
        COMPLETAR_REGISTRO.validar_parametros({"link": "http://x", "token": "abc"})


def test_parametros_con_tipos_json_y_limite_de_tamano():
    p = sms("{{ datos }}", Variable("datos"))
    p.validar_parametros({"datos": {"lista": [1, 2.5, True, None], "texto": "x"}})
    with pytest.raises(PlantillaInvalida, match="16 KB"):
        p.validar_parametros({"datos": "x" * (16 * 1024)})
    with pytest.raises(PlantillaInvalida, match="valores JSON"):
        p.validar_parametros({"datos": {1, 2}})


def test_un_secreto_tiene_que_ser_texto():
    with pytest.raises(PlantillaInvalida) as exc:
        COMPLETAR_REGISTRO.validar_parametros({"link": ["no", "texto"]})
    assert "parametros.link" in campos_con_error(exc)


def test_separar_y_redactar_secretos():
    guardados, secretos = COMPLETAR_REGISTRO.separar_secretos({"link": "http://x/t/secreto", "nombre": "Ana"})
    assert guardados == {"link": REDACTADO, "nombre": "Ana"}
    assert secretos == {"link": "http://x/t/secreto"}
    assert CORTESIA_EMITIDA.separar_secretos({"evento_nombre": "X"}) == ({"evento_nombre": "X"}, {})


def test_con_cambios_pasa_a_la_version_siguiente():
    p = sms("Hola", nombre="aviso")
    nueva = p.con_cambios(
        descripcion="otra",
        variables=(),
        email=None,
        sms=VarianteSms("Chau"),
        activa=False,
        ahora=AHORA,
        actor="u-admin",
    )
    assert (nueva.version, nueva.activa, nueva.sms.texto, nueva.actualizada_por) == (2, False, "Chau", "u-admin")
    assert p.version == 1  # la original no cambia


def test_ninguna_plantilla_del_sistema_pide_datos_sensibles():
    for p in PLANTILLAS_SISTEMA:
        nombres = " ".join(p.nombres)
        for prohibido in ("password", "contrasena", "token", "tarjeta"):
            assert prohibido not in nombres
