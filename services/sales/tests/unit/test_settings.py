import pytest

from sales.settings import (
    COMPRA_SECRET_DESARROLLO,
    OWNER_PROVISORIO_ID,
    VERIFICACION_SECRET_DESARROLLO,
    SalesSettings,
    SettingsError,
    load_settings,
)

SECRETO_LARGO = "k" * 32


def test_valores_por_defecto_para_el_compose():
    s = load_settings({})
    assert s == SalesSettings()
    assert s.database_url == "postgresql+psycopg://sales:sales@db:5432/ticketera"
    assert s.catalog_api_url == "http://catalog:8002"
    assert s.catalog_timeout_seconds == 5.0
    assert s.catalog_ui_url == "http://localhost:3002"
    assert (s.catalog_sync_intervalo_segundos, s.duracion_evento_horas) == (60, 3)
    assert s.owner_provisorio_id == OWNER_PROVISORIO_ID
    assert s.reserva_ttl_minutos == 10
    assert s.reserva_job_intervalo_segundos == 5
    assert s.reserva_max_entradas == 10
    assert s.reserva_lock_espera_ms == 1000
    assert s.payments_api_url == "http://payments:8004"
    assert s.payments_timeout_seconds == 5.0
    assert s.sales_ui_url == "http://localhost:3003"
    assert s.pagos_consulta_intervalo_segundos == 15
    assert (s.invitado_token_ttl_horas, s.invitado_max_reservas_activas) == (24, 2)
    assert (s.invitado_reservas_por_ip, s.invitado_reservas_ventana_minutos) == (10, 10)
    assert (s.invitado_tokens_por_ip, s.invitado_tokens_ventana_minutos) == (5, 60)
    assert (s.cookie_secure, s.cookie_domain) == (False, None)


