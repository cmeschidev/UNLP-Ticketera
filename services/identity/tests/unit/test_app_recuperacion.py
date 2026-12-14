"""Recuperación de contraseña, con repositorios, limitador y notificador en memoria."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fakes import crear_entorno

from identity.application.errors import (
    CredencialesInvalidas,
    DatosInvalidos,
    LimiteExcedido,
    SesionInvalida,
    TokenRecuperacionInvalido,
)
from identity.application.recuperacion import RestablecerContrasena, SolicitarRecuperacion
from identity.application.use_cases import DesactivarUsuario, IniciarSesion, RegistrarCliente, RenovarSesion
from identity.domain import events

IP = "10.0.0.1"


@pytest.fixture
def env():
    return crear_entorno()


@pytest.fixture
def ana(env):
    return RegistrarCliente(env.deps)(email="ana@example.com", nombre="Ana", password="secreta123")


def pedir(env, email="ana@example.com", ip=IP):
    return SolicitarRecuperacion(env.deps)(email=email, ip=ip)


def token_del_link(pedido) -> str:
    link = pedido["link"]
    assert link.startswith("http://localhost:3001/restablecer?token=")
    return parse_qs(urlsplit(link).query)["token"][0]


def restablecer(env, token, password="nueva-clave-1"):
    return RestablecerContrasena(env.deps)(token=token, password=password)


# --- Pedido --------------------------------------------------------------------------------------


def test_cuenta_activa_recibe_el_link(env, ana):
    assert pedir(env) is None

    [pedido] = env.notificador.pedidos
    assert pedido["email"] == "ana@example.com" and pedido["nombre"] == "Ana" and pedido["clave"]
    token = env.store.recuperaciones[ana.id]
    assert token.vence_en - token.creado_en == timedelta(minutes=30)
    assert token.token_hash != token_del_link(pedido)


@pytest.mark.parametrize("email", ["nadie@example.com", "no-es-un-email", ""])
def test_cuenta_inexistente_o_email_invalido(env, ana, email):
    assert pedir(env, email) is None
    assert env.notificador.pedidos == [] and env.store.recuperaciones == {}


def test_cuenta_desactivada(env, ana):
    DesactivarUsuario(env.deps)(actor_id="admin-id", usuario_id=ana.id)

    assert pedir(env) is None
    assert env.notificador.pedidos == [] and env.store.recuperaciones == {}


def test_email_sin_distinguir_mayusculas(env, ana):
    pedir(env, "ANA@Example.com")
    assert env.notificador.pedidos[0]["email"] == "ana@example.com"


def test_un_pedido_nuevo_anula_el_anterior(env, ana):
    pedir(env)
    env.limiter.pasar_un_minuto()
    pedir(env)

    viejo, nuevo = (token_del_link(p) for p in env.notificador.pedidos)
    with pytest.raises(TokenRecuperacionInvalido):
        restablecer(env, viejo)
    restablecer(env, nuevo)


def test_el_link_no_va_a_los_logs(env, ana, capsys):
    pedir(env)
    token = token_del_link(env.notificador.pedidos[0])

    salida = capsys.readouterr()
    assert token not in salida.out + salida.err
    assert "ana@example.com" not in salida.out + salida.err


# --- Límites -------------------------------------------------------------------------------------


def test_limite_por_ip(env, ana):
    for i in range(10):
        pedir(env, f"otro{i}@example.com")
    with pytest.raises(LimiteExcedido) as exc:
        pedir(env)
    assert exc.value.retry_after == 60


def test_dos_pedidos_seguidos_del_mismo_email(env, ana):
    pedir(env)
    anterior = env.store.recuperaciones[ana.id]

    assert pedir(env) is None

    assert len(env.notificador.pedidos) == 1 and env.store.recuperaciones[ana.id] == anterior


def test_maximo_cinco_por_hora(env, ana):
    for _ in range(6):
        pedir(env)
        env.limiter.pasar_un_minuto()
    assert len(env.notificador.pedidos) == 5


def test_sin_limitador_igual_manda(env, ana):
    env.limiter.caido = True

    pedir(env)

    assert len(env.notificador.pedidos) == 1


# --- Falla de notificaciones ---------------------------------------------------------------------


def test_notificaciones_caido_anula_el_token_y_no_cuenta(env, ana):
    env.notificador.caido = True

    assert pedir(env) is None

    assert env.store.recuperaciones == {}
    assert env.limiter.envio_reciente == set() and env.limiter.envios_hora["ana@example.com"] == 0

    env.notificador.caido = False
    pedir(env)  # enseguida, sin esperar el minuto
    assert len(env.notificador.pedidos) == 1 and ana.id in env.store.recuperaciones


def test_sin_notificador_configurado(env, ana):
    env.deps.notificador = None

    pedir(env)

    assert env.store.recuperaciones == {}


# --- Restablecimiento ----------------------------------------------------------------------------


def iniciar(env, password="secreta123"):
    return IniciarSesion(env.deps)(email="ana@example.com", password=password, ip=IP)


def test_restablecer(env, ana):
    sesiones = [iniciar(env), iniciar(env)]
    pedir(env)

    restablecer(env, token_del_link(env.notificador.pedidos[0]), "nueva-clave-1")

    assert iniciar(env, "nueva-clave-1").refresh
    with pytest.raises(CredencialesInvalidas):
        iniciar(env)
    for sesion in sesiones:
        with pytest.raises(SesionInvalida):
            RenovarSesion(env.deps)(sesion.refresh)
    [evento] = env.eventos(events.CONTRASENA_RESTABLECIDA)
    assert evento.data == {"user_id": ana.id}


def test_token_ya_usado(env, ana):
    pedir(env)
    token = token_del_link(env.notificador.pedidos[0])
    restablecer(env, token)

    with pytest.raises(TokenRecuperacionInvalido):
        restablecer(env, token, "otra-clave-2")
    assert len(env.eventos(events.CONTRASENA_RESTABLECIDA)) == 1


def test_token_vencido(env, ana):
    pedir(env)
    env.clock.avanzar(minutes=31)

    with pytest.raises(TokenRecuperacionInvalido) as exc:
        restablecer(env, token_del_link(env.notificador.pedidos[0]))
    assert str(exc.value) == TokenRecuperacionInvalido.MENSAJE


@pytest.mark.parametrize("token", ["no-existe", "", "x" * 600])
def test_token_inexistente(env, ana, token):
    with pytest.raises(TokenRecuperacionInvalido):
        restablecer(env, token)


def test_password_invalida_no_consume_el_token(env, ana):
    pedir(env)
    token = token_del_link(env.notificador.pedidos[0])

    with pytest.raises(DatosInvalidos) as exc:
        restablecer(env, token, "corta")
    assert "password" in exc.value.errores

    restablecer(env, token)


def test_cuenta_desactivada_despues_del_pedido(env, ana):
    pedir(env)
    DesactivarUsuario(env.deps)(actor_id="admin-id", usuario_id=ana.id)

    with pytest.raises(TokenRecuperacionInvalido):
        restablecer(env, token_del_link(env.notificador.pedidos[0]))
    assert env.store.recuperaciones[ana.id].usado_en is None
    assert env.eventos(events.CONTRASENA_RESTABLECIDA) == []
