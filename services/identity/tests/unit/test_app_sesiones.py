"""Login, renovación y logout con repositorios en memoria."""

import json

import pytest
from fakes import crear_entorno

from identity.application.errors import CredencialesInvalidas, LimiteExcedido, SesionInvalida
from identity.application.use_cases import (
    AsignarRol,
    CerrarSesion,
    DesactivarUsuario,
    IniciarSesion,
    RegistrarCliente,
    RenovarSesion,
    RevocarRol,
)
from identity.domain.permisos import Actor
from ticketera_logging import configure_logging

IP = "10.0.0.1"


@pytest.fixture
def env():
    env = crear_entorno()
    RegistrarCliente(env.deps)(email="ana@example.com", nombre="Ana", password="secreta123")
    return env


def login(env, email="ana@example.com", password="secreta123", ip=IP):
    return IniciarSesion(env.deps)(email=email, password=password, ip=ip)


@pytest.fixture
def logs(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    configure_logging("identity")
    capsys.readouterr()

    def _read():
        return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]

    return _read


# --- Login -------------------------------------------------------------------------------------


def test_login_con_email_normalizado(env):
    sesion = login(env, email="  ANA@example.com")

    assert sesion.access.token.startswith("access:") and sesion.access.expires_in == 900
    assert sesion.refresh and len(env.store.sesiones) == 1


def test_la_sesion_emitida_lleva_los_roles_sin_exponer_tokens(env):
    sesion = login(env)
    renovada = RenovarSesion(env.deps)(sesion.refresh)

    for emitida in (sesion, renovada):
        assert emitida.roles == frozenset({"customer"})
        assert emitida.access.token not in repr(emitida) and str(emitida.refresh) not in repr(emitida)


def test_la_renovacion_lleva_los_roles_actuales(env):
    sesion = login(env)
    AsignarRol(env.deps)(actor=Actor.de("admin", {"admin"}), usuario_id=sesion.usuario_id, rol="event_owner")

    assert RenovarSesion(env.deps)(sesion.refresh).roles == frozenset({"customer", "event_owner"})


def test_token_con_los_roles_de_la_cuenta(env):
    usuario_id = next(iter(env.store.usuarios))
    AsignarRol(env.deps)(actor=Actor.de("admin", {"admin"}), usuario_id=usuario_id, rol="event_owner")

    assert login(env).access.token == f"access:{usuario_id}:customer,event_owner"


# --- Error de login indistinguible -----------------------------------------------------------


def test_contrasenia_incorrecta(env):
    with pytest.raises(CredencialesInvalidas) as exc:
        login(env, password="otra-cosa")
    assert str(exc.value) == "Email o contraseña incorrectos"


def test_email_inexistente_mismo_error_y_verifica_contra_hash_fijo(env):
    with pytest.raises(CredencialesInvalidas) as exc:
        login(env, email="nadie@example.com")

    assert str(exc.value) == "Email o contraseña incorrectos"
    assert len(env.hasher.verificaciones) == 1  # se verificó igual (contra el hash fijo)


def test_email_mal_formado_mismo_error(env):
    with pytest.raises(CredencialesInvalidas):
        login(env, email="no-es-un-email")
    assert len(env.hasher.verificaciones) == 1


def test_cuenta_inactiva_mismo_error(env):
    usuario_id = next(iter(env.store.usuarios))
    DesactivarUsuario(env.deps)(actor_id="admin", usuario_id=usuario_id)

    with pytest.raises(CredencialesInvalidas) as exc:
        login(env)
    assert str(exc.value) == "Email o contraseña incorrectos"
    assert env.store.sesiones == {}


# --- Límite de intentos -------------------------------------------------------------------


def test_cinco_fallos_bloquean_aun_con_la_contrasenia_correcta(env):
    for _ in range(5):
        with pytest.raises(CredencialesInvalidas):
            login(env, password="mal-mal-mal")
    verificaciones = len(env.hasher.verificaciones)

    with pytest.raises(LimiteExcedido) as exc:
        login(env)
    assert exc.value.retry_after == 900
    assert len(env.hasher.verificaciones) == verificaciones  # no se verificó la contraseña


