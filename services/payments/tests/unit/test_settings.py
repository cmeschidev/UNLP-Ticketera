from payments.settings import PaymentsSettings, load_settings


def test_valores_por_defecto_para_el_compose():
    assert load_settings({}) == PaymentsSettings()
    assert load_settings({}).database_url == "postgresql+psycopg://payments:payments@db:5432/ticketera"


def test_variables_de_entorno():
    s = load_settings({"DATABASE_URL": "postgresql+psycopg://x:y@h:1/d", "REDIS_URL": " redis://r:6379/1 "})
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.redis_url == "redis://r:6379/1"


# --- etapa1-payments-core 1.2 ---------------------------------------------------------------------

from decimal import Decimal  # noqa: E402

import pytest  # noqa: E402

from payments.settings import SettingsError  # noqa: E402


def test_defaults_de_pagos():
    s = load_settings({})

    assert s.comision_porcentaje == Decimal("10") and s.comision_fija == Decimal("0")
    assert s.dias_retencion == 7 and s.vencimiento_minutos == 15
    assert "http://localhost:3003" in s.return_url_origins
    assert s.public_ui_url == "http://localhost:3004" and s.api_interna_url == "http://localhost:8004"
    assert set(s.webhook_secrets) == {"mercadopago", "modo"}
    assert not s.simulador and not s.fallas_iniciales["mercadopago"].caido


def test_variables_de_pagos():
    s = load_settings(
        {
            "PAYMENTS_COMISION_PORCENTAJE": "12.5",
            "PAYMENTS_COMISION_FIJA": "100",
            "PAYMENTS_DIAS_RETENCION": "0",
            "PAYMENTS_RETURN_URL_ORIGINS": "http://tienda.example, https://otra.example/",
            "PAYMENTS_SIMULADOR": "true",
            "FAKE_GW_MERCADOPAGO_CAIDO": "true",
            "FAKE_GW_MODO_LATENCIA_MS": "8000",
            "FAKE_GW_MODO_TASA_ERROR": "0.3",
            "FAKE_GW_MODO_PERDER_WEBHOOKS": "si",
        }
    )

    assert s.comision_porcentaje == Decimal("12.5") and s.comision_fija == Decimal("100") and s.dias_retencion == 0
    assert s.return_url_origins == {"http://tienda.example", "https://otra.example"}
    assert s.simulador and s.fallas_iniciales["mercadopago"].caido
    modo = s.fallas_iniciales["modo"]
    assert modo.latencia_ms == 8000 and modo.tasa_error == 0.3 and modo.perder_webhooks


def test_los_secretos_no_salen_en_el_repr():
    texto = repr(load_settings({}))
    assert "webhook-secret" not in texto and "checkout-token-secret" not in texto


def test_secreto_del_token_de_checkout():
    assert len(load_settings({}).checkout_token_secret) >= 32
    secreto = "s" * 32
    assert load_settings({"PAYMENTS_CHECKOUT_TOKEN_SECRET": secreto}).checkout_token_secret == secreto


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("PAYMENTS_COMISION_PORCENTAJE", "101"),
        ("PAYMENTS_COMISION_PORCENTAJE", "abc"),
        ("PAYMENTS_COMISION_FIJA", "-1"),
        ("PAYMENTS_COMISION_FIJA", "1.005"),
        ("PAYMENTS_DIAS_RETENCION", "-1"),
        ("PAYMENTS_VENCIMIENTO_MINUTOS", "0"),
        ("PAYMENTS_RETURN_URL_ORIGINS", "tienda.example"),
        ("PAYMENTS_PUBLIC_UI_URL", "localhost:3004"),
        ("FAKE_GW_MODO_TASA_ERROR", "2"),
        ("FAKE_GW_MERCADOPAGO_WEBHOOK_SECRET", "corto"),
        ("PAYMENTS_CHECKOUT_TOKEN_SECRET", "s" * 31),
        ("PAYMENTS_SIMULADOR", "quizas"),
    ],
)
def test_valor_invalido_nombra_la_variable(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})
