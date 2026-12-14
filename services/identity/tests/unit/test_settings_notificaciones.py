"""Configuración del envío a notifications y token propio de identity."""

import jwt

from identity.container import Container
from identity.settings import IdentitySettings, load_settings
from ticketera_auth import load_config

SECRETO = "s" * 16


def test_url_de_notificaciones_por_defecto_y_por_variable():
    assert load_settings({}).notifications_url == "http://notifications:8005"
    assert load_settings({"NOTIFICATIONS_URL": "http://n:9000"}).notifications_url == "http://n:9000"


def container(tmp_path, roles: str | None):
    env = {"SIGNING_KEY_PATH": str(tmp_path / "k.pem")}
    if roles is not None:
        env |= {"SERVICE_CLIENTS": "identity", "SERVICE_CLIENT_IDENTITY_SECRET": SECRETO}
        env |= {"SERVICE_CLIENT_IDENTITY_ROLES": roles}
    return Container(load_settings(env), load_config({}))


def test_token_propio_con_notifications_send(tmp_path):
    c = container(tmp_path, "notifications:send")

    token = c.token_para_notificaciones()

    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["sub"] == "svc:identity" and "notifications:send" in claims["roles"]


def test_sin_cliente_o_sin_rol_no_hay_token(tmp_path):
    assert container(tmp_path, None).token_para_notificaciones() is None
    assert container(tmp_path, "identity:contact_reader").token_para_notificaciones() is None


def test_el_link_apunta_a_la_interfaz_de_identity(tmp_path):
    c = Container(IdentitySettings(signing_key_path=str(tmp_path / "k.pem")), load_config({}))
    assert c.deps.url_restablecer == f"{c.auth_config.identity_ui_url}/restablecer"
    assert c.deps.notificador is c.notificador