def test_fallos_de_otro_email_no_bloquean(env):
    for _ in range(5):
        with pytest.raises(CredencialesInvalidas):
            login(env, email="otro@example.com", password="mal")
    assert login(env).refresh


def test_treinta_intentos_desde_una_ip(env):
    for _ in range(30):
        login(env)

    with pytest.raises(LimiteExcedido) as exc:
        login(env)
    assert exc.value.retry_after == 60
    assert login(env, ip="10.0.0.2").refresh


def test_el_limite_vence(env):
    for _ in range(5):
        with pytest.raises(CredencialesInvalidas):
            login(env, password="mal")
    env.limiter.vencer()

    assert login(env).refresh


def test_el_limite_no_impide_renovar(env):
    sesion = login(env)
    for _ in range(5):
        with pytest.raises(CredencialesInvalidas):
            login(env, password="mal")

    assert RenovarSesion(env.deps)(sesion.refresh).access


def test_limitador_caido_fail_open(env, logs):
    env.limiter.caido = True

    sesion = login(env)
    with pytest.raises(CredencialesInvalidas):
        login(env, password="mal")

    assert sesion.refresh
    avisos = [e for e in logs() if e["event"] == "rate_limit_no_aplicado"]
    assert len(avisos) == 3  # dos intentos y un fallo
    assert all(e["level"] == "warning" for e in avisos)


# --- Renovación ------------------------------------------------------------------------------


def test_renovacion_rota_el_refresh(env):
    sesion = login(env)

    renovada = RenovarSesion(env.deps)(sesion.refresh)

    assert renovada.refresh and renovada.refresh != sesion.refresh
    assert len(env.store.tokens) == 2


def test_renovacion_con_roles_actuales(env):
    sesion = login(env)
    usuario_id = sesion.usuario_id
    AsignarRol(env.deps)(actor=Actor.de("admin", {"admin"}), usuario_id=usuario_id, rol="event_owner")
    renovada = RenovarSesion(env.deps)(sesion.refresh)
    assert "event_owner" in renovada.access.token

    RevocarRol(env.deps)(actor=Actor.de("admin", {"admin"}), usuario_id=usuario_id, rol="event_owner")
    assert "event_owner" not in RenovarSesion(env.deps)(renovada.refresh).access.token


@pytest.mark.parametrize("valor", [None, "", "inventado"])
def test_sin_refresh_valido(env, valor):
    with pytest.raises(SesionInvalida):
        RenovarSesion(env.deps)(valor)


def test_refresh_vencido(env):
    sesion = login(env)
    env.clock.avanzar(days=7)

    with pytest.raises(SesionInvalida):
        RenovarSesion(env.deps)(sesion.refresh)


def test_dentro_de_la_gracia_solo_access(env):
    sesion = login(env)
    RenovarSesion(env.deps)(sesion.refresh)
    env.clock.avanzar(seconds=10)

    segunda = RenovarSesion(env.deps)(sesion.refresh)

    assert segunda.access and segunda.refresh is None
    assert len(env.store.tokens) == 2


def test_reuso_revoca_la_familia(env, logs):
    sesion = login(env)
    vigente = RenovarSesion(env.deps)(sesion.refresh).refresh
    env.clock.avanzar(minutes=5)

    with pytest.raises(SesionInvalida):
        RenovarSesion(env.deps)(sesion.refresh)
    with pytest.raises(SesionInvalida):  # el refresh vigente de la familia también quedó revocado
        RenovarSesion(env.deps)(vigente)

    eventos = logs()
    [aviso] = [e for e in eventos if e["event"] == "refresh_reuse_detected"]
    assert aviso["level"] == "warning"
    salida = json.dumps(eventos)
    assert sesion.refresh not in salida and vigente not in salida


# --- Logout ----------------------------------------------------------------------------------


def test_logout_revoca_la_sesion(env):
    sesion = login(env)

    CerrarSesion(env.deps)(sesion.refresh)

    with pytest.raises(SesionInvalida):
        RenovarSesion(env.deps)(sesion.refresh)


@pytest.mark.parametrize("valor", [None, "", "inventado"])
def test_logout_sin_sesion(env, valor):
    CerrarSesion(env.deps)(valor)
