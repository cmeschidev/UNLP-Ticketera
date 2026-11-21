import pytest

from ticketera_dbtools import InvalidServiceName, parse_services, validate_service_name


@pytest.mark.parametrize("name", ["identity", "eventos", "demo_a", "s3", "a", "a" * 63])
def test_nombres_validos(name):
    assert validate_service_name(name) == name


@pytest.mark.parametrize(
    "name",
    ["", "Identity", "Identity-Svc", "identity-svc", "1servicio", "_privado", "con espacio", "ñandu", "a" * 64],
)
def test_nombres_invalidos(name):
    with pytest.raises(InvalidServiceName) as exc:
        validate_service_name(name)
    assert exc.value.name == name


@pytest.mark.parametrize("name", ["public", "postgres", "information_schema", "pg_catalog", "pg_algo"])
def test_nombres_reservados(name):
    with pytest.raises(InvalidServiceName, match="reservado"):
        validate_service_name(name)


@pytest.mark.parametrize(
    "name",
    [
        "x; DROP",
        "x; DROP SCHEMA public CASCADE --",
        'x" CASCADE',
        "x'--",
        "x\nDROP",
        "x/*",
        "identity\x00",
    ],
)
def test_intentos_de_inyeccion(name):
    with pytest.raises(InvalidServiceName):
        validate_service_name(name)


@pytest.mark.parametrize("value", [None, "", " ", " , ,"])
def test_parse_services_vacio(value):
    assert parse_services(value) == []


def test_parse_services_ignora_espacios_y_duplicados():
    assert parse_services(" identity, eventos,,identity ,demo_a ") == ["identity", "eventos", "demo_a"]


def test_parse_services_nombre_invalido_indica_cual():
    with pytest.raises(InvalidServiceName) as exc:
        parse_services("identity,Mal-Nombre,eventos")
    assert exc.value.name == "Mal-Nombre"
    assert "Mal-Nombre" in str(exc.value)
