"""3.2 y 3.3: sincronización de clientes de servicio y emisión de tokens de servicio."""

import pytest
from fakes import crear_entorno

from identity.application.errors import ClienteInvalido, LimiteExcedido
from identity.application.use_cases import EmitirTokenDeServicio, SincronizarClientesDeServicio
from identity.settings import ConfigClienteServicio

SECRETO = "secreto-de-sales-123"
SALES = ConfigClienteServicio("sales", SECRETO, frozenset({"payments:client"}))
SIMULADOR = ConfigClienteServicio("payments-simulador", "secreto-simulador-1", frozenset({"payments:client"}))


def sincronizar(env, *clientes):
    return SincronizarClientesDeServicio(env.deps)(clientes)


def emitir(env, client_id="sales", secret=SECRETO, ip="10.0.0.1"):
    return EmitirTokenDeServicio(env.deps)(client_id=client_id, client_secret=secret, ip=ip)


# --- Sincronización ------------------------------------------------------------------------------


def test_primer_arranque_crea_los_clientes():
    env = crear_entorno()

    assert sincronizar(env, SALES, SIMULADOR) == {"creados": 2, "actualizados": 0, "desactivados": 0}

    sales = env.store.clientes["sales"]
    assert sales.activo and sales.roles == {"payments:client"}
    assert sales.secret_hash == env.hasher.hash(SECRETO)
    assert not env.eventos()  # los clientes de servicio no emiten eventos de dominio


def test_arranque_repetido_no_cambia_nada():
    env = crear_entorno()
    sincronizar(env, SALES)
    antes = env.store.clientes["sales"]

    assert sincronizar(env, SALES) == {"creados": 0, "actualizados": 0, "desactivados": 0}
    assert env.store.clientes["sales"] == antes


def test_secreto_rotado():
    env = crear_entorno()
    sincronizar(env, SALES)

    resumen = sincronizar(env, ConfigClienteServicio("sales", "secreto-nuevo-456789", SALES.roles))

    assert resumen["actualizados"] == 1
    emitir(env, secret="secreto-nuevo-456789")
    with pytest.raises(ClienteInvalido):
        emitir(env, secret=SECRETO)


def test_roles_actualizados():
    env = crear_entorno()
    sincronizar(env, SALES)

    sincronizar(env, ConfigClienteServicio("sales", SECRETO, frozenset({"payments:client", "catalog:reader"})))

    assert env.store.clientes["sales"].roles == {"payments:client", "catalog:reader"}


def test_cliente_quitado_queda_inactivo_y_vuelve_si_se_agrega():
    env = crear_entorno()
    sincronizar(env, SALES, SIMULADOR)

    assert sincronizar(env, SIMULADOR)["desactivados"] == 1
    assert not env.store.clientes["sales"].activo
    with pytest.raises(ClienteInvalido):
        emitir(env)

    sincronizar(env, SALES, SIMULADOR)
    assert env.store.clientes["sales"].activo


# --- Emisión ------------------------------------------------------------------------------------


def test_emision_exitosa():
    env = crear_entorno()
    sincronizar(env, SALES)

    access = emitir(env)

    assert access.token == "service:svc:sales:payments:client"
    assert access.expires_in == 300


@pytest.mark.parametrize(
    ("client_id", "secret"),
    [("sales", "incorrecto-123456"), ("desconocido", SECRETO), ("Sales!", SECRETO), ("", ""), ("x" * 500, SECRETO)],
)
def test_credenciales_invalidas_dan_el_mismo_error(client_id, secret):
    env = crear_entorno()
    sincronizar(env, SALES)

    with pytest.raises(ClienteInvalido):
        emitir(env, client_id=client_id, secret=secret)


def test_inexistente_verifica_contra_el_hash_ficticio():
    env = crear_entorno()

    with pytest.raises(ClienteInvalido):
        emitir(env, client_id="desconocido")

    assert env.hasher.verificaciones == [env.hasher.hash("secreto-inexistente-para-igualar-tiempos")]


def test_cliente_inactivo():
    env = crear_entorno()
    sincronizar(env, SALES)
    sincronizar(env)

    with pytest.raises(ClienteInvalido):
        emitir(env)


def test_bloqueo_tras_10_fallos_aunque_el_secreto_sea_correcto():
    env = crear_entorno()
    sincronizar(env, SALES, SIMULADOR)
    for _ in range(10):
        with pytest.raises(ClienteInvalido):
            emitir(env, secret="incorrecto-123456")

    with pytest.raises(LimiteExcedido) as exc:
        emitir(env)
    assert exc.value.retry_after == 300

    # otro cliente desde la misma IP, y el mismo cliente desde otra IP, siguen funcionando
    emitir(env, client_id="payments-simulador", secret="secreto-simulador-1")
    emitir(env, ip="10.0.0.2")


def test_solo_los_fallos_cuentan():
    env = crear_entorno()
    sincronizar(env, SALES)

    for _ in range(20):
        emitir(env)

    assert env.limiter.fallos_cliente == {}


def test_limitador_caido_no_impide_emitir():
    env = crear_entorno()
    sincronizar(env, SALES)
    env.limiter.caido = True

    assert emitir(env).expires_in == 300
    with pytest.raises(ClienteInvalido):
        emitir(env, secret="incorrecto-123456")