def test_variables_de_entorno():
    s = load_settings(
        {
            "DATABASE_URL": "postgresql+psycopg://x:y@h:1/d",
            "REDIS_URL": " redis://r:6379/1 ",
            "CATALOG_API_URL": "http://cat:9000/",
            "CATALOG_TIMEOUT_SECONDS": "2.5",
            "CATALOG_UI_URL": "https://catalogo.example/",
            "CATALOG_SYNC_INTERVALO_SEGUNDOS": "30",
            "SALES_DURACION_EVENTO_HORAS": "5",
            "SALES_OWNER_PROVISORIO_ID": " o-1 ",
            "RESERVA_TTL_MINUTOS": "1",
            "RESERVA_JOB_INTERVALO_SEGUNDOS": " 15 ",
            "RESERVA_MAX_ENTRADAS": "4",
            "RESERVA_LOCK_ESPERA_MS": "250",
            "PAYMENTS_API_URL": "http://pay:9004/",
            "PAYMENTS_TIMEOUT_SECONDS": "1.5",
            "SALES_UI_URL": "https://ventas.example/",
            "PAGOS_CONSULTA_INTERVALO_SEGUNDOS": "5",
            "INVITADO_TOKEN_TTL_HORAS": "48",
            "INVITADO_MAX_RESERVAS_ACTIVAS": "3",
            "INVITADO_RESERVAS_POR_IP": "1000",
            "INVITADO_RESERVAS_VENTANA_MINUTOS": "5",
            "INVITADO_TOKENS_POR_IP": "500",
            "INVITADO_TOKENS_VENTANA_MINUTOS": "30",
            "COOKIE_SECURE": "true",
            "COOKIE_DOMAIN": " tiketear.example ",
        }
    )
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.redis_url == "redis://r:6379/1"
    assert s.catalog_api_url == "http://cat:9000"
    assert s.catalog_timeout_seconds == 2.5
    assert s.catalog_ui_url == "https://catalogo.example"
    assert (s.catalog_sync_intervalo_segundos, s.duracion_evento_horas, s.owner_provisorio_id) == (30, 5, "o-1")
    assert (s.reserva_ttl_minutos, s.reserva_job_intervalo_segundos) == (1, 15)
    assert (s.reserva_max_entradas, s.reserva_lock_espera_ms) == (4, 250)
    assert (s.payments_api_url, s.payments_timeout_seconds) == ("http://pay:9004", 1.5)
    assert s.sales_ui_url == "https://ventas.example"
    assert s.pagos_consulta_intervalo_segundos == 5
    assert (s.invitado_token_ttl_horas, s.invitado_max_reservas_activas) == (48, 3)
    assert (s.invitado_reservas_por_ip, s.invitado_reservas_ventana_minutos) == (1000, 5)
    assert (s.invitado_tokens_por_ip, s.invitado_tokens_ventana_minutos) == (500, 30)
    assert (s.cookie_secure, s.cookie_domain) == (True, "tiketear.example")


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("CATALOG_API_URL", "catalog:8002"),
        ("CATALOG_TIMEOUT_SECONDS", "abc"),
        ("CATALOG_TIMEOUT_SECONDS", "0"),
        ("CATALOG_TIMEOUT_SECONDS", "-1"),
        ("CATALOG_UI_URL", "localhost:3002"),
        ("CATALOG_SYNC_INTERVALO_SEGUNDOS", "0"),
        ("SALES_DURACION_EVENTO_HORAS", "2.5"),
        ("SALES_DURACION_EVENTO_HORAS", "-3"),
        ("SALES_OWNER_PROVISORIO_ID", "x" * 65),
        ("RESERVA_TTL_MINUTOS", "0"),
        ("RESERVA_TTL_MINUTOS", "1.5"),
        ("RESERVA_JOB_INTERVALO_SEGUNDOS", "-60"),
        ("RESERVA_MAX_ENTRADAS", "diez"),
        ("RESERVA_LOCK_ESPERA_MS", "0"),
        ("PAYMENTS_API_URL", "payments:8004"),
        ("PAYMENTS_TIMEOUT_SECONDS", "cero"),
        ("PAYMENTS_TIMEOUT_SECONDS", "0"),
        ("SALES_UI_URL", "localhost:3003"),
        ("PAGOS_CONSULTA_INTERVALO_SEGUNDOS", "0"),
        ("PAGOS_CONSULTA_INTERVALO_SEGUNDOS", "2.5"),
        ("INVITADO_TOKEN_TTL_HORAS", "0"),
        ("INVITADO_MAX_RESERVAS_ACTIVAS", "-2"),
        ("INVITADO_RESERVAS_POR_IP", "diez"),
        ("INVITADO_RESERVAS_VENTANA_MINUTOS", "1.5"),
        ("INVITADO_TOKENS_POR_IP", "0"),
        ("INVITADO_TOKENS_VENTANA_MINUTOS", "-60"),
        ("COOKIE_SECURE", "quizas"),
    ],
)
def test_valor_invalido_nombra_la_variable(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})


# --- compra de invitados (etapa2-sales-checkout-invitado, design D6) -------------------------------


def test_verificacion_por_defecto():
    s = load_settings({})
    assert (s.entorno, s.verificacion_email) == ("desarrollo", True)
    assert s.verificacion_secret == VERIFICACION_SECRET_DESARROLLO
    assert (s.notifications_api_url, s.notifications_timeout_seconds) == ("http://notifications:8005", 3.0)


def test_verificacion_desde_el_entorno():
    s = load_settings(
        {
            "SALES_ENTORNO": "Produccion",
            "SALES_VERIFICACION_SECRET": " otro-secreto ",
            "SALES_COMPRA_SECRET": SECRETO_LARGO,
            "NOTIFICATIONS_API_URL": "http://notif:9005/",
            "NOTIFICATIONS_TIMEOUT_SECONDS": "1.5",
        }
    )
    assert (s.entorno, s.verificacion_email, s.verificacion_secret) == ("produccion", True, "otro-secreto")
    assert (s.notifications_api_url, s.notifications_timeout_seconds) == ("http://notif:9005", 1.5)


def test_verificacion_apagada_en_desarrollo():
    assert load_settings({"SALES_VERIFICACION_EMAIL": "false"}).verificacion_email is False


@pytest.mark.parametrize(
    ("variable", "valor"),
    [("SALES_ENTORNO", "staging"), ("SALES_VERIFICACION_EMAIL", "tal vez"), ("NOTIFICATIONS_API_URL", "notif:8005")],
)
def test_verificacion_valor_invalido(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})


