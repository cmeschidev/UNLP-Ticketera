import pytest
from cryptography.fernet import Fernet

from notifications.settings import CLAVE_CIFRADO_DESARROLLO, NotificationsSettings, SettingsError, load_settings


def test_valores_por_defecto_para_el_compose():
    s = load_settings({})
    assert s == NotificationsSettings()
    assert s.database_url == "postgresql+psycopg://notifications:notifications@db:5432/ticketera"
    assert (s.smtp_host, s.smtp_port) == ("mailpit", 1025)
    assert s.identity_url == "http://identity:8001"
    assert s.catalog_ui_url == "http://localhost:3002"
    assert (s.backoff_segundos, s.max_intentos, s.reclamo_segundos) == (30, 6, 60)
    assert s.consumir_etapa_iii is False
    assert s.claves_cifrado == (CLAVE_CIFRADO_DESARROLLO,)
    assert (s.sms_url, s.sms_timeout_segundos, s.sms_simulador) == ("http://localhost:8005/fake-sms/api", 3, True)


def test_variables_de_entorno():
    s = load_settings(
        {
            "DATABASE_URL": "postgresql+psycopg://x:y@h:1/d",
            "REDIS_URL": " redis://r:6379/1 ",
            "NOTIFICATIONS_SMTP_HOST": "smtp.local",
            "NOTIFICATIONS_SMTP_PORT": "2525",
            "NOTIFICATIONS_REMITENTE": "Prueba <p@x>",
            "NOTIFICATIONS_IDENTITY_URL": "http://id:9000/",
            "AUTH_IDENTITY_UI_URL": "http://localhost:3001/",
            "TICKETERA_CATALOG_UI_URL": "https://eventos.example.com/",
            "NOTIFICATIONS_MAX_INTENTOS": "3",
            "NOTIFICATIONS_BACKOFF_SEGUNDOS": "1",
            "NOTIFICATIONS_CONSUMIR_ETAPA_III": "true",
        }
    )
    assert s.database_url == "postgresql+psycopg://x:y@h:1/d"
    assert s.redis_url == "redis://r:6379/1"
    assert (s.smtp_host, s.smtp_port, s.remitente) == ("smtp.local", 2525, "Prueba <p@x>")
    assert s.identity_url == "http://id:9000"
    assert s.identity_ui_url == "http://localhost:3001"
    assert s.catalog_ui_url == "https://eventos.example.com"
    assert (s.max_intentos, s.backoff_segundos) == (3, 1)
    assert s.consumir_etapa_iii is True


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("NOTIFICATIONS_SMTP_PORT", "puerto"),
        ("NOTIFICATIONS_MAX_INTENTOS", "0"),
        ("NOTIFICATIONS_IDENTITY_URL", "identity:8001"),
        ("TICKETERA_CATALOG_UI_URL", "localhost:3002"),
        ("NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS", "-1"),
        ("NOTIFICATIONS_CLAVE_CIFRADO", "no-es-una-clave"),
        ("NOTIFICATIONS_CLAVE_CIFRADO", " , "),
        ("NOTIFICATIONS_SMS_URL", "fake-sms"),
        ("NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS", "0"),
        ("NOTIFICATIONS_SMS_SIMULADOR", "quizas"),
    ],
)
def test_valores_invalidos_nombran_la_variable(variable, valor):
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: valor})


def test_canal_sms_y_claves_de_cifrado():
    k1, k2 = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    s = load_settings(
        {
            "NOTIFICATIONS_CLAVE_CIFRADO": f" {k1} , {k2} ",
            "NOTIFICATIONS_SMS_URL": "http://sms:9000/api/",
            "NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS": "7",
            "NOTIFICATIONS_SMS_SIMULADOR": "false",
        }
    )
    assert s.claves_cifrado == (k1, k2)
    assert (s.sms_url, s.sms_timeout_segundos, s.sms_simulador) == ("http://sms:9000/api", 7, False)


def test_el_contenedor_arma_los_adaptadores_reales_sin_conectarse():
    """Sin inyectar nada: arma SMTP, SMS, cifrador, aviso, identity, breakers, casos, consumidor y worker (sin red)."""
    from notifications.container import Container
    from notifications.domain.canales import Canal
    from notifications.infrastructure.cifrado import CifradorFernet
    from notifications.infrastructure.cola import AvisoRedis
    from notifications.infrastructure.contactos import DirectorioIdentity
    from notifications.infrastructure.email_smtp import CanalSmtp
    from notifications.infrastructure.sms_http import CanalSmsHttp
    from ticketera_auth import load_config

    c = Container(load_settings({"REDIS_URL": "redis://127.0.0.1:1/0"}), load_config({}))
    assert isinstance(c.canales[Canal.EMAIL], CanalSmtp) and isinstance(c.canales[Canal.SMS], CanalSmsHttp)
    assert isinstance(c.directorio, DirectorioIdentity) and isinstance(c.cifrador, CifradorFernet)
    assert isinstance(c.aviso, AvisoRedis) and c.worker_entrega.lote == 20
    assert c.deps.contexto_reglas.catalog_ui_url == "http://localhost:3002"
    assert c.deps.max_intentos == 6 and c.consumidor.streams == [
        "identity.solicitud_rol",
        "identity.usuario",
    ]  # sin sales.cortesia (Etapa III)
