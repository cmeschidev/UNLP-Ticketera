import pytest

from ticketera_auth import AuthConfigError, get_auth_config, load_config


def test_valores_por_defecto_sin_variables():
    config = load_config({})

    assert config.issuer == "identity"
    assert config.jwks_url == "http://identity:8001/api/v1/auth/jwks"
    assert config.jwks_ttl_seconds == 300
    assert config.jwks_min_interval_seconds == 30
    assert config.jwks_timeout_seconds == 2
    assert config.identity_public_url == "http://localhost:8001"
    assert config.identity_ui_url == "http://localhost:3001"
    assert config.allowed_origins == {f"http://localhost:{p}" for p in range(3001, 3010)}


def test_lee_os_environ_por_defecto():
    assert load_config() == load_config({})
    assert get_auth_config() == load_config({})


def test_override_por_variable(monkeypatch):
    monkeypatch.setenv("AUTH_ISSUER", "https://id.ticketera.example")
    monkeypatch.setenv("AUTH_JWKS_URL", "https://id.ticketera.example/api/v1/auth/jwks")
    monkeypatch.setenv("AUTH_JWKS_TTL_SECONDS", "60")
    monkeypatch.setenv("AUTH_JWKS_MIN_INTERVAL_SECONDS", "5.5")
    monkeypatch.setenv("AUTH_JWKS_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("AUTH_IDENTITY_PUBLIC_URL", "https://id.ticketera.example/")
    monkeypatch.setenv("AUTH_IDENTITY_UI_URL", "https://login.ticketera.example")

    config = load_config()

    assert config.issuer == "https://id.ticketera.example"
    assert config.jwks_url == "https://id.ticketera.example/api/v1/auth/jwks"
    assert config.jwks_ttl_seconds == 60
    assert config.jwks_min_interval_seconds == 5.5
    assert config.jwks_timeout_seconds == 1
    assert config.identity_public_url == "https://id.ticketera.example"
    assert config.identity_ui_url == "https://login.ticketera.example"


def test_variable_vacia_usa_el_default():
    assert load_config({"AUTH_JWKS_TTL_SECONDS": "  ", "AUTH_ISSUER": ""}) == load_config({})


@pytest.mark.parametrize(
    ("var", "value"),
    [
        ("AUTH_JWKS_TTL_SECONDS", "abc"),
        ("AUTH_JWKS_TTL_SECONDS", "0"),
        ("AUTH_JWKS_MIN_INTERVAL_SECONDS", "-1"),
        ("AUTH_JWKS_TIMEOUT_SECONDS", "nan"),
        ("AUTH_JWKS_URL", "identity:8001/jwks"),
        ("AUTH_IDENTITY_PUBLIC_URL", "localhost:8001"),
        ("AUTH_ALLOWED_ORIGINS", "http://localhost:3001,localhost:3002"),
    ],
)
def test_valor_invalido_nombra_la_variable(var, value):
    with pytest.raises(AuthConfigError, match=var):
        load_config({var: value})


def test_ttl_abc_falla_al_arrancar(monkeypatch):
    monkeypatch.setenv("AUTH_JWKS_TTL_SECONDS", "abc")

    with pytest.raises(ValueError, match="AUTH_JWKS_TTL_SECONDS"):
        get_auth_config()


def test_parseo_de_origenes_permitidos():
    config = load_config({"AUTH_ALLOWED_ORIGINS": " http://localhost:3002 ,https://ticketera.example/,, "})

    assert config.allowed_origins == {"http://localhost:3002", "https://ticketera.example"}
