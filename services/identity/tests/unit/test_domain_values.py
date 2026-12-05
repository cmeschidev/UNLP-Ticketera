import pytest

from identity.domain.errors import DatoInvalido, EmailInvalido, PasswordInvalida, RolInvalido
from identity.domain.values import Email, Rol, validar_password


@pytest.mark.parametrize("raw", ["Ana@Example.COM", "  ana@example.com  ", "ANA@EXAMPLE.COM\t"])
def test_email_normalizado(raw):
    assert Email.crear(raw) == Email("ana@example.com")


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "ana", "ana@", "@example.com", "ana@@example.com", "ana example@x.com", None, "a" * 250 + "@x.com"],
)
def test_email_invalido(raw):
    with pytest.raises(EmailInvalido) as exc:
        Email.crear(raw)
    assert exc.value.campo == "email"


@pytest.mark.parametrize("raw", ["admin", "event_owner", "customer", "catalog:moderator", "sales2:operador_caja"])
def test_roles_validos(raw):
    assert Rol.crear(raw).valor == raw


@pytest.mark.parametrize(
    "raw", ["superuser", "Catalog:X", "catalog:", ":moderator", "Admin", "catalog:mod-erador", "a:b:c", ""]
)
def test_roles_invalidos(raw):
    with pytest.raises(RolInvalido):
        Rol.crear(raw)


@pytest.mark.parametrize("largo", [8, 128])
def test_password_en_los_limites(largo):
    validar_password("x" * largo)


@pytest.mark.parametrize("largo", [0, 7, 129])
def test_password_fuera_de_los_limites(largo):
    with pytest.raises(PasswordInvalida) as exc:
        validar_password("x" * largo)
    assert isinstance(exc.value, DatoInvalido) and exc.value.campo == "password"


def test_rol_de_servicio_con_largo_maximo():
    assert Rol.crear("a:" + "b" * 62).valor == "a:" + "b" * 62
    with pytest.raises(RolInvalido):
        Rol.crear("a:" + "b" * 63)