def test_produccion_no_acepta_la_verificacion_apagada():
    with pytest.raises(SettingsError, match="SALES_VERIFICACION_EMAIL"):
        load_settings(
            {"SALES_ENTORNO": "produccion", "SALES_VERIFICACION_EMAIL": "false", "SALES_VERIFICACION_SECRET": "x"}
        )


def test_produccion_no_acepta_el_secreto_de_desarrollo():
    with pytest.raises(SettingsError, match="SALES_VERIFICACION_SECRET"):
        load_settings({"SALES_ENTORNO": "produccion", "SALES_COMPRA_SECRET": SECRETO_LARGO})


def test_arranque_avisa_la_verificacion_apagada():
    from structlog.testing import capture_logs

    from sales.presentation.api.app import avisar_verificacion_apagada

    with capture_logs() as logs:
        avisar_verificacion_apagada(load_settings({"SALES_VERIFICACION_EMAIL": "false"}))
        avisar_verificacion_apagada(load_settings({}))
    assert [(e["event"], e["log_level"]) for e in logs] == [("verificacion_email_desactivada", "warning")]


# --- compra confirmada (etapa2-sales-compra-confirmada, design D10) -------------------------------


def test_compra_confirmada_por_defecto():
    s = load_settings({})
    assert s.compra_secret == COMPRA_SECRET_DESARROLLO
    assert (s.confirmaciones_intervalo_segundos, s.mi_compra_intentos, s.mi_compra_ventana_minutos) == (5, 5, 15)
    assert s.identity_api_url == "http://identity:8001"


def test_compra_confirmada_desde_el_entorno():
    s = load_settings(
        {
            "SALES_COMPRA_SECRET": " otra-clave ",
            "SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS": "2",
            "SALES_MI_COMPRA_INTENTOS": "3",
            "SALES_MI_COMPRA_VENTANA_MINUTOS": "30",
            "IDENTITY_API_URL": "http://id:9001/",
        }
    )
    assert s.compra_secret == "otra-clave"
    assert (s.confirmaciones_intervalo_segundos, s.mi_compra_intentos, s.mi_compra_ventana_minutos) == (2, 3, 30)
    assert s.identity_api_url == "http://id:9001"


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS", "0"),
        ("SALES_MI_COMPRA_INTENTOS", "cinco"),
        ("SALES_MI_COMPRA_VENTANA_MINUTOS", "-15"),
        ("IDENTITY_API_URL", "identity:8001"),
    ],
)
def test_compra_confirmada_valor_invalido(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})


def test_produccion_no_acepta_la_clave_de_compra_de_desarrollo():
    with pytest.raises(SettingsError, match="SALES_COMPRA_SECRET"):
        load_settings({"SALES_ENTORNO": "produccion", "SALES_VERIFICACION_SECRET": "x"})


def test_produccion_exige_una_clave_de_compra_larga():
    with pytest.raises(SettingsError, match="32 caracteres"):
        load_settings({"SALES_ENTORNO": "produccion", "SALES_VERIFICACION_SECRET": "x", "SALES_COMPRA_SECRET": "corta"})
    s = load_settings(
        {"SALES_ENTORNO": "produccion", "SALES_VERIFICACION_SECRET": "x", "SALES_COMPRA_SECRET": SECRETO_LARGO}
    )
    assert s.compra_secret == SECRETO_LARGO


def test_cache_por_defecto():
    s = load_settings({})
    assert s.cache_habilitada is True
    assert s.cache_timeout_segundos == 0.5


def test_cache_desde_el_entorno():
    s = load_settings({"SALES_CACHE_HABILITADA": "false", "CACHE_TIMEOUT_SEGUNDOS": "1.5"})
    assert s.cache_habilitada is False
    assert s.cache_timeout_segundos == 1.5


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("SALES_CACHE_HABILITADA", "quizas"),
        ("CACHE_TIMEOUT_SEGUNDOS", "0"),
        ("CACHE_TIMEOUT_SEGUNDOS", "-1"),
        ("CACHE_TIMEOUT_SEGUNDOS", "rapido"),
    ],
)
def test_cache_valor_invalido_nombra_la_variable(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})
